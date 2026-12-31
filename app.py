import os, secrets, sqlite3, time, shutil, threading
from pathlib import Path
from flask import Flask, request, session, abort, render_template as flask_render, redirect, send_file, g
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
def render_template(name,**data):
    return flask_render(('en-' if g.lang=='en' else '')+name,**data)

@app.template_filter("fa_number")
def fa_number(n):
    if g.lang=='en': return str(n)
    return str(n).translate(str.maketrans("0123456789","۰۱۲۳۴۵۶۷۸۹"))

root = Path(os.getenv("STORE", "data")).resolve()
root.mkdir(exist_ok=True)
app.config.update(SECRET_KEY=secrets.token_bytes(32), SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Strict", PERMANENT_SESSION_LIFETIME=14400,
                  MAX_CONTENT_LENGTH=16384)
fresh=not (root/"db").exists()
db = sqlite3.connect(root/"db", check_same_thread=False, isolation_level=None, cached_statements=0)
lock = threading.RLock()
db.executescript("""
CREATE TABLE IF NOT EXISTS ranges(ticket TEXT PRIMARY KEY,fileid TEXT,offset INTEGER,until INTEGER);
CREATE TABLE IF NOT EXISTS direct_text(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY,name,size,expires,enabled,hits);
CREATE TABLE IF NOT EXISTS log(t,event);
CREATE TABLE IF NOT EXISTS settings(title,theme);
INSERT INTO settings SELECT 'FileDrop','mint' WHERE NOT EXISTS(SELECT * FROM settings);
""")
def event_text(event):
    if g.lang=='fa': return event
    labels={"ورود مدیر":"Admin login","ورود کاربر":"Uploader login","ورود ناموفق":"Failed login",
        "حذف فایل منقضی":"Expired file removed","تغییر ورود دومرحله‌ای":"Two-factor authentication changed",
        "آپلود عمومی فعال شد":"Public uploads enabled","رمز آپلود فعال شد":"Upload password enabled",
        "ویرایش تنظیمات":"Settings changed","تغییر دسترسی":"Access changed","تمدید":"Expiry extended",
        "حذف دستی":"File deleted","پاک‌سازی انتقال":"Transfer cleanup","درخواست به‌روزرسانی":"Update requested"}
    if event in labels: return labels[event]
    for prefix,label in (("آپلود ","Uploaded "),("دانلود ","Downloaded "),("ویرایش ","Edited "),("عملیات گروهی ","Bulk ")):
        if event.startswith(prefix): return label+event[len(prefix):]
    return event

def log(event):
    db.execute("INSERT INTO log VALUES(?,?)",(int(time.time()),event))
    db.execute("DELETE FROM log WHERE rowid <= (SELECT max(rowid)-500 FROM log)")

def cleanup():
    with lock:
        db.execute("DELETE FROM ranges WHERE until<=?",(time.time(),))
        for key, in db.execute("SELECT id FROM files WHERE expires IS NOT NULL AND expires<=?",(time.time(),)).fetchall():
            try:
                (root/key).unlink(missing_ok=True)
            except OSError:
                continue
            db.execute("DELETE FROM ranges WHERE fileid=?",(key,))
            db.execute("DELETE FROM direct_text WHERE id=?",(key,))
            db.execute("DELETE FROM policy WHERE id=?",(key,))
            db.execute("DELETE FROM files WHERE id=?",(key,))
            log("حذف فایل منقضی")
def worker():
    while True:
        time.sleep(30)
        cleanup()
        purge()

db.execute("CREATE TABLE IF NOT EXISTS config(key TEXT PRIMARY KEY,value TEXT)")
db.execute("INSERT OR IGNORE INTO config VALUES('public','false')")

if fresh:
    db.execute("INSERT OR IGNORE INTO config VALUES('fullDisk','1'),('fullFile','1'),('smart','1')")

if __name__ == "__main__":
    from passwords import setup
    # Interrupted pre-1.0.14 installs may already have a public config row.
    if not (root/"admin").exists():
        db.execute("UPDATE config SET value='false' WHERE key='public'")
    setup(root)
    raise SystemExit

for role in ("admin","upload"):
    if not (root/role).exists(): raise RuntimeError("Initialize passwords with python app.py")
for tmp in root.glob("*.part"): tmp.unlink()

