"""
SMART ACADEMIC PORTFOLIO VAULT  -  Flask + MongoDB (Flask-PyMongo)

Flask concepts demonstrated here (see README for the full mapping):
  Flask fundamentals ..... app = Flask(__name__), config, context processors
  URL routing ............ @app.route with GET/POST and dynamic <id>/<username> parts
  Templates / static ..... render_template + Jinja2 inheritance, url_for('static', ...)
  Request / Response ..... request.form/args/files/json, jsonify, make_response, redirect
  Sessions / cookies ..... session[...] for login, set_cookie/delete_cookie for preferences
  Databases / CRUD ....... MongoDB via Flask-PyMongo: insert_one, find, update_one, delete_one
  Email / Web API ........ services/email_service.py and the /api/* JSON routes
"""
import re
import secrets
from datetime import datetime, timezone, timedelta

from bson import ObjectId
from flask import (Flask, request, session, redirect, url_for, render_template,
                   flash, jsonify, make_response, abort, Response)
from markupsafe import Markup
from werkzeug.security import generate_password_hash, check_password_hash

from config import Config
from extensions import mongo, get_db
from services.cloudinary_service import upload_file
from services.email_service import send_email
from services.verification_service import create_verification, qr_png_bytes
from services.pdf_service import (build_portfolio_pdf, normalise_options, SECTIONS, TEMPLATES,
                                  ACCENTS, DEFAULT_OPTIONS)
from utils.auth import login_required, admin_required, api_login_required, current_user
from utils.helpers import to_oid, split_csv, serialize, calculate_score
from utils.validators import (valid_email, valid_username, valid_password, valid_url,
                              valid_date, validate_upload)

# ------------------------------------------------------------------ Flask fundamentals
app = Flask(__name__)
app.config.from_object(Config)
mongo.init_app(app, serverSelectionTimeoutMS=5000)

CATEGORIES = ["Certification", "Internship", "Achievement", "Project",
              "Publication", "Workshop", "Hackathon", "Other"]
PUB_TYPES = ["Research Paper", "Conference Paper", "Journal", "Technical Article"]
ACH_TYPES = ["Hackathon", "Competition", "Award", "Paper Presentation", "Technical Event"]
LEVELS = ["Beginner", "Intermediate", "Advanced"]


def now():
    return datetime.now(timezone.utc)


def ensure_indexes():
    try:
        db = get_db()
        db.users.create_index("email", unique=True)
        db.users.create_index("username", unique=True)
        db.verifications.create_index("code", unique=True)
    except Exception as exc:
        print(f"[warning] Could not reach MongoDB / create indexes: {exc}")


ensure_indexes()


# ------------------------------------------------------------------ template globals
def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


def csrf_field():
    return Markup(f'<input type="hidden" name="csrf_token" value="{csrf_token()}">')


def status_badge(status):
    cls = {"Verified": "bg-success", "Rejected": "bg-danger"}.get(status, "bg-warning text-dark")
    return Markup(f'<span class="badge {cls}">{status or "Pending"}</span>')


app.jinja_env.globals.update(csrf_token=csrf_token, csrf_field=csrf_field, status_badge=status_badge)


@app.context_processor
def inject_globals():
    """Variables available in every template (theme comes from a COOKIE)."""
    theme = request.cookies.get("theme", "light")
    return dict(theme=theme if theme in ("light", "dark") else "light",
                CATEGORIES=CATEGORIES, year_now=datetime.now().year)


@app.before_request
def csrf_protect():
    """Reject form POSTs that do not carry the session's CSRF token (JSON API is exempt)."""
    if request.method == "POST" and not request.path.startswith("/api/"):
        token = session.get("csrf_token")
        if not token or token != request.form.get("csrf_token"):
            flash("Your form expired or was invalid. Please try again.", "danger")
            return redirect(request.referrer or url_for("index"))


# ------------------------------------------------------------------ helpers
def uid():
    return ObjectId(session["user_id"])


def form_get(*names):
    """request.form.get() for several fields, trimmed."""
    return {n: request.form.get(n, "").strip() for n in names}


def owned_or_404(collection, id_str):
    oid = to_oid(id_str)
    item = get_db()[collection].find_one({"_id": oid, "user_id": uid()}) if oid else None
    if not item:
        abort(404)
    return item


def flash_all(errors):
    for e in errors:
        flash(e, "danger")


def attach_status(docs):
    """Add verification status + code to each document (join between two collections)."""
    ids = [d["_id"] for d in docs]
    ver = {v["document_id"]: v for v in get_db().verifications.find({"document_id": {"$in": ids}})}
    for d in docs:
        v = ver.get(d["_id"])
        d["status"] = v["status"] if v else "Pending"
        d["code"] = v["code"] if v else None
    return docs


def build_doc_query(user_id, args):
    """Search + filter using request.args -> MongoDB query."""
    conds = [{"user_id": user_id}]
    search = args.get("search", "").strip()
    if search:
        rx = {"$regex": re.escape(search), "$options": "i"}
        conds.append({"$or": [{"title": rx}, {"organization": rx}, {"description": rx}]})
    if args.get("category"):
        conds.append({"category": args["category"]})
    if args.get("year"):
        conds.append({"issue_date": {"$regex": "^" + re.escape(args["year"])}})
    if args.get("organization"):
        conds.append({"organization": args["organization"]})
    if args.get("skill"):
        conds.append({"skills": {"$regex": "^" + re.escape(args["skill"]) + "$", "$options": "i"}})
    return {"$and": conds}


