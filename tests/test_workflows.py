import os
import re
from concurrent.futures import ThreadPoolExecutor
from itertools import count
from uuid import uuid4

import bcrypt
import mysql.connector
import pytest

from epidemic_management import create_app
from epidemic_management.database import execute, fetch_one

PASSWORD = "synthetic test passphrase"
TOKEN = re.compile(rb'name="csrf_token" value="([^"]+)"')
LOGIN_ADDRESS = count(10)


@pytest.fixture(scope="module")
def app():
    if "TEST_MYSQL_HOST" not in os.environ:
        pytest.skip("Set TEST_MYSQL_HOST for the isolated MySQL integration suite")
    host = os.environ["TEST_MYSQL_HOST"]
    if host not in ("127.0.0.1", "localhost"):
        pytest.fail("The test suite requires a local disposable MySQL server")
    database = f"epishield_test_{uuid4().hex}"
    options = dict(
        host=host,
        port=int(os.getenv("TEST_MYSQL_PORT", "33316")),
        user=os.environ["TEST_MYSQL_USER"],
        password=os.environ["TEST_MYSQL_PASSWORD"],
        autocommit=True,
    )
    with mysql.connector.connect(**options) as server, server.cursor() as query:
        query.execute(f"CREATE DATABASE `{database}`")
        try:
            app = create_app(
                dict(
                    TESTING=True,
                    SECRET_KEY=uuid4().hex,
                    DB_HOST=host,
                    DB_PORT=options["port"],
                    DB_NAME=database,
                    DB_USER=options["user"],
                    DB_PASSWORD=options["password"],
                    DB_SSL_CA=None,
                    PRODUCTION=False,
                    SESSION_COOKIE_SECURE=False,
                    RATELIMIT_STORAGE_URI="memory://",
                )
            )
            result = app.test_cli_runner().invoke(args=["init-db"])
            assert result.exit_code == 0, result.exception
            result = app.test_cli_runner().invoke(args=["init-db"])
            assert result.exit_code == 1
            result = app.test_cli_runner().invoke(args=["migrate-db"])
            assert result.exit_code == 0
            assert "already current" in result.output
            with app.app_context():
                password_hash = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode()
                for role, local in (
                    ("Admin", "admin"),
                    ("Healthcare Worker", "worker"),
                    ("Analyst", "analyst"),
                ):
                    execute(
                        "INSERT INTO Users (Role, Name, Email, Password) VALUES (%s, %s, %s, %s)",
                        (role, role, f"{local}@example.invalid", password_hash),
                    )
                execute(
                    "INSERT INTO Diseases (Disease_ID, Disease_Name, Symptoms, Mortality_Rate) "
                    "VALUES (1, 'Demo disease', 'Synthetic record', 0.00)"
                )
            yield app
        finally:
            query.execute(f"DROP DATABASE `{database}`")


def token(response):
    assert response.status_code == 200
    return TOKEN.search(response.data)[1].decode()


def login(browser, account):
    address = {"REMOTE_ADDR": f"192.0.2.{next(LOGIN_ADDRESS)}"}
    csrf_token = token(browser.get("/login", environ_overrides=address))
    response = browser.post(
        "/login",
        data={"email": f"{account}@example.invalid", "password": PASSWORD, "csrf_token": csrf_token},
        environ_overrides=address,
    )
    assert response.status_code == 302
    return token(browser.get("/"))


@pytest.mark.parametrize("field,value", [("", ""), ("mortality_rate", "NaN"), ("mortality_rate", "1.001")])
def test_percentage_validation(field, value):
    from epidemic_management.validation import percentage

    with pytest.raises(ValueError):
        percentage({field: value}, "mortality_rate", "Mortality rate")


def test_anonymous_and_csrf(app):
    browser = app.test_client()
    assert browser.get("/healthz").json == {"status": "ok"}
    assert browser.get("/readyz").json == {"status": "ready"}
    assert browser.get("/").location == "/login"
    assert browser.get("/api/v1/resources/summary").status_code == 401
    assert browser.post("/login", data={"email": "admin@example.invalid"}).status_code == 400
    assert browser.get("/logout").status_code == 405


def test_analyst_permissions_and_logout(app):
    browser = app.test_client()
    csrf_token = login(browser, "analyst")
    assert browser.get("/view-patients").status_code == 403
    assert browser.get("/report-disease").status_code == 403
    assert (
        browser.post("/view-resources", data={"csrf_token": csrf_token, "update_quantity": "1"}).status_code
        == 403
    )
    assert browser.get("/analysis").status_code == 200
    assert browser.get("/resources").status_code == 200
    assert browser.get("/outbreaks").status_code == 200
    assert browser.get("/api/v1/outbreaks/summary").status_code == 200
    assert browser.post("/logout", data={"csrf_token": csrf_token}).location == "/login"
    assert browser.get("/analysis").location == "/login"


