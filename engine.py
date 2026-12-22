"""
engine.py - Die "Buchhalter"-Engine
OCR, Daten-Extraktion, Kategorisierung, Bank-Abgleich und Steuerberater-Export.

Alle Pfade sind relativ zu BASE (= Ordner dieser App).
"""
import os, re, sqlite3, shutil, hashlib, io, datetime, json, subprocess, tempfile, secrets, contextvars
from PIL import Image, ImageOps, ImageFilter
import pytesseract
from pdf2image import convert_from_path

BASE = os.path.dirname(os.path.abspath(__file__))
# On Railway attach a persistent volume and set AYRA_DATA_DIR to its mount path.
STORE = os.path.abspath(os.environ.get("AYRA_DATA_DIR") or BASE)
DATA = os.path.join(STORE, "data")
INBOX = os.path.join(STORE, "inbox")
ARCHIVE = os.path.join(STORE, "archive")
BANK = os.path.join(STORE, "bank")
PKGS = os.path.join(STORE, "packages")
UPLOADS = os.path.join(STORE, "uploads")
_current_user = contextvars.ContextVar("ayra_current_user", default=None)
def set_current_user(user_id): return _current_user.set(user_id)
def uid(): return _current_user.get()
DB = os.path.join(DATA, "buchhalter.db")

os.makedirs(DATA, exist_ok=True)
os.makedirs(INBOX, exist_ok=True)
os.makedirs(ARCHIVE, exist_ok=True)
os.makedirs(BANK, exist_ok=True)
os.makedirs(PKGS, exist_ok=True)
os.makedirs(UPLOADS, exist_ok=True)

TESS_LANG = "deu+eng"

# ---------------------------------------------------------------------------
# Kategorien (speziell für Gastronomie / Pizzeria-Betrieb)
# Jede Kategorie hat ein Key, ein Label und Keyword-Trigger.
# ---------------------------------------------------------------------------
CATEGORIES = [
    {"key": "tankstelle", "label": "Tankstelle & Kraftstoff",
     "kw": ["aral", "shell", "esso", "total", "totalenergies", "jet", "avia", "agip",
            "tankstelle", "kraftstoff", "benzin", "diesel", "super e10", "super plus",
            "kraftstoff", "mineralöl"]},
    {"key": "lebensmittel", "label": "Lebensmittel & Einkauf",
     "kw": ["edeka", "rewe", "aldi", "lidl", "penny", "metro", "real", "frische",
            "gemüse", "obst", "lebensmittel", "feinkost", "getränkemarkt", "getränke",
            "cash & carry", "grossmarkt", "großmarkt", "späti", "kiosk"]},
    {"key": "gastronomie", "label": "Gastronomie & Lieferanten",
     "kw": ["pizza", "pizzeria", "ristorante", "trattoria", "lieferant", "gastro",
            "küche", "lebensmittelgroßhandel", "vorbereitet", "food", "catering",
            "fleischerei", "metzgerei", "bäckerei"]},
    {"key": "personal", "label": "Personal & Mitarbeiter",
     "kw": ["gehalt", "lohn", "lohnsteuer", "minijob", "mitarbeiter", "sozialversicherung",
            "kurzarbeit", "rentenversicherung", "krankenkasse", "arbeitsamt", "agentur für arbeit"]},
    {"key": "auto", "label": "Auto & Fahrzeug",
     "kw": ["werkstatt", "reifen", "autohaus", "kfz", "tüv", "dekra", "adac", "ölwechsel",
            "verschleiß", "waschanlage", "atuprivate", "nordbayern", "tyre"]},
    {"key": "bau_werkzeug", "label": "Baustelle & Werkzeug",
     "kw": ["baustelle", "baustoff", "baumarkt", "werkzeug", "bohrmaschine", "hammer", "zement", "baustahl", "bohrer", "schrauben", "obi markt", "hornbach", "bauhaus"]},
    {"key": "buero_it", "label": "Büro, IT & Software",
     "kw": ["office", "tinte", "drucker", "papier", "toner", "software", "computer",
            "laptop", "amazon", "it-dienstleistung", "webhosting", "domain", "voip"]},
    {"key": "werbung", "label": "Werbung & Marketing",
     "kw": ["werbung", "marketing", "flyer", "facebook", "instagram", "google ads",
            "werbeagentur", "plakate", "werbe"]},
    {"key": "miete_util", "label": "Miete, Strom & Versicherung",
     "kw": ["miete", "nebenkosten", "strom", "wasser", "gas", "versicherung", "telekom",
            "vodafone", "o2", "unitymedia", "internet", "gewerbe", "grundsteuer", "abwasser"]},
    {"key": "reise", "label": "Reise & Bewirtung",
     "kw": ["hotel", "bewirtung", "reise", "bahn", "flixbus", "lufthansa", "db ", "gasthaus",
            "restaurant", "bewirtungsbeleg", "tagung", "messe"]},
    {"key": "sonstiges", "label": "Sonstiges Betrieb",
     "kw": []},
]
CAT_LABEL = {c["key"]: c["label"] for c in CATEGORIES}
CAT_KEYS = [c["key"] for c in CATEGORIES]

# Saubere, deutsche Ordnernamen (ohne Sonderzeichen) – das ist der „Tisch"
CAT_FOLDER = {
    "tankstelle": "Tankstelle",
    "lebensmittel": "Einkauf_Lebensmittel",
    "gastronomie": "Gastronomie_Lieferanten",
    "personal": "Personal_Mitarbeiter",
    "auto": "Auto_Reparatur_Fahrzeug",
    "bau_werkzeug": "Baustelle_Werkzeug",
    "buero_it": "Buero_IT_Software",
    "werbung": "Werbung_Marketing",
    "miete_util": "Miete_Strom_Versicherung",
    "reise": "Reise_Bewirtung",
    "sonstiges": "Sonstiges",
}

def folder_name(cat_key):
    return CAT_FOLDER.get(cat_key, cat_key)

