# Smart Academic Portfolio Vault

A Flask + MongoDB web application where students store, organise, verify and showcase certificates, projects, achievements, internships, publications and skills. Built for the **Web Frameworks using Python Flask** syllabus.

## Problem statement
Certificates, project reports, internship letters and publications are scattered across folders, email and cloud drives. Students cannot easily prove or present them.

## Objectives
Centralise records; let students search/filter them; verify certificates with a QR code; track portfolio completeness; publish a shareable public portfolio; notify users by email.

## Features
Register/login (sessions) | profile | documents (upload to Cloudinary) | projects | achievements | publications | skills | search & filter | **Portfolio Readiness Score** | **QR certificate verification** | **email notifications** | public portfolio | JSON Web API | cookie preferences (theme, view) | admin verification screen | demo data.

## Technology stack
Python, Flask, Flask-PyMongo/PyMongo (MongoDB), Jinja2, Bootstrap 5, vanilla JavaScript, Werkzeug password hashing, Cloudinary, qrcode + Pillow, smtplib. No Docker, no Django, no React, no SQL database.

## Project structure
```
smart-academic-portfolio-vault/
├── app.py              # Flask app: all routes (pages + /api/*), seed data
├── config.py           # settings read from .env
├── extensions.py       # Flask-PyMongo object + get_db()
├── requirements.txt  .env.example  README.md
├── templates/          # Jinja2 pages (base.html + page templates + small partials)
├── static/css/style.css   static/js/{main,forms,dashboard}.js   static/images  static/uploads (local fallback)
├── services/           # cloudinary_service.py, email_service.py, verification_service.py, pdf_service.py
└── utils/              # auth.py (login_required), validators.py, helpers.py (score, serialising)
```
Routes live in `app.py` (the brief allows a single-file route layout) and are grouped by section with comments.

## Installation
```bash
python -m venv venv
# Windows:  venv\Scripts\activate        macOS/Linux:  source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env      # Windows  (macOS/Linux: cp .env.example .env)
python app.py
```
Open **http://127.0.0.1:5000**. Click **Load demo account** on the login page.

**Demo login:** `demo@student.com` / `Demo@123` (sample data: 3 certificates, 2 projects, 2 achievements, 1 publication, 6 skills, clearly marked "DEMO DATA").
**Admin login (verifies certificates):** `admin@vault.com` / `Admin@123` (created together with the demo data).
CLI alternative: `flask --app app seed-demo`.

## MongoDB setup
**Local:** install MongoDB Community, start the service (`mongod`), keep `MONGO_URI=mongodb://localhost:27017/portfolio_vault`. Collections are created automatically.
**Atlas:** create a free cluster → Database Access (add user) → Network Access (add your IP) → Connect → Drivers → copy the string and put the database name before the `?`:
`MONGO_URI=mongodb+srv://USER:PASSWORD@cluster0.xxxxx.mongodb.net/portfolio_vault?retryWrites=true&w=majority`

## Cloudinary setup
Create a free account at cloudinary.com → Dashboard → copy cloud name, API key, API secret into `.env`. PDFs are stored as Cloudinary "raw" files, images as images. If these values are empty the app saves files to `static/uploads/` (local development fallback) and still works. Only the URL and metadata go into MongoDB.

## Email setup
Fill `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USERNAME`, `EMAIL_PASSWORD` in `.env`. For Gmail use `smtp.gmail.com`, port `587` and an **App Password** (Google Account → Security → 2-Step Verification → App passwords). Emails are sent after registration, certificate upload, certificate verification (admin decision) and portfolio sharing; the admin page can send expiry reminders for certificates expiring in 30 days. With no SMTP settings the email text is printed in the server console instead.

## Environment variables
`SECRET_KEY, MONGO_URI, CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET, EMAIL_HOST, EMAIL_PORT, EMAIL_USERNAME, EMAIL_PASSWORD, EMAIL_FROM, BASE_URL, ALLOW_DEMO_SEED` (see `.env.example`). Never commit `.env`.

