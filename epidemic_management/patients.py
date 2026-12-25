from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from .auth import OPERATORS, roles_required
from .database import cursor, fetch_all, fetch_one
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
            with cursor() as query:
                query.execute(
                    "INSERT INTO Patients (Name, Age, Gender, Address, Disease_ID, Status) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (name, age, gender, address, disease_id, status),
                )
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
                else:
                    query.execute("DELETE FROM Patients WHERE Patient_ID = %s", (patient_id,))
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Patient record updated.", "success")
        return redirect(url_for("patients.view_patients"))
    patients = fetch_all(
        "SELECT p.Patient_ID, p.Name, p.Age, p.Gender, p.Address, d.Disease_Name, p.Status "
        "FROM Patients p JOIN Diseases d ON p.Disease_ID = d.Disease_ID ORDER BY p.Patient_ID DESC"
    )
    return render_template("view_patients.html", patients=patients)
