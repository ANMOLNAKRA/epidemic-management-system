from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from .auth import ALL_ROLES, OPERATORS, roles_required
from .database import audit, cursor, fetch_all, fetch_one
from .inventory import lock_resource
from .validation import date_field, integer, percentage, text_field

bp = Blueprint("outbreaks", __name__)


@bp.get("/api/v1/outbreaks")
@roles_required(*ALL_ROLES)
def api_outbreaks():
    outbreaks = fetch_all(
        "SELECT o.Outbreak_ID AS id, d.Disease_Name AS disease, o.Location AS location, "
        "o.Start_Date AS start_date, o.End_Date AS end_date, o.Number_of_Cases AS cases "
        "FROM Outbreaks o JOIN Diseases d ON d.Disease_ID = o.Disease_ID ORDER BY o.Outbreak_ID"
    )
    for outbreak in outbreaks:
        outbreak["start_date"] = outbreak["start_date"].isoformat()
        if outbreak["end_date"] is not None:
            outbreak["end_date"] = outbreak["end_date"].isoformat()
    return jsonify(data=outbreaks)


@bp.route("/add-outbreak", methods=["GET", "POST"])
@roles_required(*OPERATORS)
def add_outbreak():
    if request.method == "POST":
        form = request.form
        try:
            disease_id = integer(form, "disease_id", "Disease")
            location = text_field(form, "location", "Location")
            start = date_field(form, "start_date", "start date")
            end = date_field(form, "end_date", "end date", optional=True)
            if end and end < start:
                raise ValueError("End date cannot be earlier than start date.")
            cases = integer(form, "number_of_cases", "Number of cases", minimum=0, default="0")
            rate = percentage(form, "fatality_rate", "Fatality rate", default="0")
            if not fetch_one("SELECT Disease_ID FROM Diseases WHERE Disease_ID = %s", (disease_id,)):
                raise ValueError("Select an existing disease.")
            with cursor(transaction=True) as query:
                query.execute(
                    "INSERT INTO Outbreaks (Disease_ID, Location, Start_Date, End_Date, Number_of_Cases, Fatality_Rate) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (disease_id, location, start, end, cases, rate),
                )
                audit(query, g.user["User_ID"], "outbreak.created", "outbreak", query.lastrowid)
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Outbreak added.", "success")
            return redirect(url_for("outbreaks.view_outbreaks"))
    diseases = fetch_all("SELECT Disease_ID, Disease_Name FROM Diseases ORDER BY Disease_Name")
    return render_template("add_outbreak.html", diseases=diseases)


def delete_outbreak(query, outbreak_id):
    query.execute(
        "SELECT Resource_ID, SUM(Quantity_Allocated) AS amount FROM Resource_Allocation "
        "WHERE Outbreak_ID = %s GROUP BY Resource_ID ORDER BY Resource_ID",
        (outbreak_id,),
    )
    for allocation in query.fetchall():
        resource = lock_resource(query, allocation["Resource_ID"])
        amount = int(allocation["amount"])
        if resource["Allocated"] < amount:
            raise ValueError(
                "Existing allocation totals must be reconciled before this outbreak can be deleted."
            )
        query.execute(
            "UPDATE Resources SET Allocated = Allocated - %s WHERE Resource_ID = %s",
            (amount, allocation["Resource_ID"]),
        )
    query.execute("DELETE FROM Outbreaks WHERE Outbreak_ID = %s", (outbreak_id,))


@bp.get("/outbreaks")
@bp.route("/view-outbreaks", methods=["GET", "POST"])
@roles_required(*ALL_ROLES)
def view_outbreaks():
    if request.method == "POST":
        if g.user["Role"] not in OPERATORS:
            abort(403)
        form = request.form
        try:
            outbreak_id = integer(form, "outbreak_id", "Outbreak")
            with cursor(transaction=True) as query:
                query.execute(
                    "SELECT Start_Date FROM Outbreaks WHERE Outbreak_ID = %s FOR UPDATE", (outbreak_id,)
                )
                outbreak = query.fetchone()
                if not outbreak:
                    abort(404)
                if "update_end_date" in form:
                    end = date_field(form, "end_date", "end date", optional=True)
                    if end and end < outbreak["Start_Date"]:
                        raise ValueError("End date cannot be earlier than start date.")
                    query.execute(
                        "UPDATE Outbreaks SET End_Date = %s WHERE Outbreak_ID = %s", (end, outbreak_id)
                    )
                    action = "outbreak.end_date_updated"
                elif "update_number_of_cases" in form:
                    cases = integer(form, "number_of_cases", "Number of cases", minimum=0)
                    query.execute(
                        "UPDATE Outbreaks SET Number_of_Cases = %s WHERE Outbreak_ID = %s",
                        (cases, outbreak_id),
                    )
                    action = "outbreak.cases_updated"
                elif "update_fatality_rate" in form:
                    rate = percentage(form, "fatality_rate", "Fatality rate")
                    query.execute(
                        "UPDATE Outbreaks SET Fatality_Rate = %s WHERE Outbreak_ID = %s", (rate, outbreak_id)
                    )
                    action = "outbreak.fatality_updated"
                elif "delete_outbreak" in form:
                    delete_outbreak(query, outbreak_id)
                    action = "outbreak.deleted"
                else:
                    abort(400)
                audit(query, g.user["User_ID"], action, "outbreak", outbreak_id)
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Outbreak record updated.", "success")
        return redirect(url_for("outbreaks.view_outbreaks"))

    outbreaks = fetch_all(
        "SELECT o.Outbreak_ID, o.Location, o.Start_Date, o.End_Date, o.Number_of_Cases, o.Fatality_Rate, d.Disease_Name "
        "FROM Outbreaks o JOIN Diseases d ON d.Disease_ID = o.Disease_ID ORDER BY o.Start_Date DESC"
    )
    return render_template("view_outbreaks.html", outbreaks=outbreaks)


@bp.route("/report-disease", methods=["GET", "POST"])
@roles_required(*OPERATORS)
def report_disease():
    if request.method == "POST":
        try:
            name = text_field(request.form, "disease_name", "Disease name")
            symptoms = text_field(request.form, "symptoms", "Symptoms", maximum=4000)
            rate = percentage(request.form, "mortality_rate", "Mortality rate")
            with cursor(transaction=True) as query:
                query.execute(
                    "INSERT INTO Diseases (Disease_Name, Symptoms, Mortality_Rate) VALUES (%s, %s, %s)",
                    (name, symptoms, rate),
                )
                audit(query, g.user["User_ID"], "disease.created", "disease", query.lastrowid)
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Disease reported.", "success")
            return redirect(url_for("auth.index"))
    return render_template("report_disease.html")
