"""Database initialisation and migrations. Run with `python -m app.db.init`. Idempotent."""
from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.db import models  # noqa: F401  (register tables)
from app.db.session import Base, SessionFactory, get_engine

SCHEMA_VERSION = 2

# version -> (description, [(table, column, DDL type + default)])
# Additive only: existing rows keep working (replay/coverage columns are NULL or defaulted for projects created before they existed).
MIGRATIONS: dict[int, tuple[str, list[tuple[str, str, str]]]] = {
    2: ("replay mode, analysis coverage, retry visibility", [
        ("research_runs", "inference_mode", "VARCHAR(8) NOT NULL DEFAULT 'LIVE'"),
        ("research_runs", "replay_id", "VARCHAR(120)"),
        ("research_runs", "replay_json", "JSON"),
        ("research_runs", "coverage_status", "VARCHAR(10)"),
        ("research_runs", "coverage_json", "JSON"),
        ("research_runs", "retry_state_json", "JSON"),
        ("claims", "ordinal", "INTEGER NOT NULL DEFAULT 0"),
        ("agent_runs", "retries", "INTEGER NOT NULL DEFAULT 0"),
        ("agent_runs", "recorded_at", "DATETIME"),
    ]),
}


def _add_missing_columns(engine: Engine) -> None:
    insp = inspect(engine)
    with engine.begin() as conn:
        for _, (_, cols) in sorted(MIGRATIONS.items()):
            for table, column, ddl in cols:
                if table in insp.get_table_names() and column not in {c["name"] for c in insp.get_columns(table)}:
                    conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {ddl}'))


def init_db() -> int:
    engine = get_engine()
    Base.metadata.create_all(engine)  # creates missing tables (fresh databases get the current shape directly)
    _add_missing_columns(engine)       # upgrades tables created by an older version
    with SessionFactory() as s:
        for version, (description, _) in [(1, ("initial schema", []))] + sorted(MIGRATIONS.items()):
            if s.get(models.SchemaMigration, version) is None:
                s.add(models.SchemaMigration(version=version, description=description))
        s.commit()
    return SCHEMA_VERSION


if __name__ == "__main__":  # pragma: no cover
    print(f"database initialised at schema version {init_db()}")