# ---------------------------------------------------------------------------
# Datenbank
# ---------------------------------------------------------------------------
def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS documents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        filename TEXT,
        original_path TEXT,
        archive_path TEXT,
        mime TEXT,
        ext TEXT,
        uploaded_at TEXT,
        ocr_text TEXT,
        vendor TEXT,
        doc_date TEXT,
        amount REAL,
        vat_rate REAL,
        net REAL,
        category TEXT,
        payment_type TEXT DEFAULT 'unknown',
        bank_tx_id INTEGER,
        status TEXT DEFAULT 'new',
        note TEXT,
        hash TEXT
    );
    CREATE TABLE IF NOT EXISTS bank_tx (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source_file TEXT,
        booking_date TEXT,
        value_date TEXT,
        counterparty TEXT,
        purpose TEXT,
        amount REAL,
        raw_text TEXT,
        matched_doc_id INTEGER,
        category TEXT,
        note TEXT
    );
    CREATE TABLE IF NOT EXISTS vendor_rules (
        vendor_key TEXT PRIMARY KEY,
        category TEXT,
        count INTEGER DEFAULT 1,
        last_used TEXT
    );
    CREATE TABLE IF NOT EXISTS packages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        period_label TEXT,
        created_at TEXT,
        zip_path TEXT,
        doc_count INTEGER,
        total REAL
    );
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL, created_at TEXT NOT NULL, last_login_at TEXT);
    CREATE TABLE IF NOT EXISTS password_resets (
        token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at TEXT NOT NULL, used_at TEXT);
    CREATE TABLE IF NOT EXISTS records (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, kind TEXT NOT NULL,
        title TEXT, amount REAL, record_date TEXT, data TEXT NOT NULL DEFAULT '{}',
        file_path TEXT, created_at TEXT NOT NULL);
    """)
    for table in ("documents","bank_tx","vendor_rules","packages"):
        cols={r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        if "user_id" not in cols: c.execute(f"ALTER TABLE {table} ADD COLUMN user_id INTEGER")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS vendor_rules_user_key ON vendor_rules(user_id,vendor_key)")
    c.execute("CREATE INDEX IF NOT EXISTS documents_user ON documents(user_id)")
    c.execute("CREATE INDEX IF NOT EXISTS bank_tx_user ON bank_tx(user_id)")
    c.execute("CREATE INDEX IF NOT EXISTS records_user_kind ON records(user_id,kind)")
    c.commit(); c.close()

def claim_legacy_data(user_id, email):
    """Assign pre-login rows once. AYRA_LEGACY_OWNER_EMAIL can restrict the claim."""
    owner=os.environ.get("AYRA_LEGACY_OWNER_EMAIL","").strip().lower()
    if owner and owner != email.lower(): return False
    c=db()
    try:
        if c.execute("SELECT COUNT(*) FROM users").fetchone()[0] != 1: return False
        for table in ("documents","bank_tx","vendor_rules","packages"):
            c.execute(f"UPDATE {table} SET user_id=? WHERE user_id IS NULL",(user_id,))
        c.commit(); return True
    finally: c.close()

def add_record(kind,title,amount,record_date,data,file_path=None):
    c=db(); cur=c.execute("INSERT INTO records(user_id,kind,title,amount,record_date,data,file_path,created_at) VALUES(?,?,?,?,?,?,?,?)",
      (uid(),kind,title,amount,record_date,json.dumps(data,ensure_ascii=False),file_path,datetime.datetime.now().isoformat(timespec='seconds')))
    c.commit(); rid=cur.lastrowid; c.close(); return rid

def list_records(kind):
    c=db(); rows=c.execute("SELECT * FROM records WHERE user_id=? AND kind=? ORDER BY record_date DESC,id DESC",(uid(),kind)).fetchall(); c.close()
    out=[]
    for r in rows:
        d=dict(r)
        try:d["data"]=json.loads(d["data"] or "{}")
        except Exception:d["data"]={}
        out.append(d)
    return out

def delete_record(record_id):
    c=db(); r=c.execute("SELECT file_path FROM records WHERE id=? AND user_id=?",(record_id,uid())).fetchone()
    if r:
        c.execute("DELETE FROM records WHERE id=? AND user_id=?",(record_id,uid())); c.commit()
        if r[0] and os.path.isfile(r[0]):
            try:os.remove(r[0])
            except OSError:pass
    c.close(); return bool(r)

def monthly_chart():
    c=db(); rows=c.execute("SELECT substr(doc_date,1,7) m,COALESCE(SUM(amount),0) FROM documents WHERE user_id=? AND doc_date IS NOT NULL GROUP BY m ORDER BY m DESC LIMIT 12",(uid(),)).fetchall(); c.close()
    return list(reversed([(r[0],round(r[1],2)) for r in rows if r[0]]))

# ---------------------------------------------------------------------------
# OCR & Bildvorverarbeitung
# ---------------------------------------------------------------------------
def preprocess(img):
    """Graustufen, Kontrast, leichtes Unscharf-Maskieren für besseres OCR."""
    img = ImageOps.exif_transpose(img).convert("L")
    img = ImageOps.autocontrast(img, cutoff=1)
    img = img.filter(ImageFilter.SHARPEN)
    # Hochskalieren (OCR mag ~300 dpi)
    w, h = img.size
    if max(w, h) < 1600:
        scale = 1600 / max(w, h)
        img = img.resize((int(w * scale), int(h * scale)))
    return img

def ocr_image(img):
    try:
        return pytesseract.image_to_string(preprocess(img), lang=TESS_LANG, config="--psm 6")
    except Exception as exc:
        raise RuntimeError("Texterkennung fehlgeschlagen. Prüfe Tesseract und die deutschen Sprachdateien.") from exc

def pdf_to_images(path, dpi=200):
    try:
        return convert_from_path(path, dpi=dpi)
    except Exception as exc:
        raise RuntimeError("PDF konnte nicht gelesen werden. Prüfe die PDF-Datei und Poppler.") from exc

def ocr_file(path):
    """Read embedded PDF text when available, otherwise OCR the image/pages."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        if shutil.which("pdftotext"):
            try:
                r = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, timeout=45, check=True)
                text = r.stdout.decode("utf-8", errors="replace")
                if len(re.sub(r"\s+", "", text)) >= 30:
                    return text
            except (OSError, subprocess.SubprocessError):
                pass
        return "\n".join(ocr_image(img) for img in pdf_to_images(path))
    try:
        with Image.open(path) as img:
            return ocr_image(img)
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError("Bilddatei konnte nicht geöffnet werden. Bitte JPG oder PNG verwenden.") from exc

# ---------------------------------------------------------------------------
# Felderkennung
# ---------------------------------------------------------------------------
MONTHS = {
    "januar": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5,
    "juni": 6, "juli": 7, "august": 8, "september": 9, "oktober": 10,
    "november": 11, "dezember": 12,
}

def parse_amount(s):
    """'1.234,56' -> 1234.56 ; '12,34-' -> -12.34"""
    if not s:
        return None
    s = s.strip().replace("€", "").replace("*", "").strip()
    neg = s.endswith("-") or s.startswith("-")
    s = s.replace("-", "").strip()
    # Tausenderpunkte entfernen, Komma -> Punkt
    s = re.sub(r"(?<=\d)\.(?=\d{3}(?:[.,]|$))", "", s)
    s = s.replace(",", ".")
    m = re.search(r"\d+(?:\.\d+)?", s)
    if not m:
        return None
    try:
        v = float(m.group())
        return -v if neg else v
    except ValueError:
        return None

def extract_amounts(text):
    """Alle Euro-Beträge im Text."""
    out = []
    # deutsches Format mit , als Dezimaltrennzeichen
    pat = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}\s*-?|-?\d+,\d{2}\s*-?|-?\d+\.\d{2}")
    for m in pat.finditer(text):
        a = parse_amount(m.group())
        if a is not None and abs(a) < 1_000_000:
            out.append(round(a, 2))
    return out

