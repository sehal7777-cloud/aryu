"""
app.py - Der 'Buchhalter' (Web-Interface)
Flask-App, die engine.py nutzt.
"""
import os, io, shutil, secrets, re, time, hashlib, csv
import requests
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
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
# Production must set a stable AYRA_SESSION_SECRET; otherwise sessions reset on restart.
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("AYRA_COOKIE_SECURE","1")=="1",
    MAX_CONTENT_LENGTH=int(os.environ.get("AYRA_MAX_UPLOAD_MB","100"))*1024*1024)
PUBLIC_ENDPOINTS={"index","login","register","forgot","reset_password","health","static","service_worker"}
_attempts={}
def current_user():
    uid=session.get("user_id")
    if not uid: return None
    c=E.db(); r=c.execute("SELECT id,email FROM users WHERE id=?",(uid,)).fetchone(); c.close()
    return dict(r) if r else None
def csrf_token():
    if "csrf" not in session: session["csrf"]=secrets.token_urlsafe(32)
    return session["csrf"]
def check_csrf():
    if not session.get("csrf") or not secrets.compare_digest(session["csrf"],request.form.get("csrf","")): abort(403)
@app.before_request
def require_login():
    E.set_current_user(session.get("user_id"))
    if request.endpoint in PUBLIC_ENDPOINTS or request.path.startswith("/static/"): return None
    if not session.get("user_id"):
        if request.method=="POST" or request.path.startswith(("/upload","/match","/assistent/answer")):
            return jsonify({"error":"Bitte zuerst anmelden."}),401
        return redirect(url_for("login",next=request.path))
    return None
@app.after_request
def security_headers(resp):
    resp.headers.update({"X-Content-Type-Options":"nosniff","X-Frame-Options":"DENY",
      "Referrer-Policy":"same-origin","X-Ayra-Build":os.environ.get("RAILWAY_GIT_COMMIT_SHA","local")[:12]})
    if resp.mimetype=="text/html" or request.path=="/service-worker.js":
        resp.headers["Cache-Control"]="no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Pragma"]="no-cache"; resp.headers["Expires"]="0"
    elif request.path.startswith("/static/ayra-"):
        resp.headers["Cache-Control"]="public, max-age=31536000, immutable"
    return resp
def rate_limited(key):
    now=time.time(); hits=[t for t in _attempts.get(key,[]) if now-t<900]; _attempts[key]=hits
    return len(hits)>=10
def note_attempt(key): _attempts.setdefault(key,[]).append(time.time())
def valid_email(v): return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",v or "")) and len(v)<=254
def start_session(user):
    session.clear(); session["user_id"]=user["id"]; session["csrf"]=secrets.token_urlsafe(32); E.set_current_user(user["id"])
@app.route("/register",methods=["GET","POST"])
def register():
    error=None
    if request.method=="POST":
        check_csrf(); email=request.form.get("email","").strip().lower(); pw=request.form.get("password","")
        if not valid_email(email): error="Bitte eine gültige E-Mail eingeben."
        elif len(pw)<10: error="Passwort bitte mindestens 10 Zeichen."
        else:
            c=E.db()
            try:
                cur=c.execute("INSERT INTO users(email,password_hash,created_at) VALUES(?,?,datetime('now'))",(email,generate_password_hash(pw)))
                c.commit(); user={"id":cur.lastrowid,"email":email}
            except Exception: user=None; error="Diese E-Mail ist schon registriert. Bitte anmelden."
            finally:c.close()
            if user:
                E.claim_legacy_data(user["id"],email); start_session(user); return redirect(url_for("index"))
    return render_template("auth.html",mode="register",error=error,csrf=csrf_token())
@app.route("/login",methods=["GET","POST"])
def login():
    error=None
    if request.method=="POST":
        check_csrf(); email=request.form.get("email","").strip().lower(); pw=request.form.get("password","")
        key=(request.remote_addr,email)
        if rate_limited(key): error="Zu viele Versuche. Bitte 15 Minuten warten."
        else:
            c=E.db(); r=c.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone(); c.close()
            if r and check_password_hash(r["password_hash"],pw):
                c=E.db(); c.execute("UPDATE users SET last_login_at=datetime('now') WHERE id=?",(r["id"],)); c.commit(); c.close()
                start_session(dict(r)); nxt=request.args.get("next","/")
                return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("index"))
            note_attempt(key); error="E-Mail oder Passwort stimmt nicht."
    return render_template("auth.html",mode="login",error=error,csrf=csrf_token())
