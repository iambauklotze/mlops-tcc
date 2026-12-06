"""Plan B queue target and features on SYNTHETIC data (no real AIS)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import polars as pl

from features.geofences import ANCHOR, BERTH
from features.queue import (
    ANCHORED,
    BERTHED,
    QueueParams,
    build_dataset,
    hourly_counts,
    vessel_states,
)
from scripts.planb_eval import folds

T0 = datetime(2026, 11, 7, tzinfo=UTC)
P = QueueParams()


def zoned(rows):
    return pl.DataFrame(
        rows,
        schema={
            "mmsi": pl.Int64,
            "ts": pl.Datetime("us", "UTC"),
            "sog": pl.Float64,
            "zone": pl.Utf8,
            "zone_port": pl.Utf8,
        },
    )


def at(hours: float) -> datetime:
    return T0 + timedelta(hours=hours)


def test_last_signal_counts_until_max_age() -> None:
    z = zoned([{"mmsi": 1, "ts": at(0.2), "sog": 0.1, "zone": ANCHOR, "zone_port": "p"}])
    c = hourly_counts(vessel_states(z, P), ["p"], at(1), at(26), P)
    got = dict(zip(c["t"].to_list(), c[ANCHORED].to_list(), strict=True))
    assert got[at(24)] == 1  # 23.8 h old: still counted (P-25 memory)
    assert got[at(25)] == 0  # 24.8 h old: silent too long


def test_default_memory_is_24h() -> None:
    assert P.max_age == timedelta(hours=24)


def test_newer_state_replaces_older_one() -> None:
    z = zoned(
        [
            {"mmsi": 1, "ts": at(0.5), "sog": 0.0, "zone": ANCHOR, "zone_port": "p"},
            {"mmsi": 1, "ts": at(2.5), "sog": 0.0, "zone": BERTH, "zone_port": "p"},
            {"mmsi": 2, "ts": at(0.5), "sog": 8.0, "zone": ANCHOR, "zone_port": "p"},  # moving
        ]
    )
    c = hourly_counts(vessel_states(z, P), ["p"], at(1), at(3), P)
    rows = {r["t"]: (r[ANCHORED], r[BERTHED]) for r in c.iter_rows(named=True)}
    assert rows[at(1)] == (1, 0)
    assert rows[at(3)] == (0, 1)


def _counts(n_hours: int, value_after: int | None = None, cut: int = 0) -> pl.DataFrame:
    vals = [(i * 7) % 11 for i in range(n_hours)]
    if value_after is not None:
        vals = [v if i <= cut else value_after for i, v in enumerate(vals)]
    return pl.DataFrame(
        {
            "t": [at(h) for h in range(n_hours)],
            "port": ["p"] * n_hours,
            ANCHORED: vals,
            BERTHED: [3] * n_hours,
        },
        schema={
            "t": pl.Datetime("us", "UTC"),
            "port": pl.Utf8,
            ANCHORED: pl.Int32,
            BERTHED: pl.Int32,
        },
    )


EMPTY_EPISODES = pl.DataFrame(
    schema={
        "port": pl.Utf8,
        "anchor_known_at": pl.Datetime("us", "UTC"),
        "berth_known_at": pl.Datetime("us", "UTC"),
    }
)


def test_events_count_only_once_known() -> None:
    """An arrival confirmed late (sparse AIS) must not appear in earlier features."""
    episodes = pl.DataFrame(
        {
            "port": ["p"],
            "anchor_known_at": [at(300)],  # anchored at ~h290, but only known at h300
            "berth_known_at": [None],
        },
        schema=EMPTY_EPISODES.schema,
    )
    df = build_dataset(_counts(400), episodes, P)
    arr = dict(zip(df["t"].to_list(), df["arrivals_24h"].to_list(), strict=True))
    assert arr[at(299)] == 0
    assert arr[at(300)] == 1
    assert arr[at(324)] == 0  # out of the 24 h window


def test_features_use_only_the_past() -> None:
    cut = 250
    a = build_dataset(_counts(400), EMPTY_EPISODES, P)
    b = build_dataset(_counts(400, value_after=99, cut=cut), EMPTY_EPISODES, P)
    feats = [c for c in a.columns if c not in ("target", "target_time")]
    ra = a.filter(pl.col("t") <= at(cut)).select(feats)
    rb = b.filter(pl.col("t") <= at(cut)).select(feats)
    assert ra.height > 0
    assert ra.equals(rb)  # changing the future never changes features at t


def test_target_is_queue_twelve_hours_ahead() -> None:
    df = build_dataset(_counts(400), EMPTY_EPISODES, P)
    src = _counts(400)
    row = df.row(0, named=True)
    ahead = src.filter(pl.col("t") == row["t"] + timedelta(hours=12))[ANCHORED][0]
    assert row["target"] == ahead
    assert (
        row["anchored_lag24"]
        == src.filter(pl.col("t") == row["t"] - timedelta(hours=24))[ANCHORED][0]
    )


def test_walk_forward_never_trains_on_immature_labels() -> None:
    df = build_dataset(_counts(400), EMPTY_EPISODES, P)
    first = at(250)
    for _name, train, test in folds(df, first, days=3):
        assert train["target_time"].max() < test["t"].min()