attempts={}
@app.before_request
def before():
    g.admin_ui=request.path.startswith('/admin') or request.path in ('/manage','/export')
    choice=request.cookies.get('fd_admin_lang' if g.admin_ui else 'fd_lang')
    if choice not in ('fa','en'): choice=config('language')
    g.lang=choice if choice in ('fa','en') else ('fa' if (request.accept_languages.best or '').lower().split('-')[0]=='fa' else 'en')
    if request.endpoint == 'static' and request.method in ('GET','HEAD'):
        return
    if request.method=="POST":
        if request.endpoint in ("start","upload") and Path("/run/filedrop-update/drain").exists():
            abort(503)
        if request.endpoint in ('upload','piece'):
            request.max_content_length=(capacity()["maximum"] if config("fullFile") else config("limit")*1048576) if request.endpoint=="upload" else 32*1048576
        token=request.headers.get("X-CSRF") or (request.form.get("csrf") if request.endpoint not in ("upload","piece") else None)
        if not token or token!=session.get("csrf"): abort(403)
    g.style_nonce=secrets.token_urlsafe(18)
    g.csrf=session.setdefault("csrf",secrets.token_hex(24))
    with lock:
        g.title,g.theme=db.execute("SELECT * FROM settings").fetchone()

@app.after_request
def headers(r):
    r.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
        "X-Frame-Options":"DENY",
        "Permissions-Policy":"camera=(), microphone=(), geolocation=()",
        "Referrer-Policy":"no-referrer","Content-Security-Policy":"default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"})
    if hasattr(g, "style_nonce"):
        r.headers["Content-Security-Policy"] += f"; style-src 'self' 'nonce-{g.style_nonce}'"
    if request.endpoint == "static" and r.status_code in (200,304) and (
        request.path.endswith(".woff2") or request.args.get("v")=="13"
    ):
        r.headers["Cache-Control"]="public, max-age=604800"
    if r.headers.pop('X-FileDrop-Text',None):
        r.headers['Content-Security-Policy']="default-src 'none'; sandbox; frame-ancestors 'none'"
    return r

def uploader():
    return session.get("upload") and session.get("access_rev")==config("access_rev")

@app.route("/",methods=["GET","POST"])
@app.route("/admin",methods=["GET","POST"])
def page():
    admin=request.path=="/admin"
    role="admin" if admin else "upload"
    error=""
    if request.method=="POST":
        ip=request.remote_addr
        with lock:
            now=time.time()
            for k in list(attempts):
                if attempts[k][-1]<now-300: del attempts[k]
            a=attempts.setdefault(ip,[])
            a[:]=[t for t in a if t>now-300]
            if len(a)>=6: abort(429)
            a.append(now)
        if check_password_hash((root/role).read_text(),request.form.get("password","")) and (not admin or not config("otp") or pyotp.TOTP(config("otp")).verify(request.form.get("code",""))):
            session.clear()
            session.permanent=True
            session[role]=True
            if not admin: session["access_rev"]=config("access_rev")
            with lock: log("ورود مدیر" if admin else "ورود کاربر")
            return redirect(request.path)
        with lock: log("ورود ناموفق")
        error="رمز درست نیست" if g.lang=="fa" else "Incorrect credentials"
    allowed=session.get("admin") or (not admin and (config("public") or uploader()))
    if admin and allowed:
        cleanup()
        with lock:
            data=file_page({})
            data['expiring']=db.execute('SELECT * FROM files WHERE expires IS NOT NULL ORDER BY expires,rowid DESC LIMIT 4').fetchall()
            data['types']=dict(db.execute('SELECT filekind(name),sum(size) FROM files GROUP BY 1'))
            data['total']=sum(data['types'].values())
            data['active']=db.execute('SELECT count(*) FROM files LEFT JOIN policy USING(id) WHERE enabled AND (coalesce(cap,0)=0 OR hits<cap)').fetchone()[0]
        return render_template("admin.html",**data,stats=metrics(),pending=config("pending"),events=[(t,event_text(e)) for t,e in db.execute('SELECT * FROM log ORDER BY rowid DESC LIMIT 100')],free=round(shutil.disk_usage(root).free/2**30,1),now=time.time())
    return render_template("home.html",admin=admin,allowed=allowed,error=error)

EXTENSIONS={ext:i for i,group in enumerate(('jpeg jpg webp png gif svg avif','mp4 webm mov mp3 wav mkv','zip rar 7z gz','txt pdf doc docx xls xlsx md csv')) for ext in group.split()}
db.create_function('filekind',1,lambda name:EXTENSIONS.get(name.rsplit('.',1)[-1].lower(),4))
db.create_function('fold',1,str.casefold)

