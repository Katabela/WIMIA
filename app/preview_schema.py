"""Additive upgrade for isolated SQLite previews created with db.create_all()."""
from sqlalchemy import inspect
from app.extensions import db


def ensure_preview_schema():
    if db.engine.dialect.name != "sqlite":
        raise RuntimeError("Preview schema upgrader is SQLite-only.")
    # Existing staging previews have no Alembic revision history.
    # Never drop or rewrite data, and run idempotently before ORM queries.
    with db.engine.begin() as connection:
        inspector = inspect(connection)
        for table, additions in (
            ("event_days", (("title", "VARCHAR(150)"), ("location", "VARCHAR(200)"), ("notes", "TEXT"))),
            ("notifications", (("requested_by_id", "INTEGER REFERENCES users(id) ON DELETE SET NULL"),)),
            ("flight_info", (("checkin_url", "VARCHAR(500)"),)),
            ("users", (("date_of_birth", "DATE"), ("profile_photo", "BLOB"),
                       ("profile_photo_version", "VARCHAR(32)"), ("profile_prompt_dismissed", "BOOLEAN NOT NULL DEFAULT 0"))),
        ):
            columns = {c["name"] for c in inspector.get_columns(table)}
            for name, sql_type in additions:
                if name not in columns:
                    connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")