def portfolio_summary(user):
    """Counts + readiness score for a user."""
    db, u = get_db(), user["_id"]
    counts = {n: db[n].count_documents({"user_id": u})
              for n in ("documents", "projects", "achievements", "publications", "skills")}
    extras = {
        "has_internship": db.documents.count_documents({"user_id": u, "category": "Internship"}) > 0,
        "has_github_project": db.projects.count_documents({"user_id": u, "github_url": {"$nin": ["", None]}}) > 0,
        "docs_without_skills": db.documents.count_documents({"user_id": u, "skills": {"$size": 0}}) > 0,
    }
    score, recs = calculate_score(user, counts, extras)
    return counts, score, recs


def safe_next(target):
    return target if target and target.startswith("/") and not target.startswith("//") else None


def public_portfolio_data(user, owner_view=False):
    """Everything shown on /portfolio/<username>; only public records unless owner."""
    db = get_db()
    flt = {"user_id": user["_id"]}
    if not owner_view:
        flt["is_public"] = True
    docs = attach_status(list(db.documents.find(flt).sort("issue_date", -1)))
    for d in docs:  # private files are never exposed on a public page
        if not d.get("is_public"):
            d["file_url"] = ""
    return dict(
        docs=docs,
        projects=list(db.projects.find(flt).sort("start_date", -1)),
        achievements=list(db.achievements.find(flt).sort("date", -1)),
        publications=list(db.publications.find(flt).sort("date", -1)),
        skills=list(db.skills.find({"user_id": user["_id"]}).sort("name", 1)),
    )


# ================================================================== PUBLIC PAGES
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/about")
def about():
    return render_template("about.html")


# ================================================================== AUTH (forms + sessions)
@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("logged_in"):
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        f = form_get("name", "email", "username")
        f["email"], f["username"] = f["email"].lower(), f["username"].lower()
        password, confirm = request.form.get("password", ""), request.form.get("confirm", "")
        errors = []
        if not f["name"]:
            errors.append("Name is required.")
        if not valid_email(f["email"]):
            errors.append("Enter a valid email address.")
        if not valid_username(f["username"]):
            errors.append("Username: 3-30 characters, lowercase letters, digits or underscore.")
        if not valid_password(password):
            errors.append("Password must be at least 8 characters and contain a letter and a digit.")
        if password != confirm:
            errors.append("Passwords do not match.")
        db = get_db()
        if not errors and db.users.find_one({"$or": [{"email": f["email"]}, {"username": f["username"]}]}):
            errors.append("That email or username is already registered.")
        if errors:
            flash_all(errors)
            return render_template("register.html", form=f)
        db.users.insert_one({  # CREATE
            **f, "password": generate_password_hash(password), "role": "student",
            "phone": "", "college": "", "department": "", "graduation_year": "", "bio": "",
            "github": "", "linkedin": "", "profile_image": "", "resume_url": "",
            "portfolio_public": False, "created_at": now()})
        send_email(f["email"], "Welcome to Smart Academic Portfolio Vault",
                   f"Hi {f['name']},\n\nYour account is ready. Log in and upload your first certificate:\n"
                   f"{app.config['BASE_URL']}/login\n")
        flash("Registration successful! Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html", form={})


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("logged_in"):
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        ident = request.form.get("identifier", "").strip().lower()
        user = get_db().users.find_one({"$or": [{"email": ident}, {"username": ident}]})
        if user and check_password_hash(user["password"], request.form.get("password", "")):
            session.clear()
            session.permanent = True
            session["logged_in"] = True
            session["user_id"] = str(user["_id"])
            session["username"] = user["username"]
            session["role"] = user.get("role", "student")
            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(safe_next(request.args.get("next")) or url_for("dashboard"))
        flash("Invalid email/username or password.", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["GET", "POST"])
def logout():
    session.clear()  # removes every key stored in the signed session cookie
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


# ================================================================== DASHBOARD + PROFILE
@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    if not user:
        session.clear()
        return redirect(url_for("login"))
    counts, score, recs = portfolio_summary(user)
    recent = attach_status(list(get_db().documents.find({"user_id": user["_id"]}).sort("created_at", -1).limit(5)))
    return render_template("dashboard.html", user=user, counts=counts, score=score,
                           recs=recs[:5], recent=recent)


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user = current_user()
    if request.method == "POST":
        f = form_get("name", "phone", "college", "department", "graduation_year", "bio", "github", "linkedin")
        errors = []
        if not f["name"]:
            errors.append("Name is required.")
        if f["graduation_year"] and not re.match(r"^(19|20)\d{2}$", f["graduation_year"]):
            errors.append("Graduation year must look like 2027.")
        for field in ("github", "linkedin"):
            if not valid_url(f[field]):
                errors.append(f"{field.title()} link must start with http:// or https://")
        img, resume = request.files.get("profile_image"), request.files.get("resume")
        for err in (validate_upload(img, app.config["ALLOWED_IMG_EXT"]),
                    validate_upload(resume, {"pdf"})):
            if err:
                errors.append(err)
        if errors:
            flash_all(errors)
            return render_template("profile.html", user={**user, **f})
        if img and img.filename:
            f["profile_image"] = upload_file(img, "profiles")
        if resume and resume.filename:
            f["resume_url"] = upload_file(resume, "resumes")
        get_db().users.update_one({"_id": user["_id"]}, {"$set": f})  # UPDATE
        flash("Profile updated.", "success")
        return redirect(url_for("profile"))
    return render_template("profile.html", user=user)


# ================================================================== DOCUMENTS (CRUD)
def read_document_form():
    data = form_get("title", "category", "organization", "issue_date", "expiry_date", "description")
    data["skills"] = split_csv(request.form.get("skills", ""))
    data["is_public"] = request.form.get("is_public") == "on"
    errors = []
    if not data["title"]:
        errors.append("Title is required.")
    if data["category"] not in CATEGORIES:
        errors.append("Choose a valid category.")
    if not data["organization"]:
        errors.append("Organization is required.")
    if not valid_date(data["issue_date"]):
        errors.append("Issue date is required.")
    if data["expiry_date"] and not valid_date(data["expiry_date"]):
        errors.append("Expiry date is invalid.")
    return data, errors


