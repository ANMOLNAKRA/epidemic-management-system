# EpiShield handover

## What changed

The original Flask routes now live in Blueprints. The factory in `epidemic_management/__init__.py` reads configuration, enables common middleware, and registers those routes. The same package entry point runs on Windows through Flask and in the Linux container through Gunicorn. The MySQL schema remains relational, with an explicit initialization command and a separate seed command for synthetic data.

Users sign in with a unique email address. The application looks up the account's current role before opening any protected route. Analysts can see aggregate reports, stock, and outbreak records. Staff and administrators can manage patient and outbreak records. Only administrators can set unassigned reserves. A public demo can use a private operator account plus a separately shared read-only Analyst account.

## File inventory

Paths below reflect changes to the original working project. The first Git commit will record all included files as additions because the repository had no prior commits.

| Change | Files |
| --- | --- |
| Added at the root | `.gitignore`, `.dockerignore`, `.env.example`, `Dockerfile`, `compose.yaml`, `render.yaml`, `pyproject.toml`, `requirements.txt`, `requirements-dev.txt`, `README.md`, `HANDOVER.md`, `.github/workflows/ci.yml`, `tests/test_workflows.py` |
| Added under `epidemic_management/` | `__init__.py`, `analytics.py`, `auth.py`, `database.py`, `inventory.py`, `outbreaks.py`, `patients.py`, `validation.py`, `sql/001_initial.sql`, `sql/demo.sql`, `static/css/styles.css`, `static/js/tables.js`, `templates/error.html` |
| Modified editor and application entry points | `.vscode/settings.json`, `epidemic_management/.vscode/settings.json`, `epidemic_management/app.py` |
| Cleaned trailing whitespace | `epidemic_management/# generate_flowchart.py`, `epidemic_management/Epidemic_management_sql.sql` |
| Modified under `epidemic_management/templates/` | `add_outbreak.html`, `add_patient.html`, `add_resource.html`, `analysis.html`, `base.html`, `index.html`, `login.html`, `report_disease.html`, `resource_allocation.html`, `view_outbreaks.html`, `view_patients.html`, `view_resources.html` |
| Removed under `epidemic_management/` | `db_config.py`, `models.py`, `templates/outbreaks.html`, `templates/patients.html`, `templates/resources.html` |
| Local workspace only | `.venv/` holds the Windows environment. `.local-mysql/` holds disposable MySQL state and verification files. Six previously staged `.pyc` files are excluded from version control. |

The source SQL and the images remain available in the repository. The package factory initializes the new schema only through the explicit CLI command. The working local database was outside the verification instance.

## Verification

- The original application ran against MySQL 8.0.37 on a disposable instance. The observed role escalation and missing resource location reproduced the audit findings.
- The upgraded Windows application ran in the workspace's Python 3.14 virtual environment. The demo schema initialized and loaded synthetic fixtures. HTTP smoke checks exercised sign-in, analytics, resource and outbreak listings, resource allocations, static assets, the API, and both health endpoints.
- Pytest passed 12 cases against the disposable MySQL server. This includes identity and authorization, CSRF, rate limiting, validation, patient lifecycle, concurrent allocations, stock release, rollback, foreign keys, and safe error responses. Ruff lint and format checks passed.
- The Docker image built successfully. Gunicorn served the health endpoint and login page from a temporary non-root Linux container.
- The isolated Docker Compose stack passed schema initialization, synthetic seeding, account creation, sign-in, readiness, and the stock summary API.
- GitHub Actions results, managed MySQL connectivity, and a live deployment URL require an approved remote repository and cloud deployment. Native browser access was unavailable for visual verification in this session.

## Vercel and REST API update

The upgrade branch adds `wsgi.py`, `.python-version`, `.vercelignore`, and `vercel.json`. The allocation API uses the same database transaction as the dashboard. The schema uses table-level `CHECK` constraints that were tested on both MySQL 8.0 and TiDB 8.5.4. The GitHub repository's original license and history are included on the upgrade branch.

## Interview practice

**Why use an app factory and Blueprints?** The factory configures a new app instance for the current environment. Blueprints group routes by domain, so the application can keep a single deployable service and still isolate changes to authentication, inventory, or patient management.

**How does the app avoid overallocating stock?** The allocation transaction locks the outbreak and the selected resource, reads the available quantity, and inserts the allocation and updates the allocated total together. A competing request waits and sees the updated quantity before it can allocate. Deleting an outbreak releases the linked quantities and removes the rows in one transaction.

**How are authentication and authorization tested separately?** Tests sign in using a synthetic account and verify its session. They then submit requests directly to routes outside the account's role. The Analyst can view aggregates but gets `403` from a patient route or a resource mutation. An unauthenticated API request returns `401`.

**Why test with MySQL instead of SQLite?** This project depends on MySQL's row-locking, foreign keys and numeric constraints. Running the integration suite on the same database engine checks behavior that a substitute engine might implement differently.

**How is a managed database connection secured?** The app reads credentials from the environment and uses the provided CA to verify both the server certificate and its hostname. The running app's MySQL user needs only data-access privileges. Schema changes use an explicit command with separate authorization.

## Résumé bullets

- Refactored a Flask and MySQL epidemic management app into domain Blueprints with role-based access, bcrypt authentication, and CSRF-protected forms.
- Implemented transactional inventory allocation and verified concurrent requests, foreign keys, and rollback behavior with a MySQL-backed Pytest suite.
- Packaged the application with Docker and Gunicorn, added GitHub Actions checks, and prepared a managed MySQL deployment using synthetic demo data.
