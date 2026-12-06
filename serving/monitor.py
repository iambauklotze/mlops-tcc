"""Monitoring with delayed labels (P-18 section 8, adapted to Plan B / P-22).

Runs inside the hourly prediction job, reusing the data already in memory.
Four layers:
1. Data quality   - collector reconnections and gaps, volume of positions near ports.
2. Input drift    - PSI of the queue features (last 48 h) against the training reference.
3. Prediction drift - PSI of the served predictions (last 7 days) against the training target.
4. Real performance - once a prediction's target time has passed (12 h later), its
   label is the counted queue; rolling MAE of the champion is compared with the two
   baselines computed on exactly the same hours.

Retraining triggers (P-18 section 9, adapted):
- the champion is worse than the best baseline over the last 72 h (>= 24 labels);
- PSI > 0.25 on a queue feature;
- the model is older than 7 days (weekly schedule).
Retraining itself runs on the notebook (MLflow); the trigger is reported here and in
the API (/monitoring). Labels and drift use real data only; any synthetic replay is
labelled as such elsewhere.
"""

from __future__ import annotations

import html
import json
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl

from ml.planb import DRIFT_FEATURES, INPUT_WINDOW_H, PRED_WINDOW_H, error_metrics, psi

# P-27: the alert threshold is calibrated per port and feature (p95 of the PSI that
# windows with no drift reach inside the training data). The fixed 0.25 rule of thumb
# is only a fallback when a reference has no calibration.
PSI_FALLBACK = 0.25
PSI_NOTE = (
    "PSI: alerta quando passa do p95 que janelas sem drift atingem no próprio treino "
    "(limiar calibrado, P-27); o 0,25 clássico não serve para séries horárias."
)
MIN_LABELS = 24
MAX_MODEL_AGE = timedelta(days=7)
ANOM_HEADERS = [
    "porto",
    "status",
    "fundeados",
    "z fundeados",
    "chegadas 24 h",
    "z chegadas",
    "Isolation Forest",
]
ANOM_NOTE = (
    "Alerta quando |z| > 3 contra a mediana e o MAD dos 7 dias anteriores (P-18). "
    "Isolation Forest apenas como comparação: nas anomalias sintéticas de teste, o z-score "
    "detectou ~77% dos eventos contra ~40% do Isolation Forest."
)
PERF_HEADERS = [
    "porto",
    "janela",
    "n",
    "MAE campeão",
    "MAE persistência",
    "MAE sazonal",
    "MASE",
    "RMSE",
    "viés",
    "% erros > 5",
]
CSS = "\n".join(
    [
        ":root{--ink:#1b1f23;--muted:#5b6470;--line:#e3e1da;--card:#f6f5f1;"
        "--accent:#b85c00;--bg:#fff}",
        "@media (prefers-color-scheme:dark){:root{--ink:#e8eaed;--muted:#a0a8b3;"
        "--line:#333;--card:#1c1f23;--accent:#f2a24a;--bg:#121416}}",
        "body{font-family:system-ui,sans-serif;color:var(--ink);background:var(--bg);"
        "max-width:980px;margin:24px auto;padding:0 16px;line-height:1.45}",
        "h1{font-size:1.6rem;margin:0}",
        "h2{font-size:1.05rem;color:var(--accent);margin-top:28px;letter-spacing:.04em;"
        "text-transform:uppercase}",
        ".sub{color:var(--muted)}",
        ".card{background:var(--card);border-radius:12px;padding:14px 18px;margin-top:12px}",
        "table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}",
        "th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line)}",
        "th{color:var(--muted);font-weight:600;font-size:.85rem}",
    ]
)


def _level(v: float, threshold: float | None) -> str:
    if v != v:  # nan
        return "sem dados"
    return "alerta" if v > (threshold or PSI_FALLBACK) else "ok"


def _drift_entry(v: float, ref: dict, n: int) -> dict:
    thr = ref.get("psi_p95")
    return {
        "psi": round(v, 3),
        "threshold": thr if thr is not None else PSI_FALLBACK,
        "level": _level(v, thr),
        "n": n,
    }


def read_log(path: Path) -> pl.DataFrame:
    """Prediction log, one row per (hour, port).

    When the champion changes, the same hour can be predicted twice (one record per
    version). Only the FIRST prediction issued for an hour is kept: it is the one a
    user saw, so it is the honest one to score.
    """
    if not path.exists() or path.stat().st_size == 0:
        return pl.DataFrame()
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return _as_frame(rows).unique(subset=["t", "port"], keep="first", maintain_order=True)


def _as_frame(rows: list[dict]) -> pl.DataFrame:
    return pl.DataFrame(
        [
            {
                "t": datetime.fromisoformat(r["t"]),
                "target_time": datetime.fromisoformat(r["target_time"]),
                "port": r["port"],
                "kind": r["kind"],
                "version": r["champion_version"],
                "yhat": float(r["yhat"]),
                "anchored_now": float(r["anchored_now"]),
                "seasonal": float(r["features"]["seasonal_median"]),
            }
            for r in rows
        ]
    )


