"""Email integration using Python's smtplib (credentials come from environment variables)."""
import smtplib
import threading
from email.message import EmailMessage
from flask import current_app


def _deliver(cfg, msg):
    try:
        with smtplib.SMTP(cfg["EMAIL_HOST"], cfg["EMAIL_PORT"], timeout=15) as server:
            server.starttls()
            server.login(cfg["EMAIL_USERNAME"], cfg["EMAIL_PASSWORD"])
            server.send_message(msg)
        print(f"[email] sent to {msg['To']}")
    except Exception as exc:  # never crash a request because email failed
        print(f"[email] FAILED to send to {msg['To']}: {exc}")


def send_email(to, subject, body, attachments=None):
    """Send a plain-text email in a background thread. Returns True if it was queued.

    If SMTP is not configured the message is printed to the console (development mode).
    """
    cfg = {k: current_app.config[k] for k in
           ("EMAIL_HOST", "EMAIL_PORT", "EMAIL_USERNAME", "EMAIL_PASSWORD", "EMAIL_FROM")}
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["EMAIL_FROM"] or "no-reply@portfolio-vault.local"
    msg["To"] = to
    msg.set_content(body)
    for name, content, mime in (attachments or []):
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(content, maintype=maintype, subtype=subtype, filename=name)
    if not (cfg["EMAIL_HOST"] and cfg["EMAIL_USERNAME"] and cfg["EMAIL_PASSWORD"]):
        print(f"[email:not configured] To: {to}\nSubject: {subject}\n{body}\n")
        return False
    threading.Thread(target=_deliver, args=(cfg, msg), daemon=True).start()
    return True