def extract_date(text, filename=None):
    """Prefer labelled receipt/invoice dates; never invent a date when none is found."""
    numeric = re.compile(r"(?<!\d)(?:(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})|(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{2,4}))(?!\d)")
    named = re.compile(r"\b(\d{1,2})\.\s*([A-Za-zäöüÄÖÜ]+)\s*(\d{4})\b", re.I)
    candidates=[]
    for line_index,line in enumerate((text or "").splitlines()):
        low=line.lower()
        # A payment due date is not a receipt date.
        if any(k in low for k in ("fällig", "faellig", "zahlbar bis", "zahlungsziel", "zahlungsfrist", "due date")):
            continue
        score=1
        if any(k in low for k in ("rechnungsdatum", "belegdatum", "ausstellungsdatum", "kaufdatum", "invoice date")):score=5
        elif "datum" in low or "date:" in low:score=4
        if "leistungsdatum" in low or "lieferdatum" in low:score=2
        found=[]
        for m in numeric.finditer(line):
            if m.group(1): year,month,day=int(m.group(1)),int(m.group(2)),int(m.group(3))
            else:
                day,month,year=int(m.group(4)),int(m.group(5)),int(m.group(6))
                if year<100:year+=2000
            found.append((year,month,day,m.start()))
        for m in named.finditer(line):
            month=MONTHS.get(m.group(2).lower())
            if month:found.append((int(m.group(3)),month,int(m.group(1)),m.start()))
        for year,month,day,position in found:
            if not 2000<=year<=datetime.date.today().year+2:continue
            try:dt=datetime.date(year,month,day)
            except ValueError:continue
            candidates.append((-score,line_index,position,dt.isoformat()))
    if candidates:
        candidates.sort();return candidates[0][3]
    # A date in a filename is a fallback only when the text has no candidates.
    if filename:
        m=re.search(r"(?<!\d)(20\d{2})[-_](\d{2})[-_](\d{2})(?!\d)",filename)
        if m:
            try:
                dt=datetime.date(*map(int,m.groups()))
                if 2000<=dt.year<=datetime.date.today().year+2:return dt.isoformat()
            except ValueError:pass
    return None

def extract_total(text):
    """Gesamtbetrag: bevorzugt Zeile mit GESAMT/SUMME/TOTAL/BETRAG/ZU ZAHLEN."""
    lines = [l for l in text.splitlines() if l.strip()]
    amounts = extract_amounts(text)
    if not amounts:
        return None
    keywords = ["gesamt", "summe", "total", "betrag", "zu zahlen", "zahlen", "bar", "endbetrag", "zwischensumme"]
    best = None
    for line in lines:
        low = line.lower()
        if any(k in low for k in keywords):
            for m in re.finditer(r"\d{1,3}(?:\.\d{3})*,\d{2}\s*-?|-?\d+,\d{2}\s*-?", line):
                a = parse_amount(m.group())
                if a is not None and abs(a) < 1_000_000:
                    # negativ? dann Betrag positiv interpretieren
                    best = abs(a)
    if best is not None:
        return round(best, 2)
    # sonst größter Betrag (Kassenzettel: Summe meist die größte Zahl)
    return round(max(amounts), 2)

def detect_vat_rate(text):
    """Erkennt 19% oder 7% MwSt im Text."""
    low = text.lower()
    if "19" in low and ("mwst" in low or "ust" in low or "mehrwert" in low or "%" in low):
        # explizit 7 prüfen
        if re.search(r"\b7\s*%", low):
            return 7.0
        return 19.0
    if re.search(r"\b7\s*%", low) and ("mwst" in low or "ust" in low):
        return 7.0
    if re.search(r"\b19\s*%", low):
        return 19.0
    if re.search(r"\b7\s*%", low):
        return 7.0
    return 19.0  # deutscher Standard für Betriebsausgaben

def detect_payment_type(text):
    """Barzettel vs. Karte/Überweisung."""
    low = text.lower()
    if "bar" in low or "cash" in low or "ec-cash" in low:
        # Barzahlung -> keine Bankbuchung erwartet
        return "cash"
    if any(k in low for k in ["karte", "ec ", "girocard", "visa", "mastercard", "überweisung",
                               "ueberweisung", "lastschrift", "paypal", "kreditkarte", "sepa", "bankeinzug"]):
        return "bank"
    return "unknown"