@app.route("/documents")
@login_required
def documents():
    db = get_db()
    docs = attach_status(list(db.documents.find(build_doc_query(uid(), request.args)).sort("issue_date", -1)))
    mine = list(db.documents.find({"user_id": uid()}, {"organization": 1, "issue_date": 1}))
    orgs = sorted({d["organization"] for d in mine})
    years = sorted({d["issue_date"][:4] for d in mine}, reverse=True)
    skills = sorted(s["name"] for s in db.skills.find({"user_id": uid()}))
    view = request.cookies.get("view", "table")
    resp = make_response(render_template("documents.html", docs=docs, orgs=orgs, years=years,
                                         skills=skills, view=view, args=request.args))
    if request.args.get("category"):  # COOKIE: remember the last selected category
        resp.set_cookie("last_category", request.args["category"], max_age=30 * 86400, samesite="Lax")
    return resp


@app.route("/documents/add", methods=["GET", "POST"])
@login_required
def add_document():
    skills = [s["name"] for s in get_db().skills.find({"user_id": uid()})]
    if request.method == "POST":
        data, errors = read_document_form()
        file = request.files.get("certificate")
        err = validate_upload(file, app.config["ALLOWED_DOC_EXT"], required=True)
        if err:
            errors.append(err)
        if errors:
            flash_all(errors)
            return render_template("add_document.html", doc=data, skill_options=skills)
        db = get_db()
        data["file_url"] = upload_file(file, "documents")
        data.update(user_id=uid(), created_at=now())
        doc_id = db.documents.insert_one(data).inserted_id  # CREATE
        code = create_verification(db, doc_id, uid())
        user = current_user()
        send_email(user["email"], f"Certificate uploaded: {data['title']}",
                   f"Hi {user['name']},\n\n'{data['title']}' was added to your vault.\n"
                   f"Verification code: {code}\nVerify page: {app.config['BASE_URL']}/verify/{code}\n")
        flash(f"Document saved. Verification code: {code}", "success")
        return redirect(url_for("documents"))
    return render_template("add_document.html", doc={"skills": []}, skill_options=skills)


@app.route("/documents/edit/<id>", methods=["GET", "POST"])
@login_required
def edit_document(id):
    doc = owned_or_404("documents", id)
    skills = [s["name"] for s in get_db().skills.find({"user_id": uid()})]
    if request.method == "POST":
        data, errors = read_document_form()
        file = request.files.get("certificate")
        err = validate_upload(file, app.config["ALLOWED_DOC_EXT"])
        if err:
            errors.append(err)
        if errors:
            flash_all(errors)
            return render_template("edit_document.html", doc={**doc, **data}, skill_options=skills)
        if file and file.filename:
            data["file_url"] = upload_file(file, "documents")
        get_db().documents.update_one({"_id": doc["_id"]}, {"$set": data})  # UPDATE
        flash("Document updated.", "success")
        return redirect(url_for("documents"))
    return render_template("edit_document.html", doc=doc, skill_options=skills)


@app.route("/documents/delete/<id>", methods=["POST"])
@login_required
def delete_document(id):
    doc = owned_or_404("documents", id)
    get_db().documents.delete_one({"_id": doc["_id"]})  # DELETE
    get_db().verifications.delete_many({"document_id": doc["_id"]})
    flash("Document deleted.", "info")
    return redirect(url_for("documents"))


@app.route("/documents/qr/<id>")
@login_required
def document_qr(id):
    """Response object demo: return raw PNG bytes with an image mimetype."""
    doc = owned_or_404("documents", id)
    v = get_db().verifications.find_one({"document_id": doc["_id"]})
    if not v:
        abort(404)
    return Response(qr_png_bytes(f"{app.config['BASE_URL']}/verify/{v['code']}"), mimetype="image/png")


# ================================================================== PROJECTS (CRUD)
def read_project_form():
    data = form_get("name", "description", "github_url", "demo_url", "start_date", "end_date")
    data["technologies"] = split_csv(request.form.get("technologies", ""))
    data["skills"] = split_csv(request.form.get("skills", ""))
    data["is_public"] = request.form.get("is_public") == "on"
    errors = []
    if not data["name"]:
        errors.append("Project name is required.")
    if not data["description"]:
        errors.append("Description is required.")
    for f in ("github_url", "demo_url"):
        if not valid_url(data[f]):
            errors.append(f"{f.replace('_', ' ').title()} must start with http:// or https://")
    for f in ("start_date", "end_date"):
        if data[f] and not valid_date(data[f]):
            errors.append(f"{f.replace('_', ' ').title()} is invalid.")
    img = request.files.get("project_image")
    err = validate_upload(img, app.config["ALLOWED_IMG_EXT"])
    if err:
        errors.append(err)
    return data, errors, img


@app.route("/projects")
@login_required
def projects():
    items = list(get_db().projects.find({"user_id": uid()}).sort("start_date", -1))
    return render_template("projects.html", projects=items)


@app.route("/projects/add", methods=["GET", "POST"])
@login_required
def add_project():
    if request.method == "POST":
        data, errors, img = read_project_form()
        if errors:
            flash_all(errors)
            return render_template("add_project.html", project=data, editing=False)
        data["image_url"] = upload_file(img, "projects") if img and img.filename else ""
        data.update(user_id=uid(), created_at=now())
        get_db().projects.insert_one(data)
        flash("Project added.", "success")
        return redirect(url_for("projects"))
    return render_template("add_project.html", project={"technologies": [], "skills": []}, editing=False)


