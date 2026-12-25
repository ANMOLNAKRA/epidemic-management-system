from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .auth import OPERATORS, roles_required
from .database import audit, cursor, fetch_all, fetch_one
from .validation import integer, text_field

bp = Blueprint("patients", __name__)
GENDERS = ("Male", "Female", "Other")
STATUSES = ("Infected", "Recovered", "Deceased")


@bp.route("/add-patient", methods=["GET", "POST"])
@roles_required(*OPERATORS)
def add_patient():
    if request.method == "POST":
        form = request.form
        try:
            name = text_field(form, "name", "Name")
            age = integer(form, "age", "Age", minimum=0, maximum=150)
            address = text_field(form, "address", "Address", maximum=1000)
            disease_id = integer(form, "disease_id", "Disease")
            gender, status = form.get("gender"), form.get("status")
            if gender not in GENDERS or status not in STATUSES:
                raise ValueError("Select a valid gender and status.")
            if not fetch_one("SELECT Disease_ID FROM Diseases WHERE Disease_ID = %s", (disease_id,)):
                raise ValueError("Select an existing disease.")
            with cursor(transaction=True) as query:
                query.execute(
                    "INSERT INTO Patients (Name, Age, Gender, Address, Disease_ID, Status) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (name, age, gender, address, disease_id, status),
                )
                audit(query, g.user["User_ID"], "patient.created", "patient", query.lastrowid)
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Patient added.", "success")
            return redirect(url_for("patients.view_patients"))
    diseases = fetch_all("SELECT Disease_ID, Disease_Name FROM Diseases ORDER BY Disease_Name")
    return render_template("add_patient.html", diseases=diseases)


@bp.get("/patients")
@bp.route("/view-patients", methods=["GET", "POST"])
@roles_required(*OPERATORS)
def view_patients():
    if request.method == "POST":
        form = request.form
        try:
            patient_id = integer(form, "patient_id", "Patient")
            if "update_status" not in form and "delete_patient" not in form:
                abort(400)
            with cursor(transaction=True) as query:
                query.execute(
                    "SELECT Patient_ID FROM Patients WHERE Patient_ID = %s FOR UPDATE", (patient_id,)
                )
                if not query.fetchone():
                    abort(404)
                if "update_status" in form:
                    status = form.get("status")
                    if status not in STATUSES:
                        raise ValueError("Select a valid patient status.")
                    query.execute(
                        "UPDATE Patients SET Status = %s WHERE Patient_ID = %s", (status, patient_id)
                    )
                    action = "patient.status_updated"
                else:
                    query.execute("DELETE FROM Patients WHERE Patient_ID = %s", (patient_id,))
                    action = "patient.deleted"
                audit(query, g.user["User_ID"], action, "patient", patient_id)
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Patient record updated.", "success")
        return redirect(url_for("patients.view_patients"))
    term = request.args.get("q", "").strip()[:100]
    status = request.args.get("status", "")
    if status not in (*STATUSES, ""):
        status = ""
    page_text = request.args.get("page", "1")
    page = int(page_text) if page_text.isdecimal() and 0 < int(page_text) <= 10000 else 1
    pattern = f"%{term}%"
    patients = fetch_all(
        "SELECT p.Patient_ID, p.Name, p.Age, p.Gender, p.Address, d.Disease_Name, p.Status "
        "FROM Patients p JOIN Diseases d ON p.Disease_ID = d.Disease_ID "
        "WHERE (p.Name LIKE %s OR p.Address LIKE %s OR d.Disease_Name LIKE %s) "
        "AND (%s = '' OR p.Status = %s) "
        "ORDER BY p.Patient_ID DESC LIMIT 51 OFFSET %s",
        (pattern, pattern, pattern, status, status, (page - 1) * 50),
    )
    return render_template(
        "view_patients.html",
        patients=patients[:50],
        q=term,
        status_filter=status,
        statuses=STATUSES,
        page=page,
        has_next=len(patients) > 50,
    )


@bp.route("/patients/<int:patient_id>/edit", methods=["GET", "POST"])
@roles_required(*OPERATORS)
def edit_patient(patient_id):
    if request.method == "POST":
        try:
            name = text_field(request.form, "name", "Name")
            age = integer(request.form, "age", "Age", minimum=0, maximum=150)
            address = text_field(request.form, "address", "Address", maximum=1000)
            disease_id = integer(request.form, "disease_id", "Disease")
            gender, status = request.form.get("gender"), request.form.get("status")
            if gender not in GENDERS or status not in STATUSES:
                raise ValueError("Select a valid gender and status.")
            with cursor(transaction=True) as query:
                query.execute(
                    "SELECT Patient_ID FROM Patients WHERE Patient_ID = %s FOR UPDATE", (patient_id,)
                )
                if query.fetchone() is None:
                    abort(404)
                query.execute("SELECT Disease_ID FROM Diseases WHERE Disease_ID = %s", (disease_id,))
                if query.fetchone() is None:
                    raise ValueError("Select an existing disease.")
                query.execute(
                    "UPDATE Patients SET Name = %s, Age = %s, Gender = %s, Address = %s, "
                    "Disease_ID = %s, Status = %s WHERE Patient_ID = %s",
                    (name, age, gender, address, disease_id, status, patient_id),
                )
                audit(query, g.user["User_ID"], "patient.updated", "patient", patient_id)
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Patient updated.", "success")
            return redirect(url_for("patients.view_patients"))
    patient = fetch_one("SELECT * FROM Patients WHERE Patient_ID = %s", (patient_id,))
    if patient is None:
        abort(404)
    diseases = fetch_all("SELECT Disease_ID, Disease_Name FROM Diseases ORDER BY Disease_Name")
    return render_template(
        "edit_patient.html", patient=patient, diseases=diseases, genders=GENDERS, statuses=STATUSES
    )