def file_page(args):
    order={'size':'size DESC,','hits':'hits DESC,','end':'expires IS NULL,expires,'}.get(args.get('sort'),'')
    where={'paused':'NOT enabled','active':'enabled AND (coalesce(cap,0)=0 OR hits<cap)',
       'spent':'enabled AND cap>0 AND hits>=cap','locked':'length(pw)>0',
       'soon':'expires IS NOT NULL AND expires<unixepoch()+86400'}.get(args.get('filter'),'1')
    params=[]
    if args.get('kind','')!='':
        where+=' AND filekind(name)=?'
        params.append(int(args['kind']) if args['kind'] in ('0','1','2','3','4') else -1)
    term=args.get('search','').strip().casefold()
    if term:
        where+=' AND instr(fold(name),?)'
        params.append(term)
    source=' FROM files LEFT JOIN policy USING(id) WHERE '+where
    count=db.execute('SELECT count(*)'+source,params).fetchone()[0]
    page=max(0,min(int(args.get('page',0)),(count-1)//10))
    records=db.execute('SELECT files.*,length(pw)>0,cap,note'+source+' ORDER BY '+order+'files.rowid DESC LIMIT 10 OFFSET ?',params+[page*10]).fetchall()
    return dict(rows=[r[:6] for r in records],policies={r[0]:r[6:] for r in records if r[7] is not None},filecount=count,page=page)

@app.get('/admin/library')
def library():
    if not session.get('admin'):abort(403)
    if not request.args.get('page','0').isascii() or not request.args.get('page','0').isdigit() or len(request.args.get('page','0'))>9:abort(400)
    with lock:
        data=file_page(request.args)
    return dict(html=render_template('entries.html',**data,now=time.time()),count=data['filecount'],page=data['page'])

@app.post("/logout")
def logout():
    session.clear()
    return redirect("/")

def direct_requested(name,size):
    raw=request.args.get("direct")=="1"
    if raw and (not name.lower().endswith(".txt") or size>2**21):
        abort(400)
    return raw

def validate_text(path):
    try:
        if b"\x00" in (content:=path.read_bytes()): abort(400)
        content.decode("utf-8")
    except UnicodeDecodeError:
        abort(400)

def direct(key):
    return bool(db.execute("SELECT 1 FROM direct_text WHERE id=?",(key,)).fetchone())

@app.post("/upload")
def upload():
    if not (config("public") or uploader() or session.get("admin")): abort(403)
    size=request.content_length
    hours=request.args.get("hours",type=float)
    cap=request.args.get("cap",0,type=int)
    password=request.headers.get("X-Password","")
    from urllib.parse import unquote
    pw=generate_password_hash(unquote(password)) if password else ""
    note=request.args.get("note","")[:300]
    if not 0<=cap<=100000: abort(400)
    name=request.args.get("name","")[:180]
    if not size or not name or any(ord(c)<32 or c in "/\\ " for c in name) or hours not in (0,1/6,0.5,1,6,12,24,72,168): abort(400)
    if name.split(".")[-1].lower() in config("blocked").lower().split(","): abort(400)
    if not config("fullFile") and size>config("limit")*1048576: abort(413)
    raw=direct_requested(name,size)
    key=secrets.token_urlsafe(24)
    with lock:
        check_space(size)
        legacy[key]=size
    tmp=root/(key+".part")
    try:
        with tmp.open("xb",buffering=0) as out:
            with lock: guard=capacity()["guard"]
            while block:=request.stream.read(262144):
                if shutil.disk_usage(root).free<guard+len(block): abort(413)
                if out.write(block)!=len(block): abort(413)
        if tmp.stat().st_size!=size: abort(400)
        if raw:validate_text(tmp)
        with lock:
            legacy.pop(key,None)
            info=capacity()
            if info["over"] or (config("fullDisk")!=1 and size>info["remaining"]): abort(413)
            tmp.rename(root/key)
            try:
                db.execute("BEGIN")
                db.execute("INSERT INTO policy VALUES(?,?,?,?)",(key,pw,cap,note))
                if raw:db.execute("INSERT INTO direct_text VALUES(?)",(key,))
                record("up",size)
                db.execute("INSERT INTO files VALUES(?,?,?,?,1,0)",(key,name,size,int(time.time()+3600*hours) if hours else None))
                db.commit()
            except Exception:
                db.rollback()
                (root/key).unlink()
                raise
            log("آپلود "+name)
        return {"direct":raw,"link":"/d/"+key,"share":"/f/"+key}
    finally:
        with lock:
            legacy.pop(key,None)
            tmp.unlink(missing_ok=True)

import qrcode, qrcode.image.svg, io, json, csv, datetime, re, pyotp
from flask import Response, url_for
db.executescript("""
CREATE TABLE IF NOT EXISTS policy(id TEXT PRIMARY KEY,pw TEXT,cap INTEGER,note TEXT);
CREATE TABLE IF NOT EXISTS traffic(day TEXT,kind TEXT,size INTEGER);
CREATE TABLE IF NOT EXISTS config(key TEXT PRIMARY KEY,value TEXT);
""")
defaults=dict(language="auto",public=False,quota=10,limit=512,headline="چی می‌خوای بفرستی؟",blocked="exe,bat,cmd,com,ps1",color="mint")
def config(k):
    row=db.execute("SELECT value FROM config WHERE key=?",(k,)).fetchone()
    return json.loads(row[0]) if row else defaults.get(k)
def setval(k,v):
    db.execute("INSERT OR REPLACE INTO config VALUES(?,?)",(k,json.dumps(v)))
def record(kind,size):
    db.execute("INSERT INTO traffic VALUES(date('now'),?,?)",(kind,size))
@app.context_processor
def context():
    opts={k:config(k) for k in defaults}
    if g.lang=='en' and opts['headline']==defaults['headline']: opts['headline']='What would you like to send?'
    return dict(diskinfo=capacity() if session.get("admin") or config("public") or uploader() else {},version="v"+updates.VERSION,transfer_config={k:config(k) for k in transfers.OPTIONS},ranges=transfers.OPTIONS,opt=opts,two=bool(config('otp')),demo=os.getenv('FD_DEMO')=='1')
def metrics():
    return db.execute("SELECT day,sum(kind='up'),sum(kind='down'),sum(size) FROM traffic WHERE day>=date('now','-29 days') GROUP BY day ORDER BY day DESC LIMIT 30").fetchall()
def continuation(key):
    if request.method!="GET" or not request.range or len(request.range.ranges)!=1:return False
    offset=request.range.ranges[0][0]
    ticket=request.cookies.get("fd_range","")
    return bool(offset>0 and db.execute("SELECT 1 FROM ranges WHERE ticket=? AND fileid=? AND offset=? AND until>?",(ticket,key,offset,time.time())).fetchone())

def lookup(key):
    row=db.execute("SELECT f.name,f.size,f.expires,f.hits,p.pw,p.cap,p.note FROM files f LEFT JOIN policy p USING(id) WHERE f.id=? AND enabled AND (expires IS NULL OR expires>?)",(key,time.time())).fetchone()
    if not row or row[5] and row[3]>=row[5] and not continuation(key): abort(404)
    return row
@app.get('/f/<key>')
def share(key):
    row=lookup(key)
    if direct(key) and not row[4]:return redirect('/d/'+key)
    return render_template('share.html',key=key,row=row,raw=direct(key))
@app.errorhandler(404)
def missing(e):
    return render_template('gone.html'),404
@app.route('/d/<key>',methods=['GET','POST'])
def download(key):
    row=lookup(key)
    if row[4]:
        if request.method!='POST': return redirect('/f/'+key+('?download=1' if request.args.get('download')=='1' else ''))
        if not check_password_hash(row[4],request.form.get('pw','')):
            return render_template('share.html',key=key,row=row,raw=direct(key),error=True),403
    with lock:
        current=lookup(key)
        if current[4]!=row[4]: abort(403)
        inline=direct(key) and request.args.get('download')!='1'
        r=send_file(root/key,as_attachment=not inline,download_name=current[0],
                    mimetype='text/plain' if inline else 'application/octet-stream',conditional=True)
        if inline:
            r.headers['Content-Type']='text/plain; charset=utf-8'
            r.headers['X-Robots-Tag']='noindex, nofollow, noarchive'
            r.headers['X-FileDrop-Text']='1'
        if request.method!='HEAD' and r.status_code in (200,206):
            follow=r.status_code==206 and continuation(key)
            if not follow:
                if current[5] and current[3]>=current[5]:
                    r.close()
                    abort(404)
                db.execute("UPDATE files SET hits=hits+1 WHERE id=?",(key,))
            else:
                db.execute("DELETE FROM ranges WHERE ticket=?",(request.cookies["fd_range"],))
            if r.status_code==206 and r.content_range.stop<current[1] and not current[4]:
                ticket=secrets.token_urlsafe(24)
                db.execute("INSERT INTO ranges VALUES(?,?,?,?)",(ticket,key,r.content_range.stop,time.time()+600))
                r.set_cookie("fd_range",ticket,max_age=600,path="/d/"+key,secure=app.config['SESSION_COOKIE_SECURE'],httponly=True,samesite='Strict')
            record('down',r.content_length or 0)
            log('دانلود '+current[0])
        rate=config("downRate")*1024
        if rate and request.method!="HEAD":
            stream=r.response
            def paced():
                start=time.monotonic()
                sent=0
                try:
                    for block in stream:
                        sent+=len(block)
                        time.sleep(max(0,start+sent/rate-time.monotonic()))
                        yield block
                finally:
                    if hasattr(stream,'close'): stream.close()
            r.response=paced()
        return r
@app.get('/qr/<key>')
def qr(key):
    lookup(key)
    buf=io.BytesIO()
    qrcode.make(url_for('share',key=key,_external=True),image_factory=qrcode.image.svg.SvgPathImage).save(buf)
    return Response(buf.getvalue(),mimetype='image/svg+xml')
@app.get('/export')
def export():
    if not session.get('admin'): abort(403)
    buf=io.StringIO()
    w=csv.writer(buf)
    for t,event in db.execute('SELECT * FROM log ORDER BY rowid DESC'):
        w.writerow([t,"'"+event_text(event)])
    return Response('\ufeff'+buf.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=events.csv'})
@app.post('/security')
def security():
    if not session.get('admin'): abort(403)
    with lock:
        if not config('otp') and not config('pending'): setval('pending',pyotp.random_base32())
        elif pyotp.TOTP(config('otp') or config('pending')).verify(request.form.get('code','')):
            setval('otp',None if config('otp') else config('pending'))
            setval('pending',None)
            log('تغییر ورود دومرحله‌ای')
        else: abort(403)
    return redirect('/admin#security')

@app.post("/access")
def access():
    if not session.get("admin"): abort(403)
    mode=request.form.get("mode")
    if mode not in ("open","locked"): abort(400)
    if mode=="open" and request.form.get("confirm_public")!="yes":
        return redirect("/admin?access=confirm#settings")
    if mode=="locked":
        password=request.form.get("password","")
        if len(password.strip())<12 or password!=request.form.get("confirm"):
            return redirect("/admin?access=mismatch#settings")
        if check_password_hash((root/"admin").read_text(),password):
            return redirect("/admin?access=same#settings")
        password_hash=generate_password_hash(password)
    with lock:
        if mode=="locked":
            temp=root/"upload.pending"
            temp.write_text(password_hash)
            temp.chmod(0o600)
            temp.replace(root/"upload")
        setval("access_rev",secrets.token_hex(16))
        setval("public",mode=="open")
        log("آپلود عمومی فعال شد" if mode=="open" else "رمز آپلود فعال شد")
    return redirect("/admin?access=saved#settings")

@app.post("/manage")
def manage():
    if not session.get("admin"): abort(403)
    action=request.form["action"]
    key=request.form.get("id")
    with lock:
        cleanup()
        if action=="settings":
            title=request.form["title"].strip()
            theme=request.form["theme"]
            if not title or len(title)>32 or theme not in ("mint","sky","rose"): abort(400)
            values={}
            for k,(_,lo,hi) in transfers.OPTIONS.items():
                val=request.form.get(k,config(k),type=int)
                if k in request.form and not request.form[k].isdigit(): abort(400)
                if not lo<=val<=hi: abort(400)
                values[k]=val
            quota=request.form.get("quota",type=int)
            limit=request.form.get("limit",type=int)
            if not quota or quota<1 or not limit or limit<1: abort(400)
            unit=request.form.get('unit','MB')
            if unit not in ('MB','GB','TB'): abort(400)
            limit*={'MB':1,'GB':1024,'TB':1048576}[unit]
            info=capacity(quota,values['reserve'],values['fullDisk'],values['smart'],values['percent'])
            maximum=info['maximum']//1048576
            if not values['fullFile'] and limit>maximum and (limit!=config('limit') or config('fullFile') or quota!=config('quota') or values['fullDisk']!=config('fullDisk') or any(values[k]!=config(k) for k in ('reserve','percent','smart'))):
                return {"maximum":maximum,"capacity":info,"message":f"Maximum available size is {maximum:,} MiB." if g.lang=="en" else f"با فضای آزاد و سهمیه فعلی، حداکثر {maximum:,} مگابایت قابل تنظیم است."},422
            for key2 in ('checkHours','checkUpdates','showUpdates'):
                val=request.form.get(key2,config(key2),type=int)
                if val not in ((1,6,12,24) if key2=='checkHours' else (0,1)): abort(400)
                values[key2]=val
            language=request.form.get('language',config('language'))
            if language not in ('auto','fa','en'): abort(400)
            values.update(language=language,quota=quota,limit=limit)
            values.update({k:request.form[k][:150] for k in ("headline","blocked")})
            if values['headline']=='What would you like to send?' and config('headline')==defaults['headline']:
                values['headline']=defaults['headline']
            with db:
                db.execute("BEGIN")
                for k,v in values.items(): setval(k,v)
                db.execute("UPDATE settings SET title=?,theme=?",(title,theme))
        elif action=="edit":
            name=request.form["name"].strip()
            cap=request.form.get("cap",type=int)
            duration=request.form.get("duration",type=int)
            if not name or len(name)>180 or any(ord(c)<32 or c in "/\\ " and c!=" " for c in name) or cap is None or not 0<=cap<=100000 or duration not in (-1,0,1,24,168): abort(400)
            if name.split(".")[-1].lower() in config("blocked").lower().split(","): abort(400)
            row=db.execute("SELECT expires FROM files WHERE id=?",(key,)).fetchone()
            if not row: abort(404)
            old=db.execute("SELECT pw FROM policy WHERE id=?",(key,)).fetchone()
            pw=old[0] if old else ""
            if request.form.get("remove"): pw=""
            elif request.form.get("password"): pw=generate_password_hash(request.form["password"])
            end=None if duration==-1 else (int(time.time()+duration*3600) if duration else row[0])
            db.execute("DELETE FROM ranges WHERE fileid=?",(key,))
            db.execute("UPDATE files SET name=?,expires=? WHERE id=?",(name,end,key))
            db.execute("INSERT OR REPLACE INTO policy VALUES(?,?,?,?)",(key,pw,cap,request.form["note"][:300]))
            log("ویرایش "+name)
            return redirect("/admin#files")
        elif action in ("stop","resume","day","erase"):
            ids=list(set(request.form.getlist("ids")))
            if not 1<=len(ids)<=200: abort(400)
            statement={"stop":"UPDATE files SET enabled=0 WHERE id=?",
                       "resume":"UPDATE files SET enabled=1 WHERE id=?",
                       "day":"UPDATE files SET expires=expires+86400 WHERE id=?",
                       "erase":"UPDATE files SET expires=0 WHERE id=?"}[action]
            if values['headline']=='What would you like to send?' and config('headline')==defaults['headline']:
                values['headline']=defaults['headline']
            with db:
                db.execute("BEGIN")
                db.executemany(statement,[(k,) for k in ids])
                if action=="stop":db.executemany("DELETE FROM ranges WHERE fileid=?",[(k,) for k in ids])
            if action=="erase": cleanup()
            log("عملیات گروهی "+action+" "+str(len(ids)))
            return redirect("/admin#files")
        elif action=="delete":
            db.execute("UPDATE files SET expires=0 WHERE id=?",(key,))
            cleanup()
        elif action=="toggle": db.execute("UPDATE files SET enabled=1-enabled WHERE id=?",(key,))
        elif action=="extend": db.execute("UPDATE files SET expires=expires+86400 WHERE id=?",(key,))
        else: abort(400)
        log({"toggle":"تغییر دسترسی","extend":"تمدید","delete":"حذف دستی","settings":"ویرایش تنظیمات"}[action])
    return redirect("/admin#settings" if action=="settings" else "/admin#files")


import sys, transfers, updates
updates.install(sys.modules[__name__])
transfers.install(sys.modules[__name__])

@app.errorhandler(413)
def over_limit(e):
    if request.endpoint not in ("upload","piece","start","finish"):
        return "Too large",413
    with lock:
        available=capacity()["maximum"]//1048576
        return dict(maximum=available if config("fullFile") else min(config("limit"),available)),413

threading.Thread(target=worker,daemon=True).start()
