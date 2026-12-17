"""Authentication helpers built on Flask sessions."""
from functools import wraps
from flask import session, redirect, url_for, flash, request, jsonify, abort
from extensions import get_db
from utils.helpers import to_oid


def current_user():
    oid = to_oid(session.get("user_id"))
    return get_db().users.find_one({"_id": oid}) if oid else None


def login_required(view):
    """Redirect anonymous visitors to /login (remembering where they wanted to go)."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("logged_in"):
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapper


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapper


def api_login_required(view):
    """Same idea for JSON API routes: answer with 401 JSON instead of a redirect."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("logged_in"):
            return jsonify(success=False, message="Authentication required", data=None), 401
        return view(*args, **kwargs)
    return wrapper
