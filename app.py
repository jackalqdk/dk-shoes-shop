import json
import os
import re
import uuid
import requests
from datetime import timedelta
from dotenv import load_dotenv
load_dotenv()
import cloudinary
import cloudinary.uploader

# NO HARDCODED SECRETS - ALL FROM RENDER ENVIRONMENT ONLY!
cloudinary.config(
    cloud_name=os.environ.get('CLOUDINARY_CLOUD_NAME'),
    api_key=os.environ.get('CLOUDINARY_API_KEY'),
    api_secret=os.environ.get('CLOUDINARY_API_SECRET'),
    secure=True
)

from authlib.integrations.flask_client import OAuth
from flask import Flask, render_template, redirect, url_for, session, request, flash, jsonify
import smtplib
from email.mime.text import MIMEText
from itsdangerous import URLSafeTimedSerializer
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from models import db, Product, User, Passkey, Order, Wishlist, Review, ProductImage, ProductQuestion, Banner, Notification

app = Flask(__name__)
@app.template_filter("cimg")
def cimg(url, width=600):
    u = str(url or "")
    if "res.cloudinary.com" in u and "/upload/" in u and "/upload/f_auto" not in u:
        return u.replace("/upload/", f"/upload/f_auto,q_auto,w_{width},c_limit/", 1)
    return u
DELIVERY_FEES={"Kano":1500,"Katsina":2500,"Kaduna":4000,"Jigawa":2500,"Bauchi":4000,"Sokoto":5000,"Zamfara":4000,"Kebbi":5000,"Yobe":4000,"Borno":5000,"Gombe":4000,"Taraba":5000,"Adamawa":6000,"Plateau":4000,"Nasarawa":4000,"FCT - Abuja":5000,"Niger":5000,"Kwara":5000,"Kogi":5000,"Benue":5000,"Oyo":6000,"Osun":6000,"Ogun":7000,"Lagos":7000,"Ondo":7000,"Ekiti":6000,"Edo":6000,"Delta":7000,"Anambra":6000,"Imo":7000,"Enugu":6000,"Abia":7000,"Ebonyi":6000,"Rivers":7000,"Bayelsa":7000,"Cross River":7000,"Akwa Ibom":7000}
@app.after_request
def security_headers(r):
    r.headers.setdefault("X-Content-Type-Options", "nosniff")
    r.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    r.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    r.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    r.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return r

class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, index=True)
    title = db.Column(db.String(160))
    message = db.Column(db.Text)
    type = db.Column(db.String(30), default="system")
    link = db.Column(db.String(255), default="/orders")
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=db.func.now())

def notify_user(user_id, title, message, type="orders", link="/orders"):
    if not user_id:
        return
    try:
        db.session.add(Notification(user_id=int(user_id), title=title, message=message, type=type, link=link))
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print("NOTIFY ERROR:", e)

@app.context_processor
def inject_notification_count():
    count = 0
    try:
        uid = session.get("user_id")
        if uid:
            count = Notification.query.filter_by(user_id=int(uid), is_read=False).count()
    except Exception:
        count = 0
    return dict(notification_count=count)



@app.route("/sw.js")
def service_worker():
    r = app.send_static_file("sw.js")
    r.headers["Service-Worker-Allowed"] = "/"
    r.headers["Cache-Control"] = "no-cache"
    return r

@app.context_processor
def inject_cart_count():
    try:
        return {"cart_count": sum(int(v) for v in (session.get("cart", {}) or {}).values())}
    except Exception:
        return {"cart_count": 0}

def get_delivery_fee(state_name, addr_type):
    if addr_type=="pickup":
        return 0
    return DELIVERY_FEES.get(state_name, 6500)
import os
app.secret_key = os.environ.get("SECRET_KEY") or uuid.uuid4().hex
app.config["SECRET_KEY"] = app.secret_key
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)
app.config["SESSION_PERMANENT"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "1") == "1"
# --- EMAIL FOR PASSWORD RESET ---
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME') # abdulqadirmuhammadumar420@gmail.com
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD') # Gmail App Password - NOT normal password!
app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_USERNAME')
serializer = URLSafeTimedSerializer(app.secret_key)

def send_reset_email(to_email, reset_link):
    try:
        print(f"Trying to send reset email to: {to_email}")
        print(f"MAIL_USERNAME set? {bool(app.config.get('MAIL_USERNAME'))}")
        print(f"MAIL_PASSWORD set? {bool(app.config.get('MAIL_PASSWORD'))}")
        msg = MIMEText(f"""Hello from Dan Kabo Mart,

You requested to reset your password.

Click this link to reset (valid for 1 hour):
{reset_link}

If you did not request this, ignore this email.

Dan Kabo Mart - Zoo Road, Amana Plaza, Kano
WhatsApp: 0907 248 8838
""")
        msg['Subject'] = 'Dan Kabo Mart - Reset Your Password'
        msg['From'] = app.config['MAIL_USERNAME']
        msg['To'] = to_email
        server = smtplib.SMTP('smtp.gmail.com', 587, timeout=20)
        server.starttls()
        pwd = str(app.config.get('MAIL_PASSWORD') or '').replace(' ', '').strip()
        server.login(app.config['MAIL_USERNAME'], pwd)
        server.send_message(msg)
        server.quit()
        print("Email SENT OK")
        return True
    except Exception as e:
        print("EMAIL ERROR:", e)
        return False

def send_admin_email(subject, body):
    def _send():
        try:
            to = app.config.get("ADMIN_EMAIL") or app.config.get("MAIL_USERNAME")
            if not to or not app.config.get("MAIL_USERNAME") or not app.config.get("MAIL_PASSWORD"):
                print("ADMIN EMAIL skipped: mail not set"); return
            msg = MIMEText(body)
            msg['Subject'] = subject
            msg['From'] = app.config['MAIL_USERNAME']
            msg['To'] = to
            server = smtplib.SMTP('smtp.gmail.com', 587, timeout=20)
            server.starttls()
            server.login(app.config['MAIL_USERNAME'], str(app.config.get('MAIL_PASSWORD') or '').replace(' ','').strip())
            server.send_message(msg); server.quit()
            print("ADMIN EMAIL SENT:", subject)
        except Exception as e:
            print("ADMIN EMAIL ERROR:", e)
    try:
        import threading; threading.Thread(target=_send, daemon=True).start()
    except Exception:
        _send()


def send_verify_code_email(to_email, code):
    try:
        msg = MIMEText("Hello from Dan Kabo Mart,\n\nYour verification code is: " + str(code) + "\n\nIt expires in 10 minutes. Do not share it.\n\nDan Kabo Mart - Zoo Road, Amana Plaza, Kano\nWhatsApp: 0907 248 8838\n")
        msg['Subject'] = 'Dan Kabo Mart - Your Verification Code'
        msg['From'] = app.config['MAIL_USERNAME']; msg['To'] = to_email
        server = smtplib.SMTP('smtp.gmail.com', 587, timeout=20); server.starttls()
        server.login(app.config['MAIL_USERNAME'], str(app.config.get('MAIL_PASSWORD') or '').replace(' ','').strip())
        server.send_message(msg); server.quit(); return True
    except Exception as e:
        print("VERIFY EMAIL ERROR:", e); return False

database_url = os.environ.get("DATABASE_URL")
if database_url:
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg2://", 1)
    app.config["SQLALCHEMY_DATABASE_URI"] = database_url
else:
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///shop.db"

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["ADMIN_EMAIL"] = os.environ.get("ADMIN_EMAIL", "").strip().lower()
app.config["UPLOAD_FOLDER"] = os.path.join(app.root_path, "static", "images")
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024

PAYSTACK_SECRET_KEY = os.environ.get('PAYSTACK_SECRET_KEY', '')
PAYSTACK_PUBLIC_KEY = os.environ.get('PAYSTACK_PUBLIC_KEY', '')

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
db.init_app(app)

oauth = OAuth(app)
google = oauth.register(
    name="google",
    client_id=os.environ.get("GOOGLE_CLIENT_ID"),
    client_secret=os.environ.get("GOOGLE_CLIENT_SECRET"),
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"}
)