@app.route("/projects/edit/<id>", methods=["GET", "POST"])
@login_required
def edit_project(id):
    project = owned_or_404("projects", id)
    if request.method == "POST":
        data, errors, img = read_project_form()
        if errors:
            flash_all(errors)
            return render_template("add_project.html", project={**project, **data}, editing=True)
        if img and img.filename:
            data["image_url"] = upload_file(img, "projects")
        get_db().projects.update_one({"_id": project["_id"]}, {"$set": data})
        flash("Project updated.", "success")
        return redirect(url_for("projects"))
    return render_template("add_project.html", project=project, editing=True)


@app.route("/projects/delete/<id>", methods=["POST"])
@login_required
def delete_project(id):
    project = owned_or_404("projects", id)
    get_db().projects.delete_one({"_id": project["_id"]})
    flash("Project deleted.", "info")
    return redirect(url_for("projects"))


# ================================================================== ACHIEVEMENTS (CRUD, modal forms)
def read_simple_form(fields, required, file_key, allowed, url_key):
    data = form_get(*fields)
    data["is_public"] = request.form.get("is_public") == "on"
    errors = [f"{f.replace('_', ' ').title()} is required." for f in required if not data[f]]
    if data.get("date") and not valid_date(data["date"]):
        errors.append("Date is invalid.")
    if "link" in data and not valid_url(data["link"]):
        errors.append("Link must start with http:// or https://")
    file = request.files.get(file_key)
    err = validate_upload(file, allowed)
    if err:
        errors.append(err)
    if not errors and file and file.filename:
        data[url_key] = upload_file(file, "evidence")
    return data, errors


@app.route("/achievements")
@login_required
def achievements():
    items = list(get_db().achievements.find({"user_id": uid()}).sort("date", -1))
    return render_template("achievements.html", items=items, types=ACH_TYPES)


@app.route("/achievements/add", methods=["GET", "POST"])
@login_required
def add_achievement():
    if request.method == "POST":
        data, errors = read_simple_form(("title", "type", "organization", "date", "description"),
                                        ("title", "organization", "date"), "evidence",
                                        app.config["ALLOWED_DOC_EXT"], "evidence_url")
        if errors:
            flash_all(errors)
        else:
            data.setdefault("evidence_url", "")
            data.update(user_id=uid(), created_at=now())
            get_db().achievements.insert_one(data)
            flash("Achievement added.", "success")
    return redirect(url_for("achievements"))


@app.route("/achievements/edit/<id>", methods=["POST"])
@login_required
def edit_achievement(id):
    item = owned_or_404("achievements", id)
    data, errors = read_simple_form(("title", "type", "organization", "date", "description"),
                                    ("title", "organization", "date"), "evidence",
                                    app.config["ALLOWED_DOC_EXT"], "evidence_url")
    if errors:
        flash_all(errors)
    else:
        get_db().achievements.update_one({"_id": item["_id"]}, {"$set": data})
        flash("Achievement updated.", "success")
    return redirect(url_for("achievements"))


@app.route("/achievements/delete/<id>", methods=["POST"])
@login_required
def delete_achievement(id):
    item = owned_or_404("achievements", id)
    get_db().achievements.delete_one({"_id": item["_id"]})
    flash("Achievement deleted.", "info")
    return redirect(url_for("achievements"))


# ================================================================== PUBLICATIONS (CRUD, modal forms)
PUB_FIELDS = ("title", "authors", "type", "venue", "date", "link", "description")


@app.route("/publications")
@login_required
def publications():
    items = list(get_db().publications.find({"user_id": uid()}).sort("date", -1))
    return render_template("publications.html", items=items, types=PUB_TYPES)


@app.route("/publications/add", methods=["GET", "POST"])
@login_required
def add_publication():
    if request.method == "POST":
        data, errors = read_simple_form(PUB_FIELDS, ("title", "authors", "date"), "pdf", {"pdf"}, "pdf_url")
        if errors:
            flash_all(errors)
        else:
            data.setdefault("pdf_url", "")
            data.update(user_id=uid(), created_at=now())
            get_db().publications.insert_one(data)
            flash("Publication added.", "success")
    return redirect(url_for("publications"))


@app.route("/publications/edit/<id>", methods=["POST"])
@login_required
def edit_publication(id):
    item = owned_or_404("publications", id)
    data, errors = read_simple_form(PUB_FIELDS, ("title", "authors", "date"), "pdf", {"pdf"}, "pdf_url")
    if errors:
        flash_all(errors)
    else:
        get_db().publications.update_one({"_id": item["_id"]}, {"$set": data})
        flash("Publication updated.", "success")
    return redirect(url_for("publications"))


@app.route("/publications/delete/<id>", methods=["POST"])
@login_required
def delete_publication(id):
    item = owned_or_404("publications", id)
    get_db().publications.delete_one({"_id": item["_id"]})
    flash("Publication deleted.", "info")
    return redirect(url_for("publications"))


# ================================================================== SKILLS (CRUD)
@app.route("/skills", methods=["GET", "POST"])
@login_required
def skills():
    db = get_db()
    if request.method == "POST":
        name, level = request.form.get("name", "").strip(), request.form.get("level", "Intermediate")
        if not name or len(name) > 40:
            flash("Enter a skill name (up to 40 characters).", "danger")
        elif level not in LEVELS:
            flash("Choose a valid level.", "danger")
        elif db.skills.find_one({"user_id": uid(), "name": {"$regex": "^" + re.escape(name) + "$", "$options": "i"}}):
            flash(f"'{name}' is already in your skills.", "warning")
        else:
            db.skills.insert_one({"user_id": uid(), "name": name, "level": level, "created_at": now()})
            flash(f"Skill '{name}' added.", "success")
        return redirect(url_for("skills"))
    items = list(db.skills.find({"user_id": uid()}).sort("name", 1))
    return render_template("skills.html", items=items, levels=LEVELS)


