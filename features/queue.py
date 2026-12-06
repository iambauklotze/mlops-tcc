"""Plan B target and features: hourly anchorage queue per port (decision P-22).

Target: number of cargo/tanker vessels anchored in a port at t + horizon (12 h),
predicted at every hour t using only data available up to t.

"Anchored at time t" (counting rule, documented for the banca):
- take each vessel's LAST position at or before t, if it is at most `max_age` old
  (24 h, decision P-25);
- the vessel counts if that position is inside an anchorage polygon of the port
  with SOG < 0.5 kn ("berthed" likewise for berth polygons).

Why 24 h (P-25): AIS reception at the Santos anchorage drops every afternoon, and
with a 6 h memory the count fell from ~22 to ~6 vessels daily (a reception cycle,
not a queue cycle). An anchored vessel barely moves, and when it leaves to berth it
reappears at the quay, where reception is good, so a longer memory removes the
artefact; Rio (good reception) changes by less than 2%. Vessels that leave to sea
unseen may still be counted for up to 24 h.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import polars as pl

from features.geofences import ANCHOR, BERTH

ANCHORED, BERTHED = "anchored", "berthed"


@dataclass(frozen=True)
class QueueParams:
    max_sog: float = 0.5
    max_age: timedelta = timedelta(hours=24)  # P-25
    horizon_h: int = 12
    seasonal_days: int = 7


def vessel_states(zoned: pl.DataFrame, params: QueueParams) -> pl.DataFrame:
    """Per-position state: anchored / berthed in a port, or other (null port)."""
    return (
        zoned.filter(pl.col("sog").is_not_null())
        .with_columns(
            pl.when((pl.col("zone") == ANCHOR) & (pl.col("sog") < params.max_sog))
            .then(pl.lit(ANCHORED))
            .when((pl.col("zone") == BERTH) & (pl.col("sog") < params.max_sog))
            .then(pl.lit(BERTHED))
            .otherwise(pl.lit(None, dtype=pl.Utf8))
            .alias("state"),
        )
        .with_columns(
            pl.when(pl.col("state").is_not_null()).then(pl.col("zone_port")).alias("port")
        )
        .select("mmsi", "ts", "state", "port")
        .sort("ts")
    )


def hourly_counts(
    states: pl.DataFrame,
    ports: list[str],
    start: datetime,
    end: datetime,
    params: QueueParams,
) -> pl.DataFrame:
    """Rows (port, t, anchored, berthed) for every full hour t in [start, end]."""
    hours = pl.datetime_range(start, end, interval="1h", time_zone="UTC", eager=True).alias("t")
    grid = (
        pl.DataFrame({"t": hours})
        .join(states.select("mmsi").unique(), how="cross")
        .with_columns(pl.col("t").cast(pl.Datetime("us", "UTC")))
        .sort("t")
    )
    last = grid.join_asof(
        states.rename({"ts": "t"}),
        on="t",
        by="mmsi",
        strategy="backward",
        tolerance=params.max_age,
        check_sortedness=False,  # grid and states are both sorted by t
    )
    counts = (
        last.filter(pl.col("state").is_not_null())
        .group_by("t", "port")
        .agg(
            (pl.col("state") == ANCHORED).sum().alias(ANCHORED),
            (pl.col("state") == BERTHED).sum().alias(BERTHED),
        )
    )
    full = pl.DataFrame({"t": hours.cast(pl.Datetime("us", "UTC"))}).join(
        pl.DataFrame({"port": ports}), how="cross"
    )
    return (
        full.join(counts, on=["t", "port"], how="left")
        .with_columns(pl.col(ANCHORED).fill_null(0), pl.col(BERTHED).fill_null(0))
        .with_columns(pl.col(ANCHORED).cast(pl.Int32), pl.col(BERTHED).cast(pl.Int32))
        .sort("port", "t")
    )


def _event_counts_24h(times: pl.DataFrame, grid: pl.DataFrame, name: str) -> pl.DataFrame:
    """For each (port, t): number of events with time in (t - 24 h, t]."""
    rows = []
    for (port,), g in grid.group_by(["port"], maintain_order=True):
        ev = times.filter(pl.col("port") == port)["time"].sort()
        ts = g["t"]
        upper = ev.search_sorted(ts, side="right")
        lower = ev.search_sorted(ts - timedelta(hours=24), side="right")
        rows.append(g.select("port", "t").with_columns((upper - lower).cast(pl.Int32).alias(name)))
    return pl.concat(rows)


def with_event_counts(df: pl.DataFrame, episodes: pl.DataFrame) -> pl.DataFrame:
    """Add arrivals_24h and berthings_24h to hourly (port, t) rows.

    Events count from the moment they became known, never earlier (no leakage).
    """
    arrivals = episodes.select(pl.col("port"), pl.col("anchor_known_at").alias("time"))
    berthings = episodes.filter(pl.col("berth_known_at").is_not_null()).select(
        pl.col("port"), pl.col("berth_known_at").alias("time")
    )
    df = df.join(_event_counts_24h(arrivals, df, "arrivals_24h"), on=["port", "t"])
    return df.join(_event_counts_24h(berthings, df, "berthings_24h"), on=["port", "t"])


def build_dataset(
    counts: pl.DataFrame,
    episodes: pl.DataFrame,
    params: QueueParams,
    require_target: bool = True,
) -> pl.DataFrame:
    """Features at t (only data up to t) and target = anchored at t + horizon.

    Rows without a full history (lags, seasonal window) are dropped. With
    `require_target` (training), rows whose target is not known yet are dropped
    too; serving passes False to get the features of the latest hours.
    `target_time` is kept so that training sets can exclude immature labels.
    """
    h = params.horizon_h
    df = counts.sort("port", "t")
    lags = [1, 3, 6, 12, 24]
    df = df.with_columns(
        *[pl.col(ANCHORED).shift(k).over("port").alias(f"anchored_lag{k}") for k in lags],
        pl.col(BERTHED).shift(12).over("port").alias("berthed_lag12"),
        pl.col(ANCHORED).rolling_mean(24).over("port").alias("anchored_mean24"),
        pl.col(ANCHORED).shift(-h).over("port").alias("target"),
        (pl.col("t") + pl.duration(hours=h)).alias("target_time"),
    )
    # Seasonal baseline: median of the queue at the target's clock hour on the
    # previous `seasonal_days` days (t + h - 24k, all <= t when h <= 24).
    seas = [
        pl.col(ANCHORED).shift(24 * k - h).over("port") for k in range(1, params.seasonal_days + 1)
    ]
    df = df.with_columns(pl.concat_list(seas).list.median().alias("seasonal_median"))

    df = with_event_counts(df, episodes)

    df = df.with_columns(
        pl.col("t").dt.hour().alias("hour"),
        pl.col("t").dt.weekday().alias("weekday"),
        pl.col("target_time").dt.hour().alias("target_hour"),
        (pl.col("port") == "santos").cast(pl.Int8).alias("is_santos"),
    )
    min_hist = max(max(lags), 24 * params.seasonal_days - h)
    return (
        df.with_columns(pl.int_range(pl.len()).over("port").alias("_i"))
        .filter(pl.col("_i") >= min_hist)
        .drop("_i")
        .drop_nulls(["target", "seasonal_median"] if require_target else ["seasonal_median"])
    )


FEATURES = [
    ANCHORED,
    BERTHED,
    "anchored_lag1",
    "anchored_lag3",
    "anchored_lag6",
    "anchored_lag12",
    "anchored_lag24",
    "berthed_lag12",
    "anchored_mean24",
    "seasonal_median",
    "arrivals_24h",
    "berthings_24h",
    "hour",
    "weekday",
    "target_hour",
    "is_santos",
]