def test_invalid_login(app):
    browser = app.test_client()
    response = browser.post(
        "/login",
        data={
            "email": "admin@example.invalid",
            "password": "incorrect",
            "csrf_token": token(browser.get("/login")),
        },
    )
    assert response.status_code == 401
    assert b"Invalid email or password" in response.data


def test_patient_lifecycle_and_escaping(app):
    browser = app.test_client()
    csrf_token = login(browser, "worker")
    assert browser.get("/api/v1/resources/summary").status_code == 403
    assert browser.get("/add-patient").status_code == 200
    record = {
        "name": "<Synthetic>",
        "gender": "Other",
        "address": "Example district",
        "disease_id": "1",
        "status": "Infected",
        "csrf_token": csrf_token,
    }
    assert browser.post("/add-patient", data={**record, "age": "-1"}).status_code == 200
    assert browser.post("/add-patient", data={**record, "age": "31"}).status_code == 302
    assert b"&lt;Synthetic&gt;" in browser.get("/patients").data
    with app.app_context():
        patient_id = fetch_one("SELECT Patient_ID FROM Patients WHERE Name = %s", (record["name"],))[
            "Patient_ID"
        ]
    form = {"csrf_token": csrf_token, "patient_id": patient_id}
    assert browser.get("/patients?q=missing-patient").status_code == 200
    assert b"No patients match these filters" in browser.get("/patients?q=missing-patient").data
    edit_url = f"/patients/{patient_id}/edit"
    assert browser.get(edit_url).status_code == 200
    edit = {**record, "name": "Updated fictional patient", "age": "32"}
    assert browser.post(edit_url, data=edit).status_code == 302
    assert b"Updated fictional patient" in browser.get("/patients?q=Updated").data
    assert (
        browser.post("/view-patients", data={**form, "update_status": "1", "status": "Recovered"}).status_code
        == 302
    )
    with app.app_context():
        assert (
            fetch_one("SELECT Status FROM Patients WHERE Patient_ID = %s", (patient_id,))["Status"]
            == "Recovered"
        )
    assert browser.post("/view-patients", data={**form, "delete_patient": "1"}).status_code == 302
    assert browser.post("/view-patients", data={**form, "delete_patient": "1"}).status_code == 404
    with app.app_context():
        assert (
            fetch_one(
                "SELECT COUNT(*) AS total FROM Audit_Events WHERE Target_Type = 'patient' AND Target_ID = %s",
                (patient_id,),
            )["total"]
            == 4
        )


def test_account_management_and_session_revocation(app):
    admin = app.test_client()
    csrf_token = login(admin, "admin")
    worker = app.test_client()
    login(worker, "worker")
    assert worker.get("/admin/users").status_code == 403
    assert admin.get("/admin/users").status_code == 200
    assert admin.post("/admin/users", data={"csrf_token": csrf_token}).status_code == 302
    created = {
        "csrf_token": csrf_token,
        "name": "Fictional colleague",
        "email": "colleague@example.invalid",
        "role": "Analyst",
        "password": "new synthetic password",
    }
    assert admin.post("/admin/users", data=created).status_code == 302
    with app.app_context():
        user_id = fetch_one("SELECT User_ID FROM Users WHERE Email = %s", (created["email"],))["User_ID"]
    colleague = app.test_client()
    login_token = token(colleague.get("/login"))
    assert colleague.post("/login", data={**created, "csrf_token": login_token}).status_code == 302
    assert colleague.get("/analysis").status_code == 200
    assert (
        admin.post(
            f"/admin/users/{user_id}/update",
            data={"csrf_token": csrf_token, "role": "Analyst", "active": "0"},
        ).status_code
        == 302
    )
    assert colleague.get("/analysis").location == "/login"
    assert (
        colleague.post("/login", data={**created, "csrf_token": token(colleague.get("/login"))}).status_code
        == 401
    )
    assert admin.get("/admin/activity").status_code == 200
    assert b"user.access_updated" in admin.get("/admin/activity").data
    assert (
        admin.post(
            "/admin/users/1/update",
            data={"csrf_token": csrf_token, "role": "Analyst", "active": "0"},
        ).status_code
        == 302
    )
    assert admin.get("/admin/users").status_code == 200


