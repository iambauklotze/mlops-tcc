"""API and prediction-log helpers on SYNTHETIC files (no real AIS)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest
from fastapi.testclient import TestClient

import serving.app as api
from serving.predict_job import already_logged, region_filter


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(api, "DATA_DIR", tmp_path)
    return TestClient(api.app)


def _write_state(root: Path, t: datetime) -> None:
    (root / "models" / "champion").mkdir(parents=True)
    (root / "models" / "champion" / "meta.json").write_text(
        json.dumps({"kinds": {"rio": "forest", "santos": "linear"}, "version": 3})
    )
    rec = {
        "t": t.isoformat(),
        "target_time": (t + timedelta(hours=12)).isoformat(),
        "port": "rio",
        "kind": "forest",
        "champion_version": 3,
        "yhat": 20.5,
        "features": {"anchored": 20},
    }
    (root / "predictions").mkdir()
    (root / "predictions" / "latest.json").write_text(json.dumps([rec]))
    (root / "predictions" / "log.jsonl").write_text(json.dumps(rec) + "\n")


def test_health_is_degraded_without_state(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "degraded"


def test_latest_predictions_and_health(client: TestClient, tmp_path: Path) -> None:
    t = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    _write_state(tmp_path, t)
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["champion"]["version"] == 3
    latest = client.get("/predictions/latest").json()
    assert latest[0]["yhat"] == 20.5 and "features" not in latest[0]
    assert len(client.get("/predictions?port=rio&hours=2").json()) == 1
    assert client.get("/predictions?port=recife").status_code == 422


def test_stale_predictions_degrade_health(client: TestClient, tmp_path: Path) -> None:
    _write_state(tmp_path, datetime.now(UTC) - timedelta(hours=3))
    assert client.get("/health").json()["status"] == "degraded"


def test_prediction_log_is_idempotent_per_hour_and_version(tmp_path: Path) -> None:
    t = datetime(2026, 12, 6, 1, tzinfo=UTC)
    log = tmp_path / "log.jsonl"
    log.write_text(json.dumps({"t": t.isoformat(), "port": "rio", "champion_version": 3}) + "\n")
    assert already_logged(log, t, 3) == {"rio"}
    assert already_logged(log, t, 4) == set()
    assert already_logged(tmp_path / "missing.jsonl", t, 3) == set()


def test_region_filter_keeps_only_positions_near_ports() -> None:
    boxes = {"p": [[-24.0, -46.0], [-23.0, -45.0]]}
    df = pl.DataFrame({"lat": [-23.5, -25.0, -10.0], "lon": [-45.5, -46.5, -38.0]})
    assert df.filter(region_filter(boxes)).height == 2  # inside, inside margin; not Salvador
