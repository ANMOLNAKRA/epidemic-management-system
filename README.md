# EpiShield

EpiShield is an interactive Flask application for recording patients, reporting diseases and outbreaks, and assigning available supplies to outbreaks. It is a resume project with fictional records. Do not enter real patient information in the public deployment.

## Access and workflows

| Role | Patient records | Report diseases and manage outbreaks | Resource operations | Analysis and API |
| --- | --- | --- | --- | --- |
| Admin | Manage | Manage | Manage stock, reserves and allocations | View |
| Healthcare Worker | Manage | Manage | Manage stock and outbreak allocations | — |
| Analyst | — | View outbreaks | View stock and allocations | View aggregate results |

## Architecture

```mermaid
flowchart LR
    Browser[Browser with Jinja pages] --> Flask[Flask app factory]
    API[Authenticated API client] --> Flask
    Flask --> Modules[Auth, patients, outbreaks, inventory, analytics]
    Modules --> DB[Request-scoped MySQL connection]
    DB --> MySQL[(MySQL with InnoDB)]
```

The Flask factory reads settings and builds the same application for local development, tests and Gunicorn. Blueprints group routes by workflow. Validation happens on the server, and MySQL enforces relationships and numeric constraints. Allocations lock the affected rows and update stock in one transaction. Total stock includes allocated stock. Available stock is total minus allocated. Manual reserves are included in allocated stock and can be adjusted by administrators.

```mermaid
erDiagram
    DISEASES ||--o{ PATIENTS : classifies
    DISEASES ||--o{ OUTBREAKS : classifies
    OUTBREAKS ||--o{ RESOURCE_ALLOCATION : receives
    RESOURCES ||--o{ RESOURCE_ALLOCATION : supplies
    USERS {
        int User_ID PK
        string Email UK
        string Role
        string Password
    }
```

```text
epidemic_management/   Flask factory, Blueprints, SQL, Jinja and static assets
tests/                 Pytest validation and MySQL integration tests
.github/workflows/     GitHub Actions test and image build
Dockerfile             Production image with Gunicorn
compose.yaml           Optional local application and MySQL
render.yaml            Render Blueprint for the web service
```

## Local setup on Windows

Run these commands from the repository root with Python 3.14 and MySQL 8 installed.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Store the generated value in `SECRET_KEY` in `.env`. In MySQL Workbench or the MySQL shell, create a new `epidemic_management_dev` database and a dedicated user. Grant that user schema privileges for initialization or initialize with a separate schema-management account. The running application needs `SELECT`, `INSERT`, `UPDATE`, and `DELETE`. Set `DB_USER` and `DB_PASSWORD` in `.env`. Use the database account's actual host permissions for your connection. Keep `.env` private.

For a new local database, run the following in Workbench as a MySQL administrator. Replace the example password before running it.

```sql
CREATE DATABASE epidemic_management_dev CHARACTER SET utf8mb4;
CREATE USER 'epishield_dev'@'localhost' IDENTIFIED BY 'REPLACE_WITH_A_NEW_LOCAL_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, REFERENCES
ON epidemic_management_dev.* TO 'epishield_dev'@'localhost';
```

```powershell
.\.venv\Scripts\python.exe -m flask --app epidemic_management init-db
.\.venv\Scripts\python.exe -m flask --app epidemic_management auth create-user
.\.venv\Scripts\python.exe -m flask --app epidemic_management run
```

The user command prompts for email, name, role and password. Sign in with the email at `http://127.0.0.1:5000`. To seed examples, initialize a separate database with a name ending in `_demo`, point `.env` to it, and run `flask --app epidemic_management seed-demo` using the same interpreter. The seed command creates neither accounts nor default passwords.

An Admin can create accounts and change or disable their roles at `/admin/users`. Each user can change their password at `/account/password`; this signs out all existing sessions for that account. Disabling or changing a role also revokes existing sessions. Admins can review change events at `/admin/activity`. Patient records can be edited from the patient list, which has server-side search, status filtering and pages of 50 records. Account passwords are stored as bcrypt hashes, never as plaintext.

`DB_HOST`, `DB_PORT`, and `DB_NAME` select the MySQL instance and schema. `DB_SSL_CA` accepts a PEM certificate path and enables CA and hostname verification. `APP_ENV=production` requires the CA and database credentials and enables secure session cookies. Configure `TRUST_PROXY=1` only when every request arrives behind one trusted reverse proxy. `RATELIMIT_STORAGE_URI` selects the rate-limit backend. The default is process-local and resets on restart. The container runs one threaded worker. Configure shared rate-limit storage and install its driver before scaling workers or replicas.

