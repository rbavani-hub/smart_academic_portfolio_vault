"""File storage: Cloudinary when configured, otherwise a local-folder fallback."""
import os
import uuid
from flask import current_app, url_for
from werkzeug.utils import secure_filename


def cloudinary_configured():
    c = current_app.config
    return all([c["CLOUDINARY_CLOUD_NAME"], c["CLOUDINARY_API_KEY"], c["CLOUDINARY_API_SECRET"]])


def upload_file(file, folder="vault"):
    """Store an uploaded FileStorage and return its public URL."""
    ext = file.filename.rsplit(".", 1)[-1].lower()
    if cloudinary_configured():
        import cloudinary
        import cloudinary.uploader
        c = current_app.config
        cloudinary.config(cloud_name=c["CLOUDINARY_CLOUD_NAME"], api_key=c["CLOUDINARY_API_KEY"],
                          api_secret=c["CLOUDINARY_API_SECRET"], secure=True)
        # PDFs are stored as "raw" files so they can be opened directly
        rtype = "raw" if ext == "pdf" else "image"
        public_id = f"{uuid.uuid4().hex}.pdf" if ext == "pdf" else uuid.uuid4().hex
        result = cloudinary.uploader.upload(file, folder=f"portfolio_vault/{folder}",
                                            resource_type=rtype, public_id=public_id)
        return result["secure_url"]

    # --- local development fallback (random file names, saved in static/uploads) ---
    name = f"{uuid.uuid4().hex}_{secure_filename(file.filename)}"
    path = os.path.join(current_app.static_folder, "uploads", name)
    file.save(path)
    return url_for("static", filename=f"uploads/{name}")
