import os
from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf import CSRFProtect
from mysql.connector import Error
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from .database import close_db, get_db, register_commands

limiter = Limiter(get_remote_address)
csrf = CSRFProtect()


def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__)
    production = os.getenv("APP_ENV") == "production"
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY"),
        PRODUCTION=production,
        DB_HOST=os.getenv("DB_HOST", "127.0.0.1"),
        DB_PORT=int(os.getenv("DB_PORT", "3306")),
        DB_NAME=os.getenv("DB_NAME", "epidemic_management"),
        DB_USER=os.getenv("DB_USER"),
        DB_PASSWORD=os.getenv("DB_PASSWORD"),
        DB_SSL_CA=os.getenv("DB_SSL_CA"),
        SESSION_COOKIE_SECURE=production,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=64 * 1024,
        RATELIMIT_STORAGE_URI=os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
        TRUST_PROXY=os.getenv("TRUST_PROXY") == "1",
    )
    if test_config is not None:
        app.config.update(test_config)
    if not app.config["SECRET_KEY"] or len(app.config["SECRET_KEY"]) < 32:
        raise RuntimeError("Set SECRET_KEY to a random value of at least 32 characters.")
    if app.config["PRODUCTION"]:
        if not all(app.config[key] for key in ("DB_USER", "DB_PASSWORD", "DB_SSL_CA")):
            raise RuntimeError("Production requires DB_USER, DB_PASSWORD and DB_SSL_CA.")
        if app.config["DEBUG"]:
            raise RuntimeError("Disable Flask debug mode in production.")
    if app.config["TRUST_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

    from . import admin, analytics, auth, inventory, outbreaks, patients

    csrf.init_app(app)
    limiter.init_app(app)
    app.teardown_appcontext(close_db)
    register_commands(app)
    for module in (auth, admin, patients, inventory, outbreaks, analytics):
        app.register_blueprint(module.bp)

    @app.get("/healthz")
    def health():
        return jsonify(status="ok")

    @app.get("/readyz")
    def readiness():
        try:
            get_db()
        except Error:
            return jsonify(status="unavailable"), 503
        return jsonify(status="ready")

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith("/api/"):
            return jsonify(error=error.name, status=error.code), error.code
        return render_template("error.html", status=error.code, title=error.name), error.code

    @app.errorhandler(Error)
    def database_error(error):
        app.logger.error("Database request failed (%s)", error.errno)
        if request.path.startswith("/api/"):
            return jsonify(error="Service Unavailable", status=503), 503
        return render_template("error.html", status=503, title="Service unavailable"), 503

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        if request.path != "/healthz" and request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