### Schema changes

`epidemic_management/sql/001_initial.sql` is the initial schema for empty databases. `init-db` refuses schemas that already contain tables. `Epidemic_management_sql.sql` is the legacy reference. Apply future changes as separate numbered SQL scripts against a disposable copy and verify backups before applying reviewed migrations. For an existing installation, check the actual schema version, sample totals and foreign keys. In particular, review stock totals, allocations and any legacy default accounts because the old code could reduce both available and total stock when creating an allocation. Existing records need an explicit reconciliation decision before integer and stock constraints are applied. MySQL DDL can implicitly commit, so verify each migration and prepare a restore procedure.

For databases created from the earlier `001_initial.sql`, run `flask --app epidemic_management migrate-db` with a schema-management account **before** deploying the new application. It adds active status and session version fields to `Users` and creates `Audit_Events`. The command is safe to rerun after a partial failure and reports when the schema is current. `002_accounts_audit.sql` documents the same changes for manual review. Existing signed-in sessions will need to sign in again. Use a separate account with only data access for the running application.

## API

The API uses the signed session established by the login form. Requests without a session receive `401` once request validation passes. Users without the required role receive `403`. `GET` requests have no request body. Admins, Healthcare Workers and Analysts can read outbreak, inventory and allocation records. Admins and Healthcare Workers can create allocations. Admins and Analysts can access the summary endpoints.

| Endpoint | Example `200` JSON |
| --- | --- |
| `GET /api/v1/session` | `{"data":{"role":"Admin","csrf_token":"…"}}` |
| `GET /api/v1/outbreaks` | `{"data":[{"id":1,"disease":"Demo respiratory illness","location":"Fictional District","start_date":"2025-01-15","end_date":null,"cases":12}]}` |
| `GET /api/v1/resources` | `{"data":[{"id":1,"type":"Protective equipment kits","location":"Demo Warehouse","available":85}]}` |
| `GET /api/v1/allocations/1` | `{"data":{"id":1,"resource_id":1,"outbreak_id":1,"quantity":15}}` |
| `GET /api/v1/outbreaks/summary` | `{"data":[{"disease":"Demo respiratory illness","outbreaks":1,"cases":12}]}` |
| `GET /api/v1/resources/summary` | `{"data":{"total":100,"allocated":15,"available":85}}` |
| `GET /healthz` | `{"status":"ok"}` |
| `GET /readyz` | `{"status":"ready"}` |

`/readyz` returns `503` when MySQL is unavailable. Protected API errors use the form `{"error":"Forbidden","status":403}`.

To create an allocation, send `POST /api/v1/allocations` with `Content-Type: application/json` and `X-CSRFToken` from `GET /api/v1/session`. Use the same signed-in browser session for both requests. For example, `{"resource_id":1,"outbreak_id":1,"quantity":2}` returns `201 Created` and a `Location` header pointing to the new record. Insufficient stock returns `409`. Missing records return `404`, and invalid fields return `422`. The API and the dashboard use the same stock transaction.

## Docker and tests

With Docker Desktop running, set `SECRET_KEY` and `DB_PASSWORD` in `.env` and use a separate `DB_NAME` ending in `_demo`. Compose runs a private MySQL service backed by a named volume and exposes the web app on loopback.

```powershell
docker compose up --build -d
docker compose exec web flask --app epidemic_management init-db
docker compose exec web flask --app epidemic_management seed-demo
docker compose exec web flask --app epidemic_management auth create-user
```

Open `http://127.0.0.1:8000`. `docker compose down` stops the services and preserves the volume.