@app.route("/logout",methods=["POST"])
def logout():
    check_csrf(); session.clear(); E.set_current_user(None); return redirect(url_for("login"))
def smtp_ready(): return all(os.environ.get(k) for k in ("RESEND_API_KEY","RESEND_FROM_EMAIL","APP_BASE_URL"))
@app.route("/forgot",methods=["GET","POST"])
def forgot():
    msg=None
    if request.method=="POST":
        check_csrf(); email=request.form.get("email","").strip().lower()
        if smtp_ready() and valid_email(email):
            c=E.db(); r=c.execute("SELECT id FROM users WHERE email=?",(email,)).fetchone()
            if r:
                token=secrets.token_urlsafe(32)
                c.execute("INSERT OR REPLACE INTO password_resets(token_hash,user_id,expires_at) VALUES(?,?,datetime('now','+1 hour'))",(hashlib.sha256(token.encode()).hexdigest(),r["id"])); c.commit()
                link=os.environ["APP_BASE_URL"].rstrip("/")+"/reset/"+token
                try:
                    requests.post("https://api.resend.com/emails",timeout=15,
                      headers={"Authorization":"Bearer "+os.environ["RESEND_API_KEY"],"Content-Type":"application/json"},
                      json={"from":os.environ["RESEND_FROM_EMAIL"],"to":[email],
                            "subject":"Ayra Passwort zurücksetzen",
                            "text":"Öffne diesen Link innerhalb von 1 Stunde:\n"+link+"\n\nWenn du das nicht warst, ignoriere diese E-Mail."})
                except Exception: pass
            c.close()
        msg="Wenn die E-Mail registriert ist und E-Mail-Versand eingerichtet ist, kommt ein Link." if smtp_ready() else "Passwort-Vergessen ist noch nicht eingerichtet. In Railway RESEND_API_KEY, RESEND_FROM_EMAIL und APP_BASE_URL setzen."
    return render_template("auth.html",mode="forgot",error=msg,csrf=csrf_token(),smtp_ready=smtp_ready())
@app.route("/reset/<token>",methods=["GET","POST"])
def reset_password(token):
    error=None; th=hashlib.sha256(token.encode()).hexdigest()
    if request.method=="POST":
        check_csrf(); pw=request.form.get("password","")
        if len(pw)<10: error="Passwort bitte mindestens 10 Zeichen."
        else:
            c=E.db(); r=c.execute("SELECT user_id FROM password_resets WHERE token_hash=? AND used_at IS NULL AND expires_at>datetime('now')",(th,)).fetchone()
            if not r: error="Link ist abgelaufen oder schon benutzt."
            else:
                c.execute("UPDATE users SET password_hash=? WHERE id=?",(generate_password_hash(pw),r["user_id"]))
                c.execute("UPDATE password_resets SET used_at=datetime('now') WHERE token_hash=?",(th,)); c.commit(); c.close()
                return redirect(url_for("login"))
            c.close()
    return render_template("auth.html",mode="reset",error=error,csrf=csrf_token())


@app.context_processor
def demo_notice():
    return {"demo_mode": False,"current_user":current_user(),"csrf":csrf_token()}

def save_upload(f):
    fn = secure_filename(f.filename)
    folder=os.path.join(UPLOADS,str(session.get("user_id"))); os.makedirs(folder,exist_ok=True); dest=os.path.join(folder,secrets.token_hex(6)+"_"+fn)
    # eindeutig
    i = 1
    while os.path.exists(dest):
        base, ext = os.path.splitext(fn)
        dest = os.path.join(folder, f"{base}_{i}{ext}")
        i += 1
    f.save(dest)
    return dest

AYRA_EMBED_URL = os.environ.get("AYRA_EMBED_URL", "https://muse.ai/s/kassensystem-beleg-scan-premium-xixs6xvmxgrxxxcexk/7_TobdS-Dq04BUjTuw65J_BcAxKUHkJ88z1rpJoCueA")

@app.route("/")
def index():
    # Ayra – Beleg-Scan Ultra Premium, Vollbild ohne alte Oberfläche.
    html = f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Ayra – Beleg-Scan Ultra Premium</title>