@app.route("/skills/delete/<id>", methods=["POST"])
@login_required
def delete_skill(id):
    item = owned_or_404("skills", id)
    get_db().skills.delete_one({"_id": item["_id"]})
    flash("Skill removed.", "info")
    return redirect(url_for("skills"))


# ================================================================== PUBLIC PORTFOLIO + VERIFICATION
@app.route("/portfolio/<username>")
def portfolio(username):
    user = get_db().users.find_one({"username": username.lower()})
    if not user:
        abort(404)
    owner = session.get("user_id") == str(user["_id"])
    if not user.get("portfolio_public") and not owner:
        return render_template("portfolio.html", owner_user=user, private=True), 403
    if not owner:  # count visits from other people only
        get_db().users.update_one({"_id": user["_id"]}, {"$inc": {"portfolio_views": 1}})
    data = public_portfolio_data(user, owner_view=False)
    opts = normalise_options(user.get("portfolio_options"))
    categories = sorted({d["category"] for d in data["docs"] if d.get("category")})
    return render_template("portfolio.html", owner_user=user, private=False, owner=owner,
                           opts=opts, categories=categories,
                           portfolio_url=f"{app.config['BASE_URL']}/portfolio/{user['username']}", **data)


@app.route("/portfolio/generate", methods=["POST"])
@login_required
def generate_portfolio():
    """Publish the portfolio, then send the owner to the builder (customise + download PDF)."""
    get_db().users.update_one({"_id": uid()}, {"$set": {"portfolio_public": True}})
    flash("Your portfolio is live. Customise it below and download it as a PDF.", "success")
    return redirect(url_for("portfolio_builder"))


def _options_from_form(form):
    return normalise_options({
        "template": form.get("template"), "accent": form.get("accent"),
        "sections": form.getlist("sections"),
        "show_qr": form.get("show_qr") == "on", "show_contact": form.get("show_contact") == "on",
        "show_credential_ids": form.get("show_credential_ids") == "on",
        "show_links": form.get("show_links") == "on",
    })


@app.route("/portfolio/builder", methods=["GET", "POST"])
@login_required
def portfolio_builder():
    """Choose what goes into the portfolio PDF, then preview or download it."""
    user = current_user()
    if request.method == "POST":
        opts = _options_from_form(request.form)
        get_db().users.update_one({"_id": user["_id"]}, {"$set": {"portfolio_options": opts}})
        flash("Portfolio design saved.", "success")
        return redirect(url_for("portfolio_builder"))
    counts, score, _ = portfolio_summary(user)
    return render_template("portfolio_builder.html", user=user, counts=counts, score=score,
                           opts=normalise_options(user.get("portfolio_options")),
                           SECTIONS=SECTIONS, TEMPLATES=TEMPLATES, ACCENTS=ACCENTS)


@app.route("/portfolio/<username>/pdf")
def portfolio_pdf(username):
    """Download the portfolio as a PDF. Public portfolios: anyone. Private: owner only."""
    user = get_db().users.find_one({"username": username.lower()})
    if not user:
        abort(404)
    owner = session.get("user_id") == str(user["_id"])
    if not user.get("portfolio_public") and not owner:
        abort(403)
    opts = normalise_options(user.get("portfolio_options"))
    if owner and request.args.get("preview") == "1":  # live preview from the builder (unsaved options)
        opts = normalise_options({
            "template": request.args.get("template"), "accent": request.args.get("accent"),
            "sections": request.args.getlist("sections"),
            "show_qr": request.args.get("show_qr") == "on", "show_contact": request.args.get("show_contact") == "on",
            "show_credential_ids": request.args.get("show_credential_ids") == "on",
            "show_links": request.args.get("show_links") == "on"})
    data = public_portfolio_data(user, owner_view=False)  # public records only, never private files
    pdf = build_portfolio_pdf(user, data, opts, app.config["BASE_URL"])
    if not owner:
        get_db().users.update_one({"_id": user["_id"]}, {"$inc": {"pdf_downloads": 1}})
    inline = request.args.get("inline") == "1"
    resp = make_response(pdf)
    resp.headers["Content-Type"] = "application/pdf"
    fname = re.sub(r"[^A-Za-z0-9_-]+", "_", user["name"]) + "_Portfolio.pdf"
    resp.headers["Content-Disposition"] = f'{"inline" if inline else "attachment"}; filename="{fname}"'
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/portfolio/<username>/qr.png")
def portfolio_qr(username):
    user = get_db().users.find_one({"username": username.lower()})
    if not user:
        abort(404)
    return Response(qr_png_bytes(f"{app.config['BASE_URL']}/portfolio/{user['username']}"), mimetype="image/png")


@app.route("/portfolio/email-pdf", methods=["POST"])
@login_required
def email_portfolio_pdf():
    to = request.form.get("recipient", "").strip()
    user = current_user()
    if not valid_email(to):
        flash("Enter a valid recipient email.", "danger")
    else:
        data = public_portfolio_data(user, owner_view=False)
        pdf = build_portfolio_pdf(user, data, normalise_options(user.get("portfolio_options")), app.config["BASE_URL"])
        link = f"{app.config['BASE_URL']}/portfolio/{user['username']}"
        sent = send_email(to, f"{user['name']} - Academic Portfolio (PDF)",
                          f"{user['name']} sent you their academic portfolio. PDF attached.\nOnline version: {link}\n",
                          attachments=[(f"{user['name']}_Portfolio.pdf", pdf, "application/pdf")])
        flash("Portfolio PDF emailed." if sent else
              "SMTP is not configured, so the email was printed in the server console.", "success" if sent else "info")
    return redirect(url_for("portfolio_builder"))


