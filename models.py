from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    price = db.Column(db.Float, nullable=False)
    old_price = db.Column(db.Float, default=0)
    image = db.Column(db.String(500))
    size = db.Column(db.String(200))  # e.g "38,39,40,41" or "M,L,XL"
    category = db.Column(db.String(100), default="Fashion")  # Main: Fashion, Mobiles, Gaming...
    subcategory = db.Column(db.String(100), default="")  # Men, Women, Kids...
    brand = db.Column(db.String(100))
    material = db.Column(db.String(100))
    delivery_time = db.Column(db.String(100), default="")
    color = db.Column(db.String(100))
    condition = db.Column(db.String(50))
    stock = db.Column(db.Integer, default=1)
    fits_model = db.Column(db.String(200))
    flash_end = db.Column(db.String(50))
    is_deleted = db.Column(db.Boolean, default=False)
    deleted_at = db.Column(db.DateTime, nullable=True)
    shipment_fee = db.Column(db.Float, default=0)
    shipping_time = db.Column(db.String(100), default="")
    crop_data = db.Column(db.Text)
    filter_data = db.Column(db.Text)
    text_data = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class User(db.Model):
    __tablename__ = 'user'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    phone = db.Column(db.String(50))
    address = db.Column(db.String(300))
    first_name = db.Column(db.String(100), default='')
    last_name = db.Column(db.String(100), default='')
    birth_date = db.Column(db.String(20), default='')
    email_verified = db.Column(db.Integer, default=0)
    phone_verified = db.Column(db.Integer, default=0)
    marketing = db.Column(db.Integer, default=0)
    profile_pic = db.Column(db.String(300), default='')
    cart_data = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    account_status = db.Column(db.String(20), default='active')
    status_reason = db.Column(db.String(300), default='')
    status_at = db.Column(db.DateTime)
    orig_email = db.Column(db.String(160), default='')
    orig_phone = db.Column(db.String(50), default='')
    password_set = db.Column(db.Integer, default=1)

class Passkey(db.Model):
    __tablename__ = 'passkey'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    credential_id = db.Column(db.String(500), unique=True, nullable=False)
    public_key = db.Column(db.Text, nullable=False)
    sign_count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Order(db.Model):
    __tablename__ = 'order'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    customer_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(30), nullable=False)
    address = db.Column(db.Text, nullable=False)
    payment_method = db.Column(db.String(50), nullable=False)
    items = db.Column(db.Text, nullable=False, default="{}")
    total = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(30), default="Pending")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Wishlist(db.Model):
    __tablename__ = 'wishlist'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    saved_price = db.Column(db.Float, nullable=True)

    user = db.relationship('User', backref='wishlist_items')
    product = db.relationship('Product')

    __table_args__ = (
        db.UniqueConstraint('user_id', 'product_id', name='unique_user_product'),
    )

class Review(db.Model):
    __tablename__ = 'reviews'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=True)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref='reviews')
    product = db.relationship('Product', backref=db.backref('reviews', lazy=True, cascade="all, delete-orphan"))

class ProductImage(db.Model):
    __tablename__ = 'product_image'
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    image_url = db.Column(db.String(500), nullable=False)
    product = db.relationship('Product', backref='extra_images')
class ProductQuestion(db.Model):
    __tablename__='product_questions'
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey("user.id"),nullable=False)
    product_id=db.Column(db.Integer,db.ForeignKey("product.id"),nullable=False)
    question=db.Column(db.Text,nullable=False)
    answer=db.Column(db.Text)
    created_at=db.Column(db.DateTime,default=datetime.utcnow)
    user=db.relationship('User',backref='questions')
    product=db.relationship('Product',backref='questions')

class Banner(db.Model):
    __tablename__='banners'
    id=db.Column(db.Integer,primary_key=True)
    image=db.Column(db.String(500),nullable=False)
    title=db.Column(db.String(200),default="")
    link=db.Column(db.String(300),default="/shop")
    created_at=db.Column(db.DateTime,default=datetime.utcnow)

class Notification(db.Model):
    __tablename__='notifications'
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey("user.id"),nullable=False)
    title=db.Column(db.String(200),nullable=False)
    message=db.Column(db.Text,default="")
    link=db.Column(db.String(300),default="/orders")
    is_read=db.Column(db.Boolean,default=False)
    created_at=db.Column(db.DateTime,default=datetime.utcnow)
    user=db.relationship('User',backref='notifications')
