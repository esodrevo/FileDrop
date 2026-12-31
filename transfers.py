"""Single-worker resumable transfers. Only publish after all chunk checks pass."""
import hashlib
import os
import secrets
import shutil
import time
from urllib.parse import unquote
from flask import request, session, abort
from werkzeug.security import generate_password_hash

MB = 2**20
GB = 2**30
# Default, minimum, maximum
OPTIONS = dict(chunk=(8,1,32), parallel=(2,1,4), simultaneous=(2,1,5),
               retries=(3,0,10), retention=(24,1,168), reserve=(1,0,1000), fullDisk=(0,0,2), smart=(0,0,1), percent=(80,1,100), fullFile=(0,0,1),
               upRate=(0,0,102400), downRate=(0,0,102400), queue=(5,1,50),
               resume=(1,0,1), autoClean=(1,0,1), multi=(1,0,1),
               showSpeed=(1,0,1), showEta=(1,0,1), chunks=(1,0,1))


def install(a):
    db, lock, config, root = a.db,a.lock,a.config,a.root
    a.defaults.update({k:v[0] for k,v in OPTIONS.items()})
    db.executescript("""
    CREATE TABLE IF NOT EXISTS transfers(
      id TEXT PRIMARY KEY, secret TEXT, owner TEXT, name TEXT, size INTEGER,
      unit INTEGER, started REAL, touched REAL, hours REAL, pw TEXT, cap INTEGER, note TEXT);
    CREATE TABLE IF NOT EXISTS pieces(id TEXT, n INTEGER, len INTEGER, digest TEXT,PRIMARY KEY(id,n));
    CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY,secret TEXT,fileid TEXT,expires REAL);
    """)
    active = set()
    cancelling = set()
    legacy = {}
    def path(k):
        return root/(k+'.partial')

    def capacity(quota=None,reserve=None,full=None,smart=None,percent=None):
        total=db.execute("SELECT coalesce(sum(size),0) FROM files").fetchone()[0]
        reserved=db.execute("SELECT coalesce(sum(size),0) FROM transfers").fetchone()[0]+sum(legacy.values())
        written=db.execute("SELECT coalesce(sum(len),0) FROM pieces").fetchone()[0]
        usage=shutil.disk_usage(root)
        free=usage.free
        volume=usage.total or free
        floor=min(512*MB,max(8*MB,volume//20))
        auto=max(floor,min(2*GB,volume//50))
        manual=config('reserve') if reserve is None else reserve
        guard=auto if (config('smart') if smart is None else smart) else max(floor,manual*GB)
        disk=free-guard-reserved+written
        full=config('fullDisk') if full is None else full
        percent=config('percent') if percent is None else percent
        ceiling=volume*percent//100 if full==2 else (quota if quota is not None else config('quota'))*GB
        remain=disk if full==1 else ceiling-total-reserved
        if hasattr(os,'statvfs'):
            fs=os.statvfs(root)
            if fs.f_files and fs.f_favail<16: disk=-1
        return dict(volume=volume,floor=floor,autoGuard=auto,guard=guard,over=min(remain,disk)<0,
                    quotaBytes=max(0,disk)+total+reserved if full==1 else ceiling,free=free,reserved=reserved,written=written,used=total,
                    disk=max(0,disk),remaining=max(0,remain),maximum=max(0,min(disk,remain)))
    a.capacity=capacity

    def check_space(size):
        info=capacity()
        if size>info['maximum'] or not size and info['over']:
            abort(413)
    a.check_space=check_space
    a.legacy=legacy

    def forget(k):
        db.execute("DELETE FROM direct_text WHERE id=?",(k,))
        db.execute('DELETE FROM pieces WHERE id=?',(k,))
        db.execute('DELETE FROM transfers WHERE id=?',(k,))

    def drop(k):
        if any(x==k for x,_ in active):
            return False
        path(k).unlink(missing_ok=True)
        forget(k)
        return True

    def purge():
        with lock:
            db.execute('DELETE FROM receipts WHERE expires<?',(time.time(),))
            if config('autoClean'):
                for k, in db.execute('SELECT id FROM transfers WHERE touched<?',
                                     (time.time()-3600*config('retention'),)).fetchall():
                    drop(k)
    a.purge=purge
    for p in root.glob('*.partial'):
        if not db.execute('SELECT 1 FROM transfers WHERE id=?',(p.stem,)).fetchone():
            p.unlink()

    def allowed():
        if not (a.uploader() or session.get('admin') or config('public')):
            abort(403)

    def auth(k):
        allowed()
        if k in cancelling: abort(410)
        row=db.execute('SELECT * FROM transfers WHERE id=?',(k,)).fetchone()
        if not row: abort(404)
        if not secrets.compare_digest(row[1],secret()): abort(403)
        return row

    def secret():
        return hashlib.sha256(request.headers.get('X-Resume','').encode()).hexdigest()

    @a.app.post('/parts')
    def start():
        allowed()
        args=request.args
        size=args.get('size',type=int)
        hours=args.get('hours',type=float)
        cap=args.get('cap',0,type=int)
        name=args.get('name','')
        if not size or size<1 or not name or len(name)>180 or any(ord(c)<32 or c in "/\\" for c in name): abort(400)
        if not 0<=cap<=100000 or hours not in (0,1/6,0.5,1,6,12,24,72,168): abort(400)
        raw=a.direct_requested(name,size)
        password=unquote(request.headers.get('X-Password',''))
        if len(password)>256: abort(400)
        pw=generate_password_hash(password) if password else ''
        k=secrets.token_hex(16)
        token=secrets.token_hex(32)
        owner=hashlib.sha256(session['csrf'].encode()).hexdigest()
        with lock:
            if not config('chunks'): abort(409)
            if name.split('.')[-1].lower() in config('blocked').lower().split(','): abort(400)
            if not config('fullFile') and size>config('limit')*MB: abort(413)
            check_space(size)
            now=time.time()
            if db.execute('SELECT count(*) FROM transfers WHERE owner=? AND touched>?',(owner,now-30)).fetchone()[0]>=config('simultaneous'): abort(429)
            unit=config('chunk')*MB
            path(k).touch(exist_ok=False)
            db.execute('INSERT INTO transfers VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                       (k,hashlib.sha256(token.encode()).hexdigest(),owner,name,size,unit,now,now,hours,pw,cap,args.get('note','')[:300]))
            if raw:db.execute("INSERT INTO direct_text VALUES(?)",(k,))
            return dict(id=k,token=token,unit=unit,parts=[])

    @a.app.post('/parts/<k>/status')
    def status(k):
        with lock:
            r=auth(k)
            return dict(unit=r[5],parts=db.execute('SELECT n,digest FROM pieces WHERE id=?',(k,)).fetchall())

    @a.app.post('/parts/<k>/cancel')
    def cancel(k):
        with lock:
            auth(k)
            if not drop(k): abort(409)
            return dict(ok=True)

    @a.app.post('/parts/<k>/<int:n>')
    def piece(k,n):
        with lock:
            r=auth(k)
            size,unit=r[4:6]
            count=min(unit,size-unit*n)
            if count<1 or request.content_length!=count: abort(400)
            digest=request.headers.get('X-Digest','')
            if len(digest)!=64: abort(400)
            previous=db.execute('SELECT digest FROM pieces WHERE id=? AND n=?',(k,n)).fetchone()
            if previous:
                if previous[0]!=digest: abort(409)
                return dict(saved=n)
            if (k,n) in active or sum(x==k for x,_ in active)>=config('parallel'): abort(429)
            if not config('fullFile') and size>config('limit')*MB: abort(413)
            info=capacity()
            if config('fullDisk')!=1 and info['used']+info['reserved']>info['quotaBytes']: abort(413)
            if shutil.disk_usage(root).free<count+info['guard']: abort(413)
            active.add((k,n))
            rate=config('upRate')*1024
        try:
            h=hashlib.sha256()
            start_at=time.monotonic()
            with path(k).open('r+b',buffering=0) as f:
                f.seek(n*unit)
                done=0
                while done<count:
                    if k in cancelling: abort(410)
                    buf=request.stream.read(min(262144,count-done))
                    if not buf or f.write(buf)!=len(buf): abort(400)
                    done+=len(buf)
                    h.update(buf)
                    if rate: time.sleep(max(0,done/rate-time.monotonic()+start_at))
            if h.hexdigest()!=digest: abort(422)
            with lock:
                db.execute('INSERT INTO pieces VALUES(?,?,?,?)',(k,n,count,digest))
                db.execute('UPDATE transfers SET touched=? WHERE id=?',(time.time(),k))
            return dict(saved=n)
        finally:
            with lock:
                active.discard((k,n))
                if k in cancelling and drop(k): cancelling.discard(k)

    @a.app.post('/parts/<k>/finish')
    def finish(k):
        allowed()
        with lock:
            receipt=db.execute('SELECT fileid FROM receipts WHERE id=? AND secret=? AND expires>?',(k,secret(),time.time())).fetchone()
            if receipt:
                return dict(direct=a.direct(receipt[0]),link='/d/'+receipt[0],share='/f/'+receipt[0])
            _,sec,_,name,size,unit,_,_,hours,pw,cap,note=auth(k)
            if any(x==k for x,_ in active): abort(409)
            if db.execute('SELECT sum(len) FROM pieces WHERE id=?',(k,)).fetchone()[0]!=size or path(k).stat().st_size!=size: abort(409)
            if not config('fullFile') and size>config('limit')*MB: abort(413)
            if name.split('.')[-1].lower() in config('blocked').lower().split(','): abort(400)
            check_space(0)
            raw=a.direct(k)
            if raw:a.validate_text(path(k))
            key=secrets.token_urlsafe(24)
            import os
            os.link(path(k),root/key)
            try:
                db.execute('BEGIN')
                db.execute('INSERT INTO policy VALUES(?,?,?,?)',(key,pw,cap,note))
                db.execute('INSERT INTO files VALUES(?,?,?,?,1,0)',(key,name,size,int(time.time()+3600*hours) if hours else None))
                db.execute('INSERT INTO receipts VALUES(?,?,?,?)',(k,sec,key,time.time()+600))
                if raw:db.execute("INSERT INTO direct_text VALUES(?)",(key,))
                forget(k)
                a.record('up',size)
                a.log('آپلود '+name)
                db.commit()
            except Exception:
                db.rollback()
                (root/key).unlink()
                raise
            path(k).unlink()
            return dict(direct=raw,link='/d/'+key,share='/f/'+key)

    @a.app.route('/admin/transfers',methods=['GET','POST'])
    def transfers():
        if not session.get('admin'): abort(403)
        with lock:
            if request.method=='POST':
                k=request.form['id']
                for ident,touched in db.execute('SELECT id,touched FROM transfers').fetchall():
                    if ident==k or k=='stale' and time.time()-touched>3600*config('retention'):
                        if not drop(ident): cancelling.add(ident)
                a.log('پاک‌سازی انتقال')
            rows=db.execute("""SELECT t.id,name,size,started,touched,coalesce(sum(len),0)
            FROM transfers t LEFT JOIN pieces USING(id) GROUP BY t.id ORDER BY started DESC""").fetchall()
            return dict(rows=[[*r,any(x==r[0] for x,_ in active)] for r in rows],capacity=capacity())
