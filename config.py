"""Application configuration. All secrets come from environment variables (.env)."""
import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-secret-change-me")
    MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/portfolio_vault")

    # Sessions / cookies
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Uploads (Flask rejects bigger requests with HTTP 413)
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB
    ALLOWED_DOC_EXT = {"pdf", "png", "jpg", "jpeg"}
    ALLOWED_IMG_EXT = {"png", "jpg", "jpeg", "webp"}

    CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME", "")
    CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY", "")
    CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET", "")

    EMAIL_HOST = os.getenv("EMAIL_HOST", "")
    EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587") or 587)
    EMAIL_USERNAME = os.getenv("EMAIL_USERNAME", "")
    EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD", "")
    EMAIL_FROM = os.getenv("EMAIL_FROM", "") or os.getenv("EMAIL_USERNAME", "")

    BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:5000").rstrip("/")
    ALLOW_DEMO_SEED = os.getenv("ALLOW_DEMO_SEED", "1") == "1"
