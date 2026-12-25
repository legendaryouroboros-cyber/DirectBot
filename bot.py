import base64, hashlib, hmac, json, os, re, secrets, sqlite3, threading, time
from contextlib import closing
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parent
DB = Path(os.getenv('DIRECTBOT_DATA') or ROOT) / 'private.sqlite'
ADMIN_HOST = os.getenv('ADMIN_HOST','127.0.0.1')
PASSWORD = os.getenv('ADMIN_PASSWORD','')
KEY = secrets.token_hex(24)
PORT = int(os.getenv('ADMIN_PORT','8790'))
VERSION = os.getenv('GRAPH_VERSION','v25.0')

def db():
    return sqlite3.connect(DB, timeout=10, isolation_level=None)

def init():
    with closing(db()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS config(secret, verify);
        CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY, name, token, word, media, link, active);
        CREATE TABLE IF NOT EXISTS leads(account,user,link,created,PRIMARY KEY(account,user));
        CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,account,uid,event,created,due,tries DEFAULT 0,status DEFAULT 'wait', UNIQUE(account,uid));
        """)
        if not c.execute('SELECT 1 FROM config').fetchone():
            c.execute('INSERT INTO config VALUES (?,?)',('',secrets.token_urlsafe(24)))

class MetaError(Exception):
    pass

def graph(token,path,body=None):
    # IG... = Instagram Login; остальные токены = Unified login
    host='graph.instagram.com' if token.startswith('IG') else 'graph.facebook.com'
    req=Request(f'https://{host}/{VERSION}/{path}',
        data=None if body is None else json.dumps(body).encode(),
        headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    try:
        with urlopen(req,timeout=12) as r:
            return json.load(r)
    except HTTPError as e:
        try:
            code=json.loads(e.read())['error']['code']
        except Exception:
            code='?'
        raise MetaError(f'Meta HTTP {e.code}, код {code}') from None

def account(c,d):
    word,media,link=(d[k].strip() for k in ('word','media','link'))
    if not 1<=len(word)<=80 or (media and not re.fullmatch('[0-9]+',media)):
        raise ValueError('Укажите кодовую фразу и проверьте числовой ID публикации.')
    if not re.fullmatch(r'https://[^\s]+',link) or not urlsplit(link).hostname or len(link)>850:
        raise ValueError('Нужна HTTPS-ссылка до 850 символов.')
    token=d['token'].strip()
    old=c.execute('SELECT id,name,token FROM accounts WHERE id=?',(d.get('id'),)).fetchone()
    if token:
        if token.startswith('IG'):
            me=graph(token,'me?fields=user_id,username')
            aid,name=str(me['user_id']),me['username']
        else:
            found=graph(token,'me/assigned_instagram_accounts?fields=id,username').get('data',[])
            if not found:
                raise ValueError('Токен не даёт доступа ни к одному Instagram. Проверьте конфигурацию в Meta.')
            known={r[0] for r in c.execute('SELECT id FROM accounts')}
            fits=[a for a in found if (str(a['id'])==old[0] if old else str(a['id']) not in known)]
            me=(fits or found)[0]
            aid,name=str(me['id']),me['username']
        if not aid.isdecimal() or (old and aid!=old[0]):
            raise ValueError('Токен другого профиля. Добавьте его отдельно.')
        if not old and c.execute('SELECT 1 FROM accounts WHERE id=?',(aid,)).fetchone():
            raise ValueError('Профиль уже есть. Откройте его для изменения.')
        result=graph(token,aid+'/subscribed_apps?'+urlencode({'subscribed_fields':'comments,messages,messaging_postbacks'}),{})
        if not result.get('success'):
            raise ValueError('Не удалось подключить события Instagram.')
    elif old:
        aid,name,token=old
    else:
        raise ValueError('Введите токен Instagram.')
    c.execute('INSERT OR REPLACE INTO accounts VALUES (?,?,?,?,?,?,1)',(aid,name,token,word,media,link))
    return name

def events(data):
    if data.get('object')!='instagram':
        return
    for entry in data.get('entry',[]):
        aid=str(entry.get('id',''))
        for ch in entry.get('changes',[]):
            v=ch.get('value',{})
            if ch.get('field')=='comments' and v.get('id') and v.get('from',{}).get('id'):
                yield aid,'c'+str(v['id']),[str(v['from']['id']),v.get('text',''),str(v.get('media',{}).get('id',''))]
        for m in entry.get('messaging',[]):
            msg=m.get('message',{})
            post=m.get('postback',{})
            user=str(m.get('sender',{}).get('id',''))
            if not user or msg.get('is_echo') or msg.get('is_deleted') or str(m.get('recipient',{}).get('id',aid))!=aid:
                continue
            if post.get('payload')=='START' or msg.get('quick_reply',{}).get('payload')=='START' or msg.get('text','').strip().casefold() in ('старт','start','/start'):
                mid=msg.get('mid') or post.get('mid') or str(m.get('timestamp',''))
                yield aid,'m'+user+'_'+str(mid)+'_'+str(m.get('timestamp','')),[user,'','']

def enqueue(c,data):
    now=int(time.time())
    for aid,uid,event in events(data):
        if event[0]==aid:
            continue
        row=c.execute('SELECT word,media FROM accounts WHERE id=? AND active=1',(aid,)).fetchone()
        if not row:
            continue
        if uid.startswith('c') and ((row[1] and row[1]!=event[2]) or not re.search(r'(?<!\w)'+re.escape(row[0])+r'(?!\w)',event[1],re.I)):
            continue
        c.execute('INSERT OR IGNORE INTO jobs(account,uid,event,created,due) VALUES (?,?,?,?,?)',(aid,uid,json.dumps(event),now,now))

def button(text):
    return {'attachment':{'type':'template','payload':{'template_type':'button','text':text,
        'buttons':[{'type':'postback','title':'Старт','payload':'START'}]}}}

def handle(c,aid,uid,event,created,api):
    row=c.execute('SELECT name,token,link FROM accounts WHERE id=? AND active=1',(aid,)).fetchone()
    if not row or time.time()-created>23*3600:
        return 'Пропущено'
    name,token,link=row
    user,comment,_=json.loads(event)
    def send(recipient,message):
        api(token,aid+'/messages',{'recipient':recipient,'message':message})
    if uid.startswith('c'):
        quote=' '.join(comment.split())
        text=f'Вижу твой комментарий «{quote[:140]+("…" if len(quote)>140 else "")}» 👋 Чтобы получить материал, подпишись на @{name} и нажми «Старт» или напиши «Старт» сюда.'
        recipient={'comment_id':uid[1:]}
        try:
            result=send(recipient,button(text))
        except MetaError as e:
            if 'код 100'!=str(e).split(', ')[-1]:
                raise
            result=send(recipient,{'text':text.replace('нажми «Старт» или ','')})
        user=str((result or {}).get('recipient_id') or user)
        c.execute('INSERT OR REPLACE INTO leads VALUES (?,?,?,?)',(aid,user,link,created))
        return 'Приглашение отправлено'
    lead=c.execute('SELECT link FROM leads WHERE account=? AND user=? AND created>?',(aid,user,time.time()-30*86400)).fetchone()
    if not lead or not user.isdecimal():
        return 'Нет заявки'
    try:
        follows=api(token,user+'?fields=is_user_follow_business').get('is_user_follow_business')
    except (MetaError,OSError):
        follows=None
    if follows is True:
        send({'id':user},{'text':'Спасибо за подписку! Вот твой материал 👇\n'+lead[0]})
        c.execute('DELETE FROM leads WHERE account=? AND user=?',(aid,user))
        return 'Ссылка отправлена'
    text=(f'Пока не вижу подписку на @{name}. Подпишись и нажми «Старт» ещё раз.' if follows is False else 'Не удалось проверить подписку. Через минуту нажми «Старт» ещё раз.')
    send({'id':user},button(text))
    return 'Нет подписки' if follows is False else 'Ошибка проверки'

def step(c,api=graph):
    now=int(time.time())
    job=c.execute("""SELECT id,account,uid,event,created,tries FROM jobs j WHERE status='wait' AND due<=?
        AND NOT EXISTS (SELECT 1 FROM jobs p WHERE p.account=j.account AND p.id<j.id AND p.status='wait')
        ORDER BY id LIMIT 1""",(now,)).fetchone()
    if not job:
        return False
    i,aid,uid,event,created,n=job
    try:
        status=handle(c,aid,uid,event,created,api)
    except Exception as e:
        status=str(e) if isinstance(e,MetaError) else type(e).__name__
        if n<3 and (isinstance(e,OSError) or 'HTTP 429' in status or 'HTTP 5' in status):
            c.execute('UPDATE jobs SET tries=tries+1,due=? WHERE id=?',(now+10*4**n,i))
            return True
    c.execute("UPDATE jobs SET status=?,event='' WHERE id=?",(status,i))
    return True

def worker():
    with closing(db()) as c:
        while True:
            try:
                if not step(c):
                    c.execute('DELETE FROM jobs WHERE created<?',(time.time()-8*86400,))
                    c.execute('DELETE FROM leads WHERE created<?',(time.time()-30*86400,))
                    time.sleep(1)
            except Exception as e:
                print(type(e).__name__,flush=True)
                time.sleep(3)

class Handler(BaseHTTPRequestHandler):
    admin=False
    def log_message(self,*args):
        pass
    def reply(self,code,body='',mime='text/plain'):
        self.send_response(code)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.end_headers()
        self.wfile.write(body.encode())
    def do_GET(self):
        try:
            with closing(db()) as c:
                secret,verify=c.execute('SELECT * FROM config').fetchone()
                url=urlsplit(self.path)
                if self.admin:
                    if PASSWORD:
                        expected='Basic '+base64.b64encode(('admin:'+PASSWORD).encode()).decode()
                        if not hmac.compare_digest(self.headers.get('Authorization','').encode(),expected.encode()):
                            self.send_response(401)
                            self.send_header('WWW-Authenticate','Basic realm="DirectBot", charset="UTF-8"')
                            self.send_header('Cache-Control','no-store')
                            self.end_headers()
                            return
                    if self.headers.get('Host')!=f'127.0.0.1:{PORT}':
                        return self.reply(403)
                    if url.path=='/':
                        return self.reply(200,(ROOT/'panel.html').read_text(encoding='utf8').replace('__KEY__',KEY),'text/html')
                    if self.headers.get('X-Key')!=KEY:
                        return self.reply(403)
                    if self.command=='GET':
                        c.row_factory=sqlite3.Row
                        rows=[dict(r) for r in c.execute('SELECT id,name,word,media,link,active FROM accounts')]
                        logs=[dict(r) for r in c.execute("SELECT name,created,status FROM jobs JOIN accounts ON accounts.id=jobs.account ORDER BY jobs.id DESC LIMIT 20")]
                        return self.reply(200,json.dumps(dict(accounts=rows,logs=logs,verify=verify,ready=bool(secret))))
                elif url.path=='/healthz' and self.command=='GET':
                    return self.reply(200,'OK')
                elif url.path!='/webhook':
                    return self.reply(404)
                elif self.command=='GET':
                    q=parse_qs(url.query)
                    if q.get('hub.mode')==['subscribe'] and q.get('hub.verify_token')==[verify]:
                        return self.reply(200,q['hub.challenge'][0])
                    return self.reply(403)
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=2000000:
                    return self.reply(413)
                raw=self.rfile.read(size)
                if not self.admin:
                    sig='sha256='+hmac.new(secret.encode(),raw,hashlib.sha256).hexdigest()
                    if not secret or not hmac.compare_digest(sig,self.headers.get('X-Hub-Signature-256','')):
                        return self.reply(403)
                    enqueue(c,json.loads(raw))
                    return self.reply(200,'OK')
                d=json.loads(raw)
                if d['action']=='secret' and d['secret'].strip():
                    c.execute('UPDATE config SET secret=?',(d['secret'].strip(),))
                elif d['action']=='save':
                    return self.reply(200,'Подключён @'+account(c,d))
                elif d['action']=='toggle':
                    c.execute('UPDATE accounts SET active=1-active WHERE id=?',(d['id'],))
                else:
                    return self.reply(400,'Проверьте поля.')
                self.reply(200,'Сохранено')
        except (ValueError,MetaError) as e:
            self.reply(400,str(e) if self.admin else '')
        except Exception as e:
            self.reply(500,type(e).__name__ if self.admin else '')
    do_POST=do_GET

class Panel(Handler):
    admin=True

if __name__=='__main__':
    if ADMIN_HOST!='127.0.0.1' and len(PASSWORD.strip())<16:
        raise SystemExit('Set ADMIN_PASSWORD with at least 16 characters.')
    os.umask(0o077)
    init()
    panel=ThreadingHTTPServer((ADMIN_HOST,PORT),Panel)
    public=ThreadingHTTPServer((os.getenv('WEBHOOK_HOST','127.0.0.1'),int(os.getenv('WEBHOOK_PORT','8789'))),Handler)
    for run in (worker,panel.serve_forever):
        threading.Thread(target=run,daemon=True).start()
    print(f'http://127.0.0.1:{PORT}/',flush=True)
    public.serve_forever()