def test_password_change_revokes_prior_session(app):
    with app.app_context():
        execute(
            "INSERT INTO Users (Role, Name, Email, Password) VALUES (%s, %s, %s, %s)",
            (
                "Analyst",
                "Password test",
                "passwordtest@example.invalid",
                bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode(),
            ),
        )
    browser = app.test_client()
    csrf_token = login(browser, "passwordtest")
    second = app.test_client()
    login(second, "passwordtest")
    assert (
        browser.post(
            "/account/password",
            data={
                "csrf_token": csrf_token,
                "current_password": "incorrect",
                "new_password": "another synthetic password",
                "confirm_password": "another synthetic password",
            },
        ).status_code
        == 400
    )
    assert (
        browser.post(
            "/account/password",
            data={
                "csrf_token": csrf_token,
                "current_password": PASSWORD,
                "new_password": "another synthetic password",
                "confirm_password": "another synthetic password",
            },
        ).location
        == "/login"
    )
    assert second.get("/analysis").location == "/login"


def test_existing_schema_migration_preserves_accounts(app):
    database = f"epishield_migration_test_{uuid4().hex}"
    options = dict(
        host=app.config["DB_HOST"],
        port=app.config["DB_PORT"],
        user=app.config["DB_USER"],
        password=app.config["DB_PASSWORD"],
        autocommit=True,
    )
    with mysql.connector.connect(**options) as server, server.cursor() as query:
        query.execute(f"CREATE DATABASE `{database}`")
        try:
            query.execute(f"USE `{database}`")
            query.execute(
                "CREATE TABLE Users (User_ID INT PRIMARY KEY AUTO_INCREMENT, "
                "Role VARCHAR(32) NOT NULL, Name VARCHAR(100) NOT NULL, "
                "Email VARCHAR(100) NOT NULL UNIQUE, Password VARCHAR(255) NOT NULL) ENGINE=InnoDB"
            )
            query.execute(
                "INSERT INTO Users (Role, Name, Email, Password) "
                "VALUES ('Admin', 'Existing user', 'existing@example.invalid', 'existing-hash')"
            )
            migrated = create_app({**app.config, "DB_NAME": database})
            first = migrated.test_cli_runner().invoke(args=["migrate-db"])
            assert first.exit_code == 0, first.exception
            again = migrated.test_cli_runner().invoke(args=["migrate-db"])
            assert "already current" in again.output
            with migrated.app_context():
                account = fetch_one("SELECT Password, Is_Active, Auth_Version FROM Users WHERE User_ID = 1")
                assert account == {"Password": "existing-hash", "Is_Active": 1, "Auth_Version": 1}
                assert fetch_one("SELECT COUNT(*) AS total FROM Audit_Events")["total"] == 0
        finally:
            query.execute(f"DROP DATABASE `{database}`")


def test_outbreak_and_resource_allocation(app):
    browser = app.test_client()
    csrf_token = login(browser, "admin")
    form = {"csrf_token": csrf_token}
    assert browser.get("/add-resource").status_code == 200
    assert browser.get("/add-outbreak").status_code == 200
    assert browser.get("/report-disease").status_code == 200
    assert (
        browser.post(
            "/add-resource", data={**form, "type": "Kits", "location": "Ward", "quantity": 10}
        ).status_code
        == 302
    )
    outbreak = {**form, "disease_id": 1, "location": "Example town", "start_date": "2025-01-01"}
    assert browser.post("/add-outbreak", data={**outbreak, "end_date": "2024-01-01"}).status_code == 200
    assert browser.post("/add-outbreak", data=outbreak).status_code == 302
    assert browser.get("/view-resources").status_code == 200
    assert browser.get("/view-outbreaks").status_code == 200
    assert browser.get("/resource_allocation").status_code == 200
    with app.app_context():
        resource_id = fetch_one("SELECT Resource_ID FROM Resources WHERE Type = 'Kits'")["Resource_ID"]
        outbreak_id = fetch_one("SELECT Outbreak_ID FROM Outbreaks WHERE Location = 'Example town'")[
            "Outbreak_ID"
        ]
    allocation = {"resource_id": resource_id, "outbreak_id": outbreak_id}
    browser.post("/resource_allocation", data={**form, **allocation, "quantity_allocated": -1})

    def allocate(_):
        with app.test_client() as client:
            csrf_token = login(client, "admin")
            client.post(
                "/resource_allocation", data={**allocation, "quantity_allocated": 7, "csrf_token": csrf_token}
            )

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(allocate, range(2)))
    assert browser.get("/api/v1/resources/summary").json == {
        "data": {"total": 10, "allocated": 7, "available": 3}
    }
    with app.app_context():
        assert fetch_one("SELECT COUNT(*) AS rows_added FROM Resource_Allocation")["rows_added"] == 1
        with pytest.raises(mysql.connector.IntegrityError):
            execute(
                "INSERT INTO Resource_Allocation (Resource_ID, Outbreak_ID, Quantity_Allocated) VALUES (%s, %s, 1)",
                (resource_id, 987654),
            )
        with pytest.raises(mysql.connector.Error):
            execute("UPDATE Resources SET Allocated = 11 WHERE Resource_ID = %s", (resource_id,))
    assert (
        browser.post(
            "/view-resources", data={**form, **allocation, "update_quantity": "1", "quantity": 6}
        ).status_code
        == 302
    )
    assert browser.get("/api/v1/resources/summary").json["data"]["total"] == 10
    assert (
        browser.post(
            "/view-outbreaks", data={**form, "outbreak_id": outbreak_id, "delete_outbreak": "1"}
        ).status_code
        == 302
    )
    assert browser.get("/api/v1/resources/summary").json["data"]["allocated"] == 0
    with app.app_context():
        assert fetch_one("SELECT COUNT(*) AS rows_added FROM Resource_Allocation")["rows_added"] == 0


