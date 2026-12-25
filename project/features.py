"""Model-ready frames: one row per spaced review (an hour or more since the item's last
review), with feature columns organized into groups so they can be ablated together.

Every feature is known before the answer is given: history counts only earlier reviews,
and "known kanji" counts only kanji started on WaniKani before the review.
"""
import numpy as np
import pandas as pd

from common import load_vocab, load_wk

TIME = ["log_dt"]  # logistic models only; half-life regression takes dt directly


def _history(df, key):
    df = df.sort_values(["ts", "id"]).copy()
    df["last_correct"] = df.groupby(key)["y"].shift().fillna(1)
    df["log_nc"] = np.log1p(df["nc"])
    df["log_nw"] = np.log1p(df["n_wrong"])
    return df


def vocab_frame():
    v = _history(load_vocab(), ["item", "skill"])
    v = v[~v["first_review"] & ~v["same_session"]].copy()
    v["production"] = (v["skill"] == "production").astype(int)
    # Interaction centered at 3 days, so "production" alone means the gap at a typical delay.
    v["prod_x_log_dt"] = v["production"] * (v["log_dt"] - np.log(3.0))
    v["log_ib"] = np.log1p(v["ib"].fillna(0))
    v["sched_bucket"] = pd.cut(v["ib"].fillna(0), [-1, 0, 1, 6, 30, 1e9],
                               labels=["0", "1", "2-6", "7-30", ">30"]).astype(str)
    v["has_kanji"] = (v["n_kanji"] > 0).astype(int)
    v["log_freq"] = np.where(v["n_kanji"] > 0, np.log(v["max_freq"].clip(lower=1)), 0.0)
    v["unknown_kanji"] = v["n_kanji"] - v["n_kanji_wk"]
    v["item_key"] = v["item"]  # bootstrap unit: the word (both cards resample together)
    groups = {
        "history": ["log_nc", "log_nw", "last_correct"],
        "scheduler": ["log_ib"],
        "skill": ["production", "prod_x_log_dt"],
        "item": ["kana_len", "n_kanji", "has_kanji", "log_freq", "max_strokes",
                 "unknown_kanji", "n_senses"],
    }
    return v, groups


def wk_frame():
    w = _history(load_wk(), ["subject_id"])
    w = w[~w["first_review"]].copy()
    w["is_kanji"] = (w["type"] == "kanji").astype(int)
    w["is_vocab"] = (w["type"] == "vocabulary").astype(int)
    w["log_sim"] = np.log1p(w["n_similar_studied"])
    w["log_strokes"] = np.log1p(w["strokes"])
    w["sched_bucket"] = w["stage_before"].astype(str)
    w["item_key"] = w["subject_id"]
    groups = {
        "history": ["log_nc", "log_nw", "last_correct", "after_lesson"],
        "scheduler": ["stage_before"],
        "item": ["is_kanji", "is_vocab", "level", "log_strokes", "n_components", "nchar"],
        "similarity": ["log_sim"],
    }
    return w, groups


def columns(groups, drop=()):
    return [c for g, cols in groups.items() if g not in drop for c in cols]


def add_response_time(df, kind):
    """Lagged response time: mean log seconds to answer at the item's PREVIOUS review, so it is
    known before the current answer. From answer_events (logged since Oct 13); reviews whose
    previous review isn't covered get rt_missing = 1 and rt_prev = 0 after centering.
    """
    import json
    from common import DATA
    ev = pd.DataFrame(json.load(open(DATA / "answer_events.json", encoding="utf-8"))["events"],
                      columns=["id", "source", "subject_id", "subject_type", "kind", "srs_state_id", "ts",
                               "correct", "response_ms", "think_ms", "answer", "expected", "vocab_item", "skill"])
    ev = ev[ev["response_ms"].notna() & (ev["response_ms"] > 0)]
    ev["log_rt"] = np.log(ev["response_ms"] / 1000.0)
    if kind == "wk":
        ev = ev[ev["source"] == "wk_review"]
        groups = {k: g[["ts", "log_rt"]].values for k, g in ev.groupby("subject_id")}
        keys = df["subject_id"].values
    else:
        ev = ev[ev["source"] == "flashcard"]
        ev["card"] = ev["vocab_item"].astype(int).astype(str) + ev["skill"]
        groups = {k: g[["ts", "log_rt"]].values for k, g in ev.groupby("card")}
        keys = (df["item"].astype(str) + df["skill"].str[0]).values
    out = np.full(len(df), np.nan)
    prev_ts = df["ts"].values - df["dt"].values * 86400
    lesson = df["after_lesson"].values == 1 if "after_lesson" in df else np.zeros(len(df), bool)
    for i, (k, t0) in enumerate(zip(keys, prev_ts)):
        g = groups.get(k)
        if g is None or lesson[i]:
            continue
        sel = (g[:, 0] >= t0 - 3600) & (g[:, 0] <= t0 + 600)  # answers given at that review
        if sel.any():
            out[i] = g[sel, 1].mean()
    df = df.copy()
    df["rt_missing"] = np.isnan(out).astype(int)
    df["rt_prev_raw"] = out
    return df