def performance(log: pl.DataFrame, counts: pl.DataFrame, now: datetime) -> dict:
    """Matured predictions joined with their label (the queue counted at target time)."""
    if log.is_empty():
        return {}
    labels = counts.select(
        pl.col("port"), pl.col("t").alias("target_time"), pl.col("anchored").alias("actual")
    )
    m = log.filter(pl.col("target_time") <= now).join(labels, on=["port", "target_time"])
    out: dict = {}
    for port in sorted(log["port"].unique().to_list()):
        out[port] = {}
        for hours in (24, 72):
            w = m.filter(
                (pl.col("port") == port) & (pl.col("target_time") > now - timedelta(hours=hours))
            )
            if w.is_empty():
                out[port][f"{hours}h"] = {"n": 0}
                continue
            champ = error_metrics(w["actual"], w["yhat"], w["anchored_now"])
            out[port][f"{hours}h"] = {
                "n": w.height,
                "mae_champion": champ["mae"],
                "mae_persistence": round(float((w["anchored_now"] - w["actual"]).abs().mean()), 3),
                "mae_seasonal": round(float((w["seasonal"] - w["actual"]).abs().mean()), 3),
                # P-27 metrics of the champion (MAE remains the decision metric)
                "mase": champ["mase"],
                "rmse": champ["rmse"],
                "bias": champ["bias"],
                "big_error_pct": champ["big_error_pct"],
            }
    out["_matured_total"] = m.height
    out["_pending_total"] = log.filter(pl.col("target_time") > now).height
    return out


def input_drift(ds: pl.DataFrame, reference: dict, now: datetime) -> dict:
    recent = ds.filter(pl.col("t") > now - timedelta(hours=INPUT_WINDOW_H))
    out: dict = {}
    for port, feats in reference.items():
        g = recent.filter(pl.col("port") == port)
        out[port] = {}
        for f in DRIFT_FEATURES:
            v = psi(feats[f]["edges"], feats[f]["fractions"], g[f].cast(pl.Float64).to_numpy())
            out[port][f] = _drift_entry(v, feats[f], g.height)
    return out


def prediction_drift(log: pl.DataFrame, reference: dict, now: datetime) -> dict:
    out: dict = {}
    for port, feats in reference.items():
        y = (
            log.filter(
                (pl.col("port") == port) & (pl.col("t") > now - timedelta(hours=PRED_WINDOW_H))
            )["yhat"]
            if not log.is_empty()
            else pl.Series([], dtype=pl.Float64)
        )
        if y.len() < MIN_LABELS:
            out[port] = {"psi": None, "level": "sem dados", "n": y.len()}
            continue
        ref = feats["target"]
        v = psi(ref["edges"], ref["fractions"], y.to_numpy())
        out[port] = _drift_entry(v, ref, y.len())
    return out


def data_quality(ops_dir: Path, pos: pl.DataFrame, now: datetime) -> dict:
    out: dict = {}
    ev = ops_dir / "connection_events.jsonl"
    if ev.exists():
        since = now - timedelta(hours=24)
        disc, gaps = 0, []
        for line in ev.read_text(encoding="utf-8").splitlines():
            e = json.loads(line)
            if datetime.fromisoformat(e["ts"]) < since:
                continue
            disc += e.get("event") == "disconnected"
            if e.get("event") == "connected" and e.get("gap_since_last_disconnect_s"):
                gaps.append(float(e["gap_since_last_disconnect_s"]))
        out["disconnects_24h"] = disc
        out["max_gap_s_24h"] = max(gaps, default=0.0)
    if not pos.is_empty():
        daily = (
            pos.with_columns(pl.col("ts").dt.truncate("1d").alias("d"))
            .group_by("d")
            .len()
            .sort("d")
        )
        last24 = pos.filter(pl.col("ts") > now - timedelta(hours=24)).height
        full_days = daily.filter(pl.col("d") < now - timedelta(days=1))["len"]
        ref = float(full_days.median()) if full_days.len() else float("nan")
        out["positions_near_ports_24h"] = last24
        out["positions_per_day_median_prev"] = ref
        out["volume_ratio"] = round(last24 / ref, 2) if ref == ref and ref > 0 else None
    out["level"] = (
        "alerta" if out.get("volume_ratio") is not None and out["volume_ratio"] < 0.5 else "ok"
    )
    return out


def triggers(perf: dict, drift: dict, trained_until: str, now: datetime) -> list[str]:
    reasons = []
    for port, w in perf.items():
        if port.startswith("_"):
            continue
        s = w.get("72h", {})
        if s.get("n", 0) >= MIN_LABELS:
            best = min(s["mae_persistence"], s["mae_seasonal"])
            if s["mae_champion"] > best:
                reasons.append(
                    f"{port}: campeão pior que o melhor baseline nas últimas 72 h "
                    f"({s['mae_champion']:.2f} contra {best:.2f})"
                )
    for port, feats in drift.items():
        for f, d in feats.items():
            if d["level"] == "alerta":
                reasons.append(
                    f"{port}: PSI de {f} = {d['psi']:.2f} (limiar calibrado {d['threshold']:.2f})"
                )
    age = now - datetime.fromisoformat(trained_until)
    if age > MAX_MODEL_AGE:
        reasons.append(f"modelo treinado há {age.days} dias (retreino semanal)")
    return reasons