def test_db_error_does_not_leak_details(app, monkeypatch):
    from epidemic_management import auth

    def offline(*args):
        raise mysql.connector.Error("private database information", errno=2003)

    monkeypatch.setattr(auth, "fetch_one", offline)
    browser = app.test_client()
    with browser.session_transaction() as state:
        state["user_id"] = 100
    response = browser.get("/api/v1/resources/summary")
    assert response.status_code == 503
    assert b"private database information" not in response.data


def test_login_throttle(app):
    browser = app.test_client()
    path = "/login"
    remote_address = {"REMOTE_ADDR": "198.51.100.9"}
    csrf_token = token(browser.get(path, environ_overrides=remote_address))
    form = {"csrf_token": csrf_token, "email": "unknown@example.invalid", "password": "incorrect"}
    for _ in range(10):
        assert browser.post(path, data=form, environ_overrides=remote_address).status_code == 401
    assert browser.post(path, data=form, environ_overrides=remote_address).status_code == 429


def test_transaction_rolls_back(app):
    from epidemic_management.database import cursor

    with app.app_context():
        with pytest.raises(RuntimeError, match="simulated failure"):
            with cursor(transaction=True) as query:
                query.execute(
                    "INSERT INTO Resources (Type, Location, Quantity, Allocated) VALUES (%s, %s, %s, %s)",
                    ("Rollback test", "Test warehouse", 5, 0),
                )
                raise RuntimeError("simulated failure")
        assert fetch_one("SELECT Resource_ID FROM Resources WHERE Type = %s", ("Rollback test",)) is None


def test_production_requires_verified_database_configuration():
    with pytest.raises(RuntimeError, match="DB_SSL_CA"):
        create_app(
            {
                "SECRET_KEY": uuid4().hex,
                "PRODUCTION": True,
                "DB_USER": "demo",
                "DB_PASSWORD": "configuration-fixture",
                "DB_SSL_CA": None,
            }
        )


def test_allocation_api(app):
    operator = app.test_client()
    login(operator, "worker")
    headers = {"X-CSRFToken": operator.get("/api/v1/session").json["data"]["csrf_token"]}

    with app.app_context():
        execute(
            "INSERT INTO Resources (Type, Location, Quantity, Allocated) VALUES ('API kits', 'Demo', 3, 0)"
        )
        execute(
            "INSERT INTO Outbreaks (Disease_ID, Location, Start_Date) VALUES (1, 'API demo', '2025-01-15')"
        )

    outbreak = next(
        row for row in operator.get("/api/v1/outbreaks").json["data"] if row["location"] == "API demo"
    )
    resource = next(
        row for row in operator.get("/api/v1/resources").json["data"] if row["type"] == "API kits"
    )
    assert outbreak["start_date"] == "2025-01-15"
    payload = {"resource_id": resource["id"], "outbreak_id": outbreak["id"], "quantity": 2}
    url = "/api/v1/allocations"
    analyst = app.test_client()
    analyst_token = login(analyst, "analyst")
    assert analyst.post(url, json=payload, headers={"X-CSRFToken": analyst_token}).status_code == 403
    assert operator.post(url, json=payload).status_code == 400
    assert operator.post(url, json={**payload, "quantity": True}, headers=headers).status_code == 422
    assert (
        operator.post(url, json={**payload, "outbreak_id": 2_147_483_647}, headers=headers).status_code == 404
    )
    result = operator.post(url, json=payload, headers=headers)
    assert result.status_code == 201
    assert operator.get(result.headers["Location"]).json == result.json
    assert operator.post(url, json=payload, headers=headers).status_code == 409