@app.route("/portfolio/share", methods=["POST"])
@login_required
def share_portfolio():
    to = request.form.get("recipient", "").strip()
    user = current_user()
    if not valid_email(to):
        flash("Enter a valid recipient email.", "danger")
    elif not user.get("portfolio_public"):
        flash("Make your portfolio public first (Settings).", "warning")
    else:
        link = f"{app.config['BASE_URL']}/portfolio/{user['username']}"
        sent = send_email(to, f"{user['name']} shared their academic portfolio",
                          f"{user['name']} invites you to view their verified academic portfolio:\n{link}\n")
        flash("Portfolio link emailed." if sent else
              "SMTP is not configured, so the email was printed in the server console.", "success" if sent else "info")
    return redirect(url_for("settings"))


@app.route("/verify/<code>")
def verify(code):
    db = get_db()
    v = db.verifications.find_one({"code": code.upper()})
    if not v:
        return render_template("verification.html", found=False, code=code), 404
    doc = db.documents.find_one({"_id": v["document_id"]})
    student = db.users.find_one({"_id": v["user_id"]})
    if not doc or not student:
        return render_template("verification.html", found=False, code=code), 404
    url = f"{app.config['BASE_URL']}/verify/{v['code']}"
    return render_template("verification.html", found=True, v=v, doc=doc, student=student, code=v["code"],
                           qr_url=url_for("verify_qr", code=v["code"]))


@app.route("/certificate/<code>")
def view_certificate(code):
    """Show the certificate itself (no verification status). Public records only, unless owner."""
    db = get_db()
    v = db.verifications.find_one({"code": code.upper()})
    doc = db.documents.find_one({"_id": v["document_id"]}) if v else None
    student = db.users.find_one({"_id": doc["user_id"]}) if doc else None
    if not doc or not student:
        abort(404)
    owner = session.get("user_id") == str(student["_id"])
    if not owner and not (doc.get("is_public") and student.get("portfolio_public")):
        abort(403)
    if doc.get("file_url"):
        return redirect(doc["file_url"])
    return render_template("certificate.html", doc=doc, student=student)


@app.route("/verify/<code>/qr.png")
def verify_qr(code):
    v = get_db().verifications.find_one({"code": code.upper()})
    if not v:
        abort(404)
    return Response(qr_png_bytes(f"{app.config['BASE_URL']}/verify/{v['code']}"), mimetype="image/png")


# ================================================================== SETTINGS + COOKIES
@app.route("/settings")
@login_required
def settings():
    return render_template("settings.html", user=current_user(), cookies=request.cookies)


@app.route("/settings/preferences", methods=["POST"])
@login_required
def save_preferences():
    """COOKIES: store non-sensitive UI preferences in the browser."""
    theme = request.form.get("theme", "light")
    view = request.form.get("view", "table")
    remember = request.form.get("remember") == "on"
    theme = theme if theme in ("light", "dark") else "light"
    view = view if view in ("table", "cards") else "table"
    resp = make_response(redirect(url_for("settings")))
    age = 60 * 60 * 24 * 30 if remember else None  # None = session cookie (deleted on browser close)
    resp.set_cookie("theme", theme, max_age=age, samesite="Lax", httponly=True)
    resp.set_cookie("view", view, max_age=age, samesite="Lax", httponly=True)
    flash("Preferences saved in cookies." if remember else "Preferences saved for this browser session.", "success")
    return resp


@app.route("/settings/preferences/clear", methods=["POST"])
@login_required
def clear_preferences():
    resp = make_response(redirect(url_for("settings")))
    for name in ("theme", "view", "last_category"):
        resp.delete_cookie(name)
    flash("Preference cookies cleared.", "info")
    return resp


@app.route("/settings/visibility", methods=["POST"])
@login_required
def set_visibility():
    public = request.form.get("portfolio_public") == "on"
    get_db().users.update_one({"_id": uid()}, {"$set": {"portfolio_public": public}})
    flash("Portfolio is now public." if public else "Portfolio is now private.", "success")
    return redirect(url_for("settings"))


@app.route("/settings/password", methods=["POST"])
@login_required
def change_password():
    user = current_user()
    old, new = request.form.get("old_password", ""), request.form.get("new_password", "")
    if not check_password_hash(user["password"], old):
        flash("Current password is incorrect.", "danger")
    elif not valid_password(new):
        flash("New password must be at least 8 characters with a letter and a digit.", "danger")
    else:
        get_db().users.update_one({"_id": user["_id"]}, {"$set": {"password": generate_password_hash(new)}})
        flash("Password changed.", "success")
    return redirect(url_for("settings"))


# ================================================================== ADMIN (verify certificates, reminders)
@app.route("/admin")
@admin_required
def admin():
    db = get_db()
    rows = []
    for v in db.verifications.find().sort("created_at", -1).limit(100):
        doc = db.documents.find_one({"_id": v["document_id"]})
        student = db.users.find_one({"_id": v["user_id"]})
        if doc and student:
            rows.append(dict(v=v, doc=doc, student=student))
    return render_template("admin.html", rows=rows)


@app.route("/admin/verify/<code>", methods=["POST"])
@admin_required
def admin_verify(code):
    db = get_db()
    v = db.verifications.find_one({"code": code})
    action = request.form.get("action")
    if not v or action not in ("approve", "reject"):
        abort(400)
    status = "Verified" if action == "approve" else "Rejected"
    db.verifications.update_one({"_id": v["_id"]}, {"$set": {"status": status, "verified_at": now()}})
    doc, student = db.documents.find_one({"_id": v["document_id"]}), db.users.find_one({"_id": v["user_id"]})
    send_email(student["email"], f"Certificate {status.lower()}: {doc['title']}",
               f"Hi {student['name']},\n\nYour certificate '{doc['title']}' is now marked {status}.\n"
               f"{app.config['BASE_URL']}/verify/{code}\n")
    flash(f"{code} marked {status}.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/reminders", methods=["POST"])
