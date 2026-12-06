"""Hourly batch prediction job (Plan B, P-22): runs on the server next to the collector.

At hour t (UTC, floored), using only closed raw parts (data strictly before t):
1. read the last `window_days` of raw AIS frames into memory (no files written);
2. rebuild the hourly queue and the features at t, exactly as in training;
3. predict the queue at t + 12 h per port with the served champion;
4. append one record per port to data/predictions/log.jsonl (the prediction log
   that monitoring later joins with the matured label) and rewrite latest.json.

Idempotent: a (t, port, champion version) already in the log is not written twice.

Run: python -m serving.predict_job [--data-dir data] [--at 2026-12-06T12:00]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import yaml

from features.episodes import extract_episodes
from features.geofences import classify_positions, load_geofences
from features.queue import (
    FEATURES,
    QueueParams,
    build_dataset,
    hourly_counts,
    vessel_states,
    with_event_counts,
)
from features.treated import join_vessels
from ingest.normalize import normalize_day
from ml.anomaly import current_status
from ml.planb import load_champion, predict
from serving.monitor import build_report, render_html

log = logging.getLogger("predict_job")
WINDOW_DAYS = 9  # 7 seasonal days + 24 h signal memory (P-25) + margin
MARGIN_DEG = 1.5  # keep positions around the port boxes only (memory on a 1 GB server)


def region_filter(boxes: dict[str, Any]) -> pl.Expr:
    """Positions inside any port box grown by MARGIN_DEG (enough to see vessels leave)."""
    expr = pl.lit(False)
    for (la0, lo0), (la1, lo1) in boxes.values():
        expr = expr | (
            pl.col("lat").is_between(la0 - MARGIN_DEG, la1 + MARGIN_DEG)
            & pl.col("lon").is_between(lo0 - MARGIN_DEG, lo1 + MARGIN_DEG)
        )
    return expr


def read_window(
    data_dir: Path, start: datetime, end: datetime, boxes: dict[str, Any]
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Positions (near the ports) and static rows from raw days overlapping [start, end)."""
    pos, sta = [], []
    keep = region_filter(boxes)
    day = start.date()
    while day <= end.date():
        d = data_dir / "raw" / f"date={day:%Y-%m-%d}"
        if d.exists():
            p, s = normalize_day(d)
            pos.append(p.filter(keep & (pl.col("ts") >= start) & (pl.col("ts") < end)))
            sta.append(s)
        day += timedelta(days=1)
    if not pos:
        raise RuntimeError(f"no raw data between {start} and {end}")
    return pl.concat(pos), pl.concat(sta)


def features_at(
    pos: pl.DataFrame,
    sta: pl.DataFrame,
    t: datetime,
    boxes: dict[str, Any],
    fences_path: Path,
    params: QueueParams,
) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """Feature rows (one per port) for hour t, built like the training set.

    Also returns the hourly counts (the labels of past predictions), the whole
    feature set of the window (for drift) and the hourly flow series of the full
    window (for anomalies), so monitoring reuses this work.
    """
    cargo = join_vessels(pos, sta, cargo_tanker_only=True)
    zoned = classify_positions(cargo, load_geofences(fences_path))
    episodes = extract_episodes(zoned, boxes, data_end=t)
    start = cargo["ts"].min().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    counts = hourly_counts(vessel_states(zoned, params), list(boxes), start, t, params)
    ds = build_dataset(counts, episodes, params, require_target=False)
    rows = ds.filter(pl.col("t") == t)
    if rows.height != len(boxes):
        raise RuntimeError(f"expected one feature row per port at {t}, got {rows.height}")
    # The first 24 h of the window miss earlier signals (P-25 memory): drop them.
    series = with_event_counts(counts, episodes).filter(pl.col("t") >= start + params.max_age)
    return rows, counts, ds, series


def already_logged(log_path: Path, t: datetime, version: int) -> set[str]:
    if not log_path.exists():
        return set()
    key = t.isoformat()
    ports = set()
    with log_path.open(encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r["t"] == key and r["champion_version"] == version:
                ports.add(r["port"])
    return ports


def run(data_dir: Path, config: Path, fences: Path, at: datetime | None = None) -> list[dict]:
    params = QueueParams()
    now = at or datetime.now(UTC)
    t = now.replace(minute=0, second=0, microsecond=0)
    meta, models = load_champion(data_dir / "models" / "champion")
    out_dir = data_dir / "predictions"
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "log.jsonl"
    done = already_logged(log_path, t, meta.version)

    boxes = {k: v["bbox"] for k, v in yaml.safe_load(config.read_text())["ports"].items()}
    pos, sta = read_window(data_dir, t - timedelta(days=WINDOW_DAYS), t, boxes)
    rows, counts, ds, series = features_at(pos, sta, t, boxes, fences, params)

    records = []
    for r in rows.iter_rows(named=True):
        port = r["port"]
        kind = meta.kinds[port]
        yhat = float(predict(kind, pl.DataFrame([r]), models.get(kind))[0])
        records.append(
            {
                "made_at": datetime.now(UTC).isoformat(),
                "t": t.isoformat(),
                "target_time": (t + timedelta(hours=params.horizon_h)).isoformat(),
                "port": port,
                "kind": kind,
                "champion_version": meta.version,
                "yhat": round(yhat, 2),
                "anchored_now": r["anchored"],
                "positions_in_window": pos.height,
                "features": {f: r[f] for f in FEATURES},
            }
        )
    new = [rec for rec in records if rec["port"] not in done]
    with log_path.open("a", encoding="utf-8") as fh:
        for rec in new:
            fh.write(json.dumps(rec) + "\n")
    tmp = out_dir / "latest.json.tmp"
    tmp.write_text(json.dumps(records, indent=2), encoding="utf-8")
    tmp.replace(out_dir / "latest.json")
    log.info("t=%s: %d new predictions (%s)", t, len(new), {r["port"]: r["yhat"] for r in records})

    # Monitoring never blocks predictions: a failure is logged, not raised.
    try:
        report = build_report(
            t, log_path, counts, ds, pos, data_dir / "ops", data_dir / "models" / "champion"
        )
        report["anomalies"] = current_status(series, t)
        mon = data_dir / "monitoring"
        mon.mkdir(parents=True, exist_ok=True)
        for name, text in (
            ("latest.json", json.dumps(report, indent=2, ensure_ascii=False)),
            ("report.html", render_html(report)),
        ):
            (mon / f"{name}.tmp").write_text(text, encoding="utf-8")
            (mon / f"{name}.tmp").replace(mon / name)
        with (mon / "history.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "t": t.isoformat(),
                        "retrain_recommended": report["retrain_recommended"],
                        "performance": report["performance"],
                        "anomalies": report["anomalies"],
                    }
                )
                + "\n"
            )
        log.info("monitoring: retrain_recommended=%s", report["retrain_recommended"])
    except Exception:  # noqa: BLE001
        log.exception("monitoring failed (predictions were written)")
    return records


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument("--config", type=Path, default=Path("config/collect.yaml"))
    ap.add_argument("--geofences", type=Path, default=Path("config/geofences.yaml"))
    ap.add_argument("--at", help="UTC time to predict for (default: now)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    at = datetime.fromisoformat(args.at).replace(tzinfo=UTC) if args.at else None
    run(args.data_dir, args.config, args.geofences, at)
    return 0


if __name__ == "__main__":
    sys.exit(main())
