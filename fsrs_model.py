"""FSRS (Ye et al. 2022; open-spaced-repetition's py-fsrs v6) as a baseline memory model.

FSRS keeps a stability S and difficulty D per card and predicts retrievability
R(t) = (1 + F * t / S)^(-w20), F = 0.9^(-1/w20) - 1 (so R = 0.9 at t = S), a power-law forgetting curve; 21 parameters
are fit by gradient descent on the log loss of replayed review histories.

Here: answers map to ratings (correct -> Good, wrong -> Again); a WaniKani lesson counts as a
Good review at the lesson time (the same information our models get through after_lesson).
Parameters are fit on reviews before the cutoff only; then every card is replayed with those
parameters and R is recorded just before each review. Items whose history started before the
app's logs begin are replayed from their first logged review, a handicap our logistic model
partly avoids through the WaniKani stage feature.
"""
import datetime as dtm
import warnings

import numpy as np
import pandas as pd
from fsrs import Card, Rating, ReviewLog, Scheduler
from fsrs.optimizer import Optimizer

warnings.filterwarnings("ignore")


def _events(raw, key):
    """Review events per card: (card_id, time, rating, review id or None)."""
    ev = pd.DataFrame({"card": raw[key].values, "ts": raw["ts"].values,
                       "rating": np.where(raw["y"].values == 1, 3, 1), "id": raw["id"].values})
    if "after_lesson" in raw:
        les = raw[raw["after_lesson"] == 1]
        ev = pd.concat([ev, pd.DataFrame({"card": les[key].values,
                                          "ts": (les["ts"] - les["dt"] * 86400).round().astype(int).values,
                                          "rating": 3, "id": -1})])
    codes, _ = pd.factorize(ev["card"].astype(str))
    ev["card_id"] = codes + 1
    ev["time"] = pd.to_datetime(ev["ts"], unit="s", utc=True)
    return ev.sort_values(["ts", "id"]).reset_index(drop=True)


def fit_and_predict(raw, key, cutoff_ts=None, default=False):
    """Return a Series: review id -> FSRS retrievability just before that review."""
    ev = _events(raw, key)
    params = Scheduler().parameters
    if not default:
        tr = ev if cutoff_ts is None else ev[ev["ts"] < cutoff_ts]
        logs = [ReviewLog(card_id=int(c), rating=Rating(int(r)), review_datetime=t.to_pydatetime(),
                          review_duration=None)
                for c, r, t in zip(tr["card_id"], tr["rating"], tr["time"])]
        params = Optimizer(logs).compute_optimal_parameters()
    sched = Scheduler(parameters=params, enable_fuzzing=False)
    decay = -params[20]
    factor = 0.9 ** (1 / decay) - 1  # makes R = 0.9 when t = S
    cards, out = {}, {}
    for c, r, t, rid in zip(ev["card_id"], ev["rating"], ev["time"], ev["id"]):
        when = t.to_pydatetime()
        card = cards.get(c)
        if card is None:
            card = Card(card_id=int(c))
        elif rid != -1:
            # py-fsrs counts elapsed time in whole days, so a review later the same day gets
            # t = 0 and R = 1. WaniKani's early waits are 4 and 8 hours, so evaluate FSRS's own
            # curve at the fractional time that actually passed.
            t_days = (when - card.last_review).total_seconds() / 86400.0
            out[rid] = (1 + factor * t_days / card.stability) ** decay
        card, _ = sched.review_card(card, Rating(int(r)), review_datetime=when)
        cards[c] = card
    return pd.Series(out), params


def cutoff_timestamp(date, tz="America/Chicago"):
    return int(pd.Timestamp(dtm.datetime.combine(date, dtm.time()), tz=tz).timestamp())
