"""Input validation helpers (required fields, email, password, files)."""
import re

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_RE = re.compile(r"^[a-z0-9_]{3,30}$")
MAX_BYTES = 5 * 1024 * 1024

# First bytes ("magic numbers") of the file types we accept
SIGNATURES = {
    "pdf": [b"%PDF"],
    "png": [b"\x89PNG"],
    "jpg": [b"\xff\xd8\xff"],
    "jpeg": [b"\xff\xd8\xff"],
    "webp": [b"RIFF"],
}


def valid_email(value):
    return bool(EMAIL_RE.match(value or ""))


RESERVED_USERNAMES = {"builder", "generate", "share", "email-pdf", "admin"}


def valid_username(value):
    return bool(USERNAME_RE.match(value or "")) and (value or "").lower() not in RESERVED_USERNAMES


def valid_password(value):
    """At least 8 characters with a letter and a digit."""
    return bool(value) and len(value) >= 8 and re.search(r"[A-Za-z]", value) and re.search(r"\d", value)


def valid_url(value):
    return (not value) or value.startswith(("http://", "https://"))


def valid_date(value):
    return bool(re.match(r"^\d{4}-\d{2}-\d{2}$", value or ""))


def validate_upload(file, allowed_ext, required=False):
    """Return an error string, or None when the upload is acceptable."""
    if not file or not file.filename:
        return "Please choose a file." if required else None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in allowed_ext:
        return f"'{file.filename}': allowed file types are {', '.join(sorted(allowed_ext))}."
    file.stream.seek(0, 2)
    size = file.stream.tell()
    file.stream.seek(0)
    if size == 0:
        return f"'{file.filename}' is empty."
    if size > MAX_BYTES:
        return f"'{file.filename}' is larger than 5 MB."
    head = file.stream.read(8)
    file.stream.seek(0)
    if not any(head.startswith(sig) for sig in SIGNATURES.get(ext, [])):
        return f"'{file.filename}' does not look like a real .{ext} file."
    return None