@app.route("/orders/<int:order_id>/product/<int:product_id>/review", methods=["POST"])
def add_order_review(order_id, product_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    order = db.session.get(Order, order_id)
    if not order or (order.user_id != user.id and not is_admin()):
        return redirect(url_for("orders"))
    if (order.status or "").strip().lower() not in ["delivered", "picked up", "pickedup"]:
        flash("You can rate this product after delivery or pickup.")
        return redirect(url_for("orders", open=order_id))
    import ast
    try:
        items = ast.literal_eval(order.items) if order.items else {}
    except Exception:
        items = {}
    if str(product_id) not in [str(k) for k in items.keys()]:
        return redirect(url_for("orders", open=order_id))
    try:
        rating = int(request.form.get("rating", 0))
    except Exception:
        rating = 0
    comment = request.form.get("comment", "").strip()[:500]
    if rating < 1 or rating > 5:
        flash("Please tap the stars first.")
        return redirect(url_for("orders", open=order_id))
    existing = Review.query.filter_by(user_id=user.id, product_id=product_id, order_id=order_id).first()
    if existing:
        flash("You already rated this product for this order.")
        return redirect(url_for("orders", open=order_id))
    legacy = Review.query.filter_by(user_id=user.id, product_id=product_id, order_id=None).first()
    if legacy:
        legacy.rating = rating; legacy.comment = comment; legacy.order_id = order_id
    else:
        db.session.add(Review(user_id=user.id, product_id=product_id, order_id=order_id, rating=rating, comment=comment))
    db.session.commit()
    flash("Thank you! Your review is now showing on the product.")
    return redirect(url_for("orders", open=order_id))

with app.app_context():
    db.create_all()
    try:
        from sqlalchemy import text as _t
        db.session.execute(_t("ALTER TABLE reviews ADD COLUMN order_id INTEGER"))
        db.session.execute(_t('ALTER TABLE "order" ADD COLUMN created_at TIMESTAMP'))
        db.session.commit()
    except Exception:
        db.session.rollback()

with app.app_context():
    try:
        from sqlalchemy import text as _t2
        db.session.execute(_t2("ALTER TABLE wishlist ADD COLUMN saved_price FLOAT"))
        db.session.commit()
    except Exception:
        db.session.rollback()

with app.app_context():
    for _sql in ["ALTER TABLE product ADD COLUMN is_deleted BOOLEAN DEFAULT 0","ALTER TABLE product ADD COLUMN deleted_at TIMESTAMP"]:
        try:
            from sqlalchemy import text as _t3
            db.session.execute(_t3(_sql)); db.session.commit()
        except Exception:
            db.session.rollback()
try:
    from sqlalchemy import event as _ev
    from sqlalchemy.orm import with_loader_criteria as _wlc
    @_ev.listens_for(db.session, "do_orm_execute")
    def _hide_deleted(state):
        if state.is_select and not state.execution_options.get("include_deleted"):
            state.statement = state.statement.options(_wlc(Product, lambda cls: cls.is_deleted.isnot(True), include_aliases=True))
except Exception as _e:
    print("hide deleted filter", _e)

with app.app_context():
    try: db.create_all()
    except Exception: pass

@app.after_request
def _dkm_float(resp):
    if request.path.startswith(("/account","/profile","/orders","/settings","/checkout","/admin","/privacy","/login","/register")):
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
    try:
        if resp.content_type and "text/html" in resp.content_type:
            html=resp.get_data(as_text=True)




            html=resp.get_data(as_text=True)
            if "</body>" in html and "dkm-newmenu" not in html and not request.path.startswith("/admin") and not request.path.startswith("/receipt") and not request.path.startswith("/account") and not request.path.startswith("/profile") and not request.path.startswith("/orders") and not request.path.startswith("/terms") and not request.path.startswith("/privacy") and not request.path.startswith("/contact") and not request.path.startswith("/about"):
                _auth=request.path.startswith(("/login","/register","/forgot-password","/reset-password"))
                try:
                    _u=current_user(); _nc=Notification.query.filter_by(user_id=_u.id,is_read=False).count() if _u else 0; _adm=is_admin()
                except Exception:
                    _nc=0; _adm=False
                _badge='<span style="background:#e61601;color:#fff;font-size:10px;font-weight:800;padding:2px 7px;border-radius:10px;margin-left:auto">'+str(_nc)+'</span>' if _nc else ''
                _admin='<a class="dkm-mi" href="/admin"><span class="dkm-ic" style="background:#263238"><svg viewBox="0 0 24 24"><path d="M4 20V10M10 20V4M16 20v-8M2 20h20"/></svg></span>Admin Dashboard</a>' if _adm else ''
                _css='''<style id="dkm-newmenu">
#dkmDots{position:fixed;top:10px;right:10px;z-index:990;width:40px;height:40px;border:0;border-radius:50%;background:#f1f1f2;color:#222;font-size:24px;font-weight:900;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.15)}
#dkmMenu{display:none;position:fixed;top:56px;right:10px;z-index:991;width:250px;background:#fff;border-radius:18px;box-shadow:0 12px 34px rgba(0,0,0,.22);padding:8px;font-family:Arial}
.dkm-mi{display:flex;align-items:center;gap:11px;padding:10px;color:#222;text-decoration:none;font-size:13px;font-weight:700;border-radius:12px;background:none;border:0;width:100%;text-align:left;cursor:pointer;font-family:Arial}
.dkm-ic{width:38px;height:38px;flex:0 0 38px;border-radius:50%;display:flex;align-items:center;justify-content:center}
.dkm-ic svg{width:20px;height:20px;fill:none;stroke:#fff;stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}
.dkm-sw{margin-left:auto;width:46px;height:26px;border-radius:99px;background:#ddd;position:relative;flex:0 0 46px;cursor:pointer}
.dkm-sw:after{content:"";position:absolute;top:3px;left:3px;width:20px;height:20px;background:#fff;border-radius:50%}
.dkm-sw.on{background:#0a8a3a}.dkm-sw.on:after{left:23px}
#dkmAuth{position:fixed;top:10px;right:10px;z-index:990;display:flex;gap:8px;align-items:center}
#dkmAuth button{width:38px;height:38px;border:0;border-radius:50%;cursor:pointer;display:flex;align-items:center;justify-content:center}
#dkmAuth svg{width:19px;height:19px;fill:none;stroke:#fff;stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}
body.dark-mode #dkmMenu{background:#1c1c1c}body.dark-mode .dkm-mi{color:#fff}body.dark-mode #dkmDots{background:#2a2a2a;color:#fff}
.dkm-back{width:40px;height:40px;flex:0 0 40px;background:transparent!important;color:#f68b1e!important;display:inline-flex!important;align-items:center;justify-content:center;font-size:20px;font-weight:900;text-decoration:none!important;box-shadow:0 3px 8px rgba(246,139,30,.35);margin-right:8px}
body.dark-mode .dkm-back{background:transparent!important;color:#f68b1e!important}
/*dkm-search2*/
body .search{display:flex!important;align-items:center!important;gap:8px!important;flex:1!important;background:#fff!important;border:1.5px solid #f68b1e!important;border-radius:999px!important;padding:4px 4px 4px 14px!important;margin:0!important;box-shadow:none!important;min-height:44px;box-sizing:border-box}
body .search::before{content:'';width:18px;height:18px;flex:0 0 18px;background:url("data:image/svg+xml,[STRIPPED]http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23666' stroke-width='2.4' stroke-linecap='round'%3E%3Ccircle cx='11' cy='11' r='7'/%3E%3Cpath d='M20 20l-3.5-3.5'/%3E%3C/svg%3E") center/contain no-repeat}
body .search>svg,body .search>span{display:none!important}
body .search input{flex:1!important;min-width:0!important;border:0!important;outline:0!important;background:transparent!important;color:#222!important;font-size:14px!important;padding:0!important;margin:0!important;box-shadow:none!important}
body .search input::placeholder{color:#888!important}
body .search button{width:36px!important;height:36px!important;min-width:36px!important;flex:0 0 36px!important;border:0!important;border-radius:50%!important;background:#f68b1e url("data:image/svg+xml,[STRIPPED]' viewBox='0 0 24 24' fill='none' stroke='white' stroke-width='2.6' stroke-linecap='round'%3E%3Ccircle cx='11' cy='11' r='7'/%3E%3Cpath d='M20 20l-3.5-3.5'/%3E%3C/svg%3E") center/17px no-repeat!important;color:transparent!important;font-size:0!important;padding:0!important;margin:0!important;cursor:pointer;box-shadow:none!important}
body .search button svg{display:none!important}
body .search:not(:has(button))::after{content:'';width:36px;height:36px;flex:0 0 36px;border-radius:50%;background:#f68b1e url("data:image/svg+xml,[STRIPPED]' viewBox='0 0 24 24' fill='none' stroke='white' stroke-width='2.6' stroke-linecap='round'%3E%3Ccircle cx='11' cy='11' r='7'/%3E%3Cpath d='M20 20l-3.5-3.5'/%3E%3C/svg%3E") center/17px no-repeat}
body.dark-mode .search{background:#1c1c1e!important;border-color:#f68b1e!important}
body.dark-mode .search input{color:#fff!important}
#dkmDots{background:transparent!important;border:0!important;box-shadow:none!important;color:#f68b1e!important;font-size:28px!important;font-weight:900!important;line-height:1!important;width:36px!important;height:44px!important;min-width:36px!important;padding:0!important;margin-left:4px!important;cursor:pointer}
body.dark-mode #dkmDots{background:transparent!important;color:#f68b1e!important;box-shadow:none!important}
</style>'''
                _js='''<script>
window.dkmPrompt=null;addEventListener("beforeinstallprompt",function(e){e.preventDefault();window.dkmPrompt=e;});
function dkmSync(){document.querySelectorAll(".dkm-sw").forEach(function(x){x.classList.toggle("on",document.body.classList.contains("dark-mode"));});}
function dkmDark(e){e.preventDefault();e.stopPropagation();var on=document.body.classList.toggle("dark-mode");localStorage.setItem("dkm_dark",on?"1":"0");dkmSync();}
function dkmInstall(e){e.stopPropagation();if(dkmPrompt)dkmPrompt.prompt();else alert("Use browser menu: Add to Home Screen / Install App");}
function dkmShare(e){e.stopPropagation();var d={title:"Dan Kabo Mart",text:"Shop on Dan Kabo Mart",url:location.origin+"/"};if(navigator.share)navigator.share(d);else if(navigator.clipboard)navigator.clipboard.writeText(d.url).then(function(){alert("Shop link copied");});}
if(localStorage.getItem("dkm_dark")==="1")document.body.classList.add("dark-mode");dkmSync();
var _dots=document.getElementById("dkmDots"),_menu=document.getElementById("dkmMenu");
document.querySelectorAll('a[href="javascript:history.back()"],header .back,header .ord-back,header .set-back,header .header-top>a:first-child').forEach(function(x){x.classList.add("dkm-back");x.style.setProperty("width","40px","important");x.style.setProperty("height","40px","important");x.style.setProperty("min-width","40px","important");x.style.setProperty("border-radius","50%","important");x.style.setProperty("background","transparent","important");x.style.setProperty("color","#f68b1e","important");x.style.setProperty("box-shadow","none","important");x.style.setProperty("display","inline-flex","important");x.style.setProperty("align-items","center","important");x.style.setProperty("justify-content","center","important");x.style.setProperty("font-size","20px","important");x.style.setProperty("font-weight","900","important");x.style.setProperty("text-decoration","none","important");x.style.setProperty("flex","0 0 40px","important");if(!x.querySelector("svg")&&x.textContent.trim().length<=2)x.innerHTML="<svg width=\"26\" height=\"26\" viewBox=\"0 0 24 24\" fill=\"none\"><path d=\"M15 5L8 12L15 19\" stroke=\"#f68b1e\" stroke-width=\"3\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/></svg>";});
document.querySelectorAll('form.search input[name="q"]').forEach(function(x){x.placeholder="Search on Dan Kabo Mart";});var _dotsBtn=document.getElementById("dkmDots");if(_dotsBtn){_dotsBtn.textContent="\u22ee";_dotsBtn.style.setProperty("background","transparent","important");_dotsBtn.style.setProperty("color","#f68b1e","important");_dotsBtn.style.setProperty("box-shadow","none","important");_dotsBtn.style.setProperty("border","0","important");}
var _search=document.querySelector("header .search")||document.querySelector(".search");
var _r=_search?_search.getBoundingClientRect():null;if(_dots&&_search&&_r.height>0){_search.style.setProperty("margin-right","48px","important");_dots.style.setProperty("position","fixed","important");_dots.style.setProperty("right","6px","important");_dots.style.setProperty("top",(_r.top+_r.height/2-22)+"px","important");}else if(_dots){_dots.style.setProperty("position","fixed","important");_dots.style.setProperty("right","6px","important");_dots.style.setProperty("top","8px","important");}
if(_dots&&_menu){document.body.appendChild(_menu);_dots.style.setProperty("pointer-events","auto","important");_dots.style.setProperty("z-index","99999","important");_menu.style.setProperty("z-index","99998","important");_menu.style.setProperty("position","fixed","important");_menu.style.setProperty("top","56px","important");_menu.style.setProperty("right","10px","important");_dots.addEventListener("click",function(e){e.preventDefault();e.stopPropagation();var _open=_menu.style.display==="block";_menu.style.setProperty("display",_open?"none":"block","important");dkmSync();},true);}
if(_menu)_menu.onclick=function(e){e.stopPropagation();};
document.addEventListener("click",function(e){if(_menu&&e.target!==_dots&&!_menu.contains(e.target))_menu.style.setProperty("display","none","important");});
</script></body>'''
                if _auth:
                    _html=_css+'''<button id="dkmDots" type="button" onclick="event.preventDefault();event.stopPropagation();var m=document.getElementById('dkmMenu');m.style.setProperty('display',m.style.display==='block'?'none':'block','important');m.style.setProperty('z-index','99998','important')">&#8942;</button><div id="dkmMenu" style="z-index:99998">
<a class="dkm-mi" href="https://wa.me/2349072488838?text=Hello%20DAN%20KABO%20MART" target="_blank"><span class="dkm-ic" style="background:#25D366"><svg viewBox="0 0 24 24"><path d="M21 12a9 9 0 1 1-16.6 4L3 21l5.2-1.3A9 9 0 0 1 21 12z"/></svg></span>Help WhatsApp</a>
<button type="button" class="dkm-mi" onclick="event.stopPropagation();var u=location.origin+'/';if(navigator.share){navigator.share({title:'Dan Kabo Mart',text:'Shop on Dan Kabo Mart',url:u}).catch(function(){})}else if(navigator.clipboard){navigator.clipboard.writeText(u).then(function(){alert('Shop link copied')})}else{alert(u)}"><span class="dkm-ic" style="background:#00838f"><svg viewBox="0 0 24 24"><circle cx="6" cy="12" r="2.5"/><circle cx="17" cy="5.5" r="2.5"/><circle cx="17" cy="18.5" r="2.5"/><path d="M8.2 10.8l6.6-4M8.2 13.2l6.6 4"/></svg></span>Share Shop</button>
<button type="button" class="dkm-mi" onclick="event.stopPropagation();if(window.dkmPrompt){window.dkmPrompt.prompt()}else{alert('Use browser menu: Add to Home Screen / Install App')}"><span class="dkm-ic" style="background:#0a8a3a"><svg viewBox="0 0 24 24"><path d="M12 3v12m0 0l-4-4m4 4l4-4"/><path d="M4 17v3h16v-3"/></svg></span>Install App</button>
<button type="button" class="dkm-mi" onclick="event.preventDefault();event.stopPropagation();var on=document.body.classList.toggle('dark-mode');localStorage.setItem('dkm_dark',on?'1':'0');this.querySelector('.dkm-sw').classList.toggle('on',on)"><span class="dkm-ic" style="background:#263238"><svg viewBox="0 0 24 24"><path d="M20 14A8 8 0 1 1 10 4a6.5 6.5 0 0 0 10 10z"/></svg></span>Dark Mode<span class="dkm-sw"></span></button>
</div>'''+_js
                else:
                    _html=_css+'''<button id="dkmDots" type="button" onclick="event.preventDefault();event.stopPropagation();var m=document.getElementById('dkmMenu');m.style.setProperty('display',m.style.display==='block'?'none':'block','important');m.style.setProperty('z-index','99998','important')">&#8942;</button><div id="dkmMenu" style="z-index:99998">
<button type="button" class="dkm-mi" onclick="event.preventDefault();event.stopPropagation();var on=document.body.classList.toggle('dark-mode');localStorage.setItem('dkm_dark',on?'1':'0');this.querySelector('.dkm-sw').classList.toggle('on',on)"><span class="dkm-ic" style="background:#263238"><svg viewBox="0 0 24 24"><path d="M20 14A8 8 0 1 1 10 4a6.5 6.5 0 0 0 10 10z"/></svg></span>Dark Mode<span class="dkm-sw"></span></button>
<button type="button" class="dkm-mi" onclick="event.stopPropagation();if(window.dkmPrompt){window.dkmPrompt.prompt()}else{alert('Use browser menu: Add to Home Screen / Install App')}"><span class="dkm-ic" style="background:#0a8a3a"><svg viewBox="0 0 24 24"><path d="M12 3v12m0 0l-4-4m4 4l4-4"/><path d="M4 17v3h16v-3"/></svg></span>Install App</button>
<button type="button" class="dkm-mi" onclick="event.stopPropagation();var u=location.origin+'/';if(navigator.share){navigator.share({title:'Dan Kabo Mart',text:'Shop on Dan Kabo Mart',url:u}).catch(function(){})}else if(navigator.clipboard){navigator.clipboard.writeText(u).then(function(){alert('Shop link copied')})}else{alert(u)}"><span class="dkm-ic" style="background:#00838f"><svg viewBox="0 0 24 24"><circle cx="6" cy="12" r="2.5"/><circle cx="17" cy="5.5" r="2.5"/><circle cx="17" cy="18.5" r="2.5"/><path d="M8.2 10.8l6.6-4M8.2 13.2l6.6 4"/></svg></span>Share Shop</button>
<a class="dkm-mi" href="https://wa.me/2349072488838?text=Hello%20DAN%20KABO%20MART" target="_blank"><span class="dkm-ic" style="background:#25D366"><svg viewBox="0 0 24 24"><path d="M21 12a9 9 0 1 1-16.6 4L3 21l5.2-1.3A9 9 0 0 1 21 12z"/></svg></span>Help WhatsApp</a>
</div>'''+_js
                    _html=_html.replace("__BADGE__",_badge).replace("__ADMIN__",_admin)
                resp.set_data(html.replace("</body>",_html,1))
    except Exception:
        pass
    return resp

@app.context_processor
def _inject_notif():
    try:
        u=current_user()
        if u: return {"notif_count": Notification.query.filter_by(user_id=u.id,is_read=False).count()}
    except Exception: pass
    return {"notif_count": 0}

def notify(user_id,title,message="",link="/orders"):
    try:
        db.session.add(Notification(user_id=user_id,title=title,message=message,link=link)); db.session.commit()
    except Exception:
        db.session.rollback()

def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    u = db.session.get(User, user_id)
    if u and (getattr(u,"account_status",None) or "active") != "active":
        return None
    return u

def is_admin():
    user = current_user()
    if user is None:
        return False
    return user.email.lower() == app.config["ADMIN_EMAIL"].lower()

@app.context_processor
def inject_wishlist_and_admin():
    user = current_user()
    if user:
        try:
            count = Wishlist.query.filter_by(user_id=user.id).count()
        except Exception:
            count = 0
        return {"is_admin": is_admin(), "wishlist_count": count}
    return {"is_admin": is_admin(), "wishlist_count": 0}

@app.context_processor
def inject_paystack_key():
    return dict(paystack_public_key=PAYSTACK_PUBLIC_KEY)


@app.route("/settings")
def settings():
    return render_template("settings.html")

@app.route("/about")
def about():
    return render_template("about.html")

@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        flash("Message sent! We will reply on WhatsApp soon. Thank you!")
        return redirect(url_for("contact"))
    return render_template("contact.html")

@app.route("/agreement")
def agreement():
    return render_template("agreement.html")

@app.route("/privacy")
def privacy():
    return render_template("privacy.html")

@app.route("/terms")
def terms():
    return render_template("terms.html")

@app.route('/health')
def health():
    try:
        db.session.execute(db.text("SELECT 1"))
        return "OK", 200
    except Exception as e:
        return f"DB Error: {e}", 500

@app.route('/googledc57c5c4d08a9272.html')
def google_verify():
    return "google-site-verification: googledc57c5c4d08a9272.html"

@app.route('/robots.txt')
def robots_txt():
    body = "User-agent: *\nAllow: /\nDisallow: /admin\nDisallow: /account\nDisallow: /cart\nDisallow: /checkout\nDisallow: /orders\nSitemap: https://dankabomart420.pythonanywhere.com/sitemap.xml\n"
    return app.response_class(body, mimetype="text/plain")

@app.route('/sitemap.xml')
def sitemap_xml():
    base = "https://dankabomart420.pythonanywhere.com"
    urls = ["/", "/shop", "/categories", "/about", "/contact", "/privacy", "/terms"]
    try:
        urls += [f"/product/{p.id}" for p in Product.query.order_by(Product.id).all()]
    except Exception:
        pass
    items = "".join(f"<url><loc>{base}{u}</loc></url>" for u in urls)
    body = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>'
    return app.response_class(body, mimetype="application/xml")

def password_reset_serializer():
    return URLSafeTimedSerializer(app.config["SECRET_KEY"])

def save_image(image):
    if not image or not image.filename:
        return None
    if "." not in image.filename:
        return None
    extension = image.filename.rsplit(".", 1)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        return None
    filename = secure_filename(f"{uuid.uuid4().hex}.{extension}")
    try:
        import time, hashlib
        cfg = cloudinary.config()
        if cfg.cloud_name and cfg.api_key and cfg.api_secret:
            try:
                image.stream.seek(0)
            except Exception:
                pass
            timestamp = str(int(time.time()))
            params = {"folder": "dkm-products", "public_id": filename.rsplit(".", 1)[0], "timestamp": timestamp}
            to_sign = "&".join(f"{k}={params[k]}" for k in sorted(params)) + cfg.api_secret
            params["signature"] = hashlib.sha1(to_sign.encode()).hexdigest()
            params["api_key"] = cfg.api_key
            r = requests.post(
                f"https://api.cloudinary.com/v1_1/{cfg.cloud_name}/image/upload",
                data=params,
                files={"file": (filename, image.stream, image.mimetype or "application/octet-stream")},
                timeout=30,
            )
            data = r.json()
            if data.get("secure_url"):
                return data["secure_url"]
            print("CLOUDINARY UPLOAD FAILED:", data.get("error"))
    except Exception as e:
        print("CLOUDINARY UPLOAD ERROR:", e)
    try:
        image.stream.seek(0)
    except Exception:
        pass
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    image.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
    return "/static/images/" + filename


def is_fetch():
    return request.headers.get("X-Requested-With") == "XMLHttpRequest" or "application/json" in (request.headers.get("Accept") or "")

def parse_shipping_days(text):
    import re as _re2
    if not text:
        return 0
    nums = _re2.findall(r"\d+", str(text))
    if not nums:
        return 0
    try:
        return int(max(nums, key=lambda x: int(x)))
    except:
        return 0

def get_cart_products():
    _variants = (session.get("cart_address", {}) or {}).get("_variants") or []
    if _variants:
        products = []; total = 0; groups = {}
        for _v in _variants:
            try:
                _p = db.session.get(Product, int(_v.get("id"))); _q = int(_v.get("qty", 0))
            except Exception:
                continue
            if not _p or _q < 1:
                continue
            _price = float(_p.price or 0)
            try: _fee = float(getattr(_p, "shipment_fee", 0) or 0)
            except Exception: _fee = 0
            _time = getattr(_p, "shipping_time", "") or getattr(_p, "delivery_time", "") or ""
            groups["shipment"] = max(groups.get("shipment", 0), _fee)
            products.append({"product": _p, "quantity": _q, "subtotal": _price * _q, "size": _v.get("size", ""), "color": _v.get("color", ""), "shipment_fee": _fee, "shipping_time": _time, "shipping_days": parse_shipping_days(_time), "shipment_total": _fee * _q, "delivery_addr": "pickup", "delivery_addr_label": "Pickup Station"})
            total += _price * _q
        _shipment = sum(groups.values())
        _ua = current_user(); _oa = (((getattr(_ua,"address","") or "").strip()) or " ".join([x for x in [(getattr(_ua,"state","") or ""),(getattr(_ua,"lga","") or ""),(getattr(_ua,"area","") or ""),(getattr(_ua,"google_address","") or "")] if x]).strip()) if _ua else ""
        _delivery = 0
        if _oa and "Zoo Road" not in _oa and "Amana Plaza" not in _oa:
            _low = _oa.lower().replace("nigeria", "")
            for _state, _fee2 in DELIVERY_FEES.items():
                if _state.lower() in _low or (_state == "FCT - Abuja" and "abuja" in _low):
                    _delivery = _fee2; break
        return products, total, _shipment + _delivery, total + _shipment + _delivery
    cart_items = session.get("cart", {}) or {}
    products = []
    total = 0
    shipment_total = 0
    cart_sizes = session.get("cart_sizes", {}) or {}
    cart_colors = session.get("cart_colors", {}) or {}
    cart_addr = session.get("cart_address", {}) or {}
    # Group delivery: highest fee per address group, once. Pickup = FREE
    groups = {}
    max_days = 0
    max_time_text = "â€”"
    for product_id, quantity in list(cart_items.items()):
        try:
            pid = int(product_id)
            qty = int(quantity)
        except:
            continue
        if qty < 1:
            continue
        try:
            product = db.session.get(Product, pid)
        except Exception:
            db.session.rollback()
            continue
        if not product:
            continue
        try:
            price = float(product.price or 0)
        except:
            price = 0
        try:
            ship_fee = float(getattr(product, "shipment_fee", 0) or 0)
        except:
            ship_fee = 0
        try:
            ship_time = getattr(product, "shipping_time", "") or getattr(product, "delivery_time", "") or ""
        except:
            ship_time = ""
        days = parse_shipping_days(ship_time)
        if days > max_days:
            max_days = days
            max_time_text = ship_time or "â€”"
        # Real address only - from Profile
        _ua = current_user()
        _oa = (((getattr(_ua,"address","") or "").strip()) or " ".join([x for x in [(getattr(_ua,"state","") or ""),(getattr(_ua,"lga","") or ""),(getattr(_ua,"area","") or ""),(getattr(_ua,"google_address","") or "")] if x]).strip()) if _ua else ""
        _st = session.get("delivery_addr_type")
        addr_type = _st if _st in ("pickup", "owner") and (_st == "pickup" or _oa) else ("owner" if _oa and "Zoo Road" not in _oa and "Amana Plaza" not in _oa else "pickup")
        addr_label = "Pickup Station" if addr_type == "pickup" else "My Address"
        # Group key: pickup = one group, owner = one group, custom = its full address
        group_key = "shipment"
        if group_key not in groups or ship_fee > groups[group_key]:
            groups[group_key] = ship_fee
        subtotal = price * qty
        products.append({"product": product, "quantity": qty, "subtotal": subtotal, "size": cart_sizes.get(str(pid), ""), "color": cart_colors.get(str(pid), ""), "shipment_fee": ship_fee, "shipping_time": ship_time, "shipping_days": days, "shipment_total": ship_fee * qty, "delivery_addr": addr_type if addr_type in ("pickup", "owner") else group_key, "delivery_addr_label": addr_label})
        total += subtotal
    for k, v in groups.items():
        shipment_total += v
    _ua = current_user()
    _oa = (((getattr(_ua,"address","") or "").strip()) or " ".join([x for x in [(getattr(_ua,"state","") or ""),(getattr(_ua,"lga","") or ""),(getattr(_ua,"area","") or ""),(getattr(_ua,"google_address","") or "")] if x]).strip()) if _ua else ""
    delivery_fee = 0
    if session.get("delivery_addr_type") != "pickup" and _oa and "Zoo Road" not in _oa and "Amana Plaza" not in _oa:
        _addr_low = _oa.lower().replace("nigeria", "")
        for _state, _fee in DELIVERY_FEES.items():
            if _state.lower() in _addr_low or (_state == "FCT - Abuja" and "abuja" in _addr_low):
                delivery_fee = _fee
                break
    return products, total, shipment_total + delivery_fee, total + shipment_total + delivery_fee

@app.route("/wishlist")
def wishlist_page():
    user = current_user()
    if not user:
        flash("Please log in to view your wishlist.")
        return redirect(url_for("login"))
    items = Wishlist.query.filter_by(user_id=user.id).order_by(Wishlist.id.desc()).all()
    ratings = {}
    for it in items:
        rs = Review.query.filter_by(product_id=it.product.id).all()
        ratings[it.product.id] = round(sum(r.rating for r in rs) / len(rs), 1) if rs else 0
    return render_template("wishlist.html", items=items, ratings=ratings)

@app.route("/api/wishlist-check/<int:product_id>")
def wishlist_check(product_id):
    u=current_user()
    if not u: return {"in_wishlist":False}
    return {"in_wishlist": Wishlist.query.filter_by(user_id=u.id,product_id=product_id).first() is not None}

@app.route("/add-to-wishlist/<int:product_id>", methods=["POST"])
def add_to_wishlist(product_id):
    user = current_user()
    if not user:
        if is_fetch():
            return jsonify({"success": False, "login": True}), 401
        flash("Please log in to save items.")
        return redirect(url_for("login"))
    product = db.session.get(Product, product_id)
    if not product:
        flash("Product not found.")
        return redirect(url_for("shop"))
    exists = Wishlist.query.filter_by(user_id=user.id, product_id=product_id).first()
    if not exists:
        db.session.add(Wishlist(user_id=user.id, product_id=product_id, saved_price=product.price))
        db.session.commit()
        added = True
    else:
        db.session.delete(exists)
        db.session.commit()
        added = False
    if is_fetch():
        return jsonify({"success": True, "added": added})
    flash(f"{product.name} added to wishlist!" if added else "Removed from wishlist.")
    return redirect(request.referrer or url_for("shop"))

@app.route("/remove-from-wishlist/<int:product_id>", methods=["POST"])
def remove_from_wishlist(product_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    item = Wishlist.query.filter_by(user_id=user.id, product_id=product_id).first()
    if item:
        db.session.delete(item)
        db.session.commit()
    if is_fetch():
        return jsonify({"success": True})
    flash("Removed from wishlist.")
    return redirect(url_for("wishlist_page"))

@app.route("/")
def home():
    products = Product.query.order_by(db.func.random()).all()
    wishlist_ids = set()
    if session.get("user_id"):
        wishlist_ids = {w.product_id for w in Wishlist.query.filter_by(user_id=session["user_id"]).all()}
    return render_template("index.html", products=products, wishlist_ids=wishlist_ids, banners=Banner.query.order_by(Banner.id.desc()).all())



@app.route('/search')
def search_page():
    return render_template('search.html')

@app.route("/api/search-suggest")
def search_suggest():
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify([])
    like = "%" + q + "%"
    items = Product.query.filter(
        db.or_(Product.name.ilike(like), Product.brand.ilike(like),
               Product.category.ilike(like), Product.subcategory.ilike(like))
    ).order_by(Product.id.desc()).limit(8).all()
    return jsonify([{"id": p.id, "name": p.name, "price": p.price, "image": p.image or ""} for p in items])

@app.route("/shop")
def shop():
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    subcategory = request.args.get("subcategory", "").strip()
    price_filter = request.args.get("price", "").strip()
    size_filter = request.args.get("size", "").strip()
    brand_filter = request.args.get("brand", "").strip()
    sort = request.args.get("sort", "low").strip()
    query = Product.query

    if search:
        for _w in search.split():
            _like = f"%{_w}%"
            query = query.filter(db.or_(Product.name.ilike(_like), Product.description.ilike(_like), Product.brand.ilike(_like), Product.category.ilike(_like), Product.subcategory.ilike(_like)))

    if category:
        cat = category.strip()
        # Categories links use fake codes like Electronics-smarttv-1
        # Map them to the real codes saved by Add Product
        import re as _re
        # DO NOT strip -\d+ - it kills real codes like PowerBank-10000, Xbox-360, TV-32
        # Old categories.html -1, -2, -3 links are handled by the alias table below
        _alias = {
            "Electronics-smarttv": "Electronics-TV", "Electronics-ledtv": "Electronics-TV-LED",
            "Electronics-tvmount": "Electronics-TV-Mount", "Electronics-remote": "Electronics-TV",
            "Electronics-antenna": "Electronics-TV-Antenna", "Electronics-cables": "Electronics-Cables",
            "Electronics-sockets": "Electronics-Sockets", "Electronics-bulbs": "Electronics-Bulbs",
            "Electronics-switches": "Electronics-Switches", "Electronics-fans": "Electronics-Fans",
            "Electronics-solar": "Electronics-Solar", "Electronics-refrigerator": "Electronics-Refrigerator",
            "Electronics-aircon": "Electronics-Aircon", "Electronics-inverter": "Electronics-Inverter",
            "Electronics-battery": "Electronics-Battery", "Electronics-blender": "Electronics-Blender",
            "Electronics-microwave": "Electronics-Microwave", "Electronics-kettle": "Electronics-Kettle",
            "Electronics-ricecooker": "Electronics-RiceCooker", "Electronics-gascooker": "Electronics-GasCooker",
            "Electronics-toaster": "Electronics-Kitchen",
            "Gaming-playstation": "Gaming-Consoles-PlayStation", "Gaming-xbox": "Gaming-Consoles-Xbox",
            "Gaming-nintendo": "Gaming-Consoles-Nintendo", "Gaming-football": "Gaming-Games",
            "Gaming-basketball": "Gaming-Games", "Gaming-otherteam": "Gaming-Games",
            "Gaming-controller": "Gaming-Controllers", "Gaming-games": "Gaming-Games",
            "Gaming-audiogaming": "Gaming-Audio", "Gaming-weights": "Gaming-Accessories",
            "Gaming-cardio": "Gaming-Accessories", "Gaming-yoga": "Gaming-Accessories",
            "Auto-carparts": "Auto-CarParts", "Auto-carcare": "Auto-CarCare",
            "Auto-caraccessories": "Auto-CarAccessories", "Auto-motoparts": "Auto-MotoParts",
            "Auto-motogear": "Auto-MotoGear", "Auto-motoaccessories": "Auto-MotoAccessories",
            "Auto-bikeparts": "Auto-BikeParts", "Auto-bikegear": "Auto-BikeGear",
            "Auto-bikeaccessories": "Auto-BikeAccessories", "Auto-vehiclecars": "Auto-Car",
            "Auto-vehiclemotorcycles": "Auto-Moto", "Auto-vehiclebicycles": "Auto-Bike",
            "Machines-machinesmechanics": "Machines-Mechanics", "Machines-machineselectrics": "Machines-Electrics",
            "Machines-machinesaccessories": "Machines-Accessories",
            "Mobiles-android": "Mobiles-Phones", "Mobiles-iphone": "Mobiles-Phones",
            "Mobiles-cellphones": "Mobiles-Phones", "Mobiles-androidtablet": "Mobiles-Tablets",
            "Mobiles-ipad": "Mobiles-Tablets", "Mobiles-kidstablet": "Mobiles-Tablets",
            "Mobiles-charger": "Mobiles-Accessories", "Mobiles-earphone": "Mobiles-Accessories",
            "Mobiles-coverglass": "Mobiles-Accessories", "Mobiles-powerbank": "Mobiles-Accessories",
            "Mobiles-computers": "Mobiles-Computers", "Mobiles-parts": "Mobiles-Computers",
            "Mobiles-printers": "Mobiles-Computers",
            "Health-pain": "Health-Medicine", "Health-vitamins": "Health-Medicine",
            "Health-cold": "Health-Medicine", "Health-firstaid": "Health-Medicine",
            "Health-herbaldrinks": "Health-Herbal", "Health-herbaloils": "Health-Herbal",
            "Health-traditional": "Health-Herbal", "Health-supplements": "Health-Supplements",
            "Health-faceskin": "Health-Skin", "Health-bodyskin": "Health-Skin",
            "Health-treatment": "Health-Skin", "Health-facemakeup": "Health-Makeup",
            "Health-eyes": "Health-Makeup", "Health-lips": "Health-Makeup",
            "Health-toolsmakeup": "Health-Makeup", "Health-hair": "Health-Hair",
            "Health-oral": "Health-Personal", "Health-beard": "Health-Personal",
            "Health-bathpersonal": "Health-Personal", "Health-deodorant": "Health-Personal",
            "Health-babycare": "Health-BabyCare", "Health-devices": "Health-Devices",
            "Health-support": "Health-Support", "Health-fitness": "Health-Fitness",
            "Home-bed": "Home-Bedroom", "Home-wardrobe": "Home-Bedroom",
            "Home-bedside": "Home-Bedroom", "Home-curtains": "Home-Bedroom",
            "Home-storagebedroom": "Home-Bedroom", "Home-cookware": "Home-Kitchen",
            "Home-utensils": "Home-Kitchen", "Home-kitchenappliances": "Home-Kitchen",
            "Home-storagekitchen": "Home-Kitchen", "Home-sofa": "Home-Living",
            "Home-tablesliving": "Home-Living", "Home-decor": "Home-Living",
            "Home-lighting": "Home-Living", "Home-bath": "Home-Bathroom",
            "Home-toilet": "Home-Bathroom", "Home-carebathroom": "Home-Bathroom",
            "Home-garden": "Home-Backyards", "Home-outdoor": "Home-Backyards",
            "Home-toolsgarden": "Home-Backyards", "Home-roof": "Home-Roof",
            "Home-floor": "Home-Roof", "Home-repair": "Home-Roof",
            "Home-cleaning": "Home-Cleaning", "Home-detergents": "Home-Cleaning",
            "Home-pest": "Home-Cleaning", "Home-laundry": "Home-Cleaning",
            "Office-writing": "Office-Writing", "Office-paper": "Office-Paper",
            "Office-files": "Office-Files", "Office-toolsoffice": "Office-Tools",
            "Office-computersoffice": "Office-Computers", "Office-power": "Office-Power",
            "Office-audio": "Office-Audio", "Office-officemachines": "Office-Machines",
            "Office-tablesoffice": "Office-Tables", "Office-chairsoffice": "Office-Chairs",
            "Office-storageoffice": "Office-Storage", "Office-textbooks": "Office-Paper",
            "Office-storybooks": "Office-Paper", "Office-learning": "Office-Paper",
            "Office-backpacksschool": "Office-Storage", "Office-lunch": "Office-Storage",
        }
        _lower_alias = {k.lower(): v for k, v in _alias.items()}
        if cat in _alias:
            cat = _alias[cat]
        elif cat.lower() in _lower_alias:
            cat = _lower_alias[cat.lower()]
        elif _re.search(r"-\d+$", cat):
            # Old categories.html fake index link, e.g. Auto-bikeaccessories-1
            _base = _re.sub(r"-\d+$", "", cat)
            if _base in _alias:
                cat = _alias[_base]
            elif _base.lower() in _lower_alias:
                cat = _lower_alias[_base.lower()]
        # DO NOT strip -12, -32, -10000 etc. They are real sub-types.

        # Groups whose children do NOT share one prefix
        if cat in ("Fashion-Babys-Kids", "Babys-Kids"):
            prefixes = ["Babys", "Kids", "Fashion-Babys", "Fashion-Kids"]
        elif cat == "Fashion-Other":
            prefixes = ["Perfumes", "Men-Watches", "Women-Watches", "Sunglasses", "Fashion-Other"]
        elif cat == "Fashion":
            prefixes = ["Men-", "Women-", "Babys", "Kids", "Perfumes", "Men-Watches", "Women-Watches", "Sunglasses", "Fashion"]
        elif cat == "Watches":
            prefixes = ["Men-Watches", "Women-Watches"]
        elif cat == "Flash":
            prefixes = ["Flash"]
        elif cat in ("Flash-Auto", "Flash-Auto-Cars-Motor-Bicycle", "Flash-Auto-Vehicles", "Flash-Auto-Cars", "Flash-Auto-Motor", "Flash-Auto-Bicycle"):
            prefixes = ["Flash-Auto"]
        elif cat in ("Men", "Men-"):
            prefixes = ["Men-"]
        elif cat in ("Women", "Women-"):
            prefixes = ["Women-"]
        elif cat in ("Auto",):
            prefixes = ["Auto"]
        elif cat == "Machines":
            prefixes = ["Machines"]
        elif cat.startswith("Fashion-Mens-"):
            prefixes = [cat.replace("Fashion-Mens-", "Men-", 1)]
        elif cat.startswith("Fashion-Womens-"):
            prefixes = [cat.replace("Fashion-Womens-", "Women-", 1)]
        elif cat.startswith("Fashion-Other-Perfumes-"):
            prefixes = [cat.replace("Fashion-Other-", "", 1)]
        elif cat.startswith("Fashion-Babys-"):
            prefixes = [cat.replace("Fashion-", "", 1)]
        elif cat.startswith("Fashion-Kids-"):
            prefixes = [cat.replace("Fashion-", "", 1)]
        elif cat == "Kids":
            prefixes = ["Kids", "Fashion-Kids", "Babys-Kids"]
        elif cat in ("Men-Fashion", "Men"):
            prefixes = ["Men-"]
        elif cat in ("Women-Fashion", "Women"):
            prefixes = ["Women-"]
        elif cat == "Women-Jewelry":
            prefixes = ["Women-Jewelry", "Women-Accessories", "Women-Jewellery"]
        elif cat == "Health-Care":
            prefixes = ["Health-Care", "Health-Devices", "Health-Support", "Health-Fitness", "Health-BabyCare"]
        elif cat == "Health-Makeups":
            prefixes = ["Health-Makeup"]
        elif cat == "Health-Medicines":
            prefixes = ["Health-Medicine"]
        elif cat == "Office-Supplies":
            prefixes = ["Office-"]
        elif cat == "Office-Electronics":
            prefixes = ["Office-Computers", "Office-Audio", "Office-Machines", "Office-Power"]
        elif cat == "Office-Books":
            prefixes = ["Office-Paper"]
        elif cat == "Office-Bags":
            prefixes = ["Office-Storage"]
        elif cat == "Gaming-Team":
            prefixes = ["Gaming-Games"]
        elif cat == "Gaming-Training":
            prefixes = ["Gaming-Accessories"]
        elif cat == "Electronics-Accessories":
            prefixes = ["Electronics-Electrical", "Electronics-Cables"]
        elif cat == "Men-Shorts-Jeans":
            prefixes = ["Men-Shorts"]
        else:
            # Normal: Mobiles-Phones-iPhone, Men-Shoes, Home-Bedroom,
            # Flash-Fashion-Mens, Electronics-TV-Smart-32, etc.
            prefixes = [cat]

        conds = []
        for p in prefixes:
            conds.append(Product.category.ilike(f"{p}%"))
            conds.append(Product.subcategory.ilike(f"{p}%"))
            conds.append(Product.category == p.rstrip("-"))
            conds.append(Product.subcategory == p.rstrip("-"))
        query = query.filter(db.or_(*conds))

        # Flash must never show in normal, normal never in Flash
        if cat.startswith("Flash"):
            query = query.filter(db.or_(Product.category.ilike("Flash%"), Product.subcategory.ilike("Flash%")))
        else:
            query = query.filter(~Product.category.ilike("Flash%"), ~Product.subcategory.ilike("Flash%"))

    if subcategory:
        query = query.filter(db.or_(Product.subcategory == subcategory, Product.subcategory.ilike(f"{subcategory}-%"), Product.category == subcategory, Product.category.ilike(f"{subcategory}-%")))
    if size_filter:
        query = query.filter(Product.size.ilike(f"%{size_filter}%"))
    if brand_filter:
        query = query.filter(Product.brand.ilike(f"%{brand_filter}%"))
    if price_filter and "-" in price_filter:
        try:
            low, high = price_filter.split("-")
            query = query.filter(Product.price >= float(low), Product.price <= float(high))
        except:
            pass

    if not category and not subcategory and not search and 'sort' not in request.args:
        query = query.order_by(db.func.random())
    elif sort == "high":
        query = query.order_by(Product.price.desc())
    elif sort == "new":
        query = query.order_by(Product.id.desc())
    else:
        query = query.order_by(Product.price.asc())

    products = query.all()
    wishlist_ids = set()
    if session.get("user_id"):
        wishlist_ids = {w.product_id for w in Wishlist.query.filter_by(user_id=session["user_id"]).all()}
    return render_template("shop.html", products=products, search=search, wishlist_ids=wishlist_ids, category=category, subcategory=subcategory)

@app.route("/categories")
def categories():
    products = Product.query.order_by(Product.id.desc()).all()
    return render_template("categories.html", products=products)

@app.route("/cart")
def cart():
    try:
        products, total, shipment_total, grand_total = get_cart_products()
    except Exception as e:
        print("CART ERROR:", e)
        db.session.rollback()
        products, total, shipment_total, grand_total = [], 0, 0, 0
    # Wishlist row
    _cart_ids_set = {it["product"].id for it in products}
    wishlist_items = []
    try:
        _u = current_user()
        if _u:
            _w = Wishlist.query.filter_by(user_id=_u.id).order_by(Wishlist.id.desc()).limit(10).all()
            wishlist_items = [db.session.get(Product, w.product_id) for w in _w]
            wishlist_items = [p for p in wishlist_items if p and p.id not in _cart_ids_set]
    except Exception:
        wishlist_items = []
    # Recently Viewed - saved in product_detail
    recent_items = []
    try:
        _ids = session.get("recently_viewed", []) or []
        for _pid in _ids:
            _p = db.session.get(Product, int(_pid))
            if _p and _p.id not in _cart_ids_set: recent_items.append(_p)
    except Exception:
        recent_items = []
    # Matched - random, not in cart
    matched_items = []
    try:
        _cart_ids = [it["product"].id for it in products]
        matched_items = Product.query.filter(~Product.id.in_(_cart_ids)).order_by(db.func.random()).limit(8).all() if _cart_ids else Product.query.order_by(db.func.random()).limit(8).all()
    except Exception:
        matched_items = []
    _u2 = current_user()
    _owner_addr2 = (((getattr(_u2,"address","") or "").strip()) or " ".join([x for x in [(getattr(_u2,"state","") or ""),(getattr(_u2,"lga","") or ""),(getattr(_u2,"area","") or ""),(getattr(_u2,"google_address","") or "")] if x]).strip()) if _u2 else ""
    _st = session.get("delivery_addr_type")
    session["delivery_addr_type"] = _st if _st in ("pickup", "owner") and (_st == "pickup" or _owner_addr2) else ("owner" if _owner_addr2 and "Zoo Road" not in _owner_addr2 and "Amana Plaza" not in _owner_addr2 else "pickup")
    if session["delivery_addr_type"] == "owner":
        session["delivery_address_choice"] = _owner_addr2
    return render_template("cart.html", products=products, total=total, shipment_total=shipment_total, grand_total=grand_total, delivery_addr_type=session["delivery_addr_type"], delivery_address_choice=session.get("delivery_address_choice", ""), wishlist_items=wishlist_items, recent_items=recent_items, matched_items=matched_items, owner_address=_owner_addr2, user=_u2)

@app.route("/add-to-cart/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):
    product = db.session.get(Product, product_id)
    # Shop Now - buy only this product
    _buy_now = request.form.get("buy_now", "") == "1"
    try:
        _qty = int(request.form.get("quantity", "1") or 1)
    except Exception:
        _qty = 1
    if _qty < 1:
        _qty = 1
    if _buy_now:
        session["cart"] = {}
        session["cart_sizes"] = {}
        session["cart_colors"] = {}
        session["cart_shipment"] = {}
        session["cart_address"] = {}
    is_ajax = is_fetch()
    if not product:
        if is_ajax:
            return jsonify({"success": False, "message": "Product not found."}), 404
        flash("Product not found.")
        return redirect(url_for("shop"))
    # --- STOCK CHECK - BLOCK OUT OF STOCK + OVER-STOCK ---
    try:
        _stock = product.stock
    except Exception:
        _stock = None
    if _stock is not None and str(_stock) != '' and int(_stock) <= 0:
        if is_ajax:
            return jsonify({"success": False, "sold_out": True, "message": "This product is out of stock."}), 400
        flash("This product is out of stock.")
        return redirect(url_for("product_detail", product_id=product_id))
    try:
        _in_cart = int((session.get("cart", {}) or {}).get(str(product_id), 0))
    except Exception:
        _in_cart = 0
    if _stock is not None and str(_stock) != '' and (_in_cart + _qty) > int(_stock):
        if is_ajax:
            return jsonify({"success": False, "message": f"Only {int(_stock)} left in stock."}), 400
        flash(f"Only {int(_stock)} left in stock.")
        return redirect(url_for("product_detail", product_id=product_id))
    # --- SIZE CHECK ---
    chosen_size = request.form.get("size", "").strip()
    _already_in_cart = str(product_id) in (session.get("cart", {}) or {})
    _has_size = bool((product.size or "").strip())
    if _has_size and not chosen_size and not _already_in_cart:
        if is_fetch():
            return jsonify({"success": False, "need_size": True, "message": "Please select a size first!"}), 400
        flash("Please select a size first!")
        return redirect(url_for("product_detail", product_id=product_id))
    if chosen_size:
        sizes = session.get("cart_sizes", {})
        sizes[str(product_id)] = chosen_size
        session["cart_sizes"] = sizes
        session.modified = True
    # --- END SIZE ---
    # --- COLOUR CHECK - same as size ---
    chosen_color = (request.form.get("color", "") or "").strip()
    _has_color = bool((product.color or "").strip())
    if _has_color and not chosen_color and not _already_in_cart:
        if is_fetch():
            return jsonify({"success": False, "need_color": True, "message": "Please select a color first!"}), 400
        flash("Please select a color first!")
        return redirect(url_for("product_detail", product_id=product_id))
    # Save delivery choice from Product Details - PER PRODUCT
    _addr_type = (request.form.get("addr_type") or "").strip()
    if _addr_type not in ("pickup", "owner"):
        _addr_type = session.get("delivery_addr_type") if session.get("delivery_addr_type") in ("pickup", "owner") else "pickup"
    _addr_text = (request.form.get("delivery_address") or "").strip()
    if _addr_type:
        session["delivery_addr_type"] = _addr_type
        if _addr_text:
            session["delivery_address_choice"] = _addr_text
        _ca = session.get("cart_address", {}) or {}
        _label = "Pickup Station" if _addr_type == "pickup" else "My Address"
        _ca[str(product_id)] = {"type": _addr_type, "label": _label, "address": _addr_text}
        session["cart_address"] = _ca
        session.modified = True
    elif _addr_text:
        session["delivery_address_choice"] = _addr_text
    if request.form.get("color"):
        _cc = session.get("cart_colors", {})
        _cc[str(product_id)] = request.form.get("color")
        session["cart_colors"] = _cc
        session.modified = True
    # Save shipment fee + time from Product Details / Admin
    try:
        _sf = float(request.form.get("shipment_fee", "") or getattr(product, "shipment_fee", 0) or 0)
    except:
        _sf = 0
    _st = request.form.get("shipping_time", "") or getattr(product, "shipping_time", "") or getattr(product, "delivery_time", "") or ""
    _cs = session.get("cart_shipment", {})
    _cs[str(product_id)] = {"fee": _sf, "time": _st}
    session["cart_shipment"] = _cs
    session.modified = True
    cart_items = session.get("cart", {})
    key = str(product_id)
    try:
        quantity = int(cart_items.get(key, 0))
    except:
        quantity = 0
    cart_items[key] = max(0, quantity) + _qty
    session["cart"] = cart_items
    _ca2 = session.get("cart_address", {}) or {}
    _vs = _ca2.get("_variants") or []
    if not _vs:
        for _old_id, _old_qty in list((session.get("cart", {}) or {}).items()):
            if str(_old_id) == str(product_id):
                continue
            try:
                _old_qty = int(_old_qty)
            except Exception:
                continue
            if _old_qty > 0:
                _vs.append({"id": int(_old_id), "color": (session.get("cart_colors", {}) or {}).get(str(_old_id), ""), "size": (session.get("cart_sizes", {}) or {}).get(str(_old_id), ""), "qty": _old_qty})
        _old_self_qty = max(0, quantity)
        if _old_self_qty > 0:
            _vs.append({"id": product_id, "color": "", "size": "", "qty": _old_self_qty})
    _sizes_in = [s.strip() for s in chosen_size.split(",") if s.strip()]
    _colors_in = [c.strip() for c in chosen_color.split(",") if c.strip()]
    if len(_sizes_in) > 1 or len(_colors_in) > 1:
        _pairs = [( _colors_in[i] if i < len(_colors_in) else (_colors_in[0] if _colors_in else ""), _sizes_in[i] if i < len(_sizes_in) else (_sizes_in[0] if _sizes_in else ""), 1) for i in range(max(len(_sizes_in), len(_colors_in)))]
    else:
        _pairs = [(chosen_color, chosen_size, _qty)]
    for _c, _s, _n in _pairs:
        _found = None
        for _v in _vs:
            if int(_v.get("id", 0)) == product_id and (_v.get("color", "") or "").lower() == (_c or "").lower() and str(_v.get("size", "")) == str(_s or ""):
                _found = _v; break
        if _found:
            _found["qty"] = int(_found.get("qty", 0)) + _n
        else:
            _vs.append({"id": product_id, "color": _c or "", "size": _s or "", "qty": _n})
    _ca2["_variants"] = _vs
    session["cart_address"] = _ca2
    session.modified = True
    if _buy_now:
        session["cart"] = cart_items
        session.modified = True
        return redirect(url_for("checkout"))
    if is_ajax or is_fetch():
        return jsonify({"success": True, "message": f"{product.name} added to your cart."})
    flash(f"{product.name} added to your cart.")
    return redirect(request.referrer or url_for("shop"))

@app.route("/decrease-cart/<int:product_id>", methods=["POST"])
def decrease_cart(product_id):
    cart_items = session.get("cart", {}); key = str(product_id); qty = int(cart_items.get(key, 0))
    _size = request.form.get("size", ""); _color = request.form.get("color", "")
    _ca = session.get("cart_address", {}) or {}; _vs = _ca.get("_variants") or []
    for _v in list(_vs):
        if int(_v.get("id", 0)) == product_id and str(_v.get("size", "")) == str(_size) and (_v.get("color", "") or "").lower() == (_color or "").lower():
            _v["qty"] = int(_v.get("qty", 0)) - 1
            if _v["qty"] < 1: _vs.remove(_v)
            break
    _ca["_variants"] = _vs; session["cart_address"] = _ca
    if qty <= 1:
        cart_items.pop(key, None)
        session.get("cart_sizes", {}).pop(key, None); session.get("cart_colors", {}).pop(key, None); session.get("cart_shipment", {}).pop(key, None)
    else:
        cart_items[key] = qty - 1
    session["cart"] = cart_items; session.modified = True
    if is_fetch(): return jsonify({"success": True})
    return redirect(url_for("cart"))

@app.route("/remove-from-cart/<int:product_id>", methods=["POST"])
def remove_from_cart(product_id):
    cart_items = session.get("cart", {}); key = str(product_id)
    _size = request.form.get("size", ""); _color = request.form.get("color", "")
    _ca = session.get("cart_address", {}) or {}; _vs = _ca.get("_variants") or []; _removed = 0
    for _v in list(_vs):
        if int(_v.get("id", 0)) == product_id and str(_v.get("size", "")) == str(_size) and (_v.get("color", "") or "").lower() == (_color or "").lower():
            _removed = int(_v.get("qty", 0)); _vs.remove(_v); break
    _ca["_variants"] = _vs; session["cart_address"] = _ca
    if _removed:
        _left = int(cart_items.get(key, 0)) - _removed
        if _left > 0: cart_items[key] = _left
        else: cart_items.pop(key, None)
    elif not _vs:
        cart_items.pop(key, None)
    if key not in cart_items:
        session.get("cart_sizes", {}).pop(key, None); session.get("cart_colors", {}).pop(key, None); session.get("cart_shipment", {}).pop(key, None)
    session["cart"] = cart_items; session.modified = True
    if is_fetch(): return jsonify({"success": True})
    flash("Item removed from cart.")
    return redirect(url_for("cart"))

@app.route("/save-delivery", methods=["POST"])
def save_delivery():
    j = request.get_json() or {}
    _t = j.get("addr_type", "") or ""
    if _t not in ("pickup", "owner"):
        _t = session.get("delivery_addr_type") if session.get("delivery_addr_type") in ("pickup", "owner") else "pickup"
    _addr = j.get("delivery_address", "") or ""
    session["delivery_addr_type"] = _t
    if _addr:
        session["delivery_address_choice"] = _addr
    session.modified = True
    # Top 3 boxes in Cart: apply this address to ALL products in cart
    if j.get("apply_to_all"):
        _ca = {"_variants": (session.get("cart_address", {}) or {}).get("_variants") or []}
        if _t not in ("pickup", "owner"):
            _t = "pickup"
        _label = "Pickup Station" if _t == "pickup" else "My Address"
        for _pid in list((session.get("cart", {}) or {}).keys()):
            _ca[str(_pid)] = {"type": _t, "label": _label, "address": _addr}
        session["cart_address"] = _ca
        session.modified = True
    return jsonify({"success": True})

def get_buy_now_products():
    _old = session.get("cart_address", {})
    session["cart_address"] = {"_variants": session.get("buy_now_variants", []) or []}
    try:
        return get_cart_products()
    finally:
        session["cart_address"] = _old

@app.route("/buy-now/<int:product_id>", methods=["POST"])
def buy_now(product_id):
    if not current_user():
        return jsonify({"success": False, "login": True}), 401
    product = db.session.get(Product, product_id)
    if not product:
        return jsonify({"success": False}), 404
    try:
        _vars = json.loads(request.form.get("variants", "[]"))
    except Exception:
        _vars = []
    _clean = []; _total_qty = 0
    for _v in _vars:
        try: _q = int(_v.get("qty", 0))
        except Exception: _q = 0
        if _q > 0:
            _clean.append({"id": product_id, "qty": _q, "size": str(_v.get("size", "") or ""), "color": str(_v.get("color", "") or "")})
            _total_qty += _q
    if not _clean:
        return jsonify({"success": False, "message": "Select first"}), 400
    _s = getattr(product, "stock", None)
    if _s is not None and str(_s) != '' and _total_qty > int(_s):
        return jsonify({"success": False, "message": f"Only {int(_s)} left"}), 400
    session["buy_now_variants"] = _clean
    session["checkout_mode"] = "buy_now"
    session.modified = True
    return jsonify({"success": True, "redirect": "/checkout?buy=1"})

@app.route("/checkout", methods=["GET", "POST"])
def checkout():
    if request.method == "GET" and request.args.get("buy") != "1":
        session.pop("checkout_mode", None)
    _buy = session.get("checkout_mode") == "buy_now" and bool(session.get("buy_now_variants"))
    products, total, shipment_total, grand_total = get_buy_now_products() if _buy else get_cart_products()
    if not products:
        flash("Your cart is empty.")
        return redirect(url_for("shop"))
    _u = current_user()
    _owner_addr = (((getattr(_u,"address","") or "").strip()) or " ".join([x for x in [(getattr(_u,"state","") or ""),(getattr(_u,"lga","") or ""),(getattr(_u,"area","") or ""),(getattr(_u,"google_address","") or "")] if x]).strip()) if _u else ""
    _st = session.get("delivery_addr_type")
    delivery_type = _st if _st in ("pickup", "owner") and (_st == "pickup" or _owner_addr) else ("owner" if _owner_addr and "Zoo Road" not in _owner_addr and "Amana Plaza" not in _owner_addr else "pickup")
    session["delivery_addr_type"] = delivery_type
    if delivery_type == "owner":
        session["delivery_address_choice"] = _owner_addr
    if request.method == "POST":
        # NO FILL-IN - name/phone/email come from account, address comes from Cart
        name = (_u.name if _u and _u.name else "").strip()
        phone = (getattr(_u, "phone", "") or "").strip() if _u else ""
        email = (_u.email if _u and _u.email else "").strip()
        payment_method = "paystack"
        # delivery_type already real from Profile above, do not take from form
        if delivery_type == "owner":
            if not _owner_addr:
                flash("Please add your address in Account first.")
                return redirect(url_for("profile"))
            address = _owner_addr
        else:
            address = "Dan Kabo Mart, Pickup Station, Shop 19, Zoo Road, Amana Plaza, Opp Sufi Mart, Kano / Kano Municipal, 0907 248 8838, 0803 446 6999"
            delivery_type = "pickup"
        if not email:
            flash("Please log in with an email to pay with Paystack.")
            return redirect(url_for("login"))
        if not name or not phone:
            flash("Please add your name and phone number in Account first.")
            return redirect(url_for("profile"))
        # Block checkout if any product is now Out of Stock / over stock
        _qty_by_product = {}
        for _it in products:
            _qty_by_product[_it["product"].id] = _qty_by_product.get(_it["product"].id, 0) + int(_it["quantity"])
        for _it in products:
            _p = _it["product"]; _q = _qty_by_product.get(_p.id, 0)
            _s = getattr(_p, "stock", None)
            if _s is not None and str(_s) != '' and int(_s) <= 0:
                flash(f"{_p.name} is now out of stock. Remove it to checkout.")
                return redirect(url_for("cart"))
            if _s is not None and str(_s) != '' and _q > int(_s):
                flash(f"Only {int(_s)} left of {_p.name}. Reduce qty to checkout.")
                return redirect(url_for("cart"))
        session['delivery_name'] = name
        session['delivery_phone'] = phone
        session['delivery_email'] = email
        session['delivery_address'] = address
        session['delivery_type'] = delivery_type
        session['delivery_addr_type'] = delivery_type
        session['delivery_address_choice'] = address
        session['payment_method'] = "paystack"
        _ship_only = max([float(_x.get("shipment_fee", 0) or 0) for _x in products] or [0])
        _del_fee = 0
        if delivery_type == "owner":
            _low = _owner_addr.lower().replace("nigeria", "")
            for _state, _fee in DELIVERY_FEES.items():
                if _state.lower() in _low or (_state == "FCT - Abuja" and "abuja" in _low):
                    _del_fee = _fee
                    break
        grand_total = total + _ship_only + _del_fee
        _coupon = (request.form.get('coupon_code') or '').strip().upper()
        _discount = int(round(total * 0.03)) if _coupon == 'DKM3' else 0
        grand_total = max(0, grand_total - _discount)
        session['coupon_code'] = _coupon if _discount else ''
        session['coupon_discount'] = _discount
        session['cart_total'] = grand_total
        session['shipment_total'] = shipment_total
        # DIRECT TO PAYSTACK - NO payment.html
        try:
            _ref = "DKM-" + uuid.uuid4().hex[:12].upper()
            _headers = {"Authorization": f"Bearer {PAYSTACK_SECRET_KEY}", "Content-Type": "application/json"}
            _data = {"email": email, "amount": int(grand_total * 100), "reference": _ref, "callback_url": url_for("paystack_callback", _external=True), "metadata": {"delivery_address": address, "delivery_type": delivery_type, "customer_name": name, "customer_phone": phone, "custom_fields": [{"display_name": "Delivery Address", "variable_name": "delivery_address", "value": address}, {"display_name": "Delivery Type", "variable_name": "delivery_type", "value": "My Pickup Station" if delivery_type == "pickup" else "My Address"}, {"display_name": "Customer Name", "variable_name": "customer_name", "value": name}, {"display_name": "Customer Phone", "variable_name": "customer_phone", "value": phone}]}}
            _r = requests.post("https://api.paystack.co/transaction/initialize", json=_data, headers=_headers, timeout=15)
            _j = _r.json()
            if _j.get("status") and _j.get("data", {}).get("authorization_url"):
                session["paystack_ref"] = _ref
                session.modified = True
                return redirect(_j["data"]["authorization_url"])
            flash("Could not start Paystack. Try again.")
            return redirect(url_for("checkout"))
        except Exception as e:
            print("PAYSTACK INIT ERROR:", e)
            flash("Could not start Paystack. Try again.")
            return redirect(url_for("checkout"))
    return render_template("checkout.html", products=products, total=total, shipment_total=shipment_total, grand_total=grand_total, delivery_addr_type=delivery_type, delivery_address_choice=session.get("delivery_address_choice", ""), user=_u, owner_address=_owner_addr)

@app.route("/payment")
def payment_page():
    return redirect(url_for("checkout"))

@app.route('/paystack/callback')
def paystack_callback():
    reference = request.args.get('reference')
    if not reference:
        flash('Payment reference not found!', 'danger')
        return redirect(url_for('checkout'))
    headers = {'Authorization': f'Bearer {PAYSTACK_SECRET_KEY}'}
    try:
        r = requests.get(f'https://api.paystack.co/transaction/verify/{reference}', headers=headers, timeout=10)
        data = r.json()
        _paid = data.get('data', {}) or {}
        _expected_kobo = int(float(session.get('cart_total') or 0) * 100)
        _already = Order.query.filter(Order.payment_method.like('%' + reference + '%')).first()
        if _already:
            return redirect(url_for("orders", open=_already.id))
        if reference != session.get('paystack_ref') or _expected_kobo <= 0:
            flash('Payment session expired. Contact us with your payment reference.', 'danger')
            return redirect(url_for("checkout"))
        if data.get('status') and _paid.get('status') == 'success' and int(_paid.get('amount') or 0) >= _expected_kobo and _paid.get('currency') == 'NGN':
            name = session.get('delivery_name', 'Customer')
            phone = session.get('delivery_phone', '')
            address = session.get('delivery_address', '')
            _buy = session.get('checkout_mode') == 'buy_now' and bool(session.get('buy_now_variants'))
            products, total, shipment_total, grand_total = get_buy_now_products() if _buy else get_cart_products()
            if session.get('cart_total'):
                grand_total = float(session.get('cart_total'))
            user = current_user()
            order = Order(
                user_id=user.id if user else None,
                customer_name=name,
                phone=phone,
                address=address,
                payment_method='Paystack - Paid ' + reference,
                items=str({str(_pid): {"qty": sum(int(_x["quantity"]) for _x in products if _x["product"].id == _pid), "size": ",".join([str(_x.get("size", "")) for _x in products if _x["product"].id == _pid for _ in range(int(_x["quantity"])) if _x.get("size")]), "color": ",".join([str(_x.get("color", "")) for _x in products if _x["product"].id == _pid for _ in range(int(_x["quantity"])) if _x.get("color")]), "shipment_fee": max([float(_x.get("shipment_fee", 0) or 0) for _x in products if _x["product"].id == _pid] or [0])} for _pid in { _x["product"].id for _x in products }}),
                total=grand_total
            )
            db.session.add(order)
            db.session.commit()
            for _it in products:
                _p = _it["product"]
                try:
                    if _p.stock is not None and str(_p.stock) != '':
                        _p.stock = max(0, int(_p.stock) - int(_it["quantity"]))
                except Exception:
                    pass
            db.session.commit()
            send_admin_email(f"?? New Order #{order.id} - ?{grand_total:,.0f} - DAN KABO MART",
                f"New paid order!\n\nOrder: #{order.id}\nCustomer: {name}\nPhone: {phone}\nAddress: {address}\nTotal: ?{grand_total:,.0f}\nPayment: Paystack - Paid\n\nOpen admin: https://dankabomart420.pythonanywhere.com/admin/orders")
            if _buy:
                session.pop('buy_now_variants', None)
                session.pop('checkout_mode', None)
            else:
                session['cart'] = {}
                session.pop('cart_sizes', None)
                session.pop('cart_colors', None)
                session.pop('cart_shipment', None)
                session.pop('cart_address', None)
            session.pop('cart_total', None)
            session.pop('paystack_ref', None)
            session.modified = True
            flash(f"Payment successful! Ref: {reference}", 'success')
            return redirect(url_for("orders", open=order.id))
        else:
            flash(f"Payment verification failed! status={_paid.get('status')} paid={_paid.get('amount')} expected={_expected_kobo} currency={_paid.get('currency')}", 'danger')
            return redirect(url_for("checkout"))
    except Exception as e:
        flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for("checkout"))

@app.route('/paystack/webhook', methods=['POST'])
def paystack_webhook():
    import hashlib, hmac
    if PAYSTACK_SECRET_KEY:
        sig = request.headers.get("x-paystack-signature", "")
        calc = hmac.new(PAYSTACK_SECRET_KEY.encode(), request.get_data(), hashlib.sha512).hexdigest()
        if not hmac.compare_digest(sig, calc):
            return jsonify({'status': 'invalid signature'}), 401
    return jsonify({'status': 'success'}), 200

import random, time

@app.before_request
def _blocked_register_guard():
    if request.method != "POST" or not request.path.startswith("/register"):
        return None
    vals=[]
    for k in ("contact","email","phone"):
        v=(request.form.get(k) or "").strip().lower()
        if v: vals.append(v)
    if not vals: return None
    for u in User.query.filter_by(account_status="blocked").all():
        if u.email and u.email.lower() in vals:
            flash("This account has been blocked. Contact us on WhatsApp 0907 248 8838."); return redirect(url_for("register"))
        ud="".join(c for c in (u.phone or "") if c.isdigit())[-10:]
        if ud and any("".join(c for c in v if c.isdigit())[-10:]==ud and len("".join(c for c in v if c.isdigit()))>=10 for v in vals):
            flash("This account has been blocked. Contact us on WhatsApp 0907 248 8838."); return redirect(url_for("register"))
    return None

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        contact = request.form.get("contact", "").strip()
        if not contact:
            flash("Enter your email or phone number."); return redirect(url_for("register"))
        if "@" in contact:
            email = contact.lower()
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                flash("Enter a correct email address."); return redirect(url_for("register"))
            if User.query.filter_by(email=email).first():
                flash("This email already exists.","exists"); return redirect(url_for("register"))
            code = str(random.randint(1000, 9999))
            session["reg_email"]=email; session["reg_phone"]=""; session["reg_code"]=code
            session["reg_code_exp"]=int(time.time())+600; session["reg_code_try"]=0; session.modified=True
            if send_verify_code_email(email, code): return redirect(url_for("register_verify"))
            flash("Email failed to send. Please WhatsApp us on 0907 248 8838."); return redirect(url_for("register"))
        digits = "".join(c for c in contact if c.isdigit())
        if len(digits) < 10:
            flash("Enter a correct phone number."); return redirect(url_for("register"))
        for _u in User.query.filter(User.phone.isnot(None)).all():
            _pd = "".join(c for c in (_u.phone or "") if c.isdigit())
            if _pd and _pd[-10:] == digits[-10:]:
                flash("This phone number already exists.","exists"); return redirect(url_for("register"))
        session["reg_phone"]=digits; session["reg_email"]=""; session.modified=True
        flash("Phone SMS is not connected yet. Enter your email to verify.")
        return redirect(url_for("register_verify"))
    return redirect(url_for("account"))

@app.route("/register/verify", methods=["GET", "POST"])
def register_verify():
    email = session.get("reg_email", "")
    if request.method == "GET" and not email:
        return render_template("register_verify.html", email="", need_email=True)
    if request.method == "POST":
        if not email:
            email = request.form.get("email", "").strip().lower()
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                flash("Enter a correct email address."); return redirect(url_for("register_verify"))
            if User.query.filter_by(email=email).first():
                flash("This email already exists.","exists"); return redirect(url_for("register_verify"))
            code = str(random.randint(1000, 9999))
            session["reg_email"]=email; session["reg_code"]=code; session["reg_code_exp"]=int(time.time())+600; session["reg_code_try"]=0; session.modified=True
            if send_verify_code_email(email, code): return redirect(url_for("register_verify"))
            flash("Email failed to send."); return redirect(url_for("register_verify"))
        code = "".join(c for c in ("".join(request.form.getlist("code")) or request.form.get("code","")) if c.isdigit())
        session["reg_code_try"]=int(session.get("reg_code_try",0))+1
        if int(time.time()) > int(session.get("reg_code_exp",0)):
            flash("Code expired. Resend a new code."); return redirect(url_for("register_verify"))
        if code != str(session.get("reg_code","")):
            flash("Wrong code. Check your email + Spam and try again."); return redirect(url_for("register_verify"))
        session["reg_email_ok"]=1; session.modified=True
        flash("Email verified.", "success"); return redirect(url_for("register_password"))
    return render_template("register_verify.html", email=email, need_email=False)

@app.route("/register/resend-code", methods=["POST"])
def register_resend_code():
    email = session.get("reg_email", "")
    if not email: return redirect(url_for("register_verify"))
    code = str(random.randint(1000, 9999))
    session["reg_code"]=code; session["reg_code_exp"]=int(time.time())+600; session["reg_code_try"]=0; session.modified=True
    flash("New code sent. Check your email + Spam." if send_verify_code_email(email, code) else "Email failed to send.")
    return redirect(url_for("register_verify"))

@app.route("/register/password", methods=["GET", "POST"])
def register_password():
    if not session.get("reg_email_ok"):
        return redirect(url_for("register"))
    if request.method == "POST":
        if request.form.get("use_passkey") == "1" and session.get("reg_passkey"):
            _pw=request.form.get("password","")
            session["reg_password_hash"] = generate_password_hash(_pw) if len(_pw)>=8 and _pw==request.form.get("confirm_password","") else generate_password_hash(uuid.uuid4().hex)
            session["reg_password_set"]=1 if len(_pw)>=8 and _pw==request.form.get("confirm_password","") else 0; session["reg_password_ok"] = 1; session["reg_use_passkey"] = 1; session.modified = True
            return redirect(url_for("register_details"))
        pw = request.form.get("password", "")
        cf = request.form.get("confirm_password", "")
        if pw != cf:
            flash("Passwords do not match."); return redirect(url_for("register_password"))
        checks = [len(pw) >= 8, any(c.isupper() for c in pw), any(c.islower() for c in pw), any(c.isdigit() for c in pw), any(not c.isalnum() for c in pw)]
        if not all(checks):
            flash("Password must meet all 5 requirements below."); return redirect(url_for("register_password"))
        session["reg_password_hash"] = generate_password_hash(pw); session["reg_password_set"]=1
        session["reg_password_ok"] = 1; session.modified = True
        return redirect(url_for("register_details"))
    return render_template("register_password.html", email=session.get("reg_email", ""))

@app.route("/register/details", methods=["GET", "POST"])
def register_details():
    if not session.get("reg_password_ok"):
        return redirect(url_for("register"))
    if request.method == "POST":
        first = request.form.get("first_name", "").strip()
        last = request.form.get("last_name", "").strip()
        birth = request.form.get("birth_date", "").strip()
        phone_raw = request.form.get("phone", "").strip() or session.get("reg_phone", "")
        if not first or not last:
            flash("Enter your first name and last name."); return redirect(url_for("register_details"))
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", birth):
            flash("Enter your birth date."); return redirect(url_for("register_details"))
        try:
            from datetime import date as _date
            y,m,d = [int(x) for x in birth.split("-")]; bd = _date(y,m,d); today = _date.today()
            age = today.year - bd.year - ((today.month, today.day) < (bd.month, bd.day))
            if bd.year < 1981 or bd > today or age < 18:
                flash("You must be 18 years or above."); return redirect(url_for("register_details"))
        except Exception:
            flash("Enter a correct birth date."); return redirect(url_for("register_details"))
        digits = "".join(c for c in phone_raw if c.isdigit())
        if digits.startswith("234"): digits = digits[3:]
        if digits.startswith("0"): digits = digits[1:]
        if len(digits) < 7 or len(digits) > 15:
            flash("Enter a correct phone number."); return redirect(url_for("register_details"))
        if not request.form.get("terms"):
            flash("Tick Terms and Privacy to continue."); return redirect(url_for("register_details"))
        email = session.get("reg_email", "")
        if User.query.filter_by(email=email).first():
            flash("This email already exists.","exists"); return redirect(url_for("register_details"))
        for _u in User.query.filter(User.phone.isnot(None)).all():
            _pd = "".join(c for c in (_u.phone or "") if c.isdigit())
            if _pd and _pd[-10:] == digits:
                flash("This phone number already exists.","exists"); return redirect(url_for("register_details"))
        cc = request.form.get("country_code","+234").strip()
        if cc != "+234":
            flash("Phone SMS verification is Nigeria +234 only for now."); return redirect(url_for("register_details"))
        session["reg_pending"]={"first":first,"last":last,"birth":birth,"phone":cc+digits,"marketing":1 if request.form.get("marketing") else 0}
        session.modified=True
        return redirect(url_for("register_phone"))
    return render_template("register_details.html", phone=session.get("reg_phone", ""))



@app.route("/register/phone/send", methods=["POST"])
def register_phone_send():
    pend=session.get("reg_pending")
    if not pend: return {"ok":False,"error":"Session expired. Register again."},400
    import random, time, urllib.request, json as _json
    data_in=request.get_json(silent=True) or {}
    channel=data_in.get("channel","sms")
    code=str(random.randint(100000,999999))
    session["reg_sms_code"]=code; session["reg_sms_exp"]=time.time()+600; session["reg_sms_try"]=0; session.modified=True
    key=os.environ.get("TERMII_API_KEY","")
    if not key: return {"ok":False,"error":"SMS not set on server yet."},500
    payload={"api_key":key,"to":pend["phone"].lstrip("+"),"from":"Termii","sms":f"Your Dan Kabo Mart code is {code}. Expires in 10 minutes. Do not share it.","type":"plain","channel":"whatsapp" if channel=="whatsapp" else "generic"}
    try:
        req=urllib.request.Request("https://api.ng.termii.com/api/sms/send",data=_json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
        data=_json.loads(urllib.request.urlopen(req,timeout=20).read().decode())
        print("TERMII SEND:",data)
        if str(data.get("code")) not in ("ok","200","201") and not data.get("message_id"):
            return {"ok":False,"error":str(data.get("message") or data)[:180]},400
    except Exception as e:
        print("TERMII ERROR:",e); return {"ok":False,"error":"SMS failed. Try again."},400
    return {"ok":True}


@app.route("/register/phone/skip", methods=["POST"])
def register_phone_skip():
    pend=session.get("reg_pending")
    if not session.get("reg_password_ok") or not pend:
        return {"ok":False,"error":"Session expired. Register again."},400
    email=session.get("reg_email","")
    if User.query.filter_by(email=email).first():
        return {"ok":False,"exists":True,"error":"This email already exists."},400
    user=User(name=pend["first"]+" "+pend["last"], first_name=pend["first"], last_name=pend["last"], birth_date=pend["birth"], email=email, phone=pend["phone"], password=session.get("reg_password_hash",""), email_verified=1, phone_verified=0, marketing=pend.get("marketing",0), password_set=session.get("reg_password_set",1))
    try:
        db.session.add(user); db.session.commit()
    except Exception as e:
        db.session.rollback(); print("REGISTER SKIP CREATE ERROR:",e)
        return {"ok":False,"error":"Registration failed. Please try again."},400
    for k in ["reg_code","reg_code_exp","reg_code_try","reg_password_hash","reg_password_ok","reg_email_ok","reg_pending","reg_phone","reg_sms_code","reg_sms_exp","reg_sms_try"]:
        session.pop(k,None)
    session.permanent=True; session["user_id"]=user.id; session.modified=True
    try: load_account_cart(user)
    except Exception: pass
    _attach_pending_passkey(user)
    return {"ok":True,"next":url_for("register_done")}

@app.route("/register/phone", methods=["GET","POST"])
def register_phone():
    pend = session.get("reg_pending")
    if not session.get("reg_password_ok") or not pend:
        return redirect(url_for("register"))
    if request.method == "POST":
        import time as _time
        code=request.form.get("code","").strip()
        session["reg_sms_try"]=session.get("reg_sms_try",0)+1
        ok=bool(code and code==session.get("reg_sms_code") and _time.time()<session.get("reg_sms_exp",0) and session["reg_sms_try"]<=5)
        if not ok:
            flash("Wrong or expired code. Send code again."); return redirect(url_for("register_phone"))
        email=session.get("reg_email","")
        if User.query.filter_by(email=email).first():
            flash("This email already exists.","exists"); return redirect(url_for("register_phone"))
        user=User(name=pend["first"]+" "+pend["last"], first_name=pend["first"], last_name=pend["last"], birth_date=pend["birth"], email=email, phone=pend["phone"], password=session.get("reg_password_hash",""), email_verified=1, phone_verified=1, marketing=pend.get("marketing",0), password_set=session.get("reg_password_set",1))
        try:
            db.session.add(user); db.session.commit()
        except Exception as e:
            db.session.rollback(); print("REGISTER CREATE ERROR:", e)
            flash("Registration failed. Please try again."); return redirect(url_for("register_phone"))
        for k in ["reg_code","reg_code_exp","reg_code_try","reg_password_hash","reg_password_ok","reg_email_ok","reg_pending","reg_phone","reg_sms_code","reg_sms_exp","reg_sms_try"]:
            session.pop(k,None)
        session.permanent=True; session["user_id"]=user.id; session.modified=True
        try: load_account_cart(user)
        except Exception: pass
        _attach_pending_passkey(user)
        return redirect(url_for("register_done"))
    return render_template("register_phone.html", phone=pend["phone"])


RP_ID="dankabomart420.pythonanywhere.com"
RP_ORIGIN="https://dankabomart420.pythonanywhere.com"
def _b64u(b):
    import base64; return base64.urlsafe_b64encode(b).decode().rstrip("=")
def _b64d(s):
    import base64; return base64.urlsafe_b64decode(s+"="*(-len(s)%4))

@app.route("/passkey/register/options", methods=["POST"])
def passkey_register_options():
    user=current_user()
    if not user: return {"ok":False,"error":"Login first."},401
    from webauthn import generate_registration_options, options_to_json
    from webauthn.helpers.structs import AuthenticatorSelectionCriteria, ResidentKeyRequirement, UserVerificationRequirement, PublicKeyCredentialDescriptor
    exclude=[PublicKeyCredentialDescriptor(id=_b64d(p.credential_id)) for p in Passkey.query.filter_by(user_id=user.id).all()]
    opts=generate_registration_options(rp_id=RP_ID,rp_name="Dan Kabo Mart",user_id=str(user.id).encode(),user_name=user.email,user_display_name=user.name,exclude_credentials=exclude,authenticator_selection=AuthenticatorSelectionCriteria(resident_key=ResidentKeyRequirement.PREFERRED,user_verification=UserVerificationRequirement.PREFERRED))
    session["pk_challenge"]=_b64u(opts.challenge); session.modified=True
    return options_to_json(opts),200,{"Content-Type":"application/json"}

@app.route("/passkey/register/verify", methods=["POST"])
def passkey_register_verify():
    user=current_user()
    if not user: return {"ok":False,"error":"Login first."},401
    from webauthn import verify_registration_response
    from webauthn.helpers import parse_registration_credential_json
    try:
        cred=parse_registration_credential_json(request.get_data(as_text=True))
        v=verify_registration_response(credential=cred,expected_challenge=_b64d(session.get("pk_challenge","")),expected_rp_id=RP_ID,expected_origin=RP_ORIGIN)
    except Exception as e:
        print("PASSKEY REGISTER ERROR:",e); return {"ok":False,"error":"Passkey failed. Try again."},400
    cid=_b64u(v.credential_id)
    if not Passkey.query.filter_by(credential_id=cid).first():
        db.session.add(Passkey(user_id=user.id,credential_id=cid,public_key=_b64u(v.credential_public_key),sign_count=v.sign_count)); db.session.commit()
    session.pop("pk_challenge",None)
    return {"ok":True}

@app.route("/passkey/login/options", methods=["POST"])
def passkey_login_options():
    from webauthn import generate_authentication_options, options_to_json
    from webauthn.helpers.structs import UserVerificationRequirement
    opts=generate_authentication_options(rp_id=RP_ID,user_verification=UserVerificationRequirement.PREFERRED)
    session["pk_login_challenge"]=_b64u(opts.challenge); session.modified=True
    return options_to_json(opts),200,{"Content-Type":"application/json"}

@app.route("/passkey/login/verify", methods=["POST"])
def passkey_login_verify():
    from webauthn import verify_authentication_response
    from webauthn.helpers import parse_authentication_credential_json
    try:
        cred=parse_authentication_credential_json(request.get_data(as_text=True))
        pk=Passkey.query.filter_by(credential_id=_b64u(cred.raw_id)).first()
        if not pk: return {"ok":False,"error":"Passkey not found. Login with password, add passkey in Settings."},400
        v=verify_authentication_response(credential=cred,expected_challenge=_b64d(session.get("pk_login_challenge","")),expected_rp_id=RP_ID,expected_origin=RP_ORIGIN,credential_public_key=_b64d(pk.public_key),credential_current_sign_count=pk.sign_count or 0)
        pk.sign_count=v.new_sign_count; db.session.commit()
    except Exception as e:
        print("PASSKEY LOGIN ERROR:",e); return {"ok":False,"error":"Passkey login failed."},400
    user=User.query.get(pk.user_id)
    if not user or getattr(user,"account_status","active") in ("trash","blocked"):
        return {"ok":False,"error":"Account not available."},403
    session.pop("pk_login_challenge",None); session.permanent=True; session["user_id"]=user.id; session.modified=True
    try: load_account_cart(user)
    except Exception: pass
    return {"ok":True,"next":url_for("account")}



@app.route("/passkey/pending/options", methods=["POST"])
def passkey_pending_options():
    if not session.get("reg_email_ok"): return {"ok":False,"error":"Verify email first."},400
    from webauthn import generate_registration_options, options_to_json
    from webauthn.helpers.structs import AuthenticatorSelectionCriteria, ResidentKeyRequirement, UserVerificationRequirement
    email=session.get("reg_email","")
    opts=generate_registration_options(rp_id=RP_ID,rp_name="Dan Kabo Mart",user_id=email.encode(),user_name=email,user_display_name=email,authenticator_selection=AuthenticatorSelectionCriteria(resident_key=ResidentKeyRequirement.PREFERRED,user_verification=UserVerificationRequirement.REQUIRED))
    session["pk_pending_challenge"]=_b64u(opts.challenge); session.modified=True
    return options_to_json(opts),200,{"Content-Type":"application/json"}

@app.route("/passkey/pending/verify", methods=["POST"])
def passkey_pending_verify():
    if not session.get("reg_email_ok"): return {"ok":False,"error":"Verify email first."},400
    from webauthn import verify_registration_response
    from webauthn.helpers import parse_registration_credential_json
    try:
        cred=parse_registration_credential_json(request.get_data(as_text=True))
        v=verify_registration_response(credential=cred,expected_challenge=_b64d(session.get("pk_pending_challenge","")),expected_rp_id=RP_ID,expected_origin=RP_ORIGIN)
    except Exception as e:
        print("PASSKEY PENDING ERROR:",e); return {"ok":False,"error":"Passkey failed. Try again."},400
    session["reg_passkey"]={"credential_id":_b64u(v.credential_id),"public_key":_b64u(v.credential_public_key),"sign_count":v.sign_count}
    session.modified=True
    return {"ok":True}

def _attach_pending_passkey(user):
    pk=session.get("reg_passkey")
    if pk and not Passkey.query.filter_by(credential_id=pk["credential_id"]).first():
        db.session.add(Passkey(user_id=user.id,credential_id=pk["credential_id"],public_key=pk["public_key"],sign_count=pk.get("sign_count",0))); db.session.commit()
    session.pop("reg_passkey",None); session.pop("pk_pending_challenge",None)

@app.route("/register/done")
def register_done():
    user = current_user()
    if not user: return redirect(url_for("register"))
    return render_template("register_done.html", user=user)

@app.route("/passkey/has")
def passkey_has():
    contact=request.args.get("contact","").strip().lower()
    user=User.query.filter_by(email=contact).first()
    if not user:
        _d="".join(c for c in contact if c.isdigit())
        if len(_d)>=10:
            for _u in User.query.filter(User.phone.isnot(None)).all():
                _pd="".join(c for c in (_u.phone or "") if c.isdigit())
                if _pd and _pd[-10:]==_d[-10:]: user=_u; break
    if not user: return {"exists":False,"has":False,"password_set":1}
    return {"exists":True,"has":Passkey.query.filter_by(user_id=user.id).first() is not None,"password_set":1 if getattr(user,"password_set",1) is None else user.password_set}

@app.route("/passkey/delete", methods=["POST"])
def passkey_delete():
    user=current_user()
    if not user: return {"ok":False,"error":"Log in first."},401
    Passkey.query.filter_by(user_id=user.id).delete(); db.session.commit()
    return {"ok":True}

@app.route("/password/add", methods=["POST"])
def password_add():
    user=current_user()
    if not user: return {"ok":False,"error":"Log in with passkey first."},401
    data=request.get_json(silent=True) or {}
    pw=data.get("password",""); cf=data.get("confirm_password","")
    if pw!=cf: return {"ok":False,"error":"Passwords do not match."},400
    checks=[len(pw)>=8,any(c.isupper() for c in pw),any(c.islower() for c in pw),any(c.isdigit() for c in pw),any(not c.isalnum() for c in pw)]
    if not all(checks): return {"ok":False,"error":"Password must meet all 5 requirements."},400
    user.password=generate_password_hash(pw); user.password_set=1; db.session.commit()

    user.password_set=1
    return {"ok":True,"next":"/account"}

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        if not user:
            _d = "".join(c for c in email if c.isdigit())
            if len(_d) >= 10:
                for _u in User.query.filter(User.phone.isnot(None)).all():
                    _pd = "".join(c for c in (_u.phone or "") if c.isdigit())
                    if _pd and _pd[-10:] == _d[-10:]:
                        user = _u; break
        if user and (getattr(user,"account_status",None) or "active") == "blocked":
            flash("This account has been blocked. Contact us on WhatsApp 0907 248 8838."); return redirect(url_for("login"))
        if user and (getattr(user,"account_status",None) or "active") == "trash":
            flash("This account has been deleted. Register again or contact us on WhatsApp."); return redirect(url_for("login"))
        if user and check_password_hash(user.password, password):
            saved_addr_type = session.get("delivery_addr_type", "pickup")
            saved_addr_choice = session.get("delivery_address_choice", "")
            saved_recent = session.get("recently_viewed", []) or []
            session.clear()
            session.permanent = True
            session["user_id"] = user.id
            load_account_cart(user)
            session["delivery_addr_type"] = saved_addr_type
            session["delivery_address_choice"] = saved_addr_choice
            session["recently_viewed"] = saved_recent
            session.modified = True
            if app.config.get("ADMIN_EMAIL") and user.email.lower() == app.config["ADMIN_EMAIL"].lower():
                send_admin_email("?? Admin Login - DAN KABO MART",
                    f"Admin account just logged in.\n\nEmail: {user.email}\nTime: {__import__('datetime').datetime.now().strftime('%d %b %Y, %I:%M %p')}\nIP: {request.remote_addr}\n\nIf this was not you, change your password immediately.")
            flash("Login successful.", "success")
            return redirect('/agreement')
        flash("Incorrect email or password.")
        session["auth_contact"]=email; session.modified=True
        return redirect(url_for("login"))
    return render_template("login.html")

@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        user = User.query.filter_by(email=email).first()
        if not user:
            flash('If that email exists, we sent you a reset link. Check your inbox + Spam.')
            return redirect(url_for('forgot_password'))
        token = serializer.dumps(email, salt='password-reset')
        reset_link = url_for('reset_password', token=token, _external=True)
        sent = send_reset_email(email, reset_link)
        if sent:
            flash('Reset link sent! Check your email + Spam folder.')
        else:
            flash('Email failed to send. Please WhatsApp us on 0907 248 8838.')
        return redirect(url_for('forgot_password'))
    return render_template('forgot_password.html')

@app.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    try:
        email = serializer.loads(token, salt='password-reset', max_age=3600)
    except Exception as e:
        print("RESET TOKEN ERROR:", e)
        flash('Reset link expired or invalid. Request a new one.')
        return redirect(url_for('forgot_password'))
    if request.method == 'POST':
        new_password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')
        if new_password != confirm:
            flash('Passwords do not match.')
            return redirect(url_for('reset_password', token=token))
        if len(new_password) < 8:
            flash('Password must be at least 8 characters.')
            return redirect(url_for('reset_password', token=token))
        user = User.query.filter_by(email=email).first()
        if user:
            user.password = generate_password_hash(new_password)

            user.password_set=1
            db.session.commit()
            flash('Password changed! Now login with new password.')
            return redirect(url_for('login'))
    return render_template('reset_password.html', token=token)

@app.route("/account")
def account():
    user = current_user()
    customer_orders = []
    if user:
        customer_orders = Order.query.filter_by(user_id=user.id).order_by(Order.id.desc()).all()
    return render_template("account.html", user=user, orders=customer_orders)


# PROF_EMAIL_VERIFY
@app.route("/profile/email/send-code", methods=["POST"])
def profile_email_send_code():
    user = current_user()
    if not user: return {"ok": False, "error": "Login first."}
    email = (request.get_json(silent=True) or {}).get("email", "").strip().lower()
    if not email or "@" not in email: return {"ok": False, "error": "Enter correct email."}
    if email == (user.email or "").lower(): return {"ok": False, "error": "This is your current email."}
    if User.query.filter(User.email.ilike(email), User.id != user.id).first():
        return {"ok": False, "error": "This email already exists."}
    import random as _r
    code = str(_r.randint(100000, 999999))
    session["prof_email"] = email; session["prof_email_code"] = code
    session["prof_email_exp"] = int(time.time()) + 600; session["prof_email_ok"] = 0
    session.modified = True
    if send_verify_code_email(email, code):
        return {"ok": True, "msg": "Code sent. Check your email + Spam."}
    return {"ok": False, "error": "Email failed to send. Try again."}

@app.route("/profile/email/verify-code", methods=["POST"])
def profile_email_verify_code():
    user = current_user()
    if not user: return {"ok": False, "error": "Login first."}
    d = request.get_json(silent=True) or {}
    email = d.get("email", "").strip().lower(); code = d.get("code", "").strip()
    if email != session.get("prof_email", ""):
        return {"ok": False, "error": "Tap Verify Email first."}
    if int(time.time()) > int(session.get("prof_email_exp", 0)):
        return {"ok": False, "error": "Code expired. Tap Verify Email again."}
    if code != str(session.get("prof_email_code", "")):
        return {"ok": False, "error": "Wrong code. Check and try again."}
    session["prof_email_ok"] = 1; session.modified = True
    return {"ok": True, "msg": "Email verified."}


# PROF_FINAL3 phone verify + password guard
def _norm_phone(v):
    d = "".join(ch for ch in str(v or "") if ch.isdigit())
    if len(d) == 13 and d.startswith("234"):
        d = "0" + d[3:]
    return d

@app.route("/profile/phone/check", methods=["POST"])
def profile_phone_check():
    if not session.get("user_id"):
        return jsonify(ok=False, error="Login first."), 401
    user = User.query.get(session["user_id"])
    phone = _norm_phone((request.get_json(silent=True) or {}).get("phone",""))
    if len(phone) < 10:
        return jsonify(ok=False, error="Enter a correct phone number.")
    own = [_norm_phone(x) for x in (user.phone or "").split(",")]
    if phone in own:
        return jsonify(ok=True, msg="Verified")
    for u in User.query.filter(User.id != user.id).all():
        others = [_norm_phone(x) for x in (u.phone or "").split(",")]
        if phone in others:
            return jsonify(ok=False, error="Already exists")
    done = session.get("prof_phones_verified", [])
    if phone not in done:
        done.append(phone); session["prof_phones_verified"] = done
    return jsonify(ok=True, msg="Verified")

@app.before_request
def prof_final3_guard():
    if request.path != "/profile" or request.method != "POST" or not session.get("user_id"):
        return None
    user = User.query.get(session["user_id"])
    if not user:
        return None
    own = [_norm_phone(x) for x in (user.phone or "").split(",") if x.strip()]
    verified = session.get("prof_phones_verified", [])
    for key in ("phone","phone2","addr_phone","addr_phone2"):
        for part in request.form.get(key,"").split(","):
            val = _norm_phone(part)
            if val and val not in own and val not in verified:
                flash("Verify your phone number first before saving.")
                return redirect(url_for("profile"))
    new_pw = request.form.get("new_password","")
    if new_pw and getattr(user, "password_set", False):
        cur = request.form.get("current_password","")
        ok = False
        try:
            ok = check_password_hash(user.password, cur)
        except Exception:
            ok = False
        if not ok:
            flash("Current password is not correct. Password not saved.")
            return redirect(url_for("profile"))
    return None

@app.route("/profile", methods=["GET", "POST"])
def profile():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    if request.method == "POST" and "name" not in request.form and (request.form.get("delivery_addr_type", "").strip() in ("owner", "pickup") or request.form.get("google_address", "").strip() or request.form.get("state", "").strip() or request.form.get("lga", "").strip()):
        _at = request.form.get("delivery_addr_type", "").strip()
        _addr = request.form.get("address", "").strip() or ", ".join([x for x in [request.form.get("google_address", "").strip(), request.form.get("lga", "").strip(), request.form.get("state", "").strip()] if x])
        if _at in ("owner", "pickup"):
            session["delivery_addr_type"] = _at
        if _at != "pickup" and _addr:
            _at = "owner"; session["delivery_addr_type"] = "owner"
            user.address = _addr
            session["delivery_address_choice"] = _addr
        if request.form.get("state", "").strip(): user.state = request.form.get("state", "").strip()
        if request.form.get("lga", "").strip(): user.lga = request.form.get("lga", "").strip()
        if request.form.get("google_address", "").strip():
            user.area = request.form.get("google_address", "").strip()
            user.google_address = request.form.get("google_address", "").strip()
        try:
            db.session.commit()
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify({"success": True, "delivery_addr_type": session.get("delivery_addr_type")})
            flash("Address saved successfully.")
        except Exception as e:
            db.session.rollback()
            flash("Address not saved: " + str(e)[:150])
        return redirect(url_for("profile"))
    if request.method == "POST":
        name = request.form.get("name", "").strip() or request.form.get("full_name", "").strip() or user.name
        email = request.form.get("email", "").strip()
        _phones = [request.form.get("phone", "").strip(), request.form.get("phone2", "").strip(), request.form.get("addr_phone", "").strip(), request.form.get("addr_phone2", "").strip()]
        if not any(_phones):
            _phones = [x.strip() for x in (user.phone or "").split(",") if x.strip()]
        _seen = []
        for _ph in _phones:
            if _ph and _ph not in _seen: _seen.append(_ph)
        phone = ",".join(_seen[:2])
        address = request.form.get("address", "").strip() or request.form.get("google_address", "").strip()
        current_password = request.form.get("current_password", "").strip()
        new_password = request.form.get("new_password", "").strip()
        confirm_password = request.form.get("confirm_password", "").strip()
        # Profile pic - Change / Remove / Add
        if request.form.get("remove_pic") == "1":
            user.profile_pic = ""
        elif 'profile_pic' in request.files and request.files['profile_pic'].filename != '':
            _pic = save_image(request.files['profile_pic'])
            if _pic:
                user.profile_pic = _pic
        if not name:
            flash("Name cannot be empty.")
        elif new_password and getattr(user, "password_set", 1) and not current_password:
            flash("Enter your current password first.")
        elif new_password and getattr(user, "password_set", 1) and not check_password_hash(user.password, current_password):
            flash("Current password is wrong.")
        elif new_password and new_password != confirm_password:
            flash("New passwords do not match.")
        elif new_password and not (len(new_password) >= 8 and any(c.isupper() for c in new_password) and any(c.islower() for c in new_password) and any(c.isdigit() for c in new_password) and any(not c.isalnum() for c in new_password)):
            flash("Password must follow all rules: 8+ characters, uppercase, lowercase, number, special character.")
        elif email and email.lower() != (user.email or "").lower() and User.query.filter(User.email.ilike(email), User.id != user.id).first():
            flash("This email already exists.")
        elif phone and phone.replace(" ", "") != (user.phone or "").replace(" ", "") and any((u.phone or "").replace(" ", "") == phone.replace(" ", "") or phone.split(",")[0] in (u.phone or "").split(",") for u in User.query.filter(User.id != user.id).all() if u.phone):
            flash("This phone number already exists.")
        elif email and email.lower() != (user.email or "").lower() and not (session.get("prof_email_ok") and session.get("prof_email") == email.lower()):
            flash("Verify your new email first before saving.")
        else:
            user.name = name
            if email:
                if email.lower() != (user.email or "").lower():
                    user.email = email; user.email_verified = 1
                    session["prof_email_ok"] = 0; session.modified = True
            if hasattr(user, 'phone'): user.phone = phone
            _at = request.form.get("delivery_addr_type", "").strip()
            if _at == "pickup":
                session["delivery_addr_type"] = "pickup"
            elif _at == "owner":
                session["delivery_addr_type"] = "owner"
                if address and hasattr(user, 'address'):
                    user.address = address
                    session["delivery_address_choice"] = address
            elif address and hasattr(user, 'address'):
                user.address = address
                session["delivery_address_choice"] = address
            if new_password:
                user.password = generate_password_hash(new_password)

                user.password_set=1
            try:
                db.session.commit()
                flash("Profile updated successfully.")
            except Exception:
                db.session.rollback()
                flash("Could not update your profile.")
        return redirect(url_for("profile"))
    return render_template("profile.html", user=user)

def load_account_cart(user):
    try:
        d=json.loads(user.cart_data or "{}")
    except Exception:
        d={}
    for k in ["cart","cart_sizes","cart_colors","cart_shipment","cart_address"]:
        session[k]=d.get(k,{}) or {}
def save_account_cart():
    uid=session.get("user_id")
    if not uid: return
    u=User.query.get(uid)
    if not u: return
    u.cart_data=json.dumps({k:session.get(k,{}) or {} for k in ["cart","cart_sizes","cart_colors","cart_shipment","cart_address"]})
    db.session.commit()
@app.after_request
def _save_cart_after(resp):
    try: save_account_cart()
    except Exception: db.session.rollback()
    return resp

@app.route("/logout")
def logout():
    save_account_cart()
    saved_addr_type = session.get("delivery_addr_type", "pickup")
    saved_addr_choice = session.get("delivery_address_choice", "")
    saved_recent = session.get("recently_viewed", []) or []
    session.clear()
    session["delivery_addr_type"] = saved_addr_type
    session["delivery_address_choice"] = saved_addr_choice
    session["recently_viewed"] = saved_recent
    flash("You have logged out.")
    return redirect(url_for("account"))


@app.route("/account/continue", methods=["POST"])
def account_continue():
    import urllib.request, urllib.parse
    _tok=request.form.get("g-recaptcha-response","")
    if not _tok:
        flash("Tick I am not a robot first."); return redirect(url_for("account"))
    try:
        _req=urllib.request.Request("https://www.google.com/recaptcha/api/siteverify",data=urllib.parse.urlencode({"secret":os.environ.get("RECAPTCHA_SECRET",""),"response":_tok}).encode())
        _vr=json.loads(urllib.request.urlopen(_req,timeout=10).read()); print("ACCOUNT RECAPTCHA:",_vr); _ok=_vr.get("success")
    except Exception as e:
        print("ACCOUNT RECAPTCHA ERROR:",e); _ok=False
    if not _ok:
        flash("Human verification failed. Try again."); return redirect(url_for("account"))
    contact=request.form.get("contact","").strip()
    if not contact:
        flash("Enter your email or phone number."); return redirect(url_for("account"))
    session["auth_contact"]=contact; session.modified=True
    if "@" in contact:
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", contact.lower()):
            flash("Enter a correct email address."); return redirect(url_for("account"))
        exists=User.query.filter_by(email=contact.lower()).first()
    else:
        digits="".join(c for c in contact if c.isdigit())
        if len(digits)<10:
            flash("Enter a correct phone number."); return redirect(url_for("account"))
        exists=None
        for _u in User.query.filter(User.phone.isnot(None)).all():
            _pd="".join(c for c in (_u.phone or "") if c.isdigit())
            if _pd and _pd[-10:]==digits[-10:]: exists=_u; break
    if exists:
        return redirect(url_for("login"))
    if "@" in contact:
        email=contact.lower(); code=str(random.randint(1000,9999))
        session["reg_email"]=email; session["reg_phone"]=""; session["reg_code"]=code
        session["reg_code_exp"]=int(time.time())+600; session["reg_code_try"]=0; session.modified=True
        if send_verify_code_email(email,code): return redirect(url_for("register_verify"))
        flash("Email failed to send. Please WhatsApp us on 0907 248 8838."); return redirect(url_for("account"))
    digits="".join(c for c in contact if c.isdigit())
    session["reg_phone"]=digits; session["reg_email"]=""; session.modified=True
    flash("Enter your email to verify.")
    return redirect(url_for("register_verify"))

@app.route("/orders")
def orders():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    status_filter = request.args.get("status", "All")
    query = Order.query.filter_by(user_id=user.id)
    if status_filter and status_filter != "All":
        query = query.filter(Order.status == status_filter)
    all_orders = query.order_by(Order.id.desc()).all()
    # Build products for each order - Image, Description, Price
    import ast
    order_products = {}
    for o in all_orders:
        plist = []
        try:
            items_dict = ast.literal_eval(o.items) if o.items else {}
            if isinstance(items_dict, dict):
                for pid, qty in items_dict.items():
                    p = db.session.get(Product, int(pid))
                    if p:
                        # qty can be 2 OR {"qty":2, "size":"42"}
                        size = ""
                        color = ""
                        ship_fee = 0
                        ship_time = ""
                        q = qty
                        if isinstance(qty, dict):
                            q = qty.get("qty", 1)
                            size = qty.get("size", "")
                            color = qty.get("color", "")
                            ship_fee = qty.get("shipment_fee", 0) or 0
                            ship_time = qty.get("shipping_time", "") or ""
                        plist.append({"product": p, "qty": int(q), "subtotal": p.price * int(q), "size": size, "color": color, "shipment_fee": ship_fee, "shipping_time": ship_time})
        except:
            pass
        order_products[o.id] = plist
    my_reviews = {}
    for r in Review.query.filter_by(user_id=user.id).all():
        if r.order_id: my_reviews[str(r.order_id) + "_" + str(r.product_id)] = r
    return render_template("orders.html", orders=all_orders, selected_status=status_filter, order_products=order_products, my_reviews=my_reviews, open_id=request.args.get("open", ""))




@app.route("/orders/<int:order_id>/reorder", methods=["POST"])
def reorder(order_id):
    user=current_user()
    if not user: return redirect(url_for("login"))
    o=db.session.get(Order, order_id)
    if not o or o.user_id!=user.id:
        flash("Order not found."); return redirect(url_for("orders"))
    import ast
    try: items=ast.literal_eval(o.items) if o.items else {}
    except Exception: items={}
    if not isinstance(items, dict): items={}
    cart_items=dict(session.get("cart", {}) or {})
    sizes=dict(session.get("cart_sizes", {}) or {})
    colors=dict(session.get("cart_colors", {}) or {})
    shipment=dict(session.get("cart_shipment", {}) or {})
    added=0; skipped=0
    for pid, qty in items.items():
        prod=db.session.get(Product, int(pid))
        if not prod: skipped+=1; continue
        q=qty; size=""; color=""; fee=0; stime=""
        if isinstance(qty, dict):
            q=qty.get("qty",1); size=qty.get("size","") or ""; color=qty.get("color","") or ""
            fee=qty.get("shipment_fee",0) or 0; stime=qty.get("shipping_time","") or ""
        try: q=int(q)
        except Exception: q=1
        if q<1: q=1
        key=str(prod.id)
        try: in_cart=int(cart_items.get(key,0))
        except Exception: in_cart=0
        stock=getattr(prod,"stock",None)
        if stock is not None and str(stock)!="":
            try:
                left=int(stock)-in_cart
                if left<=0: skipped+=1; continue
                if q>left: q=left
            except Exception: pass
        cart_items[key]=in_cart+q
        if size: sizes[key]=size
        if color: colors[key]=color
        shipment[key]={"fee":fee,"time":stime}
        added+=1
    session["cart"]=cart_items; session["cart_sizes"]=sizes
    session["cart_colors"]=colors; session["cart_shipment"]=shipment
    session.modified=True
    if added: flash(f"{added} product(s) added to your cart. Recent cart items kept.")
    if skipped: flash(f"{skipped} product(s) skipped - out of stock or removed.")
    return redirect(url_for("cart"))

@app.route("/product/<int:product_id>/ask", methods=["POST"])
def ask_question(product_id):
    user=current_user()
    if not user: return redirect(url_for("login"))
    q=(request.form.get("question") or "").strip()[:300]
    if q:
        db.session.add(ProductQuestion(user_id=user.id,product_id=product_id,question=q)); db.session.commit()
        flash("Question sent! We will answer soon.")
    return redirect(url_for("product_detail",product_id=product_id))

@app.route("/question/<int:qid>/answer", methods=["POST"])
def answer_question(qid):
    if not is_admin(): return "Access denied",403
    item=db.session.get(ProductQuestion,qid)
    if item:
        _ans=(request.form.get("answer") or "").strip()[:500]
        if _ans:
            item.answer=_ans; db.session.commit()
    return redirect(request.referrer or url_for("product_detail",product_id=item.product_id if item else 0))


@app.route("/admin/questions")
def admin_questions():
    if not is_admin():
        if not current_user(): return redirect(url_for("login"))
        return "Access denied: administrators only.",403
    qs=ProductQuestion.query.order_by(ProductQuestion.answer.isnot(None),ProductQuestion.id.desc()).all()
    return render_template("admin_questions.html", questions=qs,
        unanswered=len([q for q in qs if not q.answer]))


@app.route("/admin/scan")
def admin_scan():
    if not is_admin():
        if not current_user(): return redirect(url_for("login"))
        return "Access denied: administrators only.",403
    return render_template("admin_scan.html")

@app.route("/order/<int:order_id>/receipt")
def order_receipt(order_id):
    user=current_user()
    if not user: return redirect(url_for("login"))
    o=db.session.get(Order, order_id)
    if not o or (o.user_id!=user.id and not is_admin()): return "Order not found",404
    import ast
    items=[]
    try:
        d=ast.literal_eval(o.items) if o.items else {}
        if isinstance(d,dict):
            for pid,qty in d.items():
                prod=db.session.get(Product,int(pid))
                if not prod: continue
                q=qty.get("qty",1) if isinstance(qty,dict) else qty
                items.append({"name":prod.name,"qty":int(q),"price":prod.price,"subtotal":prod.price*int(q),
                              "size":qty.get("size","") if isinstance(qty,dict) else "",
                              "color":qty.get("color","") if isinstance(qty,dict) else ""})
    except Exception: pass
    return render_template("receipt.html", o=o, items=items)

@app.route("/admin/add", methods=["GET", "POST"])
def admin_add_old():
    if request.method == "POST":
        return admin_add_page("fashion")
    _cat = request.args.get("cat", "").strip().lower()
    _back = {"fashion": "fashion", "flash sales": "flash", "flash": "flash", "mobiles": "mobiles", "gaming": "gaming", "electronics": "electronics", "health": "health", "office": "office", "home": "home", "automobiles": "automobiles", "vehicles": "automobiles", "machines": "machines", "food": "food"}
    if _cat in _back:
        return redirect(f"/admin/add/{_back[_cat]}?cat={request.args.get('cat', '')}")
    return redirect(url_for("admin"))

@app.route("/admin/add/<page>", methods=["GET", "POST"])
def admin_add_page(page):
    if not is_admin():
        if not current_user():
            return redirect(url_for("login"))
        return "Access denied: administrators only.", 403
    selected_cat = request.args.get("cat", "").strip()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        price_text = request.form.get("price", "").strip()
        old_price_text = request.form.get("old_price", "0").strip()
        category = request.form.get("category", "Fashion").strip()
        subcategory = request.form.get("subcategory", "").strip() or category
        brand = request.form.get("brand", "").strip()
        material = request.form.get("material", "").strip()
        delivery_time = request.form.get("delivery_time", "").strip()
        shipment_fee = request.form.get("shipment_fee", "").strip()
        shipping_time = request.form.get("shipping_time", "").strip() or delivery_time
        color = request.form.get("color", "").strip()
        condition = request.form.get("condition", "New").strip()
        stock_text = request.form.get("stock", "1").strip()
        fits_model = request.form.get("fits_model", "").strip()
        flash_end = request.form.get("flash_end", "").strip()
        crop_data = request.form.get("crop_data", "").strip()
        filter_data = request.form.get("filter_data", "").strip()
        text_data = request.form.get("text_data", "").strip()
        try:
            stock = int(stock_text) if stock_text else 1
        except:
            stock = 1
        _sizes = [s.strip() for s in request.form.getlist('sizes') if s and s.strip()]
        _manual = request.form.get('size', '').strip()
        if _manual and _manual not in _sizes:
            _sizes.append(_manual)
        size = ",".join(_sizes)
        image = request.files.get("image")
        if not name or not price_text:
            flash("Product name and price are required.")
            return redirect(f"/admin/add/{page}?cat={selected_cat}")
        try:
            price = float(price_text)
            old_price = float(old_price_text) if old_price_text else 0
        except:
            flash("Enter valid price.")
            return redirect(f"/admin/add/{page}?cat={selected_cat}")
        filename = save_image(image)
        if not filename:
            flash("Upload valid image.")
            return redirect(f"/admin/add/{page}?cat={selected_cat}")
        try:
            product = Product(name=name, description=description, price=price, old_price=old_price, image=filename, size=size, category=category, subcategory=subcategory, brand=brand)
            try:
                product.delivery_time = delivery_time
            except Exception:
                pass
            try:
                _ship_fee = float(shipment_fee) if str(shipment_fee).strip() else 0
            except:
                _ship_fee = 0
            for _field, _val in [("color", color), ("condition", condition), ("stock", stock), ("fits_model", fits_model), ("flash_end", flash_end), ("crop_data", crop_data), ("filter_data", filter_data), ("text_data", text_data), ("shipment_fee", _ship_fee), ("shipping_time", shipping_time), ("material", material)]:
                try:
                    setattr(product, _field, _val)
                except Exception:
                    pass
            db.session.add(product)
            db.session.commit()
            extra_files = request.files.getlist('extra_images')
            for f in extra_files:
                if f and f.filename:
                    url = save_image(f)
                    if url:
                        db.session.add(ProductImage(product_id=product.id, image_url=url))
            db.session.commit()
            flash("Product published successfully!")
        except Exception as e:
            db.session.rollback()
            flash(f"Could not save: {e}")
        return redirect(url_for("admin"))
    _map = {"fashion": "Fashion", "flash": "Flash Sales", "mobiles": "Mobiles", "gaming": "Gaming", "electronics": "Electronics", "health": "Health", "office": "Office", "home": "Home", "automobiles": "Automobiles", "auto": "Automobiles", "vehicles": "Automobiles", "machines": "Machines", "food": "Food"}
    _name = page.lower()
    if _name in ("automobiles", "auto"):
        _name = "vehicles"
    if _name not in ("fashion","flash","mobiles","gaming","electronics","health","office","home","vehicles","machines"):
        _name = "fashion"
    _cat = _map.get(_name, selected_cat or _name)
    _data = []
    for _p in Product.query.order_by(Product.id.desc()).all():
        try:
            _extras = [e.image_url for e in _p.extra_images] if getattr(_p, "extra_images", None) else []
        except Exception:
            _extras = []
        _data.append({"id": _p.id, "name": _p.name, "description": _p.description or "", "price": float(_p.price or 0), "old_price": float(getattr(_p, "old_price", 0) or 0), "brand": getattr(_p, "brand", "") or "", "color": getattr(_p, "color", "") or "", "condition": getattr(_p, "condition", "New") or "New", "stock": getattr(_p, "stock", 1) or 1, "material": getattr(_p, "material", "") or "", "delivery_time": getattr(_p, "delivery_time", "") or "", "fits_model": getattr(_p, "fits_model", "") or "", "flash_end": getattr(_p, "flash_end", "") or "", "shipment_fee": float(getattr(_p, "shipment_fee", 0) or 0), "shipping_time": getattr(_p, "shipping_time", "") or getattr(_p, "delivery_time", "") or "", "size": getattr(_p, "size", "") or "", "category": _p.category or "", "subcategory": getattr(_p, "subcategory", "") or _p.category or "", "image": _p.image or "", "extra_images": _extras})
    return render_template(f"admin_add/{_name}.html", selected_cat=_cat, products=_data)

@app.route("/admin", methods=["GET", "POST"])
def admin():
    if not is_admin():
        if not current_user():
            return redirect(url_for("login"))
        return "Access denied: administrators only.", 403

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        price_text = request.form.get("price", "").strip()
        old_price_text = request.form.get("old_price", "0").strip()
        category = request.form.get("category", "Fashion").strip()
        subcategory = request.form.get("subcategory", "").strip() or category
        brand = request.form.get("brand", "").strip()
        # Size - from checkboxes OR text box
        sizes = request.form.getlist("sizes")
        if sizes:
            size = ",".join(sizes)
        else:
            size = request.form.get("size", "").strip()

        image = request.files.get("image")
        if not name or not price_text:
            flash("Product name and price are required.")
            return redirect(url_for("admin"))
        try:
            price = float(price_text)
            old_price = float(old_price_text) if old_price_text else 0
        except:
            flash("Enter valid price.")
            return redirect(url_for("admin"))
        filename = save_image(image)
        if not filename:
            flash("Upload valid image.")
            return redirect(url_for("admin"))
        # Save with new fields
        try:
            product = Product(name=name, description=description, price=price, old_price=old_price, image=filename, size=size, category=category, subcategory=subcategory, brand=brand)
        except:
            product = Product(name=name, description=description, price=price, image=filename, size=size)
        try:
            db.session.add(product)
            db.session.commit()
            extra_files = request.files.getlist('extra_images')
            for f in extra_files:
                if f and f.filename:
                    url = save_image(f)
                    if url:
                        db.session.add(ProductImage(product_id=product.id, image_url=url))
            db.session.commit()
            flash("Product published successfully!")
        except Exception as e:
            db.session.rollback()
            flash(f"Could not save: {e}")
        return redirect(url_for("admin"))

    products = Product.query.order_by(Product.id.desc()).all()
    orders = Order.query.order_by(Order.id.desc()).all()
    customers = User.query.all()
    from datetime import datetime as _dt
    _today = (_dt.utcnow() + timedelta(hours=1)).date()
    _live = [o for o in orders if (o.status or "").lower() != "cancelled"]
    sales_total = sum(o.total or 0 for o in _live)
    _today_orders = [o for o in _live if o.created_at and (o.created_at + timedelta(hours=1)).date() == _today]
    today_sales = sum(o.total or 0 for o in _today_orders)
    pending_count = len([o for o in orders if (o.status or "").lower() == "pending"])
    delivered_count = len([o for o in orders if (o.status or "").lower() in ("delivered","picked up","picked-up")])
    low_stock = len([p for p in products if p.stock is not None and 0 < p.stock <= 3])
    low_stock_items = sorted([p for p in products if p.stock is not None and str(p.stock) != '' and int(p.stock) <= 5], key=lambda p: int(p.stock))
    return render_template("admin.html", products=products, orders=orders, customers=customers, sales_total=sales_total, today_sales=today_sales, today_orders=len(_today_orders), pending_count=pending_count, delivered_count=delivered_count, low_stock=low_stock, low_stock_items=low_stock_items, unanswered_q=ProductQuestion.query.filter(db.or_(ProductQuestion.answer==None,ProductQuestion.answer=='')).count())


@app.route("/admin/duplicate/<int:product_id>", methods=["POST"])
def admin_duplicate(product_id):
    if not is_admin():
        return "Access denied", 403
    p = db.session.get(Product, product_id)
    if not p:
        return "Not found", 404
    data = {}
    for c in Product.__table__.columns:
        if c.name not in ("id", "created_at"):
            data[c.name] = getattr(p, c.name)
    data["name"] = (p.name or "Product") + " Copy"
    newp = Product(**data)
    db.session.add(newp)
    db.session.commit()
    try:
        for e in (p.extra_images or []):
            db.session.add(ProductImage(product_id=newp.id, image_url=e.image_url))
        db.session.commit()
    except Exception:
        db.session.rollback()
    return {"ok": True, "id": newp.id, "name": newp.name}

@app.route("/admin/edit/<int:product_id>", methods=["GET", "POST"])
def edit_product(product_id):
    # Old route removed - new Edit lives in /admin/edit-products hub
    return redirect(url_for("admin_edit_hub"))

@app.route("/admin/delete/<int:product_id>", methods=["POST"])
def delete_product(product_id):
    if not is_admin():
        if not current_user():
            return redirect(url_for("login"))
        return "Access denied: administrators only.", 403
    product = db.session.get(Product, product_id)
    if not product:
        flash("Product not found.")
        return redirect(url_for("admin"))
    try:
        from datetime import datetime as _dt2
        product.is_deleted = True
        product.deleted_at = _dt2.utcnow()
        db.session.commit()
        flash("Moved to Trash. Restore anytime in Admin > Trash.")
    except Exception as e:
        db.session.rollback()
        print(f"Delete error: {e}")
        flash(f"Could not delete: {str(e)}")
    return redirect(url_for("admin"))


@app.route("/admin/trash")
def admin_trash():
    if not is_admin():
        if not current_user(): return redirect(url_for("login"))
        return "Access denied: administrators only.",403
    items=db.session.execute(db.select(Product).where(Product.is_deleted==True).order_by(Product.deleted_at.desc()).execution_options(include_deleted=True)).scalars().all()
    return render_template("admin_trash.html", items=items)

@app.route("/admin/trash/<int:product_id>/restore", methods=["POST"])
def restore_product(product_id):
    if not is_admin(): return "Access denied",403
    prod=db.session.execute(db.select(Product).where(Product.id==product_id,Product.is_deleted==True).execution_options(include_deleted=True)).scalar_one_or_none()
    if prod:
        prod.is_deleted=False; prod.deleted_at=None; db.session.commit(); flash("Product restored!")
    return redirect(url_for("admin_trash"))

@app.route("/admin/trash/<int:product_id>/delete-forever", methods=["POST"])
def delete_forever(product_id):
    if not is_admin(): return "Access denied",403
    prod=db.session.execute(db.select(Product).where(Product.id==product_id,Product.is_deleted==True).execution_options(include_deleted=True)).scalar_one_or_none()
    if prod:
        Review.query.filter_by(product_id=product_id).delete()
        Wishlist.query.filter_by(product_id=product_id).delete()
        ProductImage.query.filter_by(product_id=product_id).delete()
        ProductQuestion.query.filter_by(product_id=product_id).delete()
        db.session.delete(prod); db.session.commit(); flash("Deleted forever.")
    return redirect(url_for("admin_trash"))


@app.route("/admin/banners", methods=["GET","POST"])
def admin_banners():
    if not is_admin():
        if not current_user(): return redirect(url_for("login"))
        return "Access denied: administrators only.",403
    if request.method=="POST":
        img=(request.form.get("image") or "").strip()
        _link=(request.form.get("link") or "/shop").strip()
        if not img.startswith(("http://","https://")):
            flash("Banner image must start with https://")
        elif not _link.startswith(("/","http://","https://")):
            flash("Tap link must start with / like /shop")
        else:
            db.session.add(Banner(image=img,title=(request.form.get("title") or "").strip()[:120],link=_link[:300]))
            db.session.commit(); flash("Banner added!")
        return redirect(url_for("admin_banners"))
    return render_template("admin_banners.html", banners=Banner.query.order_by(Banner.id.desc()).all())

@app.route("/admin/banners/<int:bid>/delete", methods=["POST"])
def delete_banner(bid):
    if not is_admin(): return "Access denied",403
    b=db.session.get(Banner,bid)
    if b: db.session.delete(b); db.session.commit(); flash("Banner deleted.")
    return redirect(url_for("admin_banners"))


@app.route("/notifications")
def notifications_page():
    u=current_user()
    if not u: return redirect(url_for("login"))
    items=Notification.query.filter_by(user_id=u.id).order_by(Notification.id.desc()).all()
    return render_template("notifications.html", notifications=items)

@app.route("/notifications/read-all", methods=["POST"])
def notifications_read_all():
    u=current_user()
    if u:
        Notification.query.filter_by(user_id=u.id,is_read=False).update({"is_read":True}); db.session.commit()
    return redirect(url_for("notifications_page"))

@app.route("/notifications/<int:nid>/open")
def notification_open(nid):
    u=current_user()
    if not u: return redirect(url_for("login"))
    n=db.session.get(Notification,nid)
    if n and n.user_id==u.id:
        n.is_read=True; db.session.commit(); return redirect(n.link or "/orders")
    return redirect(url_for("notifications_page"))

@app.route("/admin/orders")
def admin_orders():
    if not is_admin():
        if not current_user():
            return redirect(url_for("login"))
        return "Access denied: administrators only.", 403
    _cid = request.args.get("customer", "").strip()
    _q = Order.query
    if _cid.isdigit():
        _q = _q.filter_by(user_id=int(_cid))
    all_orders = _q.order_by(Order.id.desc()).all()
    return render_template("admin_orders.html", orders=all_orders)

@app.route("/admin/orders/<int:order_id>/status", methods=["POST"])
def update_order_status(order_id):
    if not session.get("user_id"):
        flash("Please log in first.")
        return redirect(url_for("login"))
    user = User.query.get(session["user_id"])
    if not user or user.email.lower() != app.config["ADMIN_EMAIL"].lower():
        flash("Access denied. Administrator access required.")
        return redirect(url_for("home"))
    order = db.session.get(Order, order_id)
    if not order:
        flash("Order not found.")
        return redirect(url_for("admin_orders"))
    new_status = request.form.get("status", "").strip()
    allowed_statuses = ["Pending", "Processing", "Shipped", "Delivered", "Cancelled", "Ready to Pickup"]
    if new_status not in allowed_statuses:
        flash("Invalid order status.")
        return redirect(url_for("admin_orders"))
    order.status = new_status
    db.session.commit()
    notify_user(order.user_id, 'Order status updated', f'Order #{order.id} is now {new_status}.', 'orders', f'/orders?open={order.id}')
    flash(f"Order #{order.id} status updated to {new_status}.")
    return redirect(url_for("admin_orders"))

@app.route("/login/google")
def google_login():
    if not os.environ.get("GOOGLE_CLIENT_ID") or not os.environ.get("GOOGLE_CLIENT_SECRET"):
        flash("Google Sign-In is not configured.")
        return redirect(url_for("login"))
    redirect_uri = url_for("google_callback", _external=True)
    return google.authorize_redirect(redirect_uri)

@app.route("/login/google/callback")
def google_callback():
    try:
        token = google.authorize_access_token()
        user_info = token.get("userinfo")
        if not user_info:
            user_info = google.parse_id_token(token, nonce=None)
        email = (user_info.get("email") or "").strip().lower()
        name = user_info.get("name") or "Dan Kabo Mart Customer"
        email_verified = user_info.get("email_verified", False)
        if not email or email_verified is not True:
            flash("Google did not provide a verified email address.")
            return redirect(url_for("login"))
        user = User.query.filter_by(email=email).first()
        if user and (getattr(user,"account_status",None) or "active") == "blocked":
            flash("This account has been blocked. Contact us on WhatsApp 0907 248 8838."); return redirect(url_for("login"))
        if user is None:
            user = User(name=name, email=email, password=generate_password_hash(uuid.uuid4().hex + uuid.uuid4().hex))
            db.session.add(user)
            db.session.commit()
        saved_addr_type = session.get("delivery_addr_type", "pickup")
        saved_addr_choice = session.get("delivery_address_choice", "")
        saved_recent = session.get("recently_viewed", []) or []
        session.clear()
        session.permanent = True
        session["user_id"] = user.id
        load_account_cart(user)
        session["delivery_addr_type"] = saved_addr_type
        session["delivery_address_choice"] = saved_addr_choice
        session["recently_viewed"] = saved_recent
        session.modified = True
        flash("You signed in with Google successfully.")
        return redirect('/agreement')
    except Exception:
        db.session.rollback()
        app.logger.exception("Google sign-in failed.")
        flash("Google sign-in failed. Please try again.")
        return redirect(url_for("login"))

@app.route("/product/<int:product_id>")
def product_detail(product_id):
    product = Product.query.get_or_404(product_id)
    reviews = Review.query.filter_by(product_id=product_id).order_by(Review.created_at.asc()).all()
    avg_rating = 0
    if reviews:
        avg_rating = sum(r.rating for r in reviews) / len(reviews)
    in_wishlist = False
    if session.get("user_id"):
        in_wishlist = Wishlist.query.filter_by(user_id=session["user_id"], product_id=product_id).first() is not None
    # Matched - same category OR subcategory, not this product
    related = Product.query.filter(db.or_(Product.category == product.category, Product.subcategory == product.category, Product.category == product.subcategory, Product.subcategory == product.subcategory), Product.id != product.id).order_by(Product.id.desc()).limit(8).all()
    if not related:
        related = Product.query.filter(Product.id != product.id).order_by(db.func.random()).limit(8).all()
    # Customers Review Products - products that have reviews
    reviewed_ids = [r[0] for r in db.session.query(Review.product_id).distinct().limit(20).all()]
    reviewed_products = Product.query.filter(Product.id.in_(reviewed_ids), Product.id != product.id).limit(8).all() if reviewed_ids else []
    if not reviewed_products:
        reviewed_products = []
    try:
        total_orders = Order.query.count()
    except Exception:
        total_orders = 0
    seller_stats = {"positive": "", "orders": f"{total_orders}+"}
    # Recently Viewed - newest first, max 10, no duplicates
    try:
        _rv = session.get("recently_viewed", []) or []
        _rv = [x for x in _rv if int(x) != int(product_id)]
        _rv.insert(0, int(product_id))
        session["recently_viewed"] = _rv[:10]
        session.modified = True
    except Exception:
        pass
    _cart_qty = 0
    try:
        _cart_qty = int(session.get("cart", {}).get(str(product_id), 0))
    except:
        _cart_qty = 0
    _u = current_user()
    _owner_addr = (((getattr(_u,"address","") or "").strip()) or " ".join([x for x in [(getattr(_u,"state","") or ""),(getattr(_u,"lga","") or ""),(getattr(_u,"area","") or ""),(getattr(_u,"google_address","") or "")] if x]).strip()) if _u else ""
    _st = session.get("delivery_addr_type")
    session["delivery_addr_type"] = _st if _st in ("pickup", "owner") and (_st == "pickup" or _owner_addr) else ("owner" if _owner_addr and "Zoo Road" not in _owner_addr and "Amana Plaza" not in _owner_addr else "pickup")
    if session["delivery_addr_type"] == "owner":
        session["delivery_address_choice"] = _owner_addr
    questions=ProductQuestion.query.filter_by(product_id=product_id).order_by(ProductQuestion.id.desc()).all()
    return render_template("product_detail.html", questions=questions, delivery_fees=DELIVERY_FEES, product=product, reviews=reviews, avg_rating=avg_rating, in_wishlist=in_wishlist, related=related, reviewed_products=reviewed_products, seller_stats=seller_stats, user=_u, cart_qty=_cart_qty, delivery_addr_type=session["delivery_addr_type"], delivery_address_choice=session.get("delivery_address_choice", ""), owner_address=_owner_addr)

@app.route("/product/<int:product_id>/review", methods=["POST"])
def add_review(product_id):
    if not session.get("user_id"):
        if is_fetch():
            return jsonify({"success": False, "login": True}), 401
        return redirect(url_for("login"))
    rating = int(request.form.get("rating", 0))
    comment = request.form.get("comment", "").strip()
    if rating < 1 or rating > 5:
        if is_fetch():
            return jsonify({"success": False}), 400
        return redirect(url_for("product_detail", product_id=product_id))
    existing = Review.query.filter_by(user_id=session["user_id"], product_id=product_id).first()
    if existing:
        existing.rating = rating
        existing.comment = comment
    else:
        new_review = Review(user_id=session["user_id"], product_id=product_id, rating=rating, comment=comment)
        db.session.add(new_review)
    db.session.commit()
    if is_fetch():
        return jsonify({"success": True, "rating": rating, "comment": comment})
    return redirect(url_for("product_detail", product_id=product_id))

with app.app_context():
    db.create_all()
    # AUTO-MIGRATION: Add size column if missing (for old Neon / Render DB)
    try:
        from sqlalchemy import text
        result = db.session.execute(text("SELECT size FROM product LIMIT 1"))
        result.close()
    except Exception:
        db.session.rollback()
        try:
            db.session.execute(text("ALTER TABLE product ADD COLUMN size VARCHAR(100)"))
            db.session.commit()
            print("âœ… Added missing size column to product table!")
        except Exception as e:
            print(f"Migration note: {e}")
            db.session.rollback()
with app.app_context():
    db.create_all()
    try:
        from sqlalchemy import text
        # List of ALL columns Product must have
        cols = [
            ("size", "VARCHAR(200)"),
            ("category", "VARCHAR(100)"),
            ("subcategory", "VARCHAR(100)"),
            ("brand", "VARCHAR(100)"),
            ("delivery_time", "VARCHAR(100)"),
            ("color", "VARCHAR(100)"),
            ("condition", "VARCHAR(50)"),
            ("stock", "INTEGER"),
            ("fits_model", "VARCHAR(200)"),
            ("flash_end", "VARCHAR(50)"),
            ("crop_data", "TEXT"),
            ("filter_data", "TEXT"),
            ("text_data", "TEXT"),
            ("shipment_fee", "FLOAT"),
            ("material", "VARCHAR(100)"),
            ("shipping_time", "VARCHAR(100)"),
            ("old_price", "FLOAT"),
            ("created_at", "TIMESTAMP"),
        ]
        for col, typ in cols:
            try:
                db.session.execute(text(f"SELECT {col} FROM product LIMIT 1"))
                db.session.commit()
            except Exception:
                db.session.rollback()
                try:
                    db.session.execute(text(f"ALTER TABLE product ADD COLUMN {col} {typ}"))
                    db.session.commit()
                    print(f"Added missing column: {col}")
                except Exception as e:
                    print(f"Could not add {col}: {e}")
                    db.session.rollback()
    except Exception as e:
        print("Migration:", e)
        db.session.rollback()

# ===== MIGRATION - ADD phone/address/created_at TO user TABLE =====
with app.app_context():
    try:
        from sqlalchemy import text as _text2
        for _col, _typ in [("phone", "VARCHAR(50)"), ("address", "VARCHAR(300)"), ("created_at", "TIMESTAMP"), ("profile_pic", "VARCHAR(300)"), ("first_name", "VARCHAR(100)"), ("last_name", "VARCHAR(100)"), ("birth_date", "VARCHAR(20)"), ("email_verified", "INTEGER"), ("phone_verified", "INTEGER"), ("marketing", "INTEGER"), ("cart_data", "TEXT"), ("account_status", "VARCHAR(20)"), ("status_reason", "VARCHAR(300)"), ("status_at", "TIMESTAMP"), ("orig_email", "VARCHAR(160)"), ("orig_phone", "VARCHAR(50)"), ("password_set", "INTEGER DEFAULT 1")]:
            try:
                db.session.execute(_text2(f'ALTER TABLE "user" ADD COLUMN "{_col}" {_typ}'))
                db.session.commit(); print("Added user column", _col)
            except Exception:
                db.session.rollback()
    except Exception:
        pass

# ===== ADMIN - CUSTOMERS LIST =====


@app.route("/recently-viewed")
def recently_viewed():
    ids=session.get("recently_viewed",[]) or []
    products=[]
    for pid in ids:
        p=db.session.get(Product,int(pid))
        if p and not getattr(p,"is_deleted",False): products.append(p)
    return render_template("recently.html",products=products)

@app.route('/track', methods=['GET','POST'])
def track_order():
    phone=(request.values.get('phone') or '').strip()
    orders=[]
    if phone:
        digits=''.join(ch for ch in phone if ch.isdigit())[-10:]
        if len(digits)>=7:
            orders=[o for o in Order.query.order_by(Order.id.desc()).all() if ''.join(ch for ch in str(getattr(o,'phone','') or '') if ch.isdigit()).endswith(digits)]
    return render_template('track.html', phone=phone, orders=orders)

@app.route('/admin/customers')
def admin_customers():
    if not is_admin():
        if not current_user():
            return redirect(url_for("login"))
        return "Access denied: administrators only.", 403
    tab = request.args.get("tab","active")
    if tab not in ("active","trash","blocked"): tab="active"
    all_users = User.query.order_by(User.id.desc()).all()
    def _st(u): return (getattr(u,"account_status",None) or "active")
    counts={"active":len([u for u in all_users if _st(u)=="active"]),"trash":len([u for u in all_users if _st(u)=="trash"]),"blocked":len([u for u in all_users if _st(u)=="blocked"])}
    users=[u for u in all_users if _st(u)==tab]
    customers = []
    total_orders = 0
    total_spent = 0
    for u in users:
        orders = Order.query.filter_by(user_id=u.id).all()
        spent = sum(float(o.total or 0) for o in orders)
        customers.append({
            'id': u.id,
            'name': getattr(u, 'name', '') or '',
            'email': (getattr(u,'orig_email','') or getattr(u,'email','') or '') if _st(u)=='trash' else (getattr(u,'email','') or ''),
            'phone': (getattr(u,'orig_phone','') or getattr(u,'phone','') or '') if _st(u)=='trash' else (getattr(u,'phone','') or ''),
            'status': _st(u), 'is_admin_acct': bool(app.config.get('ADMIN_EMAIL') and (u.email or '').lower()==app.config['ADMIN_EMAIL'].lower()), 'status_reason': getattr(u,'status_reason','') or '', 'status_at': getattr(u,'status_at',None),
            'address': getattr(u, 'address', '') or '',
            'created_at': getattr(u, 'created_at', None),
            'profile_pic': getattr(u, 'profile_pic', None),
            'orders_count': len(orders),
            'total_spent': spent,
        })
        total_orders += len(orders)
        total_spent += spent
    return render_template('admin_customers/customers.html', customers=customers, total_orders=total_orders, total_spent=total_spent, tab=tab, counts=counts)


@app.route('/admin/customers/<int:uid>/action', methods=['POST'])
def admin_customer_action(uid):
    if not is_admin(): return "Access denied",403
    from datetime import datetime as _dt
    u=db.session.get(User,uid); admin=current_user()
    if not u: flash("Customer not found."); return redirect(url_for("admin_customers"))
    if admin and u.id==admin.id: flash("Admin account cannot be deleted or blocked."); return redirect(url_for("admin_customers"))
    action=request.form.get("action","")
    status=(getattr(u,"account_status",None) or "active")
    disp_email=(u.orig_email or u.email) if status=="trash" else u.email
    disp_phone=(u.orig_phone or u.phone or "") if status=="trash" else (u.phone or "")
    def digits(s): return "".join(c for c in (s or "") if c.isdigit())
    word={"delete":"DELETE","block":"BLOCK","permanent":"DELETE"}.get(action,"")
    ok = word and request.form.get("word","").strip()==word
    ok = ok and request.form.get("confirm_name","").strip().lower()==(u.name or "").strip().lower()
    if disp_email: ok = ok and request.form.get("confirm_email","").strip().lower()==disp_email.strip().lower()
    if disp_phone: ok = ok and digits(request.form.get("confirm_phone",""))[-10:]==digits(disp_phone)[-10:]
    if not ok:
        flash("Details do not match. Account not changed."); return redirect(url_for("admin_customers",tab=status))
    if action=="delete" and status=="active":
        u.orig_email=u.email; u.orig_phone=u.phone or ""; u.email=f"deleted{u.id}+{u.email}"; u.phone=None
        u.account_status="trash"; u.status_reason=request.form.get("reason","").strip(); u.status_at=_dt.utcnow(); db.session.commit()
        flash("Account moved to Trash.","success"); return redirect(url_for("admin_customers",tab="trash"))
    if action=="block" and status=="active":
        u.account_status="blocked"; u.status_reason=request.form.get("reason","").strip() or "Policy break"; u.status_at=_dt.utcnow(); db.session.commit()
        flash("Account blocked.","success"); return redirect(url_for("admin_customers",tab="blocked"))
    if action=="permanent" and status=="trash":
        try:
            Order.query.filter_by(user_id=u.id).update({"user_id":None})
            Wishlist.query.filter_by(user_id=u.id).delete()
            Notification.query.filter_by(user_id=u.id).delete()
            ProductQuestion.query.filter_by(user_id=u.id).delete()
            Review.query.filter_by(user_id=u.id).delete()
            Passkey.query.filter_by(user_id=u.id).delete()
            db.session.flush()
        except Exception: db.session.rollback()
        db.session.delete(u); db.session.commit()
        flash("Account permanently deleted.","success"); return redirect(url_for("admin_customers",tab="trash"))
    flash("Action not allowed for this account."); return redirect(url_for("admin_customers",tab=status))

@app.route('/admin/customers/<int:uid>/restore', methods=['POST'])
def admin_customer_restore(uid):
    if not is_admin(): return "Access denied",403
    u=db.session.get(User,uid)
    if not u: flash("Customer not found."); return redirect(url_for("admin_customers"))
    status=(getattr(u,"account_status",None) or "active")
    if status=="trash":
        email=u.orig_email or ""; phone=u.orig_phone or ""
        if email and User.query.filter(User.email==email,User.id!=u.id).first():
            flash("Email already used by new account. Restore blocked."); return redirect(url_for("admin_customers",tab="trash"))
        if phone:
            d="".join(c for c in phone if c.isdigit())[-10:]
            for o in User.query.filter(User.phone.isnot(None),User.id!=u.id).all():
                if "".join(c for c in (o.phone or "") if c.isdigit())[-10:]==d:
                    flash("Phone already used by new account. Restore blocked."); return redirect(url_for("admin_customers",tab="trash"))
        if email: u.email=email
        u.phone=phone or None; u.orig_email=""; u.orig_phone=""
    u.account_status="active"; u.status_reason=""; u.status_at=None; db.session.commit()
    flash("Account restored.","success"); return redirect(url_for("admin_customers"))

# ===== EDIT PRODUCT - HUB - LIST OF 10 CARTS =====
@app.route('/admin/edit-products')
def admin_edit_hub():
    if not is_admin():
        if not current_user():
            return redirect(url_for("login"))
        return "Access denied: administrators only.", 403
    try:
        return render_template('edit_product/index.html')
    except Exception:
        # Fallback - show 10 carts even if index.html is missing
        html = "<h2 style='font-family:Arial;text-align:center'>Edit Products - Choose Category</h2><div style='display:grid;grid-template-columns:1fr 1fr;gap:10px;padding:12px;max-width:600px;margin:auto'>"
        for name, slug in [('Flash Sales','flash'),('Fashion & Beauty','fashion'),('Mobiles & Computers','mobiles'),('Gaming & Sports','gaming'),('Electronics & Appliances','electronics'),('Health & Skin Care','health'),('Office & School','office'),('Home & Kitchen','home'),('Vehicles & Automobiles','vehicles'),('Machines & Engines','machines')]:
            html += f"<a href='/admin/edit-page/{slug}' style='background:#f68b1e;color:white;text-align:center;padding:20px 4px;border-radius:10px;text-decoration:none;font-weight:800'>{name}</a>"
        html += "</div><p style='text-align:center'><a href='/admin'>Back to Admin</a></p>"
        return html

# ===== EDIT PRODUCT - FASHION =====
@app.route('/admin/edit-page/<page>')
def admin_edit_page(page):
    if not is_admin():
        if not current_user():
            return redirect(url_for("login"))
        return "Access denied: administrators only.", 403
    # page = fashion, mobiles, etc.
    # Loads templates/edit_product/<page>.html
    products = Product.query.order_by(Product.id.desc()).all()
    data = []
    for p in products:
        extras = []
        try:
            if getattr(p, 'extra_images', None):
                extras = [e.image_url for e in p.extra_images]
        except:
            extras = []
        data.append({
            'id': p.id,
            'name': p.name,
            'description': p.description or '',
            'price': float(p.price or 0),
            'old_price': float(getattr(p, 'old_price', 0) or 0),
            'brand': getattr(p, 'brand', '') or '',
            'color': getattr(p, 'color', '') or '',
            'condition': getattr(p, 'condition', 'New') or 'New',
            'stock': getattr(p, 'stock', 1) or 1,
            'material': getattr(p, 'material', '') or '',
            'delivery_time': getattr(p, 'delivery_time', '') or '',
            'fits_model': getattr(p, 'fits_model', '') or '',
            'flash_end': getattr(p, 'flash_end', '') or '',
            'shipment_fee': getattr(p, 'shipment_fee', 0) or 0,
            'shipping_time': getattr(p, 'shipping_time', '') or getattr(p, 'delivery_time', '') or '',
            'size': getattr(p, 'size', '') or '',
            'category': p.category or '',
            'subcategory': getattr(p, 'subcategory', '') or p.category or '',
            'image': p.image or '',
            'extra_images': extras,
        })
    try:
        return render_template(f'edit_product/{page}.html', products=data)
    except:
        return render_template('edit_product/fashion.html', products=data)

@app.route('/admin/edit_product/<int:pid>', methods=['POST'])
def admin_edit_save(pid):
    if not is_admin():
        return "Access denied: administrators only.", 403
    p = Product.query.get_or_404(pid)
    p.name = request.form.get('name', p.name)
    p.description = request.form.get('description', p.description)
    try: p.price = float(request.form.get('price', p.price or 0))
    except: pass
    try: p.old_price = float(request.form.get('old_price', p.old_price or 0))
    except: pass
    if hasattr(p, 'brand'): p.brand = request.form.get('brand', '')
    if hasattr(p, 'color'): p.color = request.form.get('color', '')
    if hasattr(p, 'condition'): p.condition = request.form.get('condition', 'New')
    try:
        if hasattr(p, 'stock'): p.stock = int(request.form.get('stock', 1))
    except: pass
    if hasattr(p, 'material'): p.material = request.form.get('material', '')
    if hasattr(p, 'delivery_time'): p.delivery_time = request.form.get('delivery_time', '')
    if hasattr(p, 'fits_model'): p.fits_model = request.form.get('fits_model', '')
    if hasattr(p, 'flash_end'): p.flash_end = request.form.get('flash_end', '')
    if hasattr(p, 'shipment_fee'):
        try: p.shipment_fee = float(request.form.get('shipment_fee', p.shipment_fee or 0) or 0)
        except Exception: pass
    if hasattr(p, 'shipping_time'): p.shipping_time = request.form.get('shipping_time', '')
    # sizes - ticked boxes + manual
    sizes = [s.strip() for s in request.form.getlist('sizes') if s and s.strip()]
    manual = request.form.get('size', '').strip()
    if manual and manual not in sizes:
        sizes.append(manual)
    p.size = ','.join(sizes) if sizes else p.size
    # category + subcategory - keep them separate, do NOT overwrite category with subcategory
    _cat = request.form.get('category', '').strip()
    _sub = request.form.get('subcategory', '').strip()
    if _cat:
        p.category = _cat
    if _sub and hasattr(p, 'subcategory'):
        p.subcategory = _sub
    # main image - REMOVE first, then CHANGE / EDIT
    if request.form.get('remove_main') == '1':
        p.image = ''
    elif 'image' in request.files and request.files['image'].filename != '':
        fn = save_image(request.files['image'])
        if fn:
            p.image = fn
    # extra images - DELETE removed ones, then ADD new / changed ones
    keep = request.form.getlist('keep_extra')
    for old in ProductImage.query.filter_by(product_id=p.id).all():
        if old.image_url not in keep:
            db.session.delete(old)
    for f in request.files.getlist('extra_images'):
        if f and f.filename:
            url = save_image(f)
            if url:
                db.session.add(ProductImage(product_id=p.id, image_url=url))
    db.session.commit()
    # Go back to SAME edit page, not always Fashion
    _c = (p.category or '').lower()
    if _c.startswith('flash'):
        _back = 'flash'
    elif _c.startswith('auto'):
        _back = 'vehicles'
    elif _c.startswith('mobile'):
        _back = 'mobiles'
    elif _c.startswith('gaming'):
        _back = 'gaming'
    elif _c.startswith('electronic'):
        _back = 'electronics'
    elif _c.startswith('health'):
        _back = 'health'
    elif _c.startswith('office'):
        _back = 'office'
    elif _c.startswith('home'):
        _back = 'home'
    elif _c.startswith('machine'):
        _back = 'machines'
    else:
        _back = 'fashion'
    return redirect(f'/admin/edit-page/{_back}')

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)

