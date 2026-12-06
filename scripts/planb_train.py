"""Train and select the Plan B champion per port with weekly walk-forward (P-22, P-26).

1. Rebuild the hourly dataset from the treated layer (scripts.planb_eval.build).
2. Walk-forward: for each test week, fit every candidate on matured labels only
   and compare with the persistence and seasonal baselines, per port.
3. Champion rule (P-26): per port, the model with the lowest pooled MAE that beats
   BOTH baselines in that port; if none does, the best baseline is served.
4. Log everything to MLflow (SQLite store under data/mlflow), register the
   champion models and export the served predictors to data/models/champion.

Run: python -m scripts.planb_train [--data-dir data]
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from datetime import UTC, datetime
from pathlib import Path

import mlflow
import polars as pl

from features.queue import FEATURES, QueueParams
from ml.planb import (
    BASELINES,
    KINDS,
    LABELS,
    MODELS,
    ChampionMeta,
    error_metrics,
    fit,
    load_champion,
    mae,
    predict,
    reference_distribution,
    save_champion,
)
from scripts.planb_eval import build, folds

EXPERIMENT = "planb-queue"


def walk_forward(df: pl.DataFrame, first_test: datetime) -> tuple[pl.DataFrame, pl.DataFrame]:
    """MAE per fold/port/kind, plus every out-of-sample prediction (for P-27 metrics)."""
    rows, preds = [], []
    for name, train, test in folds(df, first_test):
        models = {k: fit(k, train) for k in MODELS}
        naive = predict("persistence", test)
        for kind in KINDS:
            yhat = predict(kind, test, models.get(kind))
            preds.append(
                pl.DataFrame(
                    {
                        "fold": name,
                        "port": test["port"],
                        "kind": kind,
                        "y": test["target"].cast(pl.Float64),
                        "yhat": yhat,
                        "naive": naive,
                    }
                )
            )
            for port in sorted(test["port"].unique().to_list()):
                m = (test["port"] == port).to_numpy()
                rows.append(
                    {
                        "fold": name,
                        "port": port,
                        "kind": kind,
                        "n": int(m.sum()),
                        "mae": mae(test["target"].to_numpy()[m], yhat[m]),
                        "train_rows": train.height,
                    }
                )
    return pl.DataFrame(rows), pl.concat(preds)


def metrics_by_kind(preds: pl.DataFrame) -> dict[str, dict[str, dict[str, float]]]:
    """Pooled out-of-sample P-27 metrics per port and predictor."""
    out: dict = {}
    for (port, kind), g in preds.group_by(["port", "kind"], maintain_order=True):
        out.setdefault(port, {})[kind] = error_metrics(g["y"], g["yhat"], g["naive"])
    return out


def pooled(res: pl.DataFrame) -> dict[str, dict[str, float]]:
    agg = res.group_by("port", "kind").agg(
        ((pl.col("mae") * pl.col("n")).sum() / pl.col("n").sum()).alias("mae")
    )
    out: dict[str, dict[str, float]] = {}
    for r in agg.iter_rows(named=True):
        out.setdefault(r["port"], {})[r["kind"]] = round(r["mae"], 3)
    return out


def choose(scores: dict[str, dict[str, float]]) -> tuple[dict[str, str], str]:
    """Per port: best model that beats both baselines, else the best baseline."""
    kinds, notes = {}, []
    for port, s in sorted(scores.items()):
        bar = min(s[b] for b in BASELINES)
        winners = {k: v for k, v in s.items() if k in MODELS and v < bar}
        if winners:
            kinds[port] = min(winners, key=winners.get)
            notes.append(f"{port}: {kinds[port]} beats both baselines")
        else:
            kinds[port] = min(BASELINES, key=lambda b: s[b])
            notes.append(f"{port}: no model beats both baselines, serving {kinds[port]}")
    return kinds, "; ".join(notes)


def challenger_vs_champion(
    proposed: dict[str, str], current: dict[str, str] | None, res: pl.DataFrame
) -> tuple[dict[str, str], str]:
    """Champion/challenger (P-18 section 9): a new METHOD replaces the served one only
    if it has the lower MAE on the most recent test week (unseen by its training).
    Keeping the same method is a plain refresh on more data."""
    if not current:
        return proposed, "no current champion"
    latest = res.filter(pl.col("fold") == res["fold"].unique().sort()[-1])
    out, notes = {}, []
    for port, chall in proposed.items():
        cur = current.get(port)
        if cur is None or cur == chall:
            out[port] = chall
            notes.append(f"{port}: refresh {chall}")
            continue
        m = {
            r["kind"]: r["mae"] for r in latest.filter(pl.col("port") == port).iter_rows(named=True)
        }
        if m[chall] < m[cur]:
            out[port] = chall
            notes.append(f"{port}: promote {chall} ({m[chall]:.2f}) over {cur} ({m[cur]:.2f})")
        else:
            out[port] = cur
            notes.append(f"{port}: keep {cur} ({m[cur]:.2f}); challenger {chall} ({m[chall]:.2f})")
    return out, "; ".join(notes)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument("--config", type=Path, default=Path("config/collect.yaml"))
    ap.add_argument("--geofences", type=Path, default=Path("config/geofences.yaml"))
    ap.add_argument("--first-test", default="2026-11-17")
    args = ap.parse_args(argv)
    warnings.filterwarnings("ignore", category=UserWarning)

    store = (args.data_dir / "mlflow").resolve()
    store.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{store / 'mlflow.db'}")
    if mlflow.get_experiment_by_name(EXPERIMENT) is None:
        mlflow.create_experiment(EXPERIMENT, artifact_location=(store / "artifacts").as_uri())
    mlflow.set_experiment(EXPERIMENT)

    params = QueueParams()
    df = build(args.data_dir, args.config, args.geofences, params)
    first = datetime.fromisoformat(args.first_test).replace(tzinfo=UTC)
    res, preds = walk_forward(df, first)
    scores = pooled(res)
    full = metrics_by_kind(preds)
    proposed, reason = choose(scores)
    champ_dir = args.data_dir / "models" / "champion"
    current = load_champion(champ_dir)[0].kinds if (champ_dir / "meta.json").exists() else None
    kinds, cc_note = challenger_vs_champion(proposed, current, res)
    reason = f"{reason} | champion/challenger: {cc_note}"

    with mlflow.start_run(run_name=f"train-{datetime.now(UTC):%Y%m%dT%H%MZ}") as run:
        mlflow.log_params(
            {
                "target_form": "12h change over persistence",
                "candidates": ",".join(MODELS),
                "max_age_h": params.max_age.total_seconds() / 3600,
                "horizon_h": params.horizon_h,
                "n_features": len(FEATURES),
                "rows": df.height,
                "data_from": str(df["t"].min()),
                "data_to": str(df["target_time"].max()),
                "first_test": args.first_test,
            }
        )
        for port, by_kind in full.items():
            for k, ms in by_kind.items():
                for metric, v in ms.items():
                    if metric != "n":
                        mlflow.log_metric(f"wf_{metric}_{port}_{k}", v)
        mlflow.log_text(res.write_csv(), "walk_forward_by_fold.csv")
        mlflow.set_tags({f"champion_{p}": k for p, k in kinds.items()} | {"reason": reason})

        client = mlflow.MlflowClient()
        final = {k: fit(k, df) for k in set(kinds.values()) & set(MODELS)}
        version = run.info.start_time  # monotonic id shared by all ports of this run
        for kind, model in final.items():
            name = f"planb-queue-{kind}"
            info = mlflow.sklearn.log_model(
                model,
                name=f"model_{kind}",
                registered_model_name=name,
                input_example=df.select(FEATURES).head(3).to_pandas(),
                serialization_format="cloudpickle",
            )
            for port, k in kinds.items():
                if k == kind:
                    client.set_registered_model_alias(
                        name, f"champion-{port}", int(info.registered_model_version)
                    )

        meta = ChampionMeta(
            kinds=kinds,
            version=version,
            trained_until=str(df["target_time"].max()),
            walk_forward_mae=scores,
            walk_forward_metrics=full,
            mlflow_run_id=run.info.run_id,
            reason=reason,
        )
        ref = reference_distribution(df)
        mlflow.log_dict(ref, "reference.json")
        save_champion(champ_dir, meta, final, extra={"reference.json": json.dumps(ref)})

    table = pl.DataFrame(
        [
            {"porto": port, "modelo": LABELS[k], **{m: v for m, v in ms.items() if m != "n"}}
            for port, by_kind in full.items()
            for k, ms in by_kind.items()
        ]
    ).sort("porto", "mae")
    with pl.Config(tbl_rows=20, float_precision=2, tbl_width_chars=140):
        print(table)
    print(f"champion: {kinds} - {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