## MongoDB collections
`users`, `documents`, `projects`, `achievements`, `publications`, `skills`, `verifications` (code, document_id, user_id, status). Every record stores `user_id`; every query filters by it (authorization).

## CRUD operations
| Entity | Create | Read | Update | Delete |
|---|---|---|---|---|
| documents | `/documents/add` → `insert_one` | `/documents` → `find` | `/documents/edit/<id>` → `update_one` | `/documents/delete/<id>` → `delete_one` |
| projects | `/projects/add` | `/projects` | `/projects/edit/<id>` | `/projects/delete/<id>` |
| achievements | modal → `/achievements/add` | `/achievements` | modal → `/achievements/edit/<id>` | `/achievements/delete/<id>` |
| publications | modal → `/publications/add` | `/publications` | modal → `/publications/edit/<id>` | `/publications/delete/<id>` |
| skills | form on `/skills` | `/skills` | – | `/skills/delete/<id>` |
| profile | at registration | `/profile` | `/profile` (`$set`) | – |

## Web API (JSON via `jsonify`)
Private endpoints use the login session (log in in the browser first, or use a session cookie in Postman); public ones need no login.
```
GET  /api/documents            (?search= &category= &year= &organization= &skill=)
POST /api/documents            JSON: title, category, organization, issue_date[, description, skills[], file_url, is_public]
PUT  /api/documents/<id>       DELETE /api/documents/<id>
GET  /api/projects   POST /api/projects   GET /api/skills   GET /api/score
GET  /api/portfolio/<username> (public portfolios only)      GET /api/verify/<code>
```
Response shape: `{"success": true, "message": "...", "data": ...}`.

## Portfolio generation & PDF export (new)
- **No Verified/Pending labels** on the generated portfolio page or in the PDF. (Status still shows inside your private Documents/Dashboard pages and on the `/verify/<code>` page.)
- **Generate Portfolio** publishes the portfolio and opens the **Portfolio builder** (`/portfolio/builder`).
- **PDF export** (`/portfolio/<username>/pdf`, ReportLab): 3 layouts (Classic / Modern / Minimal), 6 accent colours, choose which sections to include, optional QR code, contact details, links and certificate credential IDs with clickable verify links, page numbers and footer.
- **Live preview** of the PDF in the builder before saving; design is stored on your user record.
- **Email the PDF** as an attachment to a recruiter (`/portfolio/email-pdf`).
- **Portfolio page extras:** Download PDF, Print (print-friendly CSS), Copy link, QR code modal (`/portfolio/<username>/qr.png`), LinkedIn/WhatsApp share, stats strip, skills grouped by level, certificate category filter.
- **Analytics:** portfolio view counter and PDF download counter on the dashboard (owner visits are not counted).
- Only records marked *public* are ever included; private portfolios can only be exported by their owner.

## The 3 extra features
1. **Portfolio Readiness Score** (`utils/helpers.py::calculate_score`): plain Python rules, no AI. Points: profile 25, certificates 15 (3 for full), projects 15 (2), achievements 10 (2), publications 5, skills 10 (5), GitHub 5, LinkedIn 5, resume 10. It also returns recommendations such as "Add a GitHub project." The dashboard loads the score from `/api/score` with `fetch()`.
2. **QR certificate verification:** each upload creates a `verifications` record with a code like `SPV-2026-A8F91K` and a QR image pointing to `/verify/<code>`. The public page shows only title, student, organization, issue date, category and status – never the file. Status starts as *Pending*; an admin approves/rejects at `/admin`.
3. **Email notifications:** `services/email_service.py::send_email()`; credentials come from environment variables only.

