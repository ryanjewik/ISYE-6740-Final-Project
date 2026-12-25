"""Shared loading and feature code for the ISYE 6740 spaced-repetition project.

Two review logs, one row per review:
  data/vocab_reviews.csv  SM-2 vocab deck (recognition and production cards)
  data/wk_reviews.csv     WaniKani reviews done in the app
Both are exported from the app's Supabase database (see export.sql).
"""
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
FIG = HERE / "figures"
TZ = "America/Chicago"

# WaniKani wait before the next review, in days, by SRS stage (stage 9 = burned).
WK_WAIT_DAYS = {1: 4 / 24, 2: 8 / 24, 3: 1, 4: 2, 5: 7, 6: 14, 7: 30, 8: 120}
# Levels 1-2 use the accelerated ladder for the Apprentice stages.
WK_WAIT_DAYS_FAST = {1: 2 / 24, 2: 4 / 24, 3: 8 / 24, 4: 1}

SAME_SESSION_DAYS = 1 / 24  # a repeat within an hour is a relearning step, not a spaced review


def _common(df):
    df["time"] = pd.to_datetime(df["ts"], unit="s", utc=True).dt.tz_convert(TZ)
    df["date"] = df["time"].dt.date
    df["first_review"] = df["dt"].isna()
    df["same_session"] = df["dt"] < SAME_SESSION_DAYS
    df["log_dt"] = np.log(df["dt"].clip(lower=1 / 1440))  # floor at one minute
    df["n_wrong"] = df["n"] - df["nc"]
    return df


def load_vocab():
    df = pd.read_csv(DATA / "vocab_reviews.csv")
    words = DATA / "vocab_word_features.csv"
    if words.exists():  # per-review word features; n_kanji_wk counts only kanji started before the review
        df = df.merge(pd.read_csv(words), on="id", how="left", validate="one_to_one")
    df["skill"] = df["skill"].map({"r": "recognition", "p": "production"})
    df["log"] = "sm2_vocab"
    return _common(df)


def wk_wait(stage, level):
    fast = level <= 2 and stage in WK_WAIT_DAYS_FAST
    return (WK_WAIT_DAYS_FAST if fast else WK_WAIT_DAYS).get(stage, np.nan)


def load_wk():
    df = pd.read_csv(DATA / "wk_reviews.csv")
    df["y"] = ((df["inc_meaning"] + df["inc_reading"]) == 0).astype(int)
    df["type"] = df["type"].map({"r": "radical", "k": "kanji", "v": "vocabulary"})
    df["scheduled_wait"] = [wk_wait(s, l) for s, l in zip(df["stage_before"], df["level"])]
    df["log"] = "wanikani"
    # The first review after a lesson has no earlier review, but the lesson itself (the
    # assignment's started_at) is the moment the item was learned, so it gives the gap.
    # Only for items whose first logged review is at stage 1: items started before the app
    # logged anything have an unknown earlier history.
    df["after_lesson"] = 0
    if "dt_lesson" in df:
        first = df["dt"].isna() & (df["n"] == 0) & (df["stage_before"] == 1) & df["dt_lesson"].notna()
        df.loc[first, "dt"] = df.loc[first, "dt_lesson"]
        df.loc[first, "after_lesson"] = 1
    df = df.sort_values(["ts", "id"]).reset_index(drop=True)
    # A review done on the WaniKani site, outside the app, leaves a gap: the
    # stage an item starts at no longer matches where the app last left it.
    prev_after = df.groupby("subject_id")["stage_after"].shift()
    df["chain_break"] = prev_after.notna() & (prev_after != df["stage_before"])
    return _common(df)


def date_split(df, test_frac=0.25):
    """Train on the earliest reviews, test on the latest, cutting at a date boundary."""
    days = np.sort(df["date"].unique())
    counts = df.groupby("date").size().reindex(days).cumsum() / len(df)
    cutoff = days[np.searchsorted(counts.values, 1 - test_frac)]
    return df[df["date"] < cutoff], df[df["date"] >= cutoff], cutoff


def scheduler_baseline(train, test, prior_weight=4):
    """Recall rate of the scheduler's state (WaniKani stage or SM-2 interval bucket) in training,
    shrunk toward the overall rate with `prior_weight` pseudo-reviews so that a bucket seen only
    a few times can't predict 0% or 100%."""
    overall = train["y"].mean()
    g = train.groupby("sched_bucket")["y"].agg(["sum", "size"])
    rate = (g["sum"] + prior_weight * overall) / (g["size"] + prior_weight)
    return test["sched_bucket"].map(rate).fillna(overall).values
