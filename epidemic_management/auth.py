from functools import wraps

import bcrypt
import click
from flask import (
    Blueprint,
    abort,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_wtf.csrf import generate_csrf
from mysql.connector import IntegrityError

from . import limiter
from .database import audit, cursor, execute, fetch_one

bp = Blueprint("auth", __name__)
OPERATORS = ("Admin", "Healthcare Worker")
ALL_ROLES = (*OPERATORS, "Analyst")
DUMMY_HASH = bcrypt.hashpw(b"placeholder for unknown accounts", bcrypt.gensalt())


def roles_required(*roles):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user_id = session.get("user_id")
            if user_id and "user" not in g:
                g.user = fetch_one(
                    "SELECT User_ID, Name, Role, Is_Active, Auth_Version FROM Users WHERE User_ID = %s",
                    (user_id,),
                )
            user = g.get("user")
            if user is None or not user["Is_Active"] or session.get("auth_version") != user["Auth_Version"]:
                session.clear()
                if request.path.startswith("/api/"):
                    abort(401)
                return redirect(url_for("auth.login"))
            if user["Role"] not in roles:
                abort(403)
            session["username"] = user["Name"]
            session["role"] = user["Role"]
            return view(*args, **kwargs)

        return wrapped

    return decorate


@bp.get("/")
@roles_required(*ALL_ROLES)
def index():
    return render_template("index.html", username=g.user["Name"], role=g.user["Role"])


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip()
    password = request.form.get("password", "").encode("utf-8")
    user = None
    if 0 < len(email) <= 100 and 0 < len(password) <= 72:
        user = fetch_one(
            "SELECT User_ID, Password, Is_Active, Auth_Version FROM Users WHERE Email = %s",
            (email,),
        )
        try:
            matches = bcrypt.checkpw(password, user["Password"].encode("utf-8") if user else DUMMY_HASH)
        except ValueError:
            matches = False
        if user and user["Is_Active"] and matches:
            session.clear()
            session.permanent = True
            session["user_id"] = user["User_ID"]
            session["auth_version"] = user["Auth_Version"]
            return redirect(url_for("auth.index"))
    return render_template("login.html", login_error="Invalid email or password."), 401


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@bp.get("/api/v1/session")
@roles_required(*ALL_ROLES)
def api_session():
    return jsonify(data={"role": g.user["Role"], "csrf_token": generate_csrf()})


@bp.route("/account/password", methods=["GET", "POST"])
@roles_required(*ALL_ROLES)
def change_password():
    if request.method == "GET":
        return render_template("change_password.html")
    current = request.form.get("current_password", "").encode("utf-8")
    replacement = request.form.get("new_password", "").encode("utf-8")
    confirm = request.form.get("confirm_password", "").encode("utf-8")
    if not 1 <= len(current) <= 72 or not 12 <= len(replacement) <= 72 or replacement != confirm:
        return render_template(
            "change_password.html", error="Use a matching password of 12 to 72 UTF-8 bytes."
        ), 400
    with cursor(transaction=True) as query:
        query.execute("SELECT Password FROM Users WHERE User_ID = %s FOR UPDATE", (g.user["User_ID"],))
        old_hash = query.fetchone()["Password"].encode("utf-8")
        if not bcrypt.checkpw(current, old_hash):
            return render_template("change_password.html", error="Current password is incorrect."), 400
        query.execute(
            "UPDATE Users SET Password = %s, Auth_Version = Auth_Version + 1 WHERE User_ID = %s",
            (bcrypt.hashpw(replacement, bcrypt.gensalt()).decode("utf-8"), g.user["User_ID"]),
        )
        audit(query, g.user["User_ID"], "password.changed", "user", g.user["User_ID"])
    session.clear()
    return redirect(url_for("auth.login"))


@bp.cli.command("create-user")
@click.option("--email", prompt=True)
@click.option("--name", prompt=True)
@click.option("--role", type=click.Choice(ALL_ROLES), prompt=True)
@click.password_option()
def create_user(email, name, role, password):
    """Create an account with a password entered at a private prompt."""
    email, name = email.strip(), name.strip()
    encoded = password.encode("utf-8")
    if not 0 < len(name) <= 100 or not 3 <= len(email) <= 100 or "@" not in email:
        raise click.ClickException("Enter a valid name and email address.")
    if len(password) < 12 or len(encoded) > 72:
        raise click.ClickException("Use at least 12 characters and at most 72 UTF-8 bytes.")
    try:
        execute(
            "INSERT INTO Users (Name, Email, Role, Password) VALUES (%s, %s, %s, %s)",
            (name, email, role, bcrypt.hashpw(encoded, bcrypt.gensalt()).decode("utf-8")),
        )
    except IntegrityError as error:
        current_app.logger.info("Account rejected by database (%s)", error.errno)
        raise click.ClickException(
            "The account could not be created. Check whether the email is already used."
        ) from None
    click.echo("Account created.")
