"""Read-only IMAP scan. Credentials are never persisted or put into URLs."""
import email, imaplib, os, re, ssl, time, threading, secrets
from email.header import decode_header, make_header
from email.utils import parseaddr
from werkzeug.utils import secure_filename

HOSTS={'gmail':'imap.gmail.com','gmx':'imap.gmx.net','webde':'imap.web.de'}
ALLOWED={'.pdf','.jpg','.jpeg','.png','.webp','.csv','.txt','.xls','.xlsx'}
LOCK=threading.Lock()
QUEUES={}
TTL=20*60
MAX_SIZE=10*1024*1024
MAX_TOTAL=35*1024*1024

def decode(s):
    try:return str(make_header(decode_header(s or '')))[:200]
    except Exception:return '(unlesbar)'

def add_items(owner, items):
    with LOCK:
        prune()
        q=QUEUES.setdefault(owner,[])
        total=sum(len(i['data']) for i in q)
        for i in items:
            if len(q)>=60 or total+len(i['data'])>MAX_TOTAL:break
            i.update(token=secrets.token_urlsafe(24), added=time.monotonic())
            q.append(i);total+=len(i['data'])
        return len(q)

def prune():
    now=time.monotonic()
    for key in list(QUEUES):
        QUEUES[key]=[x for x in QUEUES[key] if now-x['added']<TTL]
        if not QUEUES[key]:del QUEUES[key]

def list_items(owner):
    with LOCK:
        prune()
        return [{k:v for k,v in i.items() if k!='data'} for i in QUEUES.get(owner,[])]

def pop_item(owner,token):
    with LOCK:
        prune();q=QUEUES.get(owner,[])
        for i,x in enumerate(q):
            if secrets.compare_digest(x['token'],token):return q.pop(i)
    return None

def clear_items(owner):
    with LOCK: QUEUES.pop(owner,None)

def scan(provider, username, password, account):
    if provider not in HOSTS: raise ValueError('Dieser Anbieter wird noch nicht unterstützt.')
    conn=None
    try:
        conn=imaplib.IMAP4_SSL(HOSTS[provider],993,ssl_context=ssl.create_default_context(),timeout=15)
        conn.login(username,password)
        status,_=conn.select('INBOX',readonly=True)
        if status!='OK':raise ValueError('Posteingang konnte nicht geöffnet werden.')
        status,result=conn.uid('search',None,'ALL')
        if status!='OK':raise ValueError('Posteingang konnte nicht durchsucht werden.')
        found=[]; total=0; messages=(result[0] or b'').split()[-40:]
        for uid in reversed(messages):
            status,meta=conn.uid('fetch',uid,'(RFC822.SIZE)')
            if status!='OK':continue
            size=next((int(m.group(1)) for row in meta if isinstance(row,bytes) for m in [re.search(rb'RFC822.SIZE (\d+)',row)] if m),None)
            if size is None or size>MAX_SIZE:continue
            status,rows=conn.uid('fetch',uid,'(BODY.PEEK[])')
            if status!='OK':continue
            raw=next((x[1] for x in rows if isinstance(x,tuple) and len(x)>1 and isinstance(x[1],bytes)),None)
            if raw is None:continue
            message=email.message_from_bytes(raw)
            for part in message.walk():
                filename=part.get_filename()
                if not filename:continue
                filename=secure_filename(decode(filename)) or 'datei'
                ext=os.path.splitext(filename)[1].lower()
                if ext not in ALLOWED:continue
                data=part.get_payload(decode=True)
                if not data or len(data)>MAX_SIZE or total+len(data)>MAX_TOTAL:continue
                total+=len(data)
                found.append({'account':account,'sender':decode(message.get('From')),'subject':decode(message.get('Subject')),'date':decode(message.get('Date')),'filename':filename,'data':data})
                if len(found)>=40:return found
        return found
    finally:
        if conn:
            try:conn.logout()
            except Exception:pass