Integration tests require a disposable local MySQL server. Set `TEST_MYSQL_HOST=127.0.0.1` and configure `TEST_MYSQL_PORT`, `TEST_MYSQL_USER`, and `TEST_MYSQL_PASSWORD` for that server in your shell. That test account must be able to create and drop a uniquely named test database. The application database from `.env` is never used by the tests. Without `TEST_MYSQL_HOST` the MySQL tests are skipped.

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check epidemic_management tests
.\.venv\Scripts\python.exe -m pytest -q
```

GitHub Actions starts its own MySQL service, runs Ruff and Pytest, and builds the image. Enable required checks on the deployment branch before relying on automatic deploys.

## Cloud deployment

### Vercel Hobby and TiDB Cloud Starter

Use a free, **MySQL-compatible** TiDB Cloud Starter instance with an empty `epishield_demo` database. Set up the cloud demo with synthetic records only. Initialize and seed from a trusted terminal before publishing. Vercel runs `wsgi.py` as a Python function and loads the same Flask app used on Windows. [Vercel Flask guide](https://vercel.com/docs/frameworks/backend/flask), [TiDB public TLS endpoint](https://docs.pingcap.com/tidbcloud/connect-via-standard-connection-serverless/)

On a dedicated TiDB demo instance, an administrator should check `SELECT @@GLOBAL.tidb_enable_check_constraint;` and run `SET GLOBAL tidb_enable_check_constraint = ON;` if it is disabled. Then use the Flask `init-db`, `seed-demo`, and `auth create-user` commands above with `DB_SSL_CA=certifi` and the TLS hostname and port from TiDB. Configure the bootstrap account privately and use an application account with only data access for Vercel. Verify that the hosted instance enforces foreign keys, check constraints and allocation transactions before using it for a public demonstration. [TiDB check constraints](https://docs.pingcap.com/tidb/stable/constraints/#check)

Configure the Vercel project to deploy the `upgrade/portfolio` branch, with these Production environment variables:

| Variable | Value |
| --- | --- |
| `APP_ENV` | `production` |
| `SECRET_KEY` | A private random value of at least 32 characters |
| `DB_HOST`, `DB_PORT` | The TLS endpoint and port from the TiDB **Connect** dialog |
| `DB_NAME` | `epishield_demo` |
| `DB_USER`, `DB_PASSWORD` | The full TiDB application username and its private password |
| `DB_SSL_CA` | `certifi` |
| `TRUST_PROXY` | `1` |

Verify the dashboard, `/healthz`, `/readyz`, an authenticated API request and an authorized test allocation after deployment. Flask's in-memory login rate limit is per function instance on Vercel. Use a shared backend if you need a single limit across instances. [Vercel environment variables](https://vercel.com/docs/environment-variables), [Vercel forwarding headers](https://vercel.com/docs/headers/request-headers)

### Render and native MySQL alternatives

| Option | Cost and limits | Persistence and setup |
| --- | --- | --- |
| Render Free + Aiven Developer | US$5/month for managed MySQL. The free web service sleeps after 15 minutes idle. Aiven lists 1 GB RAM and 8 GB storage on one database node. | Aiven keeps the database online and provides daily disaster recovery backups. Point-in-time recovery requires a higher plan. Set up two providers and connect over verified TLS. [Render limits](https://render.com/docs/free), [Aiven Developer plan](https://aiven.io/developer-tier-pg-mysql) |
| Railway Hobby | US$5/month includes US$5 of usage. Running the app and database can increase the bill, and Hobby includes up to a 5 GB volume per service. | The MySQL template and web app can share a private project network. Configure backups and validate the database TLS setup for the chosen service. [Railway pricing](https://docs.railway.com/pricing/plans), [Railway MySQL](https://docs.railway.com/databases/mysql) |

1. Create the provider accounts and approve the cost and public deployment. The proposed setup is [Render](https://render.com/docs/free) for the Flask service and [Aiven for MySQL](https://aiven.io/pricing/mysql) for the database. Aiven lists its Developer tier at US$5 per month. Render's free web service sleeps after 15 minutes without traffic.
2. Create a fresh `epishield_demo` database and download its provider CA. From a trusted machine, run the schema and synthetic seed commands with the cloud host, port and CA configured. Create a limited demo account using the Flask user command. For public review, share only an Analyst account through a private channel. Use separate credentials with narrower grants for the running app.
3. Connect the approved GitHub repository to Render and configure the Blueprint in `render.yaml`. Add the CA as a Render Secret File named `mysql-ca.pem` and set the database host, port, user and password in the provider dashboard. The Ready endpoint must pass before serving traffic. [Render Blueprint reference](https://render.com/docs/blueprint-spec), [Render secret files](https://render.com/docs/configure-environment-variables)
4. Confirm HTTPS, then verify sign-in, Analyst access, the aggregate API, and management workflows with private operator accounts. Record the verified URL here once deployment is complete.

## Security and limits

The app uses bcrypt, server-side role checks, CSRF protection, a Content Security Policy, parameterized SQL and sanitized error responses. Signed browser cookies expire after eight hours of inactivity. Disabled accounts and changed passwords or roles invalidate prior sessions on their next request. Activity events record the actor, action, target identifier and time within each write transaction, without copying patient names or addresses. The app does not implement MFA, email-based password recovery, tamper-resistant audit storage, automated backup restoration, or a shared rate-limit service on Vercel. The current analytics report aggregate counts by disease and status and do not infer links between individual patients and outbreaks. Use fictional records only in shared deployments.
