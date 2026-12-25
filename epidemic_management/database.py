from contextlib import contextmanager
from pathlib import Path

import certifi
import click
import mysql.connector
from flask import current_app, g


def get_db():
    if "db" not in g:
        config = current_app.config
        ca = config["DB_SSL_CA"]
        if ca == "certifi":
            ca = certifi.where()
        options = {"ssl_ca": ca, "ssl_verify_cert": True, "ssl_verify_identity": True} if ca else {}
        g.db = mysql.connector.connect(
            host=config["DB_HOST"],
            port=config["DB_PORT"],
            database=config["DB_NAME"],
            user=config["DB_USER"],
            password=config["DB_PASSWORD"],
            connection_timeout=5,
            autocommit=True,
            **options,
        )
    return g.db


def close_db(error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


@contextmanager
def cursor(*, transaction=False):
    connection = get_db()
    if transaction:
        connection.start_transaction()
    try:
        with connection.cursor(buffered=True, dictionary=True) as query:
            yield query
        if transaction:
            connection.commit()
    except Exception:
        if transaction:
            connection.rollback()
        raise


def fetch_all(sql, params=()):
    with cursor() as query:
        query.execute(sql, params)
        return query.fetchall()


def fetch_one(sql, params=()):
    with cursor() as query:
        query.execute(sql, params)
        return query.fetchone()


def execute(sql, params=()):
    with cursor() as query:
        query.execute(sql, params)
        return query.rowcount


def audit(query, actor_id, action, target_type, target_id):
    """Record a change in the same transaction as the change itself."""
    query.execute(
        "INSERT INTO Audit_Events (Actor_User_ID, Action, Target_Type, Target_ID) VALUES (%s, %s, %s, %s)",
        (actor_id, action, target_type, target_id),
    )


def register_commands(app):
    @app.cli.command("init-db")
    def init_db():
        """Initialize an explicitly configured, empty MySQL database."""
        with cursor() as query:
            query.execute("SHOW TABLES")
            if query.fetchone() is not None:
                raise click.ClickException("Select an empty database before initializing the schema.")
            query.execute("SELECT VERSION() AS server_version")
            if "tidb" in query.fetchone()["server_version"].lower():
                query.execute("SELECT @@GLOBAL.tidb_enable_check_constraint AS enabled")
                if not query.fetchone()["enabled"]:
                    raise click.ClickException(
                        "Enable TiDB CHECK constraints before initializing the demo schema."
                    )
            sql_path = Path(__file__).with_name("sql") / "001_initial.sql"
            query.execute(sql_path.read_text(encoding="utf-8"))
            while query.nextset():
                pass
        click.echo("Initialized the MySQL schema.")

    @app.cli.command("migrate-db")
    def migrate_db():
        """Upgrade the original schema without replacing its records."""
        with cursor() as query:
            query.execute("SHOW COLUMNS FROM Users LIKE 'Is_Active'")
            active_column = query.fetchone() is not None
            query.execute("SHOW COLUMNS FROM Users LIKE 'Auth_Version'")
            version_column = query.fetchone() is not None
            query.execute("SHOW TABLES LIKE 'Audit_Events'")
            audit_table = query.fetchone() is not None
            if active_column and version_column and audit_table:
                click.echo("Schema is already current.")
                return
            if not active_column:
                query.execute("ALTER TABLE Users ADD COLUMN Is_Active BOOLEAN NOT NULL DEFAULT TRUE")
            if not version_column:
                query.execute("ALTER TABLE Users ADD COLUMN Auth_Version INT NOT NULL DEFAULT 1")
            if not audit_table:
                query.execute(
                    "CREATE TABLE Audit_Events ("
                    "Event_ID BIGINT PRIMARY KEY AUTO_INCREMENT, "
                    "Actor_User_ID INT, Action VARCHAR(64) NOT NULL, "
                    "Target_Type VARCHAR(32) NOT NULL, Target_ID INT NOT NULL, "
                    "Occurred_At TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
                    "INDEX idx_audit_occurred (Occurred_At), "
                    "FOREIGN KEY (Actor_User_ID) REFERENCES Users(User_ID) ON DELETE SET NULL"
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
                )
        click.echo("Applied account and audit migration.")

    @app.cli.command("seed-demo")
    @click.confirmation_option(prompt="Populate the configured demo database with synthetic records?")
    def seed_demo():
        """Populate an initialized, empty demo database without creating accounts."""
        if not current_app.config["DB_NAME"].endswith("_demo"):
            raise click.ClickException("Configure a database whose name ends with _demo.")
        sql_path = Path(__file__).with_name("sql") / "demo.sql"
        with cursor(transaction=True) as query:
            for name in ("Diseases", "Patients", "Outbreaks", "Resources", "Resource_Allocation"):
                query.execute(f"SELECT 1 FROM {name} LIMIT 1")
                if query.fetchone():
                    raise click.ClickException("Demo tables must be empty before seeding.")
            query.execute(sql_path.read_text(encoding="utf-8"))
            while query.nextset():
                pass
        click.echo("Created synthetic demonstration records.")
