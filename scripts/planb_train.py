"""Train and select the Plan B champion with weekly walk-forward (P-22, P-23).

1. Rebuild the hourly dataset from the treated layer (scripts.planb_eval.build).
2. Walk-forward: for each test week, fit the model on matured labels only and
   compare its MAE with persistence and seasonal, per port.
3. Champion rule (P-22): the model is champion only if its pooled MAE beats BOTH
   baselines in BOTH ports; otherwise the best baseline is served.
4. Log everything to MLflow (local SQLite store under data/mlflow), register the
   final model, and export the served predictor to data/models/champion.

Run: python -m scripts.planb_train [--data-dir data]
"""

from __future__ import annotations

import argparse
import sys
import warnings
from datetime import UTC, datetime
from pathlib import Path

import mlflow
import polars as pl

from features.queue import FEATURES, QueueParams
from ml.planb import KINDS, MODEL_PARAMS, ChampionMeta, fit_gbm, mae, predict, save_champion
from scripts.planb_eval import build, folds

EXPERIMENT = "planb-queue"
REGISTERED = "planb-queue-gbm"


def walk_forward(df: pl.DataFrame, first_test: datetime) -> pl.DataFrame:
    rows = []
    for name, train, test in folds(df, first_test):
        model = fit_gbm(train)
        for kind in KINDS:
            yhat = predict(kind, test, model)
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
    return pl.DataFrame(rows)


def pooled(res: pl.DataFrame) -> dict[str, dict[str, float]]:
    agg = res.group_by("port", "kind").agg(
        ((pl.col("mae") * pl.col("n")).sum() / pl.col("n").sum()).alias("mae")
    )
    out: dict[str, dict[str, float]] = {}
    for r in agg.iter_rows(named=True):
        out.setdefault(r["port"], {})[r["kind"]] = round(r["mae"], 3)
    return out


def choose(scores: dict[str, dict[str, float]]) -> tuple[str, str]:
    wins = {p: s["gbm"] < min(s["persistence"], s["seasonal"]) for p, s in scores.items()}
    if all(wins.values()):
        return "gbm", "model beats both baselines in every port"
    total = {k: sum(s[k] for s in scores.values()) for k in ("persistence", "seasonal")}
    best = min(total, key=total.get)
    lost = ", ".join(p for p, w in wins.items() if not w)
    return best, f"model did not beat both baselines in: {lost}; serving best baseline"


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
    res = walk_forward(df, first)
    scores = pooled(res)
    kind, reason = choose(scores)

    with mlflow.start_run(run_name=f"train-{datetime.now(UTC):%Y%m%dT%H%MZ}") as run:
        mlflow.log_params({f"gbm_{k}": v for k, v in MODEL_PARAMS.items()})
        mlflow.log_params(
            {
                "max_age_h": params.max_age.total_seconds() / 3600,
                "horizon_h": params.horizon_h,
                "n_features": len(FEATURES),
                "rows": df.height,
                "data_from": str(df["t"].min()),
                "data_to": str(df["target_time"].max()),
                "first_test": args.first_test,
            }
        )
        for port, s in scores.items():
            for k, v in s.items():
                mlflow.log_metric(f"wf_mae_{port}_{k}", v)
        mlflow.log_text(res.write_csv(), "walk_forward_by_fold.csv")
        mlflow.set_tags({"champion_kind": kind, "champion_reason": reason})

        model = fit_gbm(df)  # final fit on every matured label
        info = mlflow.sklearn.log_model(
            model,
            name="model",
            registered_model_name=REGISTERED,
            input_example=df.select(FEATURES).head(3).to_pandas(),
            # Trained here, by us: safe to trust sklearn's internal tree type.
            skops_trusted_types=[
                "sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor"
            ],
        )
        client = mlflow.MlflowClient()
        version = int(info.registered_model_version)
        if kind == "gbm":
            client.set_registered_model_alias(REGISTERED, "champion", version)
        client.set_model_version_tag(REGISTERED, str(version), "walk_forward_winner", kind)

        meta = ChampionMeta(
            kind=kind,
            version=version,
            trained_until=str(df["target_time"].max()),
            walk_forward_mae=scores,
            mlflow_run_id=run.info.run_id,
            reason=reason,
        )
        save_champion(args.data_dir / "models" / "champion", meta, model if kind == "gbm" else None)

    with pl.Config(tbl_rows=40, float_precision=2):
        print(res.pivot(on="kind", index=["fold", "port"], values="mae"))
    print("pooled MAE:", scores)
    print(f"champion: {kind} (model version {version}) - {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
