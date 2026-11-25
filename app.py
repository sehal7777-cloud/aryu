"""
app.py - Der 'Buchhalter' (Web-Interface)
Flask-App, die engine.py nutzt.
"""
import os, io, shutil, secrets
import email_service as mail
from flask import Flask, request, render_template, redirect, url_for, send_file, jsonify, send_from_directory, session, flash, abort
from werkzeug.utils import secure_filename
import engine as E

BASE = E.BASE
UPLOADS = E.UPLOADS
ALLOWED_DOC = {".jpg", ".jpeg", ".png", ".pdf", ".webp", ".bmp", ".tif", ".tiff"}
ALLOWED_BANK = {".csv", ".txt", ".xls", ".xlsx", ".pdf"}

app = Flask(__name__, template_folder=os.path.join(BASE, "templates"))
app.secret_key = os.environ.get("AYRA_SESSION_SECRET") or secrets.token_bytes(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict")

@app.context_processor
def demo_notice():
    return {"demo_mode": os.getenv("AYRA_DEMO") == "1"}

def save_upload(f):
    fn = secure_filename(f.filename)
    dest = os.path.join(UPLOADS, fn)
    # eindeutig
    i = 1
    while os.path.exists(dest):
        base, ext = os.path.splitext(fn)
        dest = os.path.join(UPLOADS, f"{base}_{i}{ext}")
        i += 1
    f.save(dest)
    return dest

@app.route("/")
def index():
    s = E.stats()
    ocr_ready = bool(shutil.which("tesseract"))
    docs = E.recent_docs(12)
    tx = E.recent_tx(10)
    return render_template("dashboard.html", stats=s, docs=docs, tx=tx,
                           cat_labels=E.CAT_LABEL, ocr_ready=ocr_ready)

@app.route("/upload", methods=["POST"])
def upload():
    if not shutil.which("tesseract"):
        return jsonify({"results": [{"name": "OCR", "status": "error", "msg": "Tesseract ist nicht installiert. Belegerkennung ist nicht verfügbar."}]}), 503
    files = request.files.getlist("files")
    note = request.form.get("note", "")
    results = []
    for f in files:
        if not f or f.filename == "":
            continue
        ext = os.path.splitext(f.filename)[1].lower()
        if ext not in ALLOWED_DOC:
            results.append({"name": f.filename, "status": "skipped", "msg": "Format nicht unterstützt"})
            continue
        if ext == ".pdf" and not shutil.which("pdftoppm"):
            results.append({"name": f.filename, "status": "error", "msg": "Poppler fehlt. PDF-Erkennung ist nicht verfügbar."})
            continue
        dest = save_upload(f)
        try:
            doc = E.process_document(dest, f.filename, note or None)
            if "error" in doc and doc["error"] == "duplicate":
                results.append({"name": f.filename, "status": "dup", "msg": "Duplikat (schon vorhanden)"})
            else:
                results.append({"id": doc["id"], "name": doc["vendor"] or f.filename, "status": "ok",
                                "cat": E.CAT_LABEL.get(doc["category"], doc["category"]),
                                "needs_category": doc["category"] == "sonstiges",
                                "amount": doc["amount"], "date": doc["doc_date"]})
        except Exception as e:
            results.append({"name": f.filename, "status": "error", "msg": str(e)[:200]})
    return jsonify({"results": results})

@app.route("/upload_bank", methods=["POST"])
def upload_bank():
    files = request.files.getlist("files")
    total = 0
    msgs = []
    for f in files:
        if not f or f.filename == "":
            continue
        ext = os.path.splitext(f.filename)[1].lower()
        if ext not in ALLOWED_BANK:
            msgs.append(f"{f.filename}: Format nicht unterstützt")
            continue
        if ext == ".pdf" and (not shutil.which("pdftoppm") or not shutil.which("tesseract")):
            msgs.append(f"{f.filename}: PDF-Erkennung benötigt Poppler und Tesseract.")
            continue
        dest = save_upload(f)
        try:
            n = E.import_bank(dest, f.filename)
            total += n
            msgs.append(f"{f.filename}: {n} Umsätze importiert")
        except Exception as e:
            msgs.append(f"{f.filename}: Fehler {str(e)[:150]}")
    return jsonify({"imported": total, "msgs": msgs})

@app.route("/match", methods=["POST"])
def match():
    E.match_transactions()
    return jsonify({"ok": True})

@app.route("/review")
def review():
    docs = E.all_docs()
    return render_template("review.html", docs=docs, cat_labels=E.CAT_LABEL,
                           cat_keys=E.CAT_KEYS, cats=E.CATEGORIES)

@app.route("/doc/<int:doc_id>", methods=["GET", "POST"])
def doc_detail(doc_id):
    if request.method == "POST":
        category = request.form.get("category")
        vendor = request.form.get("vendor")
        date = request.form.get("doc_date")
        amount = request.form.get("amount")
        note = request.form.get("note")
        amt = None
        if amount not in (None, ""):
            try:
                amt = float(amount.replace(",", "."))
            except Exception:
                amt = None
        E.reclassify(doc_id, category, vendor, amt, date, note, learn=True)
        return redirect(url_for("doc_detail", doc_id=doc_id))
    d = E.get_doc(doc_id)
    if not d:
        return "nicht gefunden", 404
    return render_template("doc.html", d=d, cat_labels=E.CAT_LABEL,
                           cat_keys=E.CAT_KEYS, cats=E.CATEGORIES)

@app.route("/doc/<int:doc_id>/delete", methods=["POST"])
def doc_delete(doc_id):
    E.delete_doc(doc_id)
    return redirect(url_for("review"))

@app.route("/bank")
def bank():
    tx = E.recent_tx(200)
    docs = E.all_docs()
    pairs = []
    open_tx = []
    for t in tx:
        if t["matched_doc_id"] and t["matched_doc_id"] > 0:
            doc = next((d for d in docs if d["id"] == t["matched_doc_id"]), None)
            pairs.append((doc, t))
        elif t["amount"] is not None and t["amount"] < 0:
            open_tx.append(t)
    inflow = [t for t in tx if t["amount"] is not None and t["amount"] >= 0]
    matched_sum = sum(abs(t["amount"] or 0) for _, t in pairs)
    return render_template("bank.html", pairs=pairs, open_tx=open_tx, inflow=inflow,
                           matched_sum=matched_sum, docs=docs, cat_labels=E.CAT_LABEL)

@app.route("/ordner")
def ordner():
    tree = E.folder_tree()
    return render_template("ordner.html", tree=tree, cat_labels=E.CAT_LABEL)

@app.route("/vendor_rules")
def vendor_rules():
    rules = E.list_vendor_rules()
    return render_template("vendor_rules.html", rules=rules, cat_labels=E.CAT_LABEL)

@app.route("/vendor_rules/<key>/delete", methods=["POST"])
def vendor_rule_delete(key):
    import sqlite3
    c = E.db()
    c.execute("DELETE FROM vendor_rules WHERE vendor_key=?", (key,))
    c.commit(); c.close()
    return redirect(url_for("vendor_rules"))

def package_page(error=None, code=200):
    periods = sorted({d['doc_date'][:7] for d in E.all_docs() if d['doc_date'] and len(d['doc_date']) >= 7}, reverse=True)
    return render_template('package.html', periods=periods, pkgs=E.list_packages(), error=error), code

@app.route('/package', methods=['GET', 'POST'])
def package():
    if request.method == 'GET':
        return package_page()
    try:
        path = E.build_package(request.form.get('period','all'), anonymize=request.form.get('anonymize') == 'on',
            exclude_private=request.form.get('exclude_private') == 'on',
            start_date=request.form.get('start_date'), end_date=request.form.get('end_date'))
        if not path:
            return package_page('Keine Belege für diesen Zeitraum gefunden.', 400)
        return send_file(path, as_attachment=True, download_name=os.path.basename(path))
    except ValueError as e:
        return package_page(str(e), 400)

@app.route("/packages/<int:pkg_id>/download")
def pkg_download(pkg_id):
    c = E.db()
    r = c.execute("SELECT zip_path FROM packages WHERE id=?", (pkg_id,)).fetchone()
    c.close()
    if not r:
        return "nicht gefunden", 404
    return send_file(r["zip_path"], as_attachment=True,
                     download_name=os.path.basename(r["zip_path"]))

@app.route("/file/<int:doc_id>")
def file_view(doc_id):
    d = E.get_doc(doc_id)
    if not d or not d["archive_path"] or not os.path.exists(d["archive_path"]):
        return "Datei nicht gefunden", 404
    return send_file(d["archive_path"])

@app.route("/service-worker.js")
def service_worker():
    response = send_from_directory(os.path.join(BASE, "static"), "service-worker.js")
    response.headers["Cache-Control"] = "no-cache"
    return response

# E-mail is intentionally manual, read-only and limited to local use.
def email_owner():
    if 'mail_owner' not in session:
        session['mail_owner'] = secrets.token_urlsafe(24)
    return session['mail_owner']

def email_csrf():
    if 'mail_csrf' not in session:
        session['mail_csrf'] = secrets.token_urlsafe(32)
    return session['mail_csrf']

def verify_email_post():
    if not secrets.compare_digest(session.get('mail_csrf', ''), request.form.get('csrf', '')) or not session.get('mail_csrf'):
        abort(403)

def allow_local_mail():
    # The existing app has no login; credentials must never be accepted via a remote/public preview.
    if os.getenv('AYRA_DEMO') == '1' or request.remote_addr not in ('127.0.0.1', '::1'):
        abort(403)

@app.route('/email')
def email_page():
    return render_template('email.html', items=mail.list_items(email_owner()), csrf=email_csrf())

@app.route('/email/demo', methods=['POST'])
def email_demo():
    verify_email_post()
    if os.getenv('AYRA_DEMO') != '1': abort(403)
    account = request.form.get('account','')
    if account not in ('Geschäftlich · Beispiel', 'Privat · Beispiel', 'Gmail · Beispiel', 'Outlook / Hotmail · Beispiel', 'GMX · Beispiel', 'WEB.DE · Beispiel'): abort(400)
    import re
    example_email=request.form.get('example_email','').strip().lower()
    if not re.fullmatch(r'[a-z0-9._%+\-]+@example\.(com|org|net)', example_email) or len(example_email)>120:
        flash('Bitte nur eine erfundene Adresse wie name@example.com eingeben.', 'error')
        return redirect(url_for('email_page'))
    filename='beleg_edeka_2026-02-28.jpg' if account.startswith(('Geschäftlich', 'Gmail', 'GMX')) else 'beleg_aral_2026-03-14.jpg'
    with open(os.path.join(BASE,'samples',filename),'rb') as f: data=f.read()
    mail.add_items(email_owner(), [{'account':account + ' · ' + example_email,'sender':'Test-Absender','subject':'Beispielrechnung – keine echte E-Mail','date':'','filename':filename,'data':data}])
    flash('Beispiel-Anhang gefunden. Bitte auswählen.', 'ok')
    return redirect(url_for('email_page'))

@app.route('/email/search', methods=['POST'])
def email_search():
    allow_local_mail(); verify_email_post()
    provider=request.form.get('provider','');username=request.form.get('username','').strip();password=request.form.get('password','');account=request.form.get('account','').strip()[:60]
    if not username or not password or not account:
        flash('Bitte alle Felder ausfüllen.', 'error'); return redirect(url_for('email_page'))
    try:
        items=mail.scan(provider,username,password,account)
        mail.add_items(email_owner(),items)
        flash(f'{len(items)} mögliche Anhänge gefunden. Bitte prüfen und auswählen.', 'ok')
    except Exception:
        flash('Die Suche ist fehlgeschlagen. Prüfe IMAP-Einstellungen, Zugangsdaten und ob ein App-Passwort benötigt wird.', 'error')
    finally:
        password = None
    return redirect(url_for('email_page'))

@app.route('/email/import', methods=['POST'])
def email_import():
    verify_email_post()
    if os.getenv('AYRA_DEMO') != '1': allow_local_mail()
    tokens=request.form.getlist('selected')[:60]
    if not tokens:
        flash('Bitte wähle mindestens einen Anhang aus.', 'error'); return redirect(url_for('email_page'))
    counts={'ok':0,'duplicate':0,'failed':0}
    for token in tokens:
        item=mail.pop_item(email_owner(),token)
        if not item: counts['failed']+=1; continue
        fn=item['filename'];ext=os.path.splitext(fn)[1].lower()
        if ext in ALLOWED_DOC and (not shutil.which('tesseract') or (ext=='.pdf' and not shutil.which('pdftoppm'))):
            counts['failed']+=1; mail.add_items(email_owner(),[item]); continue
        path=os.path.join(UPLOADS, secrets.token_hex(12)+'_'+fn)
        try:
            with open(path,'xb') as f:f.write(item['data'])
            if ext in ('.csv','.txt','.xls','.xlsx'):
                n=E.import_bank(path,fn);counts['ok']+=1 if n else 0;counts['failed']+=0 if n else 1
            elif ext in ALLOWED_DOC:
                result=E.process_document(path,fn)
                if result.get('error')=='duplicate': counts['duplicate']+=1
                else: counts['ok']+=1
            else:counts['failed']+=1
        except Exception:
            counts['failed']+=1
        finally:
            try:os.remove(path)
            except OSError:pass
    flash(f"Übernommen: {counts['ok']}. Duplikate: {counts['duplicate']}. Nicht verarbeitet: {counts['failed']}. Bitte Ergebnisse überprüfen.", 'ok' if not counts['failed'] else 'error')
    return redirect(url_for('email_page'))

@app.route('/email/clear', methods=['POST'])
def email_clear():
    verify_email_post();mail.clear_items(email_owner());flash('Suchergebnisse verworfen.', 'ok');return redirect(url_for('email_page'))

@app.route("/health")
def health():
    return "ok"

# ---------------------------------------------------------------------------
# Scan (Kamera erfassen) – nur im Browser, nichts verlässt das Gerät
# ---------------------------------------------------------------------------
@app.route("/scan")
def scan():
    return render_template("scan.html", cat_labels=E.CAT_LABEL)

# ---------------------------------------------------------------------------
# Assistent – offene Punkte & Rückfragen
# ---------------------------------------------------------------------------
@app.route("/assistent")
def assistent():
    items = E.assistant_items()
    return render_template("assistent.html", items=items, cats=E.CATEGORIES,
                           cat_labels=E.CAT_LABEL)

@app.route("/assistent/answer", methods=["POST"])
def assistent_answer():
    kind = request.form.get("kind")
    item_id = int(request.form.get("id"))
    if kind == "set_category":
        E.set_doc_category(item_id, request.form.get("category"))
    elif kind == "ignore_tx":
        E.ignore_tx(item_id)
    elif kind == "mark_private":
        E.mark_doc_private(item_id)
    return jsonify({"ok": True})

# ---------------------------------------------------------------------------
# DATEV-Export
# ---------------------------------------------------------------------------
@app.route('/datev', methods=['POST'])
def datev():
    try:
        path = E.build_datev(request.form.get('period','all'), exclude_private=request.form.get('exclude_private') == 'on',
            start_date=request.form.get('start_date'), end_date=request.form.get('end_date'))
        if not path:
            return package_page('Keine Belege für diesen Zeitraum gefunden.', 400)
        return send_file(path, as_attachment=True, download_name=os.path.basename(path))
    except ValueError as e:
        return package_page(str(e), 400)

# ---------------------------------------------------------------------------
# "Senden & abschließen" – ein Knopf für alles
# ---------------------------------------------------------------------------
@app.route("/send", methods=["POST"])
def send_all():
    period = request.form.get("period", "all")
    anonymize = request.form.get("anonymize") == "on"
    exclude = request.form.get("exclude_private") == "on"
    E.match_transactions()
    try:
        zip_path = E.build_package(period, anonymize=anonymize, exclude_private=exclude)
    except ValueError as e:
        flash(str(e), 'error')
        return redirect(url_for('package'))
    if not zip_path:
        flash("Noch keine Belege vorhanden. Bitte zuerst Belege hinzufügen.", "error")
        return redirect(url_for("package"))
    return send_file(zip_path, as_attachment=True,
                     download_name=os.path.basename(zip_path))

if __name__ == "__main__":
    # 0.0.0.0 für Live-Preview
    app.run(host="0.0.0.0" if os.getenv("AYRA_DEMO") == "1" else "127.0.0.1", port=5000, debug=False, threaded=True)
