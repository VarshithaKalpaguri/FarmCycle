"""
models.py

This file defines the "shape" of our database using Flask-SQLAlchemy.
Each class below becomes a table, and each class attribute becomes a
column in that table. SQLAlchemy is an ORM (Object-Relational Mapper) —
it lets us work with Python classes and objects instead of writing raw
SQL queries.

THE THREE TABLES:

1. User          -> every person who signs up, either a Farmer or a Buyer
2. WasteListing  -> a piece of agricultural waste/by-product a Farmer is selling
3. PurchaseRequest -> a Buyer's request to purchase (part of) a listing

HOW THEY RELATE TO EACH OTHER (this is the important part):

    User (Farmer) 1 ----< many  WasteListing
    User (Buyer)  1 ----< many  PurchaseRequest
    WasteListing  1 ----< many  PurchaseRequest

In plain English:
- One farmer can create MANY listings, but each listing belongs to
  exactly ONE farmer.
- One buyer can send MANY purchase requests, but each purchase request
  was sent by exactly ONE buyer.
- One listing can receive MANY purchase requests (from different
  buyers, or the same buyer at different times), but each purchase
  request is about exactly ONE listing.

This is called a "one-to-many" relationship, and it's the most common
relationship type in web apps. We set it up below using ForeignKey
columns (which store the id of the related row) and db.relationship()
(which lets Python code navigate between related objects easily, e.g.
`my_listing.farmer.username`).
"""

from datetime import datetime, timezone
from flask_login import UserMixin
from extensions import db, login_manager


def utcnow():
    """Helper so every timestamp column uses the same timezone-aware clock."""
    return datetime.now(timezone.utc)


@login_manager.user_loader
def load_user(user_id):
    """
    Flask-Login calls this on every request to figure out who is logged
    in. It stores only the user's id in the session cookie (never the
    password), and uses this function to look up the full User object.
    """
    return User.query.get(int(user_id))


class User(UserMixin, db.Model):
    """
    A registered user — either a Farmer or a Buyer.

    UserMixin (from Flask-Login) adds the properties Flask-Login needs
    (is_authenticated, is_active, is_anonymous, get_id) so we don't have
    to write them ourselves.
    """

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)

    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)

    # We NEVER store the real password — only its secure hash.
    # See Werkzeug's generate_password_hash() / check_password_hash(),
    # used in the registration/login routes in app.py.
    password_hash = db.Column(db.String(255), nullable=False)

    # Either "farmer" or "buyer". We enforce this choice in the
    # registration form, not with a database-level ENUM, to keep things
    # simple and beginner-friendly.
    account_type = db.Column(db.String(10), nullable=False)

    # Optional extra profile info, useful to show buyers/farmers who
    # they're dealing with.
    location = db.Column(db.String(120))
    phone = db.Column(db.String(20))

    created_at = db.Column(db.DateTime, default=utcnow)

    # --- Relationships ---

    # All listings this user created (only meaningful if account_type == "farmer").
    # `backref="farmer"` means: from a WasteListing object, you can write
    # `listing.farmer` to get the User who owns it.
    listings = db.relationship(
        "WasteListing",
        backref="farmer",
        lazy=True,
        cascade="all, delete-orphan",
        foreign_keys="WasteListing.farmer_id",
    )

    # All purchase requests this user has sent (only meaningful if
    # account_type == "buyer"). `backref="buyer"` gives us
    # `request.buyer` to get the User who sent it.
    purchase_requests = db.relationship(
        "PurchaseRequest",
        backref="buyer",
        lazy=True,
        cascade="all, delete-orphan",
        foreign_keys="PurchaseRequest.buyer_id",
    )

    def is_farmer(self):
        return self.account_type == "farmer"

    def is_buyer(self):
        return self.account_type == "buyer"

    def __repr__(self):
        return f"<User {self.username} ({self.account_type})>"


class WasteListing(db.Model):
    """A single agricultural waste / by-product listing created by a farmer."""

    __tablename__ = "waste_listings"

    id = db.Column(db.Integer, primary_key=True)

    # Foreign key: stores the id of the User (farmer) who owns this listing.
    # This is the "many" side pointing back to the "one" farmer.
    farmer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

    title = db.Column(db.String(120), nullable=False)

    # One of: "Rice Husk", "Sugarcane Bagasse", "Crop Residue",
    # "Coconut Shell", "Groundnut Shell", "Fruit and Vegetable Waste", "Other"
    category = db.Column(db.String(50), nullable=False, index=True)

    description = db.Column(db.Text, nullable=False)

    quantity = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(20), nullable=False)  # e.g. "kg", "tonnes", "bags"

    price = db.Column(db.Float, nullable=False)  # price per unit
    location = db.Column(db.String(120), nullable=False, index=True)

    # "Available" or "Sold Out" — farmers can toggle this manually,
    # and we can also auto-update it based on accepted requests later.
    availability_status = db.Column(db.String(20), nullable=False, default="Available")

    # Just the filename (e.g. "a1b2c3.jpg"), stored inside
    # static/uploads/. We store only the filename, not a full path, so
    # the upload folder can move without breaking the database.
    image_filename = db.Column(db.String(255))

    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    # All purchase requests sent for THIS listing.
    # `backref="listing"` gives us `request.listing` to get the
    # WasteListing a given PurchaseRequest is about.
    purchase_requests = db.relationship(
        "PurchaseRequest",
        backref="listing",
        lazy=True,
        cascade="all, delete-orphan",
        foreign_keys="PurchaseRequest.listing_id",
    )

    def __repr__(self):
        return f"<WasteListing {self.title} ({self.category})>"


class PurchaseRequest(db.Model):
    """A buyer's request to purchase some quantity from a specific listing."""

    __tablename__ = "purchase_requests"

    id = db.Column(db.Integer, primary_key=True)

    listing_id = db.Column(db.Integer, db.ForeignKey("waste_listings.id"), nullable=False)
    buyer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

    requested_quantity = db.Column(db.Float, nullable=False)

    # One of: "Pending", "Accepted", "Rejected"
    status = db.Column(db.String(20), nullable=False, default="Pending", index=True)

    message = db.Column(db.Text)  # optional note from the buyer to the farmer

    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    def __repr__(self):
        return f"<PurchaseRequest #{self.id} status={self.status}>"
