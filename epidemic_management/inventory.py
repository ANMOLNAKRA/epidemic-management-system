from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .auth import ALL_ROLES, OPERATORS, roles_required
from .database import cursor, execute, fetch_all
from .validation import integer, text_field

bp = Blueprint("inventory", __name__)


@bp.route("/add-resource", methods=["GET", "POST"])
@roles_required(*OPERATORS)
def add_resource():
    if request.method == "POST":
        form = request.form
        try:
            kind = text_field(form, "type", "Resource type")
            location = text_field(form, "location", "Location")
            quantity = integer(form, "quantity", "Total quantity")
            allocated = integer(
                form, "allocated", "Reserved quantity", minimum=0, maximum=quantity, default="0"
            )
            if allocated and g.user["Role"] != "Admin":
                abort(403)
            execute(
                "INSERT INTO Resources (Type, Location, Quantity, Allocated) VALUES (%s, %s, %s, %s)",
                (kind, location, quantity, allocated),
            )
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Resource added.", "success")
            return redirect(url_for("inventory.view_resources"))
    return render_template("add_resource.html")


def lock_resource(query, resource_id):
    query.execute(
        "SELECT Quantity, Allocated FROM Resources WHERE Resource_ID = %s FOR UPDATE", (resource_id,)
    )
    resource = query.fetchone()
    if resource is None:
        abort(404)
    return resource


@bp.get("/resources")
@bp.route("/view-resources", methods=["GET", "POST"])
@roles_required(*ALL_ROLES)
def view_resources():
    if request.method == "POST":
        form = request.form
        if g.user["Role"] not in OPERATORS or ("update_allocated" in form and g.user["Role"] != "Admin"):
            abort(403)
        try:
            resource_id = integer(form, "resource_id", "Resource")
            with cursor(transaction=True) as query:
                resource = lock_resource(query, resource_id)
                if "update_quantity" in form:
                    quantity = integer(
                        form, "quantity", "Total quantity", minimum=max(1, resource["Allocated"])
                    )
                    query.execute(
                        "UPDATE Resources SET Quantity = %s WHERE Resource_ID = %s", (quantity, resource_id)
                    )
                elif "update_allocated" in form:
                    query.execute(
                        "SELECT COALESCE(SUM(Quantity_Allocated), 0) AS linked "
                        "FROM Resource_Allocation WHERE Resource_ID = %s",
                        (resource_id,),
                    )
                    linked = int(query.fetchone()["linked"])
                    reserved = integer(
                        form,
                        "allocated",
                        "Reserved quantity",
                        minimum=0,
                        maximum=max(0, resource["Quantity"] - linked),
                    )
                    if reserved + linked > resource["Quantity"]:
                        raise ValueError("Total stock must cover the linked allocations.")
                    query.execute(
                        "UPDATE Resources SET Allocated = %s WHERE Resource_ID = %s",
                        (reserved + linked, resource_id),
                    )
                elif "delete_resource" in form:
                    query.execute("DELETE FROM Resources WHERE Resource_ID = %s", (resource_id,))
                else:
                    abort(400)
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Resource record updated.", "success")
        return redirect(url_for("inventory.view_resources"))

    resources = fetch_all(
        "SELECT r.Resource_ID, r.Type, r.Location, r.Quantity, r.Allocated, "
        "r.Quantity - r.Allocated AS Available, r.Allocated - COALESCE(a.Linked, 0) AS Reserved "
        "FROM Resources r LEFT JOIN (SELECT Resource_ID, SUM(Quantity_Allocated) AS Linked "
        "FROM Resource_Allocation GROUP BY Resource_ID) a ON a.Resource_ID = r.Resource_ID ORDER BY r.Type"
    )
    return render_template("view_resources.html", resources=resources)


@bp.route("/resource_allocation", methods=["GET", "POST"])
@roles_required(*ALL_ROLES)
def resource_allocation():
    if request.method == "POST":
        if g.user["Role"] not in OPERATORS:
            abort(403)
        try:
            resource_id = integer(request.form, "resource_id", "Resource")
            outbreak_id = integer(request.form, "outbreak_id", "Outbreak")
            amount = integer(request.form, "quantity_allocated", "Quantity to allocate")
            with cursor(transaction=True) as query:
                query.execute(
                    "SELECT Outbreak_ID FROM Outbreaks WHERE Outbreak_ID = %s FOR UPDATE", (outbreak_id,)
                )
                if not query.fetchone():
                    abort(404)
                resource = lock_resource(query, resource_id)
                if amount > resource["Quantity"] - resource["Allocated"]:
                    raise ValueError("There is insufficient stock for this allocation.")
                query.execute(
                    "INSERT INTO Resource_Allocation (Resource_ID, Outbreak_ID, Quantity_Allocated) "
                    "VALUES (%s, %s, %s)",
                    (resource_id, outbreak_id, amount),
                )
                query.execute(
                    "UPDATE Resources SET Allocated = Allocated + %s WHERE Resource_ID = %s",
                    (amount, resource_id),
                )
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Resource allocated.", "success")
        return redirect(url_for("inventory.resource_allocation"))

    resources = fetch_all("SELECT Resource_ID, Type FROM Resources ORDER BY Type")
    outbreaks = fetch_all("SELECT Outbreak_ID, Location FROM Outbreaks ORDER BY Location")
    allocations = fetch_all(
        "SELECT r.Type AS resource_type, o.Location AS outbreak_location, "
        "a.Resource_ID AS resource_id, a.Outbreak_ID AS outbreak_id, a.Quantity_Allocated AS quantity_allocated "
        "FROM Resource_Allocation a JOIN Resources r ON r.Resource_ID=a.Resource_ID "
        "JOIN Outbreaks o ON o.Outbreak_ID=a.Outbreak_ID ORDER BY a.Allocation_ID DESC"
    )
    return render_template(
        "resource_allocation.html", resources=resources, outbreaks=outbreaks, allocations=allocations
    )