def clean_line(s):
    s = re.sub(r"[^A-Za-zÄÖÜäöüÀ-ÿ0-9&.\- ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def detect_vendor(text, filename=None):
    """Händler = Kopfzeile des Belegs; Ketten werden per Marken-Erkennung getroffen."""
    lines = [clean_line(l) for l in text.splitlines() if clean_line(l)]
    lines = [l for l in lines if len(l) >= 2]
    blob = text.lower()
    # eindeutige Marken (reine Kassenwörter wie 'netto' bewusst NICHT, da = Nettobetrag)
    brands = ["aral", "shell", "esso", "total", "jet", "avia", "agip",
              "edeka", "rewe", "aldi", "lidl", "penny", "metro", "lidl"]
    for b in brands:
        if b in blob:
            for l in lines:
                if b in l.lower():
                    return l[:60]
    # erste sinnvolle Kopfzeile (kein Bon/Quittung/Datum)
    junk = {"kassenbon", "quittung", "bon", "rechnung", "beleg", "kasse",
            "www", "http", "tankstelle"}
    for l in lines:
        first = l.lower().split()[0]
        if first in junk:
            continue
        if not re.fullmatch(r"[\d.\-/ ]+", l):
            return l[:60]
    base = os.path.splitext(filename or "")[0]
    return clean_line(base)[:60] if base else "Unbekannt"

# ---------------------------------------------------------------------------
# Kategorisierung
# ---------------------------------------------------------------------------
def categorize(text, vendor, amount=None):
    blob = (text + " " + (vendor or "")).lower()
    learned = lookup_vendor_rule(vendor)
    if learned:
        return learned
    scored = []
    for c in CATEGORIES:
        score = 0
        for kw in c["kw"]:
            if kw == "gas":
                if re.search(r"\bgas\b", blob): score += 1
            elif kw in blob:
                score += 1
        if score:
            scored.append((score, c["key"]))
    if scored:
        scored.sort(reverse=True)
        return scored[0][1]
    return "sonstiges"

def norm_vendor(vendor):
    if not vendor:
        return ""
    return re.sub(r"[^a-z0-9]", "", vendor.lower())[:40]

def lookup_vendor_rule(vendor):
    key = norm_vendor(vendor)
    if not key:
        return None
    c = db()
    r = c.execute("SELECT category FROM vendor_rules WHERE vendor_key IN (?,?) AND user_id=?", (f"{uid()}:{key}",key,uid())).fetchone()
    c.close()
    return r["category"] if r else None

def learn_vendor_rule(vendor, category, connection=None):
    key = norm_vendor(vendor)
    if not key:
        return
    own_connection = connection is None
    c = connection if connection is not None else db()
    now = datetime.date.today().isoformat()
    r = c.execute("SELECT count FROM vendor_rules WHERE vendor_key=? AND user_id=?", (f"{uid()}:{key}",uid())).fetchone()
    if r:
        c.execute("UPDATE vendor_rules SET count=count+1, category=?, last_used=? WHERE vendor_key=? AND user_id=?",
                  (category, now, f"{uid()}:{key}", uid()))
    else:
        c.execute("INSERT INTO vendor_rules(vendor_key,category,count,last_used,user_id) VALUES(?,?,1,?,?)",
                  (f"{uid()}:{key}", category, now, uid()))
    if own_connection:
        c.commit()
        c.close()

# ---------------------------------------------------------------------------
# Dokument verarbeiten
# ---------------------------------------------------------------------------
def safe_name(s, maxlen=40):
    s = re.sub(r"[^A-Za-z0-9ÄÖÜäöüÀ-ÿ _-]", "", s or "unbekannt").strip()
    s = s.replace(" ", "_")
    return s[:maxlen] or "unbekannt"

def archive_path_for(doc_id, category, vendor, date, ext):
    y, m = "0000", "00"
    if date:
        try:
            d = datetime.date.fromisoformat(date)
            y, m = str(d.year), f"{d.month:02d}"
        except Exception:
            pass
    folder = os.path.join(ARCHIVE, str(uid() or "legacy"), folder_name(category), y, m)
    os.makedirs(folder, exist_ok=True)
    name = f"{doc_id:05d}_{safe_name(vendor)}_{date or 'nodate'}{ext}"
    return os.path.join(folder, name)

def secure_original(name):
    return re.sub(r"[^A-Za-z0-9._-]+","_",os.path.basename(name or "beleg"))[:100]

def process_document(path, original_name=None, note=None):
    """OCR + Extraktion + Kategorisierung + Speichern. Gibt Doc-Dict zurück."""
    original_name = original_name or os.path.basename(path)
    ext = os.path.splitext(original_name)[1].lower()
    # Duplikat-Check per Hash
    h = hashlib.md5(open(path, "rb").read()).hexdigest()
    c = db()
    dup = c.execute("SELECT id FROM documents WHERE hash=? AND user_id=?", (h,uid())).fetchone()
    if dup:
        c.close()
        return {"error": "duplicate", "id": dup["id"]}
    # Inbox-Kopie
    inbox_name = f"{uid()}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(4)}_{secure_original(original_name)}"
    inbox_path = os.path.join(INBOX, inbox_name)
    shutil.copy(path, inbox_path)
    mime = "application/pdf" if ext == ".pdf" else "image"
    text = ocr_file(path)
    text = text or ""
    date = extract_date(text, original_name)
    amount = extract_total(text)
    vat = detect_vat_rate(text) if amount else 0
    net = round(amount / (1 + vat / 100), 2) if amount else None
    vendor = detect_vendor(text, original_name)
    category = categorize(text, vendor, amount)
    ptype = detect_payment_type(text)
    cur = c.execute(
        """INSERT INTO documents
           (user_id,filename,original_path,archive_path,mime,ext,uploaded_at,ocr_text,
            vendor,doc_date,amount,vat_rate,net,category,payment_type,status,note,hash)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (uid(), original_name, inbox_path, "", mime, ext,
         datetime.datetime.now().isoformat(timespec="seconds"), text,
         vendor, date, amount, vat, net, category, ptype, "new", note or "", h))
    doc_id = cur.lastrowid
    # ins Archiv verschieben
    ap = archive_path_for(doc_id, category, vendor, date, ext)
    shutil.copy(path, ap)
    c.execute("UPDATE documents SET archive_path=? WHERE id=? AND user_id=?", (ap, doc_id, uid()))
    c.commit()
    doc = c.execute("SELECT * FROM documents WHERE id=? AND user_id=?", (doc_id,uid())).fetchone()
    c.close()
    return dict(doc)

def reclassify(doc_id, category, vendor=None, amount=None, date=None, note=None, learn=True):
    c = db()
    doc = c.execute("SELECT * FROM documents WHERE id=? AND user_id=?", (doc_id,uid())).fetchone()
    if not doc:
        c.close()
        return None
    doc = dict(doc)
    old_archive = doc["archive_path"]
    vendor = vendor if vendor is not None else doc["vendor"]
    category = category if category else doc["category"]
    amount = amount if amount is not None else doc["amount"]
    date = date if date else doc["doc_date"]
    vat = doc["vat_rate"] or (19.0 if amount else 0)
    net = round(amount / (1 + vat / 100), 2) if amount else None
    # A correction can invalidate an existing match. Return it to the open queue.
    c.execute("UPDATE bank_tx SET matched_doc_id=NULL, category=NULL WHERE matched_doc_id=? AND user_id=?", (doc_id,uid()))
    c.execute("""UPDATE documents SET vendor=?, category=?, amount=?, doc_date=?,
                 net=?, status='reviewed', note=?, bank_tx_id=NULL WHERE id=? AND user_id=?""",
              (vendor, category, amount, date, net, note or doc["note"] or "", doc_id, uid()))
    # Archiv-Datei neu ablegen
    ext = doc["ext"] or os.path.splitext(doc["archive_path"])[1]
    new_archive = archive_path_for(doc_id, category, vendor, date, ext)
    if old_archive and os.path.exists(old_archive) and old_archive != new_archive:
        shutil.move(old_archive, new_archive)
        # leere Ordner aufräumen
        try:
            os.removedirs(os.path.dirname(old_archive))
        except Exception:
            pass
    c.execute("UPDATE documents SET archive_path=? WHERE id=? AND user_id=?", (new_archive, doc_id, uid()))
    if learn and vendor:
        learn_vendor_rule(vendor, category, connection=c)
    c.commit()
    doc = dict(c.execute("SELECT * FROM documents WHERE id=? AND user_id=?", (doc_id,uid())).fetchone())
    c.close()
    return doc

# ---------------------------------------------------------------------------
# Bank-Importe
# ---------------------------------------------------------------------------
def _parse_de_amount(s):
    if s is None:
        return None
    s = str(s).strip()
    neg = s.endswith("-") or s.startswith("-")
    s = s.replace("-", "").strip()
    s = re.sub(r"(?<=\d)\.(?=\d{3}(?:[.,]|$))", "", s)
    s = s.replace(",", ".")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return None
    v = float(m.group())
    return -v if neg else v

def _parse_de_date(s):
    if s is None:
        return None
    s = str(s).strip()
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.search(r"(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{2,4})", s)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000
        try:
            return datetime.date(y, mo, d).isoformat()
        except Exception:
            return None
    return None

def _detect_cols(header):
    h = [str(x).lower() for x in header]
    def find(*keys):
        for i, cell in enumerate(h):
            if any(k in cell for k in keys):
                return i
        return None
    date_i = find("buchungstag", "buchung", "datum", "booked", "date", "valuta", "wert")
    amt_i = find("betrag", "amount", "umsatz", "wert")
    cp_i = find("empfänger", "zahlungsempfänger", "payee", "auftraggeber", "gegenkonto", "konto")
    purp_i = find("verwendungszweck", "zweck", "purpose", "buchungstext", "info")
    return date_i, amt_i, cp_i, purp_i

def import_bank_csv(path):
    rows = []
    sep = ";"
    with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
        head = f.readline()
        if head.count(",") > head.count(";"):
            sep = ","
    df = __import__("pandas").read_csv(path, sep=sep, dtype=str, keep_default_na=False,
                                       encoding="utf-8-sig", engine="python")
    cols = list(df.columns)
    date_i, amt_i, cp_i, purp_i = _detect_cols(cols)
    if amt_i is None:
        # letzte Spalte mit Zahl
        for i in reversed(range(len(cols))):
            if df.iloc[:, i].astype(str).str.contains(r"\d").any():
                amt_i = i
                break
    if date_i is None:
        date_i = 0
    for _, r in df.iterrows():
        date = _parse_de_date(r.iloc[date_i]) if date_i is not None else None
        amt = _parse_de_amount(r.iloc[amt_i]) if amt_i is not None else None
        if amt is None:
            continue
        cp = str(r.iloc[cp_i]).strip() if cp_i is not None else ""
        purp = str(r.iloc[purp_i]).strip() if purp_i is not None else ""
        raw = " | ".join(str(r[c]) for c in cols)
        rows.append({"booking_date": date, "counterparty": cp, "purpose": purp,
                     "amount": round(amt, 2), "raw_text": raw})
    return rows

def import_bank_xls(path):
    df = __import__("pandas").read_excel(path, dtype=str, keep_default_na=False)
    cols = list(df.columns)
    date_i, amt_i, cp_i, purp_i = _detect_cols(cols)
    if amt_i is None:
        for i in reversed(range(len(cols))):
            if df.iloc[:, i].astype(str).str.contains(r"\d").any():
                amt_i = i
                break
    if date_i is None:
        date_i = 0
    rows = []
    for _, r in df.iterrows():
        date = _parse_de_date(r.iloc[date_i]) if date_i is not None else None
        amt = _parse_de_amount(r.iloc[amt_i]) if amt_i is not None else None
        if amt is None:
            continue
        cp = str(r.iloc[cp_i]).strip() if cp_i is not None else ""
        purp = str(r.iloc[purp_i]).strip() if purp_i is not None else ""
        raw = " | ".join(str(r[c]) for c in cols)
        rows.append({"booking_date": date, "counterparty": cp, "purpose": purp,
                     "amount": round(amt, 2), "raw_text": raw})
    return rows

def import_bank_pdf(path):
    """PDF-Kontoauszug: OCR je Seite, dann Zeilen mit Datum+Betrag suchen."""
    rows = []
    for img in pdf_to_images(path, dpi=200):
        text = ocr_image(img)
        for line in text.splitlines():
            d = _parse_de_date(line)
            amts = [a for a in extract_amounts(line)]
            if d and amts:
                amt = max(amts, key=abs)
                # Gegenkonto = Rest der Zeile ohne Datum/Betrag
                clean = re.sub(r"\d{1,2}[.\-/]\d{1,2}[.\-/]\d{2,4}", "", line)
                clean = re.sub(r"\d{1,3}(?:\.\d{3})*,\d{2}\s*-?|-?\d+,\d{2}\s*-?", "", clean)
                rows.append({"booking_date": d, "counterparty": clean_line(clean)[:60],
                             "purpose": clean_line(clean)[:120], "amount": round(amt, 2),
                             "raw_text": line})
    return rows

def import_bank(path, original_name=None):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".txt"):
        rows = import_bank_csv(path)
    elif ext in (".xls", ".xlsx"):
        rows = import_bank_xls(path)
    elif ext == ".pdf":
        rows = import_bank_pdf(path)
    else:
        return 0
    c = db()
    cnt = 0
    for r in rows:
        c.execute("""INSERT INTO bank_tx (user_id,source_file,booking_date,value_date,counterparty,
                     purpose,amount,raw_text) VALUES (?,?,?,?,?,?,?,?)""",
                  (uid(), original_name or os.path.basename(path), r["booking_date"], r["booking_date"],
                   r["counterparty"], r["purpose"], r["amount"], r["raw_text"]))
        cnt += 1
    c.commit()
    c.close()
    return cnt

# ---------------------------------------------------------------------------
# Bank-Abgleich (Beleg <-> Umsatz)
# ---------------------------------------------------------------------------
def match_transactions():
    """Conservative matching: exact cents, date and merchant; ambiguous cases remain open."""
    c = db()
    docs = [dict(row) for row in c.execute("SELECT * FROM documents WHERE amount IS NOT NULL AND user_id=?",(uid(),)).fetchall()]
    txs = [dict(row) for row in c.execute("SELECT * FROM bank_tx WHERE matched_doc_id IS NULL AND user_id=?",(uid(),)).fetchall()]
    matched_docs = {row[0] for row in c.execute("SELECT matched_doc_id FROM bank_tx WHERE matched_doc_id > 0 AND user_id=?",(uid(),))}
    for tx in txs:
        if tx["amount"] is None or tx["amount"] >= 0:
            continue
        target = abs(round(tx["amount"] * 100))
        candidates = []
        for d in docs:
            if d["id"] in matched_docs or d["payment_type"] == "cash" or d["amount"] is None:
                continue
            if abs(round(d["amount"] * 100)) != target:
                continue
            try:
                dd = datetime.date.fromisoformat(d["doc_date"] or "")
                td = datetime.date.fromisoformat(tx["booking_date"] or "")
                diff = abs((dd - td).days)
                if diff > 5: continue
            except (TypeError, ValueError):
                continue
            blob = ((tx["counterparty"] or "") + " " + (tx["purpose"] or "")).lower()
            vendor = (d["vendor"] or "").lower()
            nv = norm_vendor(vendor)
            if nv and nv in norm_vendor(blob):
                score = 20 - diff
            elif len(vendor) >= 4 and vendor[:4] in blob:
                score = 10 - diff
            else:
                continue
            candidates.append((score, d))
        candidates.sort(key=lambda pair: pair[0], reverse=True)
        if not candidates or (len(candidates) > 1 and candidates[0][0] == candidates[1][0]):
            continue
        best = candidates[0][1]
        c.execute("UPDATE bank_tx SET matched_doc_id=?, category=? WHERE id=? AND user_id=?",
                  (best["id"], best["category"], tx["id"], uid()))
        c.execute("UPDATE documents SET bank_tx_id=?, payment_type='bank', status='matched' WHERE id=? AND user_id=?",
                  (tx["id"], best["id"], uid()))
        matched_docs.add(best["id"])
    c.commit()
    c.close()

# ---------------------------------------------------------------------------
# Export: Steuerberater-Paket
# ---------------------------------------------------------------------------
def period_of(doc):
    if doc.get("doc_date"):
        try:
            d = datetime.date.fromisoformat(doc["doc_date"])
            return f"{d.year}-{d.month:02d}"
        except Exception:
            pass
    return None

def export_selection(period, start_date=None, end_date=None):
    """Validate a period and return an inclusive, parameterized document filter."""
    if period == 'range':
        try:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', start_date or '') or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', end_date or ''):
                raise ValueError
            start = datetime.date.fromisoformat(start_date)
            end = datetime.date.fromisoformat(end_date)
        except (ValueError, TypeError):
            raise ValueError('Bitte ein gültiges Von- und Bis-Datum auswählen.')
        if start > end:
            raise ValueError('Das Von-Datum darf nicht nach dem Bis-Datum liegen.')
        return 'doc_date >= ? AND doc_date <= ?', (start.isoformat(), end.isoformat()), f'{start.isoformat()}_bis_{end.isoformat()}'
    if period == 'all':
        return '1=1', (), 'alle'
    if not re.fullmatch(r'\d{4}-\d{2}', period or ''):
        raise ValueError('Bitte einen gültigen Zeitraum auswählen.')
    try:
        datetime.date.fromisoformat(period + '-01')
    except ValueError:
        raise ValueError('Bitte einen gültigen Monat auswählen.')
    return 'substr(doc_date,1,7) = ?', (period,), period


def selected_export_docs(period, start_date=None, end_date=None, exclude_private=False):
    where, args, label = export_selection(period, start_date, end_date)
    c = db()
    try:
        docs = [dict(d) for d in c.execute('SELECT * FROM documents WHERE user_id=? AND (' + where + ') ORDER BY doc_date, id', (uid(),)+args).fetchall()]
    finally:
        c.close()
    if exclude_private:
        docs = [d for d in docs if 'privat' not in (d['note'] or '').lower()]
    return docs, label


def require_export_files(docs):
    if any(not d['archive_path'] or not os.path.isfile(d['archive_path']) for d in docs):
        raise ValueError('Mindestens eine Belegdatei fehlt. Bitte die Belege prüfen, bevor du das Paket erstellst.')


def export_filename(doc):
    ext = os.path.splitext(doc['archive_path'])[1]
    return f"{doc['doc_date'] or 'nodate'}_{safe_name(doc['vendor'])}_{doc['amount'] or 0}_{doc['id']}{ext}"


def build_package(period, anonymize=False, exclude_private=False, start_date=None, end_date=None):
    """Create an inclusive-range accountant ZIP. Undated docs occur only in 'all'."""
    import zipfile
    docs, label = selected_export_docs(period, start_date, end_date, exclude_private)
    if not docs:
        return None
    require_export_files(docs)
    if anonymize:
        for d in docs:
            d['note'] = ''
    zip_path = os.path.join(PKGS, f"{uid()}_Steuerberaterpaket_{label}_{secrets.token_hex(6)}.zip")
    with tempfile.TemporaryDirectory(prefix='pkg_', dir=UPLOADS) as work:
        for d in docs:
            folder = os.path.join(work, 'Belege', folder_name(d['category']))
            os.makedirs(folder, exist_ok=True)
            shutil.copy(d['archive_path'], os.path.join(folder, export_filename(d)))
        write_excel(os.path.join(work, 'Auswertung_' + label + '.xlsx'), docs)
        write_cover(os.path.join(work, 'Deckblatt_' + label + '.pdf'), docs, label)
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
            for root, _, files in os.walk(work):
                for f in files:
                    fp = os.path.join(root, f)
                    z.write(fp, os.path.relpath(fp, work))
    total = round(sum((d['amount'] or 0) for d in docs), 2)
    c = db()
    try:
        c.execute('INSERT INTO packages(user_id,period_label,created_at,zip_path,doc_count,total) VALUES(?,?,?,?,?,?)',
                  (uid(), label, datetime.datetime.now().isoformat(timespec='seconds'), zip_path, len(docs), total))
        c.commit()
    finally:
        c.close()
    return zip_path

def write_excel(path, docs):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    ws = wb.active
    ws.title = "Belege"
    headers = ["Belegdatum", "Kategorie", "Händler", "Beschreibung/Zweck", "Brutto (€)",
               "MwSt-Satz %", "MwSt (€)", "Netto (€)", "Zahlungsart",
               "Bank-Gegenbuchung", "Notiz"]
    ws.append(headers)
    for col in range(1, len(headers) + 1):
        cell = ws.cell(1, col)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
        cell.alignment = Alignment(horizontal="center")
    for d in sorted(docs, key=lambda x: x["doc_date"] or ""):
        amt = d["amount"] or 0
        vat = d["vat_rate"] or 0
        net = d["net"] if d["net"] is not None else round(amt / (1 + vat / 100), 2)
        mwst = round(amt - net, 2)
        ws.append([
            d["doc_date"] or "", CAT_LABEL.get(d["category"], d["category"]),
            d["vendor"] or "", d["note"] or "",
            round(amt, 2), vat, mwst, round(net, 2),
            {"bank": "Überweisung/Karte", "cash": "Barzahlung", "unknown": "unbekannt"}.get(d["payment_type"], ""),
            "", d["note"] or ""
        ])
    # Summenzeile
    total_row = ["", "", "", "SUMME",
                 round(sum(d["amount"] or 0 for d in docs), 2), "",
                 round(sum((d["amount"] or 0) - (d["net"] if d["net"] is not None else (d["amount"] or 0)/(1+(d["vat_rate"] or 19)/100)) for d in docs), 2),
                 round(sum((d["net"] if d["net"] is not None else (d["amount"] or 0)/(1+(d["vat_rate"] or 19)/100)) for d in docs), 2),
                 "", "", ""]
    ws.append(total_row)
    # Übersicht je Kategorie
    ws2 = wb.create_sheet("Nach Kategorie")
    ws2.append(["Kategorie", "Anzahl", "Brutto (€)", "MwSt (€)", "Netto (€)"])
    for col in range(1, 6):
        cell = ws2.cell(1, col); cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
    agg = {}
    for d in docs:
        k = CAT_LABEL.get(d["category"], d["category"])
        amt = d["amount"] or 0
        vat = d["vat_rate"] or 0
        net = d["net"] if d["net"] is not None else round(amt / (1 + vat / 100), 2)
        agg.setdefault(k, [0, 0, 0, 0])
        agg[k][0] += 1; agg[k][1] += amt; agg[k][2] += (amt - net); agg[k][3] += net
    for k, v in sorted(agg.items(), key=lambda x: -x[1][1]):
        ws2.append([k, v[0], round(v[1], 2), round(v[2], 2), round(v[3], 2)])
    ws2.append(["SUMME", sum(a[0] for a in agg.values()),
                round(sum(a[1] for a in agg.values()), 2),
                round(sum(a[2] for a in agg.values()), 2),
                round(sum(a[3] for a in agg.values()), 2)])
    # Spaltenbreiten
    for ws_ in (ws, ws2):
        for col_cells in ws_.columns:
            length = max((len(str(c.value)) for c in col_cells if c.value is not None), default=10)
            ws_.column_dimensions[col_cells[0].column_letter].width = min(max(length + 2, 12), 50)
    wb.save(path)

def write_cover(path, docs, label):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.pdfgen import canvas
    cm = 28.35  # Punktwert pro cm
    c = canvas.Canvas(path, pagesize=A4)
    width, height = A4
    c.setFillColor(colors.HexColor("#1F4E79"))
    c.rect(0, height - 3 * cm, width, 3 * cm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(2 * cm, height - 2 * cm, "Steuerberater-Paket")
    c.setFont("Helvetica", 12)
    c.drawString(2 * cm, height - 2.6 * cm, f"Zeitraum: {label}   |   Erstellt: {datetime.date.today().isoformat()}")
    c.setFillColor(colors.black)
    y = height - 4.5 * cm
    c.setFont("Helvetica-Bold", 14)
    c.drawString(2 * cm, y, "Zusammenfassung")
    y -= 0.8 * cm
    c.setFont("Helvetica", 11)
    total = round(sum(d["amount"] or 0 for d in docs), 2)
    matched = sum(1 for d in docs if d["payment_type"] == "bank")
    cash = sum(1 for d in docs if d["payment_type"] == "cash")
    c.drawString(2 * cm, y, f"Anzahl Belege: {len(docs)}")
    y -= 0.6 * cm
    c.drawString(2 * cm, y, f"Gesamtbetrag (Brutto): {total:,.2f} EUR".replace(",", "X").replace(".", ",").replace("X", "."))
    y -= 0.6 * cm
    c.drawString(2 * cm, y, f"Per Bank/Karte bezahlt: {matched}   |   Barzahlung: {cash}")
    y -= 1 * cm
    c.setFont("Helvetica-Bold", 12)
    c.drawString(2 * cm, y, "Aufschlüsselung nach Kategorie")
    y -= 0.7 * cm
    c.setFont("Helvetica", 10)
    agg = {}
    for d in docs:
        k = CAT_LABEL.get(d["category"], d["category"])
        agg[k] = agg.get(k, 0) + (d["amount"] or 0)
    for k, v in sorted(agg.items(), key=lambda x: -x[1]):
        c.drawString(2.3 * cm, y, f"- {k}: {v:,.2f} EUR".replace(",", "X").replace(".", ",").replace("X", "."))
        y -= 0.55 * cm
        if y < 3 * cm:
            c.showPage(); y = height - 3 * cm
    y -= 0.8 * cm
    c.setFont("Helvetica-Oblique", 9)
    c.drawString(2 * cm, y, "Hinweis: Alle Belege liegen als PDF/JPG im Ordner 'Belege' dieses Pakets.")
    c.drawString(2 * cm, y - 0.5 * cm, "Beträge in EUR, Brutto inkl. MwSt. Netto-Berechnung mit erkanntem Steuersatz.")
    c.save()

# ---------------------------------------------------------------------------
# Statistik
# ---------------------------------------------------------------------------
MONTHS_GER = {1: "Januar", 2: "Februar", 3: "März", 4: "April", 5: "Mai", 6: "Juni",
               7: "Juli", 8: "August", 9: "September", 10: "Oktober", 11: "November", 12: "Dezember"}

def folder_tree():
    """Liefert die fertig sortierte Ordnerstruktur – der 'Tisch' (nach Datum gruppiert)."""
    c = db()
    cats = c.execute("SELECT DISTINCT category FROM documents WHERE user_id=?",(uid(),)).fetchall()
    tree = []
    for (cat,) in cats:
        docs = c.execute("SELECT * FROM documents WHERE category=? AND user_id=? ORDER BY doc_date", (cat,uid())).fetchall()
        docs = [dict(x) for x in docs]
        # nach Monat gruppieren
        months = []
        cur = None
        for d in sorted(docs, key=lambda x: (x["doc_date"] or "")):
            ym = (d["doc_date"] or "")[:7]
            if not cur or cur["ym"] != ym:
                label = ym
                if ym and "-" in ym:
                    y, mo = ym.split("-")
                    try:
                        label = f"{MONTHS_GER.get(int(mo), mo)} {y}"
                    except Exception:
                        pass
                cur = {"ym": ym, "label": label, "docs": []}
                months.append(cur)
            cur["docs"].append(d)
        tree.append({
            "key": cat,
            "label": CAT_LABEL.get(cat, cat),
            "folder": folder_name(cat),
            "docs": docs,
            "months": months,
            "total": round(sum((d["amount"] or 0) for d in docs), 2),
            "count": len(docs),
        })
    c.close()
    tree.sort(key=lambda x: -x["total"])
    return tree

def rebuild_archive():
    """Beleg-Dateien in die (ggf. umbenannten) Ordner verschieben."""
    c = db()
    docs = c.execute("SELECT * FROM documents WHERE user_id=?",(uid(),)).fetchall()
    moved = 0
    for d in docs:
        d = dict(d)
        if not d["archive_path"] or not os.path.exists(d["archive_path"]):
            continue
        ext = os.path.splitext(d["archive_path"])[1]
        newp = archive_path_for(d["id"], d["category"], d["vendor"], d["doc_date"], ext)
        if newp != d["archive_path"]:
            try:
                shutil.move(d["archive_path"], newp)
                try:
                    os.removedirs(os.path.dirname(d["archive_path"]))
                except Exception:
                    pass
                c.execute("UPDATE documents SET archive_path=? WHERE id=? AND user_id=?", (newp, d["id"], uid()))
                moved += 1
            except Exception as e:
                print("rebuild_archive Fehler:", e)
    c.commit()
    c.close()
    return moved

def stats():
    c = db()
    n_docs = c.execute("SELECT COUNT(*) FROM documents WHERE user_id=?",(uid(),)).fetchone()[0]
    n_tx = c.execute("SELECT COUNT(*) FROM bank_tx WHERE user_id=?",(uid(),)).fetchone()[0]
    n_matched = c.execute("SELECT COUNT(*) FROM documents WHERE bank_tx_id IS NOT NULL AND user_id=?",(uid(),)).fetchone()[0]
    n_cash = c.execute("SELECT COUNT(*) FROM documents WHERE payment_type='cash' AND user_id=?",(uid(),)).fetchone()[0]
    total = c.execute("SELECT COALESCE(SUM(amount),0) FROM documents WHERE user_id=?",(uid(),)).fetchone()[0]
    per_cat = c.execute("""SELECT category, COUNT(*) n, COALESCE(SUM(amount),0) t
                            FROM documents WHERE user_id=? GROUP BY category ORDER BY t DESC""",(uid(),)).fetchall()
    unmatched_tx = c.execute("SELECT COUNT(*) FROM bank_tx WHERE matched_doc_id IS NULL AND amount<0 AND user_id=?",(uid(),)).fetchone()[0]
    n_pkgs = c.execute("SELECT COUNT(*) FROM packages WHERE user_id=?",(uid(),)).fetchone()[0]
    n_rules = c.execute("SELECT COUNT(*) FROM vendor_rules WHERE user_id=?",(uid(),)).fetchone()[0]
    c.close()
    return {
        "n_docs": n_docs, "n_tx": n_tx, "n_matched": n_matched,
        "n_cash": n_cash, "total": round(total, 2),
        "per_cat": [(CAT_LABEL.get(r[0], r[0]), r[1], round(r[2], 2)) for r in per_cat],
        "unmatched_tx": unmatched_tx, "n_pkgs": n_pkgs, "n_rules": n_rules,
    }

def recent_docs(limit=15):
    c = db()
    rows = c.execute("SELECT * FROM documents WHERE user_id=? ORDER BY uploaded_at DESC LIMIT ?", (uid(),limit)).fetchall()
    c.close()
    return [dict(r) for r in rows]

def recent_tx(limit=15):
    c = db()
    rows = c.execute("SELECT * FROM bank_tx WHERE user_id=? ORDER BY booking_date DESC LIMIT ?", (uid(),limit)).fetchall()
    c.close()
    return [dict(r) for r in rows]

def list_packages():
    c = db()
    rows = c.execute("SELECT * FROM packages WHERE user_id=? ORDER BY created_at DESC",(uid(),)).fetchall()
    c.close()
    return [dict(r) for r in rows]

def list_vendor_rules():
    c = db()
    rows = c.execute("SELECT * FROM vendor_rules WHERE user_id=? ORDER BY count DESC",(uid(),)).fetchall()
    c.close()
    return [dict(r) for r in rows]

def all_docs():
    c = db()
    rows = c.execute("SELECT * FROM documents WHERE user_id=? ORDER BY doc_date DESC",(uid(),)).fetchall()
    c.close()
    return [dict(r) for r in rows]

def get_doc(doc_id):
    c = db()
    r = c.execute("SELECT * FROM documents WHERE id=? AND user_id=?", (doc_id,uid())).fetchone()
    c.close()
    return dict(r) if r else None

def delete_doc(doc_id):
    c = db()
    r = c.execute("SELECT * FROM documents WHERE id=? AND user_id=?", (doc_id,uid())).fetchone()
    if r:
        r = dict(r)
        if r["archive_path"] and os.path.exists(r["archive_path"]):
            try: os.remove(r["archive_path"]); os.removedirs(os.path.dirname(r["archive_path"]))
            except Exception: pass
        c.execute("DELETE FROM documents WHERE id=? AND user_id=?", (doc_id,uid()))
        c.commit()
    c.close()
    return True

init_db()

# ---------------------------------------------------------------------------
# DATEV-Export (Buchungsstapel, SKR03) – für die Steuerkanzlei
# ---------------------------------------------------------------------------
DATEV_ACCOUNTS = {
    "tankstelle": 4200, "lebensmittel": 4700, "gastronomie": 4700,
    "personal": 6000, "auto": 6800, "buero_it": 4900, "werbung": 6600,
    "miete_util": 5700, "reise": 6900, "sonstiges": 6850,
}
DATEV_BANK = 1200    # Bankkonto (SKR03)
DATEV_CASH = 1000    # Kasserkonto (SKR03)

def fmt_de(x):
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", "")

def build_datev(period, exclude_private=False, start_date=None, end_date=None):
    """Experimental DATEV export: only dated documents of a single calendar year."""
    import zipfile
    docs, label = selected_export_docs(period, start_date, end_date, exclude_private)
    if not docs:
        return None
    require_export_files(docs)
    try:
        years = {datetime.date.fromisoformat(d['doc_date']).year for d in docs}
    except (TypeError, ValueError):
        raise ValueError('Für DATEV brauchen alle ausgewählten Belege ein gültiges Datum.')
    if len(years) != 1:
        raise ValueError('Für DATEV bitte nur Belege aus einem Kalenderjahr auswählen. Für weitere Jahre separate Exporte erstellen.')
    yr = next(iter(years))
    cols = ["Umsatz", "Soll/Haben-Kennzeichen", "Konto", "Gegenkonto (ohne Buchungsnr.)",
            "BU-Schlüssel", "Belegdatum", "Buchungstext", "KOST1", "KOST2", "Kost-Menge",
            "EU-Land u. USt-ID", "Steuersatz", "Festschreibung", "Skonto", "Buchungstyp",
            "Stapel-Umsatz", "Bonus", "Zinssperre", "Buchungsnummer", "Buchungstext (Zusatz)", "Beleg-Link"]
    lines = []
    lines.append("EXTF;500; Buchungsstapel;12;RECHNUNG;000000;" + f"{yr}0101;{yr}1231" + ";" * 33)
    lines.append(";".join(cols))
    for d in docs:
        amt = d["amount"] or 0
        vat = d["vat_rate"] or 0
        net = d["net"] if d["net"] is not None else round(amt / (1 + vat / 100), 2)
        konto = DATEV_ACCOUNTS.get(d["category"], 6850)
        geg = DATEV_CASH if d["payment_type"] == "cash" else DATEV_BANK
        try:
            dt = datetime.date.fromisoformat(d["doc_date"])
            ddmm = f"{dt.day:02d}{dt.month:02d}"
        except Exception:
            ddmm = ""
        text = (d["vendor"] or "Beleg")[:30].replace(";", ",")
        row = [fmt_de(net), "S", str(konto), str(geg), "40", ddmm, text] + [""] * 14
        lines.append(";".join(row))
    csv_text = "\n".join(lines)
    zip_path = os.path.join(PKGS, f"{uid()}_DATEV_{label}_{secrets.token_hex(6)}.zip")
    with tempfile.TemporaryDirectory(prefix='datev_', dir=UPLOADS) as work:
        for d in docs:
            cf = os.path.join(work, 'Belege', folder_name(d['category']))
            os.makedirs(cf, exist_ok=True)
            shutil.copy(d['archive_path'], os.path.join(cf, export_filename(d)))
        with open(os.path.join(work, f'DATEV_Buchungsstapel_{label}.csv'), 'w', encoding='utf-8') as f:
            f.write(csv_text)
        with open(os.path.join(work, 'ANLEITUNG.txt'), 'w', encoding='utf-8') as f:
            f.write('DATEV-Vorschlag: Vor dem Import durch die Steuerberatung pruefen.\n')
            f.write('Der Export setzt ein Kalenderjahr als Wirtschaftsjahr voraus.\n')
            f.write('Kontierung, Steuerschluessel, Format und Belegzuordnung fachlich pruefen.\n')
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
            for root, _, files in os.walk(work):
                for fl in files:
                    fp = os.path.join(root, fl)
                    z.write(fp, os.path.relpath(fp, work))
    return zip_path

# ---------------------------------------------------------------------------
# Assistent: offene Punkte & Rückfragen (arbeitet wie dein Buchhalter)
# ---------------------------------------------------------------------------
def assistant_items():
    c = db()
    items = []
    docs = c.execute("SELECT * FROM documents WHERE category='sonstiges' AND user_id=? ORDER BY uploaded_at DESC",(uid(),)).fetchall()
    for d in docs:
        d = dict(d)
        items.append({"type": "doc", "id": d["id"],
            "question": f"Wohin soll ich \u201e{d['vendor'] or 'Beleg #' + str(d['id'])}\u201c ({ (d['amount'] or 0):.2f} \u20ac) einsortieren?",
            "sub": (d["doc_date"] or ""), "vendor": d["vendor"]})
    missing = c.execute("SELECT * FROM documents WHERE (doc_date IS NULL OR doc_date='' OR amount IS NULL) AND user_id=? ORDER BY uploaded_at DESC",(uid(),)).fetchall()
    for d in missing:
        d = dict(d)
        fields = []
        if not d["doc_date"]: fields.append("Datum")
        if d["amount"] is None: fields.append("Betrag")
        items.append({"type": "missing", "id": d["id"],
            "question": "Bitte prüfe " + " und ".join(fields) + " für „" + (d["vendor"] or "Beleg #" + str(d["id"])) + "“.",
            "sub": "Die Angabe konnte nicht sicher erkannt werden."})
    txs = c.execute("SELECT * FROM bank_tx WHERE matched_doc_id IS NULL AND amount<0 AND user_id=? ORDER BY booking_date DESC",(uid(),)).fetchall()
    for t in txs:
        t = dict(t)
        items.append({"type": "tx", "id": t["id"],
            "question": f"Diese Bank-Ausgabe hat keinen Beleg: {t['counterparty'] or '?'} \u2013 {(t['amount'] or 0):.2f} \u20ac ({t['booking_date'] or '?'})",
            "sub": (t.get("purpose") or "")[:60]})
    c.close()
    return items

def set_doc_category(doc_id, category):
    d = get_doc(doc_id)
    if not d:
        return
    reclassify(doc_id, category, vendor=d["vendor"], amount=d["amount"],
               date=d["doc_date"], note=d["note"], learn=True)

def ignore_tx(tx_id):
    c = db()
    c.execute("UPDATE bank_tx SET matched_doc_id=-1, note='vom Assistenten ignoriert' WHERE id=? AND user_id=?", (tx_id,uid()))
    c.commit(); c.close()

def mark_doc_private(doc_id):
    c = db()
    c.execute("UPDATE documents SET note='privat' WHERE id=? AND user_id=?", (doc_id,uid()))
    c.commit(); c.close()
