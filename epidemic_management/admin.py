import bcrypt
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from mysql.connector import IntegrityError

from .auth import ALL_ROLES, roles_required
from .database import audit, cursor, fetch_all
from .validation import text_field

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.get("/users")
@roles_required("Admin")
def users():
    accounts = fetch_all("SELECT User_ID, Name, Email, Role, Is_Active FROM Users ORDER BY User_ID")
    return render_template("admin_users.html", accounts=accounts, roles=ALL_ROLES)


@bp.post("/users")
@roles_required("Admin")
def create_user():
    try:
        name = text_field(request.form, "name", "Name", maximum=100)
        email = text_field(request.form, "email", "Email", maximum=100).lower()
        role = request.form.get("role")
        password = request.form.get("password", "").encode("utf-8")
        if "@" not in email or role not in ALL_ROLES or not 12 <= len(password) <= 72:
            raise ValueError("Enter a valid email, role, and password of 12 to 72 UTF-8 bytes.")
        with cursor(transaction=True) as query:
            query.execute(
                "INSERT INTO Users (Name, Email, Role, Password) VALUES (%s, %s, %s, %s)",
                (name, email, role, bcrypt.hashpw(password, bcrypt.gensalt()).decode("utf-8")),
            )
            audit(query, g.user["User_ID"], "user.created", "user", query.lastrowid)
    except ValueError as error:
        flash(str(error), "danger")
    except IntegrityError:
        flash("That email is already in use.", "danger")
    else:
        flash("Account created. Share its password privately.", "success")
    return redirect(url_for("admin.users"))


@bp.post("/users/<int:user_id>/update")
@roles_required("Admin")
def update_user(user_id):
    try:
        role = request.form.get("role")
        active = request.form.get("active") == "1"
        if role not in ALL_ROLES:
            raise ValueError("Select a valid role.")
        if user_id == g.user["User_ID"] and (role != "Admin" or not active):
            raise ValueError("You cannot remove your own administrator access.")
        with cursor(transaction=True) as query:
            query.execute("SELECT Role, Is_Active FROM Users WHERE User_ID = %s FOR UPDATE", (user_id,))
            previous = query.fetchone()
            if previous is None:
                abort(404)
            if previous["Role"] != role or bool(previous["Is_Active"]) != active:
                query.execute(
                    "UPDATE Users SET Role = %s, Is_Active = %s, "
                    "Auth_Version = Auth_Version + 1 WHERE User_ID = %s",
                    (role, active, user_id),
                )
                audit(query, g.user["User_ID"], "user.access_updated", "user", user_id)
    except ValueError as error:
        flash(str(error), "danger")
    else:
        flash("Account access updated.", "success")
    return redirect(url_for("admin.users"))


@bp.get("/activity")
@roles_required("Admin")
def activity():
    page_text = request.args.get("page", "1")
    page = int(page_text) if page_text.isdecimal() and 0 < int(page_text) <= 10000 else 1
    events = fetch_all(
        "SELECT e.Event_ID, e.Occurred_At, e.Action, e.Target_Type, e.Target_ID, "
        "u.Name AS Actor FROM Audit_Events e LEFT JOIN Users u ON u.User_ID = e.Actor_User_ID "
        "ORDER BY e.Event_ID DESC LIMIT 51 OFFSET %s",
        ((page - 1) * 50,),
    )
    return render_template("activity.html", events=events[:50], page=page, has_next=len(events) > 50)
