"""
app.py

This is the entry point of the FarmCycle application. Running
`python app.py` starts a local development server.

STAGE 3 SCOPE:
Adds the Farmer Dashboard: creating, editing, and deleting listings,
plus accepting/rejecting purchase requests. Buyers can't send requests
yet (that's Stage 4), so the "Purchase Requests" panel will show an
empty state until then — that's expected.
"""

import os
import re
import uuid
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from config import Config
from extensions import db, login_manager

# --- 1. Create and configure the Flask app ---
app = Flask(__name__)
app.config.from_object(Config)

# --- 2. Attach our extensions (defined in extensions.py) to this app ---
db.init_app(app)
login_manager.init_app(app)

# Importing models here (after db.init_app) registers them with
# SQLAlchemy so `db.create_all()` below knows what tables to build.
# This also runs every model class's definition even though we only
# name a few here — importing a module always runs the whole file.
from models import User, WasteListing, PurchaseRequest  # noqa: E402

EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

WASTE_CATEGORIES = [
    "Rice Husk",
    "Sugarcane Bagasse",
    "Crop Residue",
    "Coconut Shell",
    "Groundnut Shell",
    "Fruit and Vegetable Waste",
    "Other",
]

UNITS = ["kg", "tonnes", "bags", "quintals"]


def farmer_required(view_func):
    """
    Route decorator: requires the visitor to be logged in AND to have a
    Farmer account. Stack this on top of @app.route() for any page only
    farmers should reach (dashboard, add/edit/delete listing, etc).
    """
    @wraps(view_func)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_farmer():
            flash("That page is only available to farmer accounts.", "danger")
            return redirect(url_for("index"))
        return view_func(*args, **kwargs)
    return wrapped


def allowed_image(filename):
    """True if the filename's extension is one we accept for uploads."""
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in Config.ALLOWED_EXTENSIONS
    )


def save_listing_image(file_storage):
    """
    Validates and saves an uploaded listing photo, returning the safe
    filename to store in the database (or None if no file was given).

    Two security steps happen here:
    1. We check the extension against an allow-list (ALLOWED_EXTENSIONS)
       instead of trusting the browser-supplied content type.
    2. We generate a brand-new random filename with uuid4() instead of
       reusing the user's original filename. This avoids directory-
       traversal tricks (a filename like "../../app.py") and stops two
       different users from silently overwriting each other's image.
    """
    if not file_storage or file_storage.filename == "":
        return None

    original_name = secure_filename(file_storage.filename)
    if not allowed_image(original_name):
        raise ValueError("Unsupported image type. Please upload a PNG, JPG, JPEG, or WEBP file.")

    extension = original_name.rsplit(".", 1)[1].lower()
    safe_filename = f"{uuid.uuid4().hex}.{extension}"

    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
    file_storage.save(os.path.join(Config.UPLOAD_FOLDER, safe_filename))
    return safe_filename


def delete_listing_image(filename):
    """Removes an image file from disk, ignoring the case where it's already gone."""
    if not filename:
        return
    path = os.path.join(Config.UPLOAD_FOLDER, filename)
    if os.path.exists(path):
        os.remove(path)


# --- 3. Routes ---

