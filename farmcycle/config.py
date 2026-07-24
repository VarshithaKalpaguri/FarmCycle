"""
config.py

Centralizes app settings so app.py stays clean, and so secrets
(like SECRET_KEY) never get hard-coded and accidentally pushed to GitHub.

We read secrets from environment variables using python-dotenv, which
loads a local `.env` file (which is git-ignored — see .gitignore) into
the environment during development.
"""

import os
from dotenv import load_dotenv

# Load variables from a .env file in the project root, if one exists.
# On a real deployment server, you'd set these as actual environment
# variables instead of using a .env file.
load_dotenv()

# Base directory of the project, used to build absolute file paths
# (SQLite needs an absolute path to reliably find its database file).
BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    # SECRET_KEY is used by Flask to sign session cookies and protect
    # forms from tampering. NEVER commit a real one to GitHub.
    # We fall back to a clearly-fake dev key so the app still runs out
    # of the box for anyone cloning the repo, but warn them to change it.
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key-change-me")

    # Where our SQLite database file lives. It's stored inside instance/,
    # which Flask automatically treats as a private, git-ignored folder
    # meant for things that shouldn't be in version control.
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'farmcycle.db')}"
    )

    # Turns off a feature we don't need that adds overhead.
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Folder (relative to /static) where uploaded listing images are saved.
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")

    # Only these image file extensions are allowed to be uploaded.
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    # Cap uploads at 5 MB to prevent abuse.
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024