## Security
Password hashing (Werkzeug), signed session cookies (HttpOnly, SameSite=Lax), `login_required` / `admin_required`, per-user query filtering, CSRF token on every form POST, allowed extensions + 5 MB limit + file-signature check, private records never shown on public pages, no secrets in code, no sensitive data in cookies.

## FLASK SYLLABUS CONCEPT MAPPING
| Concept | Where Used |
|---|---|
| Flask Fundamentals | `app.py`: `Flask(__name__)`, `app.config.from_object`, context processor, error handlers, CLI command |
| Back-end development | `app.py` route functions, `services/`, `utils/` |
| URL Routing | `@app.route` with GET/POST and dynamic `<id>`, `<username>`, `<code>` |
| Template Rendering | `templates/` – `render_template`, Jinja2 inheritance (`base.html`), `{{ }}`, `{% if %}`, `{% for %}`, includes |
| Static Files | `static/css/style.css`, `static/js/*.js` via `url_for('static', ...)` |
| DOM | `main.js`, `forms.js`: search filter, show/hide, delete confirm, password toggle, file preview, char counter, dynamic skill tags, alert dismissal |
| CSS and DOM | `classList` toggles, Bootstrap + `style.css`, dashboard progress bar animation (`dashboard.js`) |
| Request Object | `request.form`, `request.args` (search/filter), `request.files` (uploads), `request.method`, `request.json` (API) |
| Response Object | `jsonify`, `make_response`, `Response(..., mimetype="image/png")` for QR images, `redirect` |
| Web Forms | register, login, profile, document, project, achievement, publication, skill forms with server validation + `flash` |
| Redirects | `redirect(url_for(...))` after login, logout, every create/update/delete (Post/Redirect/Get) |
| User Sessions / Flask Sessions | `session['user_id'/'username'/'role'/'logged_in']`, `login_required`, `session.clear()` on logout |
| Cookies | `/settings/preferences`: `set_cookie` theme + view; `last_category` on filtering; `delete_cookie` to clear |
| Databases / Python DB frameworks | MongoDB through Flask-PyMongo (`extensions.py`) |
| ORM concepts | MongoDB stores documents directly (an "ODM" style). Flask-SQLAlchemy would map classes to SQL tables; here each Python `dict` maps to a MongoDB document, with no SQL layer |
| CRUD | `insert_one`, `find`, `find_one`, `update_one`, `delete_one` for all entities |
| NoSQL | 7 MongoDB collections, embedded arrays (`skills`, `technologies`), `$regex`, `$or`, `$and`, `$in`, `$size` queries |
| Email | `services/email_service.py` (registration, upload, verification, share, expiry reminders) |
| Web APIs | `/api/*` routes returning real MongoDB data |

## Testing checklist
- [ ] Register a new user; invalid email/short password shows flash errors
- [ ] Login/logout; visiting `/dashboard` while logged out redirects to `/login`
- [ ] "Load demo account" → log in as demo; dashboard shows score and counts
- [ ] Upload PDF certificate (OK), upload `.exe` or a fake PDF (rejected), upload >5 MB (rejected)
- [ ] Edit and delete a document; confirm the delete prompt appears
- [ ] Search by text; filter by category/year/issuer/skill; quick filter box
- [ ] Click **QR** on a document; open `/verify/<code>` (shows Pending)
- [ ] Log in as admin → `/admin` → Approve → verify page shows Verified; email text appears
- [ ] Add/edit/delete a project, achievement, publication; add/delete skills
- [ ] Settings: switch to dark theme, "Clear preference cookies" resets it (check browser dev tools → Cookies)
- [ ] Settings: make portfolio public/private; `/portfolio/<username>` respects it
- [ ] Share portfolio by email (console output without SMTP)
- [ ] API: `/api/documents`, `/api/portfolio/demo_student`, `/api/verify/<code>`; POST/PUT/DELETE with JSON

## Notes
- Demo data is for demonstration only; set `ALLOW_DEMO_SEED=0` in production.
- Run with `debug=True` only on your own computer.
