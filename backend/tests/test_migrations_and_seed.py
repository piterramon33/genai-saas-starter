from __future__ import annotations

from pathlib import Path

from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, inspect, select

from alembic import command
from app import seed as seed_module
from app.db import Base, SessionLocal
from app.models import Plan, Review, User

BACKEND = Path(__file__).resolve().parent.parent


def test_alembic_migration_matches_models(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'migrated.db').as_posix()}"
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")

    engine = create_engine(url)
    insp = inspect(engine)
    for table in Base.metadata.sorted_tables:
        assert {c["name"] for c in insp.get_columns(table.name)} == {c.name for c in table.columns}
    with engine.connect() as conn:
        assert conn.execute(select(Plan.slug, Plan.monthly_review_quota)).all() == [("free", 50)]
    command.downgrade(cfg, "base")
    assert "users" not in inspect(create_engine(url)).get_table_names()


def test_seed_is_idempotent_and_demo_user_can_log_in(client: TestClient) -> None:
    seed_module.seed()
    seed_module.seed()
    with SessionLocal() as db:
        assert db.scalar(select(func.count(User.id))) == 1
        assert db.scalar(select(func.count(Review.id))) == len(seed_module.SAMPLES)
    res = client.post(
        "/auth/login", json={"email": seed_module.DEMO_EMAIL, "password": seed_module.DEMO_PASSWORD}
    )
    assert res.status_code == 200
    overview = client.get("/api/overview").json()
    assert overview["usage"]["used"] == len(seed_module.SAMPLES)
