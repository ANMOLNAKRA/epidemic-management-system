from flask import Blueprint, jsonify, render_template

from .auth import roles_required
from .database import fetch_all, fetch_one

bp = Blueprint("analytics", __name__)


def outbreak_summary():
    return fetch_all(
        "SELECT d.Disease_Name AS disease, COUNT(*) AS outbreaks, SUM(o.Number_of_Cases) AS cases "
        "FROM Outbreaks o JOIN Diseases d ON d.Disease_ID = o.Disease_ID "
        "GROUP BY d.Disease_ID, d.Disease_Name ORDER BY cases DESC, disease"
    )


def resource_summary():
    return fetch_one(
        "SELECT COALESCE(SUM(Quantity), 0) AS total, COALESCE(SUM(Allocated), 0) AS allocated, "
        "COALESCE(SUM(Quantity - Allocated), 0) AS available FROM Resources"
    )


@bp.get("/analysis")
@roles_required("Admin", "Analyst")
def analysis():
    patients = fetch_all(
        "SELECT d.Disease_Name AS disease, p.Status AS status, COUNT(*) AS patients "
        "FROM Patients p JOIN Diseases d ON d.Disease_ID = p.Disease_ID "
        "GROUP BY d.Disease_ID, d.Disease_Name, p.Status ORDER BY disease, status"
    )
    allocations = fetch_all(
        "SELECT r.Type AS resource, o.Location AS location, SUM(a.Quantity_Allocated) AS quantity "
        "FROM Resource_Allocation a JOIN Resources r ON r.Resource_ID = a.Resource_ID "
        "JOIN Outbreaks o ON o.Outbreak_ID = a.Outbreak_ID GROUP BY r.Type, o.Location ORDER BY o.Location, r.Type"
    )
    return render_template(
        "analysis.html",
        patients=patients,
        outbreaks=outbreak_summary(),
        allocations=allocations,
        stock=resource_summary(),
    )


@bp.get("/api/v1/outbreaks/summary")
@roles_required("Admin", "Analyst")
def api_outbreaks():
    return jsonify(data=[{**row, "cases": int(row["cases"])} for row in outbreak_summary()])


@bp.get("/api/v1/resources/summary")
@roles_required("Admin", "Analyst")
def api_resources():
    return jsonify(data={key: int(value) for key, value in resource_summary().items()})