@admin_required
def admin_reminders():
    """Email students whose certificates expire within the next 30 days."""
    db = get_db()
    today = datetime.now().date()
    start, end = today.isoformat(), (today + timedelta(days=30)).isoformat()
    sent = 0
    for d in db.documents.find({"expiry_date": {"$gte": start, "$lte": end}}):
        u = db.users.find_one({"_id": d["user_id"]})
        if u:
            send_email(u["email"], f"Certificate expiring soon: {d['title']}",
                       f"Hi {u['name']},\n\n'{d['title']}' expires on {d['expiry_date']}. Consider renewing it.\n")
            sent += 1
    flash(f"{sent} expiry reminder(s) processed.", "info")
    return redirect(url_for("admin"))


# ================================================================== WEB API (JSON)
def api(success, message, data=None, status=200):
    return jsonify(success=success, message=message, data=serialize(data)), status


def json_body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else None


@app.route("/api/documents", methods=["GET"])
@api_login_required
def api_documents():
    docs = attach_status(list(get_db().documents.find(build_doc_query(uid(), request.args)).sort("created_at", -1)))
    return api(True, "Documents retrieved successfully", docs)


@app.route("/api/documents", methods=["POST"])
@api_login_required
def api_create_document():
    body = json_body()
    if body is None:
        return api(False, "Send a JSON body (Content-Type: application/json)", status=400)
    data = {k: str(body.get(k, "")).strip() for k in
            ("title", "category", "organization", "issue_date", "expiry_date", "description", "file_url")}
    skills = body.get("skills", [])
    data["skills"] = split_csv(",".join(skills)) if isinstance(skills, list) else split_csv(str(skills))
    data["is_public"] = bool(body.get("is_public", False))
    if not data["title"] or data["category"] not in CATEGORIES or not data["organization"] or not valid_date(data["issue_date"]):
        return api(False, "title, category, organization and issue_date (YYYY-MM-DD) are required", status=400)
    data.update(user_id=uid(), created_at=now())
    doc_id = get_db().documents.insert_one(data).inserted_id
    code = create_verification(get_db(), doc_id, uid())
    data["_id"], data["code"] = doc_id, code
    return api(True, "Document created successfully", data, 201)


@app.route("/api/documents/<id>", methods=["PUT"])
@api_login_required
def api_update_document(id):
    oid, body = to_oid(id), json_body()
    if body is None:
        return api(False, "Send a JSON body", status=400)
    allowed = ("title", "category", "organization", "issue_date", "expiry_date", "description", "file_url")
    changes = {k: str(body[k]).strip() for k in allowed if k in body}
    if "skills" in body and isinstance(body["skills"], list):
        changes["skills"] = split_csv(",".join(body["skills"]))
    if "is_public" in body:
        changes["is_public"] = bool(body["is_public"])
    if changes.get("category") and changes["category"] not in CATEGORIES:
        return api(False, "Invalid category", status=400)
    if not oid or not changes:
        return api(False, "Nothing to update", status=400)
    res = get_db().documents.update_one({"_id": oid, "user_id": uid()}, {"$set": changes})
    if not res.matched_count:
        return api(False, "Document not found", status=404)
    return api(True, "Document updated successfully", get_db().documents.find_one({"_id": oid}))


@app.route("/api/documents/<id>", methods=["DELETE"])
@api_login_required
def api_delete_document(id):
    oid = to_oid(id)
    res = get_db().documents.delete_one({"_id": oid, "user_id": uid()}) if oid else None
    if not res or not res.deleted_count:
        return api(False, "Document not found", status=404)
    get_db().verifications.delete_many({"document_id": oid})
    return api(True, "Document deleted successfully")


@app.route("/api/projects", methods=["GET"])
@api_login_required
def api_projects():
    return api(True, "Projects retrieved successfully", list(get_db().projects.find({"user_id": uid()})))


@app.route("/api/projects", methods=["POST"])
@api_login_required
def api_create_project():
    body = json_body()
    if body is None or not str(body.get("name", "")).strip() or not str(body.get("description", "")).strip():
        return api(False, "name and description are required (JSON body)", status=400)
    data = {k: str(body.get(k, "")).strip() for k in
            ("name", "description", "github_url", "demo_url", "start_date", "end_date")}
    for k in ("technologies", "skills"):
        v = body.get(k, [])
        data[k] = split_csv(",".join(v)) if isinstance(v, list) else split_csv(str(v))
    data.update(image_url="", is_public=bool(body.get("is_public", False)), user_id=uid(), created_at=now())
    data["_id"] = get_db().projects.insert_one(data).inserted_id
    return api(True, "Project created successfully", data, 201)


@app.route("/api/skills")
@api_login_required
def api_skills():
    return api(True, "Skills retrieved successfully", list(get_db().skills.find({"user_id": uid()})))


@app.route("/api/score")
@api_login_required
def api_score():
    counts, score, recs = portfolio_summary(current_user())
    return api(True, "Score calculated", {"score": score, "counts": counts, "recommendations": recs})


@app.route("/api/portfolio/<username>")
def api_portfolio(username):
    user = get_db().users.find_one({"username": username.lower()})
    if not user or not user.get("portfolio_public"):
        return api(False, "Portfolio not found or private", status=404)
    d = public_portfolio_data(user)
    profile_ = {k: user.get(k, "") for k in ("name", "username", "college", "department",
                                             "graduation_year", "bio", "github", "linkedin")}
    return api(True, "Portfolio retrieved successfully", {"profile": profile_, **d})


@app.route("/api/verify/<code>")
def api_verify(code):
    db = get_db()
    v = db.verifications.find_one({"code": code.upper()})
    doc = db.documents.find_one({"_id": v["document_id"]}) if v else None
    student = db.users.find_one({"_id": v["user_id"]}) if v else None
    if not doc or not student:
        return api(False, "Verification code not found", status=404)
    return api(True, "Verification record found", {
        "code": v["code"], "status": v["status"], "title": doc["title"], "student": student["name"],
        "organization": doc["organization"], "issue_date": doc["issue_date"], "category": doc["category"]})