<style>html,body{{margin:0;padding:0;width:100%;height:100%;background:#fff;overflow:hidden}}iframe{{display:block;width:100vw;height:100dvh;border:0;background:#fff}}</style>
</head><body>
<iframe src="{AYRA_EMBED_URL}" title="Ayra – Beleg-Scan Ultra Premium" allow="camera; microphone; clipboard-read; clipboard-write; fullscreen" allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe>
<script>
(function(){{
  var frame=document.querySelector('iframe'), loaded=false;
  frame.addEventListener('load',function(){{loaded=true;}});
  setTimeout(function(){{
    try{{
      // Blockierte Einbettung bleibt leer / about:blank; dann direkt öffnen.
      if(!loaded || frame.contentWindow.location.href==='about:blank') location.replace(frame.src);
    }}catch(e){{ /* Cross-origin geladen: Einbettung läuft. */ }}
  }},6000);
}})();
</script>
<noscript><meta http-equiv="refresh" content="0;url={AYRA_EMBED_URL}"></noscript>
</body></html>"""
    return app.response_class(html, mimetype="text/html")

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
        check_csrf()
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
    check_csrf(); E.delete_doc(doc_id)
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

@app.route("/vendor_rules")
def vendor_rules():
    rules = E.list_vendor_rules()
    return render_template("vendor_rules.html", rules=rules, cat_labels=E.CAT_LABEL)

@app.route("/vendor_rules/<key>/delete", methods=["POST"])
def vendor_rule_delete(key):
    check_csrf()
    import sqlite3
    c = E.db()
    c.execute("DELETE FROM vendor_rules WHERE vendor_key=? AND user_id=?", (key,session["user_id"]))
    c.commit(); c.close()
    return redirect(url_for("review"))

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
    r = c.execute("SELECT zip_path FROM packages WHERE id=? AND user_id=?", (pkg_id,session["user_id"])).fetchone()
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
        session['mail_owner'] = str(session.get('user_id'))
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
    if os.getenv('AYRA_ALLOW_IMAP') != '1' and request.remote_addr not in ('127.0.0.1', '::1'):
        abort(403)

@app.route('/email')
def email_page():
    return render_template('email.html', items=mail.list_items(email_owner()), csrf=email_csrf())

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
    allow_local_mail()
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
    return jsonify({"ok":True,"app":"Ayra – Beleg-Scan Ultra Premium","build":os.environ.get("RAILWAY_GIT_COMMIT_SHA","local")})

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
    items = E.assistant_items(); q=request.args.get("q","").strip(); ql=q.lower()
    docs=E.all_docs(); total=sum(float(d.get("amount") or 0) for d in docs)
    if not q: answer="Frag mich zum Beispiel: Was fehlt noch?"
    elif "fehlt" in ql: answer=(f"Es gibt {len(items)} offene Punkte. Arbeite sie unten Schritt für Schritt ab." if items else "Nichts fehlt. Alle offenen Punkte sind erledigt.")
    elif "beleg" in ql and ("viele" in ql or "anzahl" in ql): answer=f"Du hast {len(docs)} Belege mit zusammen {eur(total)}."
    elif "scan" in ql or "fotograf" in ql: answer="1. Kamera unten tippen. 2. Bon in den Rahmen legen. 3. Ruhig halten. 4. Nochmal scannen oder Beleg lesen tippen."
    elif "steuer" in ql or "elster" in ql: answer="1. Monat & Steuer öffnen. 2. Umsätze eintragen. 3. Elster öffnen. 4. XML herunterladen und in Mein ELSTER prüfen."
    elif "bank" in ql: answer="Bank öffnen, Kontoauszug hochladen, dann Abgleich starten. Offene Zahlungen siehst du darunter."
    elif "winorder" in ql: answer="WinOrder öffnen und Datei hochladen. CSV-Umsätze liest Ayra. Eine .wob-Datei wird sicher abgelegt."
    else: answer="Dazu habe ich keine gespeicherte Antwort. Frag mich: Was fehlt noch? Wie viele Belege habe ich? Wie scanne ich einen Beleg?"
    return render_template("assistent.html", items=items, cats=E.CATEGORIES,
                           cat_labels=E.CAT_LABEL, q=q, answer=answer)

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


@app.template_filter("eur")
def eur(v):
    try: return f"{float(v):,.2f}".replace(",","X").replace(".",",").replace("X",".")+" €"
    except Exception: return "0,00 €"
SECTION_META={
 "winorder":("Kasse & WinOrder","Datei wählen. Ayra legt sie sicher ab und liest CSV-Umsätze.",["WinOrder-Datei wählen","Ayra prüft die Datei","Umsätze unten sehen"]),
 "tagesabschluss":("Tagesabschluss","Ein Tag, alle Zahlen. Ruhig und klar.",["Datum wählen","Bar und Karte eintragen","Speichern"]),
 "lieferplattformen":("Lieferplattformen","Umsatz und Gebühren je Plattform.",["Plattform wählen","Umsatz eintragen","Gebühren eintragen"]),
 "warenkosten":("Warenkosten","Preis und Kosten je Produkt.",["Produkt eintragen","Preis eintragen","Kosten eintragen"]),
 "mitarbeiter":("Mitarbeiter","Fahrer und Minijobber an einem Platz.",["Name eintragen","Art wählen","Stunden und Lohn eintragen"]),
 "monat-steuer":("Monat & Steuer","Die Zahlen für deinen Elster-Entwurf.",["Monat wählen","Umsätze eintragen","Elster öffnen"]),
 "steuer-topf":("Steuer-Topf","Sieh sofort, wie viel schon gespart ist.",["Ziel eintragen","Gespart eintragen","Stand sehen"]),
 "jahresabschluss":("Jahresabschluss","Das ganze Jahr auf einen Blick.",["Jahr wählen","Einnahmen eintragen","Ausgaben eintragen"]),
 "steuerberater":("Steuerberater","Kontakt und Notizen. Gesendet wird nur mit deinem Ja.",["Name eintragen","E-Mail eintragen","Notiz schreiben"]),
 "dokumente":("Dokumente","Wichtige Dateien sicher ablegen.",["Titel eintragen","Datei wählen","Speichern"]),
 "sicherheit":("Sicherheit","Dein Konto. Deine Daten. Nur für dich.",["E-Mail prüfen","Passwort schützen","Abmelden wenn fertig"]),
 "ordner-neu":("Eigene Ordner","Ordner so nennen, wie du sie brauchst.",["Name eintragen","Speichern","Belege zuordnen"]),
}
FIELD_LABELS={"month":"Monat","sales7":"Umsatz 7 % brutto","sales19":"Umsatz 19 % brutto","cash":"Bar","card":"Karte","date":"Datum","total":"Umsatz gesamt","note":"Notiz","platform":"Plattform","sales":"Umsatz","fees":"Gebühren","product":"Produkt","price":"Preis","cost":"Warenkosten","name":"Name","type":"Art","hours":"Stunden","wage":"Lohn","vat_in":"Vorsteuer","target":"Ziel","saved":"Gespart","year":"Jahr","income":"Einnahmen","expenses":"Ausgaben","status":"Status","email":"E-Mail","title":"Titel","file":"Datei","csv_numbers":"CSV-Zahlen gelesen","csv_sum":"CSV-Summe","csv_error":"Hinweis"}
MONEY={"sales7","sales19","cash","card","total","sales","fees","price","cost","wage","vat_in","target","saved","income","expenses","csv_sum"}
def section_context(kind,records):
    vals=[]
    for r in records:
        d=r.get("data") or {}
        total=(num(d.get("sales7")) or 0)+(num(d.get("sales19")) or 0) if kind in ("winorder","monat-steuer") else (r.get("amount") or num(d.get("total")) or num(d.get("sales")) or 0)
        vals.append((str(r.get("record_date") or d.get("month") or d.get("date") or "")[-7:],float(total or 0)))
    mx=max([v for _,v in vals],default=0)
    chart=[{"label":l or "—","value":v,"pct":round(v/mx*100) if mx else 0} for l,v in reversed(vals[:8])]
    latest=records[0]["data"] if records else {}
    stats=[("Einträge",str(len(records))),("Summe",eur(sum(v for _,v in vals)))]
    if kind in ("winorder","monat-steuer"):
        stats=[("Umsatz gesamt",eur(sum((num((r.get("data") or {}).get("sales7")) or 0)+(num((r.get("data") or {}).get("sales19")) or 0) for r in records))),
               ("7 % Umsatz",eur(sum(num((r.get("data") or {}).get("sales7")) or 0 for r in records))),
               ("19 % Umsatz",eur(sum(num((r.get("data") or {}).get("sales19")) or 0 for r in records))),
               ("Bar / Karte",eur(sum(num((r.get("data") or {}).get("cash")) or 0 for r in records))+" / "+eur(sum(num((r.get("data") or {}).get("card")) or 0 for r in records)))]
    elif kind=="steuer-topf":
        t=num(latest.get("target")) or 0; sv=num(latest.get("saved")) or 0
        stats=[("Ziel",eur(t)),("Gespart",eur(sv)),("Fehlt noch",eur(max(t-sv,0)))]
    elif kind=="warenkosten":
        pr=num(latest.get("price")) or 0; co=num(latest.get("cost")) or 0
        stats=[("Produkte",str(len(records))),("Letzter Preis",eur(pr)),("Gewinn je Stück",eur(pr-co))]
    return {"meta":SECTION_META.get(kind,(kind,"",[])),"stats":stats,"chart":chart,"labels":FIELD_LABELS,"money":MONEY}
SECTIONS={
 "winorder":("WinOrder","Datei hochladen (.wob, CSV, PDF). CSV-Umsätze werden gelesen; .wob wird sicher abgelegt, Auswertung nur wenn Parser/Key eingerichtet ist.",[("Monat","month"),("Umsatz 7 % brutto","sales7"),("Umsatz 19 % brutto","sales19"),("Bar","cash"),("Karte","card")]),
 "tagesabschluss":("Tagesabschluss / Kasse","Umsatz, Bar, Karte und Plattformen eintragen.",[("Datum","date"),("Umsatz gesamt","total"),("Bar","cash"),("Karte","card"),("Notiz","note")]),
 "lieferplattformen":("Lieferplattformen","Lieferando, Uber Eats, Wolt: Umsatz und Gebühren.",[("Plattform","platform"),("Monat","month"),("Umsatz","sales"),("Gebühren","fees")]),
 "warenkosten":("Warenkosten / Gewinn","Produkt, Verkaufspreis und Warenkosten.",[("Produkt","product"),("Preis","price"),("Warenkosten","cost")]),
 "mitarbeiter":("Mitarbeiter / Fahrer","Minijobber und Fahrer verwalten. Lohnmeldung ist nicht verbunden.",[("Name","name"),("Art","type"),("Stunden","hours"),("Lohn","wage")]),
 "monat-steuer":("Monat & Steuer","Monatsumsätze für Elster-Entwurf.",[("Monat","month"),("Umsatz 7 % brutto","sales7"),("Umsatz 19 % brutto","sales19"),("Vorsteuer","vat_in")]),
 "steuer-topf":("Steuer-Topf","Rücklage eintragen und Ziel sehen.",[("Monat","month"),("Ziel","target"),("Gespart","saved")]),
 "jahresabschluss":("Jahresabschluss einfach","Jahr, Einnahmen, Ausgaben und Status.",[("Jahr","year"),("Einnahmen","income"),("Ausgaben","expenses"),("Status","status")]),
 "steuerberater":("Steuerberater","Paket unter Paket & DATEV erstellen. Nichts wird ohne deine Bestätigung gesendet.",[("Name","name"),("E-Mail","email"),("Notiz","note")]),
 "dokumente":("Dokumente","Wichtige Dokumente als Eintrag ablegen.",[("Titel","title"),("Datum","date"),("Notiz","note")]),
 "sicherheit":("Sicherheit","Angemeldet als deine E-Mail. Belege sind nur für dein Konto sichtbar. Passwort vergessen braucht SMTP.",[("Notiz","note")]),
 "ordner-neu":("Belege & Ordner","Eigene Ordner-Namen anlegen; Belege selbst stehen unter Belege.",[("Ordnername","name"),("Notiz","note")]),
}
def num(v):
    try:return float(str(v).replace(".","").replace(",","."))
    except Exception:return None
@app.route("/bereich/<kind>",methods=["GET","POST"])
def section(kind):
    if kind not in SECTIONS: abort(404)
    title,info,fields=SECTIONS[kind]
    if request.method=="POST":
        check_csrf(); data={k:request.form.get(k,"").strip()[:500] for _,k in fields}
        amount=next((num(data[k]) for k in ("total","sales","price","wage","saved","income") if data.get(k)),None)
        date=data.get("date") or data.get("month") or data.get("year") or ""
        file_path=None; f=request.files.get("file")
        if f and f.filename:
            folder=os.path.join(E.STORE,"records",str(session["user_id"])); os.makedirs(folder,exist_ok=True)
            file_path=os.path.join(folder,secrets.token_hex(8)+"_"+secure_filename(f.filename)); f.save(file_path)
            data["file"]=f.filename
            if kind=="winorder" and f.filename.lower().endswith(".csv"):
                try:
                    text=open(file_path,encoding="utf-8-sig",errors="ignore").read()
                    vals=[num(x) for x in re.findall(r"-?\d{1,3}(?:\.\d{3})*,\d{2}|-?\d+\.\d{2}",text)]
                    data["csv_numbers"]=len([v for v in vals if v is not None]); data["csv_sum"]=round(sum(v for v in vals if v),2)
                except Exception:data["csv_error"]="CSV konnte nicht gelesen werden"
            if kind=="winorder" and f.filename.lower().endswith(".wob"):
                data["status"]="Backup sicher abgelegt. Automatische .wob-Auswertung in dieser Installation noch nicht aktiv."
        E.add_record(kind,data.get("name") or data.get("title") or data.get("platform") or title,amount,date,data,file_path)
        return redirect(url_for("section",kind=kind))
    records=E.list_records(kind)
    rich=[]
    for label,key in fields:
        typ="month" if key=="month" else "date" if key=="date" else "email" if key=="email" else "text"
        mode="decimal" if key in MONEY or key in ("hours","year") else "text"
        ph="2026-12" if key=="month" else "0,00" if key in MONEY else label
        rich.append({"label":label,"key":key,"type":typ,"mode":mode,"placeholder":ph,"money":key in MONEY})
    return render_template("section.html",kind=kind,title=title,info=info,fields=rich,records=records,csrf=csrf_token(),**section_context(kind,records))
@app.route("/bereich/<kind>/<int:rid>/delete",methods=["POST"])
def section_delete(kind,rid):
    check_csrf(); E.delete_record(rid); return redirect(url_for("section",kind=kind))
@app.route("/suche")
def search():
    q=request.args.get("q","").strip().lower(); docs=[]; recs=[]
    if q:
        docs=[d for d in E.all_docs() if q in " ".join(str(d.get(k) or "") for k in ("vendor","category","doc_date","note","filename")).lower()]
        c=E.db(); rows=c.execute("SELECT * FROM records WHERE user_id=? ORDER BY id DESC",(session["user_id"],)).fetchall(); c.close()
        recs=[dict(r) for r in rows if q in (str(r["kind"])+" "+str(r["title"] or "")+" "+str(r["data"])).lower()]
    return render_template("search.html",q=q,docs=docs,records=recs)
@app.route("/elster")
def elster():
    rows=E.list_records("monat-steuer")+E.list_records("winorder")
    latest=rows[0]["data"] if rows else {}
    s7=num(latest.get("sales7")) or 0; s19=num(latest.get("sales19")) or 0; vin=num(latest.get("vat_in")) or 0
    k86=round(s7/1.07); k81=round(s19/1.19); due=round(k86*.07+k81*.19-vin,2)
    return render_template("elster.html",month=latest.get("month",""),k81=k81,k86=k86,vat_in=vin,due=due,has=bool(rows))
@app.route("/elster.xml")
def elster_xml():
    rows=E.list_records("monat-steuer")+E.list_records("winorder"); latest=rows[0]["data"] if rows else {}
    month=latest.get("month",""); 
    if not re.fullmatch(r"\d{4}-\d{2}",month or ""): abort(400)
    s7=num(latest.get("sales7")) or 0; s19=num(latest.get("sales19")) or 0; vin=num(latest.get("vat_in")) or 0
    k86=round(s7/1.07); k81=round(s19/1.19); due=round(k86*.07+k81*.19-vin,2); y,m=month.split("-")
    xml=f"""<?xml version="1.0" encoding="ISO-8859-15"?><Anmeldungssteuern xmlns="http://finkonsens.de/elster/elsteranmeldung/ustva/v{y}" version="{y}"><Steuerfall><Umsatzsteuervoranmeldung><Jahr>{y}</Jahr><Zeitraum>{m}</Zeitraum><Kz81>{k81}</Kz81><Kz86>{k86}</Kz86><Kz66>{vin:.2f}</Kz66><Kz83>{due:.2f}</Kz83></Umsatzsteuervoranmeldung></Steuerfall></Anmeldungssteuern>"""
    return app.response_class(xml,mimetype="application/xml",headers={"Content-Disposition":f"attachment; filename=ayra-elster-{month}.xml"})

if __name__ == "__main__":
    # 0.0.0.0 für Live-Preview
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT","5000")), debug=False, threaded=True)