@app.route("/")
def index():
    """Homepage / landing page."""
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    """
    Account creation. On GET, just show the form. On POST, validate the
    submitted data and, if everything checks out, create the User row.
    """
    # If someone who is already logged in visits /register, send them
    # onward instead of showing the form again.
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        account_type = request.form.get("account_type", "")
        location = request.form.get("location", "").strip()

        errors = []

        # --- Validation. We collect every error instead of stopping at
        # the first one, so the user can fix everything in one pass. ---
        if len(username) < 3:
            errors.append("Username must be at least 3 characters long.")
        if not EMAIL_PATTERN.match(email):
            errors.append("Please enter a valid email address.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters long.")
        if password != confirm_password:
            errors.append("Passwords do not match.")
        if account_type not in ("farmer", "buyer"):
            errors.append("Please choose an account type.")

        if not errors:
            # These queries only run once the basic format checks pass,
            # to avoid wasting a database hit on obviously-bad input.
            if User.query.filter_by(username=username).first():
                errors.append("That username is already taken.")
            if User.query.filter_by(email=email).first():
                errors.append("An account with that email already exists.")

        if errors:
            for error in errors:
                flash(error, "danger")
            # Re-render the form with what they typed still filled in
            # (except passwords, which we never echo back).
            return render_template(
                "register.html",
                username=username,
                email=email,
                account_type=account_type,
                location=location,
            )

        # generate_password_hash() turns the plain password into a
        # salted hash (e.g. "scrypt:32768:8:1$...") — the original
        # password is never stored or recoverable from it.
        new_user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
            account_type=account_type,
            location=location or None,
        )
        db.session.add(new_user)
        db.session.commit()

        flash("Account created! You can log in now.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    """Log an existing user in."""
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == "POST":
        # Users log in with either their username or email — a small
        # convenience that costs us one extra `or_()` in the query.
        identifier = request.form.get("identifier", "").strip().lower()
        password = request.form.get("password", "")
        remember = bool(request.form.get("remember"))

        user = User.query.filter(
            (db.func.lower(User.username) == identifier) | (User.email == identifier)
        ).first()

        # check_password_hash() re-hashes the submitted password with
        # the same salt stored in user.password_hash and compares them.
        # We deliberately show the SAME error for "no such user" and
        # "wrong password" — telling them apart would let an attacker
        # figure out which usernames/emails exist.
        if user is None or not check_password_hash(user.password_hash, password):
            flash("Incorrect username/email or password.", "danger")
            return render_template("login.html", identifier=identifier)

        login_user(user, remember=remember)
        flash(f"Welcome back, {user.username}!", "success")

        # Support a "next" redirect so @login_required pages can send
        # users back to where they were headed after they log in.
        next_page = request.args.get("next")
        return redirect(next_page or url_for("index"))

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    """Sends the logged-in user to the right dashboard for their account type."""
    if current_user.is_farmer():
        return redirect(url_for("farmer_dashboard"))
    flash("The buyer dashboard is coming in the next stage.", "info")
    return redirect(url_for("index"))


@app.route("/farmer/dashboard")
@farmer_required
def farmer_dashboard():
    listings = (
        WasteListing.query
        .filter_by(farmer_id=current_user.id)
        .order_by(WasteListing.created_at.desc())
        .all()
    )

    # Pull every purchase request aimed at any of this farmer's listings,
    # newest first, so they all show up in one "Purchase Requests" panel.
    listing_ids = [listing.id for listing in listings]
    incoming_requests = (
        PurchaseRequest.query
        .filter(PurchaseRequest.listing_id.in_(listing_ids))
        .order_by(PurchaseRequest.created_at.desc())
        .all()
        if listing_ids else []
    )

    stats = {
        "total_listings": len(listings),
        "available_listings": sum(1 for l in listings if l.availability_status == "Available"),
        "pending_requests": sum(1 for r in incoming_requests if r.status == "Pending"),
        "accepted_requests": sum(1 for r in incoming_requests if r.status == "Accepted"),
    }

    return render_template(
        "farmer_dashboard.html",
        listings=listings,
        requests=incoming_requests,
        stats=stats,
    )


@app.route("/listings/add", methods=["GET", "POST"])
@farmer_required
def add_listing():
    if request.method == "POST":
        errors, cleaned = _validate_listing_form(request.form)

        image_filename = None
        image_file = request.files.get("image")
        if image_file and image_file.filename:
            try:
                image_filename = save_listing_image(image_file)
            except ValueError as e:
                errors.append(str(e))

        if errors:
            for error in errors:
                flash(error, "danger")
            return render_template(
                "add_listing.html", categories=WASTE_CATEGORIES, units=UNITS, form=request.form
            )

        listing = WasteListing(
            farmer_id=current_user.id,
            title=cleaned["title"],
            category=cleaned["category"],
            description=cleaned["description"],
            quantity=cleaned["quantity"],
            unit=cleaned["unit"],
            price=cleaned["price"],
            location=cleaned["location"],
            image_filename=image_filename,
        )
        db.session.add(listing)
        db.session.commit()

        flash("Listing created.", "success")
        return redirect(url_for("farmer_dashboard"))

    return render_template("add_listing.html", categories=WASTE_CATEGORIES, units=UNITS, form={})


@app.route("/listings/<int:listing_id>/edit", methods=["GET", "POST"])
@farmer_required
def edit_listing(listing_id):
    listing = WasteListing.query.get_or_404(listing_id)

    # Ownership check: a farmer can only ever edit their own listings,
    # no matter what id is typed into the URL.
    if listing.farmer_id != current_user.id:
        flash("You can only edit your own listings.", "danger")
        return redirect(url_for("farmer_dashboard"))

    if request.method == "POST":
        errors, cleaned = _validate_listing_form(request.form)

        image_file = request.files.get("image")
        new_image_filename = None
        if image_file and image_file.filename:
            try:
                new_image_filename = save_listing_image(image_file)
            except ValueError as e:
                errors.append(str(e))

        if errors:
            for error in errors:
                flash(error, "danger")
            return render_template("edit_listing.html", listing=listing, categories=WASTE_CATEGORIES, units=UNITS)

        listing.title = cleaned["title"]
        listing.category = cleaned["category"]
        listing.description = cleaned["description"]
        listing.quantity = cleaned["quantity"]
        listing.unit = cleaned["unit"]
        listing.price = cleaned["price"]
        listing.location = cleaned["location"]
        listing.availability_status = request.form.get("availability_status", "Available")

        if new_image_filename:
            delete_listing_image(listing.image_filename)  # remove the old photo
            listing.image_filename = new_image_filename

        db.session.commit()
        flash("Listing updated.", "success")
        return redirect(url_for("farmer_dashboard"))

    return render_template("edit_listing.html", listing=listing, categories=WASTE_CATEGORIES, units=UNITS)


@app.route("/listings/<int:listing_id>/delete", methods=["POST"])
@farmer_required
def delete_listing(listing_id):
    listing = WasteListing.query.get_or_404(listing_id)

    if listing.farmer_id != current_user.id:
        flash("You can only delete your own listings.", "danger")
        return redirect(url_for("farmer_dashboard"))

    delete_listing_image(listing.image_filename)
    db.session.delete(listing)  # cascade in models.py also removes its purchase requests
    db.session.commit()

    flash("Listing deleted.", "info")
    return redirect(url_for("farmer_dashboard"))


@app.route("/requests/<int:request_id>/accept", methods=["POST"])
@farmer_required
def accept_request(request_id):
    purchase_request = PurchaseRequest.query.get_or_404(request_id)

    # A farmer may only act on requests aimed at THEIR OWN listings.
    if purchase_request.listing.farmer_id != current_user.id:
        flash("You can only respond to requests on your own listings.", "danger")
        return redirect(url_for("farmer_dashboard"))

    purchase_request.status = "Accepted"
    db.session.commit()
    flash("Purchase request accepted.", "success")
    return redirect(url_for("farmer_dashboard"))


@app.route("/requests/<int:request_id>/reject", methods=["POST"])
@farmer_required
def reject_request(request_id):
    purchase_request = PurchaseRequest.query.get_or_404(request_id)

    if purchase_request.listing.farmer_id != current_user.id:
        flash("You can only respond to requests on your own listings.", "danger")
        return redirect(url_for("farmer_dashboard"))

    purchase_request.status = "Rejected"
    db.session.commit()
    flash("Purchase request rejected.", "info")
    return redirect(url_for("farmer_dashboard"))


def _validate_listing_form(form):
    """
    Shared validation for the add/edit listing forms. Returns
    (errors_list, cleaned_data_dict). Keeping this in one function means
    add_listing and edit_listing can't quietly drift out of sync.
    """
    title = form.get("title", "").strip()
    category = form.get("category", "")
    description = form.get("description", "").strip()
    unit = form.get("unit", "")
    location = form.get("location", "").strip()

    errors = []

    if len(title) < 3:
        errors.append("Title must be at least 3 characters long.")
    if category not in WASTE_CATEGORIES:
        errors.append("Please choose a valid waste category.")
    if len(description) < 10:
        errors.append("Description must be at least 10 characters long.")
    if unit not in UNITS:
        errors.append("Please choose a valid unit.")
    if len(location) < 2:
        errors.append("Location is required.")

    quantity = None
    try:
        quantity = float(form.get("quantity", ""))
        if quantity <= 0:
            errors.append("Quantity must be greater than 0.")
    except ValueError:
        errors.append("Quantity must be a number.")

    price = None
    try:
        price = float(form.get("price", ""))
        if price <= 0:
            errors.append("Price must be greater than 0.")
    except ValueError:
        errors.append("Price must be a number.")

    cleaned = {
        "title": title,
        "category": category,
        "description": description,
        "quantity": quantity,
        "unit": unit,
        "price": price,
        "location": location,
    }
    return errors, cleaned


# --- 4. Create database tables on first run ---
# In a larger app you'd use Flask-Migrate for this, but for a beginner
# project, creating tables automatically if they don't exist yet keeps
# setup simple: no extra CLI steps needed after `pip install`.
with app.app_context():
    db.create_all()


if __name__ == "__main__":
    # debug=True gives helpful error pages + auto-reload while developing.
    # Turn this off (or remove it) before ever deploying publicly.
    app.run(debug=True)
