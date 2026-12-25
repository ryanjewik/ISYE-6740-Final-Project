"""Population model with personalization (the transfer question).

1. Fit theta_pop on Duolingo's public learning traces (Settles & Meeder 2016), using only
   the features both datasets share: log time since last review, log(1 + prior correct),
   log(1 + prior wrong). Duolingo has no kanji, skill type or cluster labels, so those can't
   take part in the prior.
2. On your data, fit theta_you = argmax loglik_you(theta) - lam/2 ||theta - theta_pop||^2,
   choosing lam on the last quarter of the training period, and compare on the test period:
     population model alone | your data alone (lam = 0) | personalized (chosen lam).

Needs data/learning_traces.13m.csv.gz from
https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/N8XJME
Note the domain gap: Duolingo learners study European languages (and English), not Japanese.

Writes results/population.csv.
"""
import sys

import numpy as np
import pandas as pd

from common import DATA, HERE, date_split
from features import vocab_frame, wk_frame
from models import PriorLogistic, auc, log_loss, paired_bootstrap

# Accept the original file name or the one some browsers save it under.
DUO = next((p for p in [DATA / "learning_traces.13m.csv.gz",
                        DATA / "settles_acl16_learning_traces_13m_csv.gz",
                        DATA / "settles.acl16.learning_traces.13m.csv.gz"] if p.exists()),
           DATA / "learning_traces.13m.csv.gz")
SAMPLE_ROWS = 1_000_000  # plenty for 4 coefficients; raise if you like
LAMBDAS = [0, 0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1, 3, 10]
SHARED = ["log_dt", "log_nc", "log_nw"]

if not DUO.exists():
    sys.exit(f"Missing {DUO.name}. Download it from Harvard Dataverse (see this file's docstring) "
             f"into {DATA} and run again.")


def load_duolingo():
    cols = ["delta", "history_seen", "history_correct", "session_seen", "session_correct"]
    rng = np.random.default_rng(0)
    parts = []
    for chunk in pd.read_csv(DUO, usecols=cols, chunksize=500_000):
        parts.append(chunk.sample(frac=SAMPLE_ROWS / 12_854_226, random_state=int(rng.integers(1e9))))
    d = pd.concat(parts, ignore_index=True)
    d = d[(d["delta"] >= 3600) & (d["session_seen"] > 0)]  # same "spaced review" rule as ours
    X = np.column_stack([
        np.log(d["delta"] / 86400.0),
        np.log1p(d["history_correct"]),
        np.log1p(d["history_seen"] - d["history_correct"]),
    ])
    # Each session row becomes weighted Bernoulli rows: correct answers and wrong answers.
    ones, zeros = d["session_correct"].values, (d["session_seen"] - d["session_correct"]).values
    Xb = np.vstack([X, X])
    yb = np.r_[np.ones(len(d)), np.zeros(len(d))]
    wb = np.r_[ones, zeros].astype(float)
    keep = wb > 0
    print(f"Duolingo sample: {len(d):,} sessions, {int(wb.sum()):,} answers, "
          f"recall {ones.sum() / wb.sum():.3f}, median gap {np.median(d['delta']) / 86400:.1f} days")
    return Xb[keep], yb[keep], wb[keep]


Xp, yp, wp = load_duolingo()
pop = PriorLogistic(lam=0).fit(Xp, yp, wp)
print("theta_pop (intercept, log_dt, log_nc, log_nw):", pop.theta.round(3))

NAMES = ["intercept"] + SHARED
coef_rows = [dict(fit="Duolingo population", **dict(zip(NAMES, pop.theta.round(3))))]
rows = []
for name, (df, _) in [("SM-2 vocab", vocab_frame()), ("WaniKani", wk_frame())]:
    train, test, _ = date_split(df)
    fit_part, val_part, _ = date_split(train)  # last quarter of training picks lambda
    Xf, Xv = fit_part[SHARED].values, val_part[SHARED].values
    best = min(LAMBDAS, key=lambda lam: log_loss(
        val_part["y"].values, PriorLogistic(lam, pop.theta).fit(Xf, fit_part["y"].values).predict(Xv)))
    Xtr, Xte, yte = train[SHARED].values, test[SHARED].values, test["y"].values
    P = {
        "Population model alone": pop.predict(Xte),
        "Your data alone (lam=0)": PriorLogistic(0).fit(Xtr, train["y"].values).predict(Xte),
        f"Personalized (lam={best})": PriorLogistic(best, pop.theta).fit(Xtr, train["y"].values).predict(Xte),
    }
    own = PriorLogistic(0).fit(Xtr, train["y"].values).theta
    coef_rows.append(dict(fit=f"{name}, your data alone", **dict(zip(NAMES, own.round(3)))))
    ref = P["Your data alone (lam=0)"]
    print(f"\n== {name}: lambda chosen on validation = {best}")
    for m, p in P.items():
        d, lo, hi = paired_bootstrap(yte, p, ref, groups=test["item_key"].values)
        rows.append(dict(log=name, model=m, log_loss=log_loss(yte, p), auc=auc(yte, p),
                         diff_vs_own=d, ci_low=lo, ci_high=hi))
        print(f"  {m:28s} log loss {log_loss(yte, p):.3f}  AUC {auc(yte, p):.3f}  "
              f"vs your-data-alone {d:+.3f} [{lo:+.3f}, {hi:+.3f}]")
pd.DataFrame(rows).round(6).to_csv(HERE / "results" / "population.csv", index=False)
coefs = pd.DataFrame(coef_rows)
print("\n== Coefficients on the shared raw features (log_dt in log-days)")
print(coefs.to_string(index=False))
coefs.to_csv(HERE / "results" / "population_coefficients.csv", index=False)
