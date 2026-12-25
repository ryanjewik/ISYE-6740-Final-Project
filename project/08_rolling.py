"""Rolling-origin evaluation: is the H1 result specific to the Nov 23 split?

For each weekly cutoff c, train on every review before c and test on the following week
[c, c + 7 days). Predictions from all folds are pooled and compared with the scheduler-state
baseline using the item-level paired bootstrap. Each test review appears in exactly one fold.

Writes results/rolling.csv (per fold) and results/rolling_pooled.csv; figures/rolling.png.
"""
import matplotlib

matplotlib.use("Agg")
import datetime as dtm

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import FIG, HERE, load_vocab, load_wk, scheduler_baseline
try:  # FSRS needs `pip install "fsrs[optimizer]"` (pulls in PyTorch); skipped if missing
    from fsrs_model import cutoff_timestamp, fit_and_predict
    HAVE_FSRS = True
except ImportError:
    HAVE_FSRS = False
    print("fsrs not installed: FSRS rows skipped")
from features import TIME, columns, vocab_frame, wk_frame
from models import HalfLifeRegression, LogisticRegressionGD, log_loss, paired_bootstrap

CUTOFFS = [dtm.date(2026, 10, 19) + dtm.timedelta(weeks=k) for k in range(7)]  # Oct 19 ... Nov 30
MIN_TEST = 30


def predict_all(train, test, feats):
    ytr = train["y"].values
    out = {
        "Scheduler state": scheduler_baseline(train, test),
        "Constant": np.full(len(test), ytr.mean()),
        "Logistic regression": LogisticRegressionGD(lam=1e-2).fit(
            train[feats + TIME].values.astype(float), ytr).predict(test[feats + TIME].values.astype(float)),
        "Half-life regression": HalfLifeRegression(lam=1e-2).fit(
            train[feats].values.astype(float), train["dt"].values, ytr).predict(
            test[feats].values.astype(float), test["dt"].values),
    }
    return out


per_fold, pooled_rows, curves = [], [], {}
for name, (df, groups) in [("WaniKani", wk_frame()), ("SM-2 vocab", vocab_frame())]:
    feats = columns(groups)
    raw = load_wk() if name == "WaniKani" else load_vocab().assign(card=lambda d: d["item"].astype(str) + d["skill"])
    key = "subject_id" if name == "WaniKani" else "card"
    preds, tests = [], []
    for c in CUTOFFS:
        train = df[df["date"] < c]
        test = df[(df["date"] >= c) & (df["date"] < c + dtm.timedelta(days=7))]
        if len(test) < MIN_TEST:
            continue
        P = predict_all(train, test, feats)
        if HAVE_FSRS:
            R, _ = fit_and_predict(raw, key, cutoff_timestamp(c))
            P["FSRS-6"] = test["id"].map(R).values
        y = test["y"].values
        row = dict(log=name, cutoff=c, n_train=len(train), n_test=len(test), recall=y.mean())
        for m, p in P.items():
            row[m] = log_loss(y, p)
        per_fold.append(row)
        preds.append(pd.DataFrame(P).assign(y=y, item=test["item_key"].values, cutoff=c))
    allp = pd.concat(preds, ignore_index=True)
    for m in ["Constant", "Logistic regression", "Half-life regression"] + (["FSRS-6"] if HAVE_FSRS else []):
        d, lo, hi = paired_bootstrap(allp["y"].values, allp[m].values, allp["Scheduler state"].values,
                                     groups=allp["item"].values)
        wins = sum(r[m] < r["Scheduler state"] for r in per_fold if r["log"] == name)
        nf = sum(r["log"] == name for r in per_fold)
        pooled_rows.append(dict(log=name, model=m, folds=nf, folds_better=wins, n_test=len(allp),
                                pooled_log_loss=log_loss(allp["y"].values, allp[m].values),
                                scheduler_log_loss=log_loss(allp["y"].values, allp["Scheduler state"].values),
                                diff=d, ci_low=lo, ci_high=hi))

pf = pd.DataFrame(per_fold)
pp = pd.DataFrame(pooled_rows)
pf.round(6).to_csv(HERE / "results" / "rolling.csv", index=False)
pp.round(6).to_csv(HERE / "results" / "rolling_pooled.csv", index=False)
print(pf.round(3).to_string(index=False))
print()
for _, r in pp.iterrows():
    print(f"{r['log']:10s} {r['model']:22s} better than scheduler in {r.folds_better}/{r.folds} weeks; pooled "
          f"{r.pooled_log_loss:.3f} vs {r.scheduler_log_loss:.3f}, diff {r['diff']:+.3f} "
          f"[{r.ci_low:+.3f}, {r.ci_high:+.3f}] (n = {r.n_test})")

fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
for ax, name in zip(axes, ["WaniKani", "SM-2 vocab"]):
    d = pf[pf["log"] == name]
    for m, st in [("Scheduler state", "s--"), ("Constant", "^:"), ("Logistic regression", "o-"),
                  ("Half-life regression", "d-"), ("FSRS-6", "x-.")]:
        if m in d:
            ax.plot(d["cutoff"].astype(str).str[5:], d[m], st, label=m)
    ax.set_title(f"{name}: log loss on each following week")
    ax.set_xlabel("training cutoff (test = next 7 days)")
    ax.grid(alpha=0.3)
axes[0].set_ylabel("test log loss")
axes[1].legend(fontsize=8)
fig.tight_layout()
fig.savefig(FIG / "rolling.png", dpi=160)
print("wrote", FIG / "rolling.png")
