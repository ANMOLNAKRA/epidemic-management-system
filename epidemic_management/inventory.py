from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from .auth import ALL_ROLES, OPERATORS, roles_required
from .database import audit, cursor, fetch_all, fetch_one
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
            with cursor(transaction=True) as query:
                query.execute(
                    "INSERT INTO Resources (Type, Location, Quantity, Allocated) VALUES (%s, %s, %s, %s)",
                    (kind, location, quantity, allocated),
                )
                audit(query, g.user["User_ID"], "resource.created", "resource", query.lastrowid)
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


def allocate_stock(resource_id, outbreak_id, amount):
    with cursor(transaction=True) as query:
        query.execute("SELECT Outbreak_ID FROM Outbreaks WHERE Outbreak_ID = %s FOR UPDATE", (outbreak_id,))
        if not query.fetchone():
            abort(404)
        resource = lock_resource(query, resource_id)
        if amount > resource["Quantity"] - resource["Allocated"]:
            raise ValueError("There is insufficient stock for this allocation.")
        query.execute(
            "INSERT INTO Resource_Allocation (Resource_ID, Outbreak_ID, Quantity_Allocated) VALUES (%s, %s, %s)",
            (resource_id, outbreak_id, amount),
        )
        allocation_id = query.lastrowid
        query.execute(
            "UPDATE Resources SET Allocated = Allocated + %s WHERE Resource_ID = %s", (amount, resource_id)
        )
        audit(query, g.user["User_ID"], "allocation.created", "allocation", allocation_id)
    return allocation_id


@bp.get("/api/v1/resources")
@roles_required(*ALL_ROLES)
def api_resources():
    return jsonify(
        data=fetch_all(
            "SELECT Resource_ID AS id, Type AS type, Location AS location, "
            "Quantity - Allocated AS available FROM Resources ORDER BY Resource_ID"
        )
    )


@bp.get("/api/v1/allocations/<int:allocation_id>")
@roles_required(*ALL_ROLES)
def api_allocation(allocation_id):
    allocation = fetch_one(
        "SELECT Allocation_ID AS id, Resource_ID AS resource_id, Outbreak_ID AS outbreak_id, "
        "Quantity_Allocated AS quantity FROM Resource_Allocation WHERE Allocation_ID = %s",
        (allocation_id,),
    )
    if allocation is None:
        abort(404)
    return jsonify(data=allocation)


@bp.post("/api/v1/allocations")
@roles_required(*OPERATORS)
def api_create_allocation():
    payload = request.get_json()
    if not isinstance(payload, dict):
        return jsonify(error="Unprocessable Content", status=422, message="Provide a JSON object."), 422
    try:
        values = {}
        for field in ("resource_id", "outbreak_id", "quantity"):
            if type(payload.get(field)) is not int:
                raise ValueError(f"{field} must be an integer.")
            values[field] = integer(payload, field, field)
    except ValueError as error:
        return jsonify(error="Unprocessable Content", status=422, message=str(error)), 422
    try:
        allocation_id = allocate_stock(values["resource_id"], values["outbreak_id"], values["quantity"])
    except ValueError as error:
        return jsonify(error="Conflict", status=409, message=str(error)), 409
    return (
        jsonify(data={"id": allocation_id, **values}),
        201,
        {"Location": url_for("inventory.api_allocation", allocation_id=allocation_id)},
    )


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
                    action = "resource.quantity_updated"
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
                    action = "resource.reserve_updated"
                elif "delete_resource" in form:
                    query.execute("DELETE FROM Resources WHERE Resource_ID = %s", (resource_id,))
                    action = "resource.deleted"
                else:
                    abort(400)
                audit(query, g.user["User_ID"], action, "resource", resource_id)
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
            allocate_stock(resource_id, outbreak_id, amount)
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
