"""Certificate verification codes and QR images."""
import io
import secrets
import string
from datetime import datetime, timezone
import qrcode

ALPHABET = string.ascii_uppercase + string.digits


def generate_code(db):
    """Unique code such as SPV-2026-A8F91K."""
    year = datetime.now().year
    while True:
        code = f"SPV-{year}-" + "".join(secrets.choice(ALPHABET) for _ in range(6))
        if not db.verifications.find_one({"code": code}):
            return code


def create_verification(db, document_id, user_id, status="Pending"):
    code = generate_code(db)
    db.verifications.insert_one({
        "code": code, "document_id": document_id, "user_id": user_id,
        "status": status, "created_at": datetime.now(timezone.utc),
        "verified_at": datetime.now(timezone.utc) if status == "Verified" else None,
    })
    return code


def qr_png_bytes(url):
    img = qrcode.make(url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
