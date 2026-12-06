"""Prediction API (Plan B, P-22/P-23): serves the hourly batch predictions.

Predictions are computed by serving.predict_job every hour and read from
data/predictions; the API itself stays light (no model inference per request),
which fits the 1 GB server next to the collector.

Endpoints:
  GET /health                      champion, freshness of predictions and of the collector
  GET /predictions/latest          queue predicted for t + 12 h, per port
  GET /predictions?port=rio&hours=24   recent prediction log
  GET /champion                    what is served and its walk-forward MAE
  GET /monitoring                  drift, real MAE with delayed labels, retrain triggers
  GET /monitoring/report           the same as a small HTML page
  GET /anomalies                   flow anomaly status per port (agent persona)

Run: uvicorn serving.app:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse

DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))
STALE_AFTER = timedelta(minutes=90)  # an hourly job missing one run is tolerated

app = FastAPI(
    title="Fila de navios fundeados (TCC MLOps portuário)",
    version="1.0",
    description="Previsão do número de navios de carga e tanque fundeados em 12 h, por porto.",
)


def _read_json(path: Path):
    if not path.exists():
        raise HTTPException(status_code=503, detail=f"{path.name} not available yet")
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/health")
def health() -> dict:
    out: dict = {"status": "ok", "checked_at": datetime.now(UTC).isoformat()}
    try:
        meta = _read_json(DATA_DIR / "models" / "champion" / "meta.json")
        out["champion"] = {"version": meta["version"], "kinds": meta["kinds"]}
    except HTTPException:
        out["status"] = "degraded"
        out["champion"] = None
    latest = DATA_DIR / "predictions" / "latest.json"
    if latest.exists():
        t = datetime.fromisoformat(json.loads(latest.read_text())[0]["t"])
        age = datetime.now(UTC) - t
        out["last_prediction_t"] = t.isoformat()
        out["prediction_age_min"] = round(age.total_seconds() / 60, 1)
        if age > STALE_AFTER:
            out["status"] = "degraded"
    else:
        out["status"] = "degraded"
        out["last_prediction_t"] = None
    hb = DATA_DIR / "ops" / "heartbeat"
    out["collector_heartbeat_age_s"] = (
        round(time.time() - hb.stat().st_mtime, 1) if hb.exists() else None
    )
    return out


@app.get("/predictions/latest")
def latest() -> list[dict]:
    rows = _read_json(DATA_DIR / "predictions" / "latest.json")
    return [{k: v for k, v in r.items() if k != "features"} for r in rows]


@app.get("/predictions")
def history(
    port: str | None = Query(None, pattern="^(santos|rio)$"),
    hours: int = Query(24, ge=1, le=24 * 30),
) -> list[dict]:
    path = DATA_DIR / "predictions" / "log.jsonl"
    if not path.exists():
        raise HTTPException(status_code=503, detail="prediction log not available yet")
    since = datetime.now(UTC) - timedelta(hours=hours)
    out = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if (port is None or r["port"] == port) and datetime.fromisoformat(r["t"]) >= since:
                out.append({k: v for k, v in r.items() if k != "features"})
    return out


@app.get("/champion")
def champion() -> dict:
    return _read_json(DATA_DIR / "models" / "champion" / "meta.json")


@app.get("/monitoring")
def monitoring() -> dict:
    """Latest monitoring report: data quality, drift, real MAE and retrain triggers."""
    return _read_json(DATA_DIR / "monitoring" / "latest.json")


@app.get("/anomalies")
def anomalies() -> dict:
    """Flow anomaly status per port at the last hourly run (robust z-score, P-18)."""
    report = _read_json(DATA_DIR / "monitoring" / "latest.json")
    if "anomalies" not in report:
        raise HTTPException(status_code=503, detail="anomaly status not available yet")
    return {"t": report["generated_at"], "ports": report["anomalies"]}


@app.get("/monitoring/report", response_class=HTMLResponse)
def monitoring_report() -> str:
    path = DATA_DIR / "monitoring" / "report.html"
    if not path.exists():
        raise HTTPException(status_code=503, detail="report not available yet")
    return path.read_text(encoding="utf-8")