def build_report(
    now: datetime,
    log_path: Path,
    counts: pl.DataFrame,
    ds: pl.DataFrame,
    pos: pl.DataFrame,
    ops_dir: Path,
    champion_dir: Path,
) -> dict:
    meta = json.loads((champion_dir / "meta.json").read_text(encoding="utf-8"))
    ref_path = champion_dir / "reference.json"
    reference = json.loads(ref_path.read_text(encoding="utf-8")) if ref_path.exists() else {}
    log = read_log(log_path)
    perf = performance(log, counts, now)
    drift = input_drift(ds, reference, now) if reference else {}
    reasons = triggers(perf, drift, meta["trained_until"], now)
    return {
        "generated_at": now.isoformat(),
        "champion": {
            "kinds": meta["kinds"],
            "version": meta["version"],
            "trained_until": meta["trained_until"],
            "walk_forward_mae": meta.get("walk_forward_mae", {}),
            "walk_forward_metrics": meta.get("walk_forward_metrics", {}),
        },
        "data_quality": data_quality(ops_dir, pos, now),
        "input_drift": drift,
        "prediction_drift": prediction_drift(log, reference, now) if reference else {},
        "performance": perf,
        "retrain_recommended": bool(reasons),
        "retrain_reasons": reasons,
    }


def render_html(r: dict) -> str:
    """Small self-contained HTML report (served at /monitoring/report)."""
    e = html.escape

    def table(headers: list[str], rows: list[list]) -> str:
        th = "".join(f"<th>{e(h)}</th>" for h in headers)
        body = "".join(
            "<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in row) + "</tr>" for row in rows
        )
        return f"<table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>"

    perf_rows = []
    for port, w in r["performance"].items():
        if port.startswith("_"):
            continue
        for win in ("24h", "72h"):
            s = w.get(win, {})
            perf_rows.append(
                [
                    port,
                    win,
                    s.get("n", 0),
                    s.get("mae_champion", "—"),
                    s.get("mae_persistence", "—"),
                    s.get("mae_seasonal", "—"),
                    s.get("mase", "—"),
                    s.get("rmse", "—"),
                    s.get("bias", "—"),
                    s.get("big_error_pct", "—"),
                ]
            )
    drift_rows = [
        [port, f, d["psi"], d.get("threshold", "—"), d["level"]]
        for port, fs in r["input_drift"].items()
        for f, d in fs.items()
    ]
    pd_rows = [
        [p, d["psi"] if d["psi"] is not None else "—", d["level"], d["n"]]
        for p, d in r["prediction_drift"].items()
    ]
    anom_rows = [
        [
            p,
            a.get("status", "—"),
            a.get("anchored", "—"),
            a.get("z_anchored", "—"),
            a.get("arrivals_24h", "—"),
            a.get("z_arrivals_24h", "—"),
            a.get("isolation_forest_alerta", "—"),
        ]
        for p, a in r.get("anomalies", {}).items()
    ]
    dq = r["data_quality"]
    status = "Retreino recomendado" if r["retrain_recommended"] else "Sem gatilho de retreino"
    reasons = "".join(f"<li>{e(x)}</li>" for x in r["retrain_reasons"]) or "<li>nenhum</li>"
    perf_note = (
        f"{r['performance'].get('_matured_total', 0)} previsões já com rótulo; "
        f"{r['performance'].get('_pending_total', 0)} aguardando (rótulo chega 12 h depois)."
    )
    kinds = json.dumps(r["champion"]["kinds"], ensure_ascii=False)
    sub = (
        f"Gerado em {r['generated_at']} · campeão {kinds} · "
        f"treinado até {r['champion']['trained_until']}"
    )
    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Monitoramento · fila de navios</title>
<style>{CSS}</style></head><body>
<h1>Monitoramento · previsão da fila em 12 h</h1>
<p class="sub">{e(sub)}</p>
<div class="card"><strong>{e(status)}</strong><ul>{reasons}</ul></div>
<h2>Anomalias de fluxo (agora)</h2>
{table(ANOM_HEADERS, anom_rows)}
<p class="sub">{e(ANOM_NOTE)}</p>
<h2>4 · Desempenho real (rótulo atrasado)</h2><p class="sub">{e(perf_note)}</p>
{table(PERF_HEADERS, perf_rows)}
<h2>2 · Drift das entradas (PSI, últimas 48 h)</h2>
{table(["porto", "variável", "PSI", "limiar calibrado", "nível"], drift_rows)}
<h2>3 · Drift da previsão (PSI, últimos 7 dias)</h2>
{table(["porto", "PSI", "nível", "n"], pd_rows)}
<h2>1 · Qualidade do dado (24 h)</h2>
{table(["indicador", "valor"], [[k, v] for k, v in dq.items()])}
<p class="sub">{e(PSI_NOTE)} MAE em número de navios.</p>
</body></html>"""