# ================================================================== ERRORS
@app.errorhandler(404)
def not_found(_e):
    if request.path.startswith("/api/"):
        return api(False, "Resource not found", status=404)
    return render_template("error.html", code=404, message="We couldn't find that page."), 404


@app.errorhandler(403)
def forbidden(_e):
    return render_template("error.html", code=403, message="You don't have access to this page."), 403


@app.errorhandler(413)
def too_large(_e):
    flash("Upload too large. The maximum request size is 5 MB.", "danger")
    return redirect(request.referrer or url_for("dashboard"))


@app.errorhandler(500)
def server_error(_e):
    return render_template("error.html", code=500, message="Something went wrong on our side."), 500


# ================================================================== DEMO DATA
def seed_demo():
    """Create demo + admin accounts with sample data (clearly marked as demo)."""
    db = get_db()
    old = db.users.find_one({"email": "demo@student.com"})
    if old:
        for coll in ("documents", "projects", "achievements", "publications", "skills", "verifications"):
            db[coll].delete_many({"user_id": old["_id"]})
        db.users.delete_one({"_id": old["_id"]})
    if not db.users.find_one({"email": "admin@vault.com"}):
        db.users.insert_one({"name": "Vault Admin", "email": "admin@vault.com", "username": "admin",
                             "password": generate_password_hash("Admin@123"), "role": "admin",
                             "created_at": now(), "portfolio_public": False})
    u = db.users.insert_one({
        "name": "Demo Student", "email": "demo@student.com", "username": "demo_student",
        "password": generate_password_hash("Demo@123"), "role": "student", "phone": "+91 90000 00000",
        "college": "Demo Institute of Technology", "department": "Computer Science", "graduation_year": "2027",
        "bio": "DEMO DATA: Final-year CS student who loves building web apps with Flask and MongoDB.",
        "github": "https://github.com/demo-student", "linkedin": "https://linkedin.com/in/demo-student",
        "profile_image": "", "resume_url": "", "portfolio_public": True, "demo": True, "created_at": now(),
    }).inserted_id
    docs = [
        ("Python for Everybody", "Certification", "Coursera", "2025-03-14", ["Python"], "Verified"),
        ("Flask Web Development", "Workshop", "IIT Bombay Spoken Tutorial", "2025-08-02", ["Flask", "HTML"], "Verified"),
        ("Smart India Hackathon Participation", "Hackathon", "AICTE", "2025-12-20", ["JavaScript"], "Pending"),
    ]
    for title, cat, org, date, sk, status in docs:
        did = db.documents.insert_one({
            "title": title, "category": cat, "organization": org, "issue_date": date, "expiry_date": "",
            "description": "DEMO DATA - sample certificate without an uploaded file.", "skills": sk,
            "file_url": "", "is_public": True, "user_id": u, "created_at": now()}).inserted_id
        create_verification(db, did, u, status)
    db.projects.insert_many([
        {"name": "Campus Event Tracker", "description": "DEMO DATA: Flask + MongoDB app to track campus events.",
         "technologies": ["Flask", "MongoDB", "Bootstrap"], "github_url": "https://github.com/demo-student/event-tracker",
         "demo_url": "", "start_date": "2025-01-10", "end_date": "2025-04-30", "image_url": "",
         "skills": ["Flask", "MongoDB"], "is_public": True, "user_id": u, "created_at": now()},
        {"name": "ML Marks Predictor", "description": "DEMO DATA: Predicts exam scores using scikit-learn.",
         "technologies": ["Python", "scikit-learn"], "github_url": "https://github.com/demo-student/marks-predictor",
         "demo_url": "", "start_date": "2025-05-01", "end_date": "2025-07-15", "image_url": "",
         "skills": ["Machine Learning", "Python"], "is_public": True, "user_id": u, "created_at": now()}])
    db.achievements.insert_many([
        {"title": "Hackathon Finalist", "type": "Hackathon", "organization": "Smart India Hackathon",
         "date": "2025-12-20", "description": "DEMO DATA: Reached the national finals.", "evidence_url": "",
         "is_public": True, "user_id": u, "created_at": now()},
        {"title": "Best Paper Presentation", "type": "Paper Presentation", "organization": "TechFest 2025",
         "date": "2025-10-05", "description": "DEMO DATA: Presented a paper on NoSQL design.", "evidence_url": "",
         "is_public": True, "user_id": u, "created_at": now()}])
    db.publications.insert_one({
        "title": "A Study of NoSQL Databases for Student Portals", "authors": "Demo Student, Prof. A. Guide",
        "type": "Conference Paper", "venue": "National Conference on Computing", "date": "2025-11-12",
        "link": "", "description": "DEMO DATA: Compares MongoDB with relational databases.", "pdf_url": "",
        "is_public": True, "user_id": u, "created_at": now()})
    db.skills.insert_many([{"user_id": u, "name": n, "level": lv, "created_at": now()} for n, lv in
                           [("Python", "Advanced"), ("Flask", "Intermediate"), ("MongoDB", "Intermediate"),
                            ("HTML", "Advanced"), ("CSS", "Intermediate"), ("JavaScript", "Intermediate")]])


@app.route("/seed-demo", methods=["POST"])
def seed_demo_route():
    if not app.config["ALLOW_DEMO_SEED"]:
        abort(404)
    seed_demo()
    flash("Demo data loaded. Log in with demo@student.com / Demo@123 (admin: admin@vault.com / Admin@123).", "success")
    return redirect(url_for("login"))


@app.cli.command("seed-demo")
def seed_demo_cli():
    """flask --app app seed-demo"""
    seed_demo()
    print("Demo data created: demo@student.com / Demo@123  |  admin@vault.com / Admin@123")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
