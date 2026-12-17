from sqlalchemy import create_engine, inspect, text

from app.db import models  # noqa: F401
from app.db.init import MIGRATIONS, _add_missing_columns
from app.db.session import Base


def test_v1_database_is_upgraded_in_place_without_losing_rows(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    Base.metadata.create_all(eng)
    with eng.begin() as c:  # make the database look like it was created before schema v2
        for _, (_, cols) in MIGRATIONS.items():
            for table, column, _ddl in cols:
                c.execute(text(f"ALTER TABLE {table} DROP COLUMN {column}"))
        c.execute(text("INSERT INTO research_runs (id, created_at, updated_at, status, mode, product_name, product_description, target_customer, "
                       "positioning_hypothesis, scope_json, current_revision, analysis_stale, review_active_seconds) "
                       "VALUES ('r1','2026-12-01 00:00:00','2026-12-01 00:00:00','APPROVED','LIVE','P','d','t','h','[]',1,0,0)"))
    assert "inference_mode" not in {c["name"] for c in inspect(eng).get_columns("research_runs")}
    _add_missing_columns(eng)
    _add_missing_columns(eng)  # idempotent
    cols = {c["name"] for c in inspect(eng).get_columns("research_runs")}
    assert {"inference_mode", "replay_id", "replay_json", "coverage_status", "coverage_json", "retry_state_json"} <= cols
    assert {"ordinal"} <= {c["name"] for c in inspect(eng).get_columns("claims")}
    with eng.connect() as c:
        row = c.execute(text("SELECT status, inference_mode, coverage_status FROM research_runs WHERE id='r1'")).one()
    assert tuple(row) == ("APPROVED", "LIVE", None)  # old projects are LIVE and have no coverage verdict (never invented)
