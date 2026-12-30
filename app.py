from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, send_from_directory, abort
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from pathlib import Path
import sqlite3, os, secrets, re, uuid

BASE = Path(__file__).resolve().parent
UPLOAD = BASE / 'uploads'
UPLOAD.mkdir(exist_ok=True)
app = Flask(__name__)
app.config.update(SECRET_KEY=os.environ.get('SECRET_KEY') or secrets.token_hex(32), MAX_CONTENT_LENGTH=8*1024*1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')
DB = BASE / 'brainbarter.db'
CATEGORIES = ['Tech','Business','Science','Life Skills','Design','Education','Other']

def db():
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c

def init():
    with db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, username TEXT UNIQUE COLLATE NOCASE NOT NULL, email TEXT UNIQUE COLLATE NOCASE NOT NULL, hashed_password TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user', interests TEXT DEFAULT '', status TEXT DEFAULT 'active', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS knowledge_items(id INTEGER PRIMARY KEY, seller_id INTEGER NOT NULL REFERENCES users(id), title TEXT NOT NULL, description TEXT NOT NULL, content TEXT NOT NULL, category TEXT NOT NULL, price REAL NOT NULL, ai_suggested_price REAL NOT NULL, attachment TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS transactions(id INTEGER PRIMARY KEY, buyer_id INTEGER NOT NULL REFERENCES users(id), seller_id INTEGER NOT NULL REFERENCES users(id), item_id INTEGER NOT NULL REFERENCES knowledge_items(id), price REAL NOT NULL, proof_screenshot_path TEXT, status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','verified','rejected')), created_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(buyer_id,item_id));
        CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES knowledge_items(id), reviewer_id INTEGER NOT NULL REFERENCES users(id), rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5), comment TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(item_id,reviewer_id));
        CREATE TABLE IF NOT EXISTS complaints(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), transaction_id INTEGER NOT NULL REFERENCES transactions(id), issue_type TEXT NOT NULL, message TEXT NOT NULL, status TEXT DEFAULT 'open' CHECK(status IN ('open','resolved')), created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        ''')
        if not c.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
            c.execute('INSERT INTO users(name,username,email,hashed_password,role) VALUES(?,?,?,?,?)',('Administrator','admin','admin@brainbarter.local',generate_password_hash(os.environ.get('ADMIN_PASSWORD','admin123'),method='pbkdf2:sha256'),'admin'))
        if not c.execute('SELECT 1 FROM knowledge_items LIMIT 1').fetchone():
            c.execute('INSERT OR IGNORE INTO users(name,username,email,hashed_password) VALUES(?,?,?,?)',('BrainBarter Studio','studio','studio@brainbarter.local',generate_password_hash(os.environ.get('DEMO_SELLER_PASSWORD','demo12345'),method='pbkdf2:sha256')))
            sid=c.execute("SELECT id FROM users WHERE username='studio'").fetchone()[0]
            samples=[('Python Automation Starter','Practical guide to automating everyday tasks.','Start by identifying repetitive tasks. Use Python pathlib to organize files, then automate a report with the csv module. Practice with a folder of sample files.','Tech',149),('Business Model Basics','Learn how to structure a small business idea.','Define your customer, value proposition, channels, costs and revenue. Test your assumptions with five customer interviews.','Business',99),('Effective Study Systems','Build a repeatable learning routine.','Use active recall, spaced repetition and weekly reviews. Create questions after each study session and revisit them over time.','Education',0),('Everyday Communication','Practical tips for clearer conversations.','Listen without interrupting, summarize what you heard and ask open questions. Practice with a short feedback conversation.','Life Skills',0),('Introduction to Data Visualization','Turn data into readable charts.','Choose a chart based on the question. Use bars for comparisons and lines for trends. Label axes and avoid misleading scales.','Science',199)]
            c.executemany('INSERT INTO knowledge_items(seller_id,title,description,content,category,price,ai_suggested_price) VALUES(?,?,?,?,?,?,?)',[(sid,t,d,b,k,p,p) for t,d,b,k,p in samples])

@app.before_request
def prepare():
    if 'csrf' not in session: session['csrf']=secrets.token_urlsafe(24)
    if request.method=='POST' and not secrets.compare_digest(request.form.get('csrf',''),session['csrf']): abort(400)
    guser=None
    if session.get('uid'):
        with db() as c: guser=c.execute("SELECT * FROM users WHERE id=? AND status='active'",(session['uid'],)).fetchone()
    from flask import g
    g.user=guser

@app.context_processor
def context():
    from flask import g
    return dict(current_user=g.user, csrf=session.get('csrf',''), categories=CATEGORIES)

def guard(role=None):
    def deco(fn):
        @wraps(fn)
        def inner(*a,**kw):
            from flask import g
            if not g.user: return redirect(url_for('index'))
            if role and g.user['role']!=role: abort(403)
            return fn(*a,**kw)
        return inner
    return deco

def price_engine(title, description, content, category):
    words=len((title+' '+description+' '+content).split())
    technical=sum(1 for w in set(re.findall(r'\b[a-z]{6,}\b',(title+' '+content).lower())))
    base={'Tech':99,'Business':89,'Science':89,'Design':79,'Education':59,'Life Skills':49,'Other':49}.get(category,49)
    uniqueness=min(40,len(set(content.lower().split()))//5)
    score=min(100,45+words//20+technical//8+uniqueness//4)
    return min(999,round((base+min(words,1500)*.16+min(technical,100)*.45+uniqueness)/10)*10),score

def save_upload(file, proof=False):
    if not file or not file.filename: return None
    ext=Path(secure_filename(file.filename)).suffix.lower()
    allowed={'.png','.jpg','.jpeg','.webp'} if proof else {'.pdf','.txt','.png','.jpg','.jpeg','.webp'}
    if ext not in allowed: raise ValueError('Unsupported file type.')
    head=file.stream.read(16); file.stream.seek(0)
    signatures={'.png':b'\x89PNG\r\n\x1a\n','.jpg':b'\xff\xd8\xff','.jpeg':b'\xff\xd8\xff','.pdf':b'%PDF-', '.webp':b'RIFF'}
    if ext in signatures and not head.startswith(signatures[ext]): raise ValueError('File does not match its extension.')
    name=uuid.uuid4().hex+ext
    file.save(UPLOAD/name)
    return name

@app.route('/')
def index():
    from flask import g
    if g.user: return redirect(url_for('admin' if g.user['role']=='admin' else 'dashboard'))
    return render_template('index.html')

@app.post('/login')
def login():
    ident=request.form.get('identity','').strip(); password=request.form.get('password',''); role=request.form.get('role','user')
    with db() as c: u=c.execute("SELECT * FROM users WHERE (username=? OR email=?) AND role=? AND status='active'",(ident,ident,role)).fetchone()
    if not u or not check_password_hash(u['hashed_password'],password):
        flash('Invalid credentials or account unavailable.'); return redirect(url_for('index'))
    session.clear(); session['uid']=u['id']; session['csrf']=secrets.token_urlsafe(24)
    return redirect(url_for('admin' if u['role']=='admin' else 'dashboard'))

@app.post('/register')
def register():
    name=request.form.get('name','').strip()[:100]; email=request.form.get('email','').strip().lower()[:254]; username=request.form.get('username','').strip(); pw=request.form.get('password',''); interests=request.form.get('interests','').strip()[:200]
    if not name or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or not re.fullmatch(r'[A-Za-z0-9_]{3,30}',username) or len(pw)<8 or not request.form.get('agree') or request.form.get('captcha')!='7':
        flash('Check all fields, use an 8+ character password, and answer the captcha.'); return redirect(url_for('index'))
    try:
        with db() as c: c.execute('INSERT INTO users(name,email,username,hashed_password,interests) VALUES(?,?,?,?,?)',(name,email,username,generate_password_hash(pw,method='pbkdf2:sha256'),interests))
    except sqlite3.IntegrityError: flash('Email or username already exists.'); return redirect(url_for('index'))
    flash('Account created. Please log in.'); return redirect(url_for('index'))

@app.post('/logout')
def logout():
    session.clear(); return redirect(url_for('index'))

@app.route('/dashboard')
@guard('user')
def dashboard():
    from flask import g
    uid=g.user['id']
    with db() as c:
        items=c.execute('''SELECT k.*,u.name seller, COALESCE((SELECT AVG(rating) FROM reviews WHERE item_id=k.id),0) rating, (SELECT COUNT(*) FROM reviews WHERE item_id=k.id) review_count, (SELECT status FROM transactions WHERE item_id=k.id AND buyer_id=?) my_status FROM knowledge_items k JOIN users u ON u.id=k.seller_id ORDER BY k.id DESC''',(uid,)).fetchall()
        sales=c.execute('''SELECT t.*,k.title,u.name buyer FROM transactions t JOIN knowledge_items k ON k.id=t.item_id JOIN users u ON u.id=t.buyer_id WHERE t.seller_id=? ORDER BY t.id DESC''',(uid,)).fetchall()
        purchases=c.execute('''SELECT t.*,k.title,u.name seller FROM transactions t JOIN knowledge_items k ON k.id=t.item_id JOIN users u ON u.id=t.seller_id WHERE t.buyer_id=? ORDER BY t.id DESC''',(uid,)).fetchall()
    return render_template('dashboard.html',items=items,sales=sales,purchases=purchases)

@app.post('/suggest')
@guard('user')
def suggest():
    p,s=price_engine(request.form.get('title',''),request.form.get('description',''),request.form.get('content',''),request.form.get('category','Other'))
    return jsonify(price=p,confidence=s)

@app.post('/share')
@guard('user')
def share():
    from flask import g
    title=request.form.get('title','').strip()[:150]; desc=request.form.get('description','').strip()[:500]; content=request.form.get('content','').strip()[:50000]; cat=request.form.get('category','Other')
    try:
        price=float(request.form.get('price','0'))
        if not 0<=price<=100000 or not title or not desc or cat not in CATEGORIES: raise ValueError('Invalid listing fields.')
        f=request.files.get('attachment')
        if not content and not (f and f.filename): raise ValueError('Add content or an attachment.')
        attachment=save_upload(f)
        suggested,_=price_engine(title,desc,content,cat)
        with db() as c: c.execute('INSERT INTO knowledge_items(seller_id,title,description,content,category,price,ai_suggested_price,attachment) VALUES(?,?,?,?,?,?,?,?)',(g.user['id'],title,desc,content,cat,price,suggested,attachment))
        flash('Knowledge published.')
    except ValueError as e: flash(str(e))
    return redirect(url_for('dashboard'))

@app.post('/buy/<int:item_id>')
@guard('user')
def buy(item_id):
    from flask import g
    uid=g.user['id']
    with db() as c:
        k=c.execute('SELECT * FROM knowledge_items WHERE id=?',(item_id,)).fetchone()
        if not k or k['seller_id']==uid: abort(403)
        if c.execute('SELECT 1 FROM transactions WHERE buyer_id=? AND item_id=?',(uid,item_id)).fetchone(): flash('You already have a transaction for this item.'); return redirect(url_for('dashboard'))
        proof=None
        try:
            if k['price']>0:
                proof=save_upload(request.files.get('proof'),True)
                if not proof: raise ValueError('Upload a payment screenshot.')
            c.execute('INSERT INTO transactions(buyer_id,seller_id,item_id,price,proof_screenshot_path,status) VALUES(?,?,?,?,?,?)',(uid,k['seller_id'],item_id,k['price'],proof,'verified' if k['price']==0 else 'pending'))
            flash('Free item unlocked.' if k['price']==0 else 'Proof submitted for seller verification.')
        except ValueError as e: flash(str(e))
        except sqlite3.IntegrityError: flash('Transaction already exists.')
    return redirect(url_for('dashboard'))

@app.post('/verify/<int:tid>')
@guard('user')
def verify(tid):
    from flask import g
    status=request.form.get('status')
    if status not in ('verified','rejected'): abort(400)
    with db() as c:
        result=c.execute("UPDATE transactions SET status=? WHERE id=? AND seller_id=? AND status='pending'",(status,tid,g.user['id']))
        if not result.rowcount: abort(403)
    flash('Transaction updated.'); return redirect(url_for('dashboard'))

@app.route('/content/<int:item_id>')
@guard()
def content(item_id):
    from flask import g
    with db() as c:
        k=c.execute('SELECT * FROM knowledge_items WHERE id=?',(item_id,)).fetchone()
        if not k: abort(404)
        if g.user['role']!='admin' and k['seller_id']!=g.user['id'] and not c.execute("SELECT 1 FROM transactions WHERE buyer_id=? AND item_id=? AND status='verified'",(g.user['id'],item_id)).fetchone(): abort(403)
    return render_template('content.html',item=k)

@app.route('/attachment/<int:item_id>')
@guard()
def attachment(item_id):
    from flask import g
    with db() as c:
        k=c.execute('SELECT * FROM knowledge_items WHERE id=?',(item_id,)).fetchone()
        if not k or not k['attachment']: abort(404)
        if g.user['role']!='admin' and k['seller_id']!=g.user['id'] and not c.execute("SELECT 1 FROM transactions WHERE buyer_id=? AND item_id=? AND status='verified'",(g.user['id'],item_id)).fetchone(): abort(403)
    return send_from_directory(UPLOAD,k['attachment'],as_attachment=True)

@app.route('/proof/<int:tid>')
@guard()
def proof(tid):
    from flask import g
    with db() as c: t=c.execute('SELECT * FROM transactions WHERE id=?',(tid,)).fetchone()
    if not t or not t['proof_screenshot_path']: abort(404)
    if g.user['role']!='admin' and g.user['id'] not in (t['buyer_id'],t['seller_id']): abort(403)
    return send_from_directory(UPLOAD,t['proof_screenshot_path'])

@app.post('/review/<int:item_id>')
@guard('user')
def review(item_id):
    from flask import g
    try: rating=int(request.form.get('rating','0'))
    except ValueError: abort(400)
    comment=request.form.get('comment','').strip()[:1000]
    if rating not in range(1,6) or not comment: abort(400)
    with db() as c:
        if not c.execute("SELECT 1 FROM transactions WHERE buyer_id=? AND item_id=? AND status='verified'",(g.user['id'],item_id)).fetchone(): abort(403)
        c.execute('INSERT INTO reviews(item_id,reviewer_id,rating,comment) VALUES(?,?,?,?) ON CONFLICT(item_id,reviewer_id) DO UPDATE SET rating=excluded.rating,comment=excluded.comment',(item_id,g.user['id'],rating,comment))
    flash('Review saved.'); return redirect(url_for('dashboard'))

@app.post('/complaint/<int:tid>')
@guard('user')
def complaint(tid):
    from flask import g
    kind=request.form.get('issue_type','').strip()[:100]; msg=request.form.get('message','').strip()[:2000]
    if not kind or not msg: abort(400)
    with db() as c:
        if not c.execute('SELECT 1 FROM transactions WHERE id=? AND (buyer_id=? OR seller_id=?)',(tid,g.user['id'],g.user['id'])).fetchone(): abort(403)
        c.execute('INSERT INTO complaints(user_id,transaction_id,issue_type,message) VALUES(?,?,?,?)',(g.user['id'],tid,kind,msg))
    flash('Complaint submitted.'); return redirect(url_for('dashboard'))

@app.route('/admin')
@guard('admin')
def admin():
    with db() as c:
        users=c.execute('SELECT * FROM users ORDER BY id DESC').fetchall()
        deals=c.execute('''SELECT t.*,b.name buyer,s.name seller,k.title FROM transactions t JOIN users b ON b.id=t.buyer_id JOIN users s ON s.id=t.seller_id JOIN knowledge_items k ON k.id=t.item_id ORDER BY t.id DESC''').fetchall()
        complaints=c.execute('''SELECT x.*,u.name FROM complaints x JOIN users u ON u.id=x.user_id ORDER BY x.id DESC''').fetchall()
        count=c.execute('SELECT COUNT(*) FROM knowledge_items').fetchone()[0]
    return render_template('admin.html',users=users,deals=deals,complaints=complaints,count=count)

@app.post('/admin/resolve/<int:cid>')
@guard('admin')
def resolve(cid):
    with db() as c: c.execute("UPDATE complaints SET status='resolved' WHERE id=?",(cid,))
    flash('Complaint resolved.'); return redirect(url_for('admin'))

@app.post('/admin/status/<int:uid>')
@guard('admin')
def status(uid):
    state=request.form.get('status')
    if state not in ('active','suspended'): abort(400)
    with db() as c: c.execute("UPDATE users SET status=? WHERE id=? AND role='user'",(state,uid))
    flash('Account status updated.'); return redirect(url_for('admin'))

init()
if __name__=='__main__':
    app.run(host='127.0.0.1',port=5000,debug=False)
