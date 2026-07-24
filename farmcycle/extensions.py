"""
extensions.py

Why this file exists:
Flask extensions like SQLAlchemy (our database tool) and LoginManager
(our login/session tool) need to be created ONCE, but used in multiple
files (models.py, app.py, routes, etc).

If we created `db = SQLAlchemy()` directly inside app.py, then models.py
would need to import it FROM app.py — but app.py also needs to import
FROM models.py. That's called a "circular import" and it crashes Python.

The fix: create the extension objects in their own small file (this one)
with no dependencies on the rest of our app. Every other file can safely
import from here.
"""

from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager

# The database object. We'll "attach" it to our Flask app in app.py
# using db.init_app(app).
db = SQLAlchemy()

# Handles logged-in user sessions (remembering who is logged in between
# page requests using a secure cookie).
login_manager = LoginManager()

# If someone tries to view a page that requires login without being
# logged in, Flask-Login will redirect them to this route.
login_manager.login_view = "login"
login_manager.login_message = "Please log in to access this page."
login_manager.login_message_category = "info"
