"""Small helpers: ObjectId parsing, JSON serialisation, portfolio score."""
from datetime import datetime, date
from bson import ObjectId
from bson.errors import InvalidId

PROFILE_FIELDS = ["name", "phone", "college", "department", "graduation_year",
                  "bio", "github", "linkedin", "profile_image"]


def to_oid(value):
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return None


def split_csv(text):
    seen, out = set(), []
    for part in (text or "").split(","):
        part = part.strip()
        if part and part.lower() not in seen:
            seen.add(part.lower())
            out.append(part)
    return out


def serialize(obj):
    """Make MongoDB documents JSON-safe (ObjectId/datetime -> str) and hide secrets."""
    if isinstance(obj, list):
        return [serialize(o) for o in obj]
    if isinstance(obj, dict):
        return {k: serialize(v) for k, v in obj.items() if k not in ("password",)}
    if isinstance(obj, ObjectId):
        return str(obj)
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    return obj


def calculate_score(user, counts, extras):
    """Rule-based Portfolio Readiness Score (0-100) + recommendations. No AI involved.

    Points: profile 25 | certificates 15 | projects 15 | achievements 10 |
            publications 5 | skills 10 | GitHub 5 | LinkedIn 5 | resume 10
    """
    recs = []
    filled = sum(1 for f in PROFILE_FIELDS if user.get(f))
    pts = round(filled / len(PROFILE_FIELDS) * 25)
    if filled < len(PROFILE_FIELDS):
        recs.append("Complete your profile (phone, college, bio and photo).")

    pts += round(min(counts["documents"], 3) / 3 * 15)
    if counts["documents"] == 0:
        recs.append("Upload your first certificate.")
    if not extras["has_internship"]:
        recs.append("Add an internship certificate.")
    if extras["docs_without_skills"]:
        recs.append("Add evidence for your skills: tag certificates with related skills.")

    pts += round(min(counts["projects"], 2) / 2 * 15)
    if not extras["has_github_project"]:
        recs.append("Add a GitHub project.")

    pts += round(min(counts["achievements"], 2) / 2 * 10)
    if counts["achievements"] < 2:
        recs.append("Add at least two achievements (hackathons, awards, events).")

    pts += 5 if counts["publications"] >= 1 else 0
    if counts["publications"] == 0:
        recs.append("Add a publication or technical article.")

    pts += round(min(counts["skills"], 5) / 5 * 10)
    if counts["skills"] < 5:
        recs.append("Add at least 5 skills.")

    if user.get("github"):
        pts += 5
    else:
        recs.append("Add your GitHub link.")
    if user.get("linkedin"):
        pts += 5
    else:
        recs.append("Complete your LinkedIn profile.")
    if user.get("resume_url"):
        pts += 10
    else:
        recs.append("Upload your resume (Profile page).")
    return min(pts, 100), recs
