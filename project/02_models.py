"""Model comparison on a date-based split (hypothesis 1, and hypothesis 4 via clusters).

Train on the earliest ~75% of each log's spaced reviews, test on the rest, so no model
sees an item's future. Every model outputs P(recall); all are scored on the same test rows.
Confidence intervals are paired bootstraps that resample whole items, since reviews of the
same item aren't independent.

Writes results/model_comparison.csv and figures/calibration.png.
"""
import warnings

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.discriminant_analysis import (LinearDiscriminantAnalysis,
                                           QuadraticDiscriminantAnalysis)
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier

from clusters import add_cluster_features
from common import FIG, HERE, date_split, load_vocab, load_wk, scheduler_baseline
from features import TIME, add_response_time, columns, vocab_frame, wk_frame
try:  # FSRS needs `pip install "fsrs[optimizer]"` (pulls in PyTorch); skipped if missing
    from fsrs_model import cutoff_timestamp, fit_and_predict
    HAVE_FSRS = True
except ImportError:
    HAVE_FSRS = False
    print("fsrs not installed: FSRS rows skipped")
from models import (HalfLifeRegression, LogisticRegressionGD, Standardizer, auc, brier,
                    log_loss, paired_bootstrap)

warnings.filterwarnings("ignore", category=UserWarning)
RESULTS = HERE / "results"
RESULTS.mkdir(exist_ok=True)
BASELINE = "Scheduler state"


def choose_k(Xtr, ytr, dates):
    """k for kNN by a time-ordered validation split inside the training period."""
    cut = np.sort(np.unique(dates))[int(0.75 * len(np.unique(dates)))]
    fit, val = dates < cut, dates >= cut
    sc = Standardizer().fit(Xtr[fit])
    best = min(range(5, 101, 5), key=lambda k: log_loss(
        ytr[val], KNeighborsClassifier(k).fit(sc.transform(Xtr[fit]), ytr[fit])
        .predict_proba(sc.transform(Xtr[val]))[:, 1]))
    return best


def run(name, kind, df, groups):
    train, test, cutoff = date_split(df)
    train_b, test, ccols, _ = add_cluster_features(train, test, kind)
    ytr, yte = train["y"].values, test["y"].values
    feats = columns(groups)
    Xtr, Xte = train[feats + TIME].values.astype(float), test[feats + TIME].values.astype(float)
    print(f"\n######## {name}: train {len(train)} spaced reviews before {cutoff}, "
          f"test {len(test)} ({test['item_key'].nunique()} items), test recall {yte.mean():.3f}")

    P = {}
    P["Constant (training recall)"] = np.full(len(test), ytr.mean())
    P[BASELINE] = scheduler_baseline(train, test)

    lr = LogisticRegressionGD(lam=1e-2).fit(Xtr, ytr)
    P["Logistic regression (ours)"] = lr.predict(Xte)
    # Hypothesis 4: clusters come from the first half of training, so both of these models
    # are fit on the second half only; the comparison between them is the fair one.
    yb = train_b["y"].values
    P["Logistic regression, 2nd half of training"] = LogisticRegressionGD(lam=1e-2).fit(
        train_b[feats + TIME].values.astype(float), yb).predict(Xte)
    P["  + item clusters"] = LogisticRegressionGD(lam=1e-2).fit(
        train_b[feats + TIME + ccols].values.astype(float), yb).predict(
        test[feats + TIME + ccols].values.astype(float))
    hlr = HalfLifeRegression(lam=1e-2).fit(train[feats].values.astype(float), train["dt"].values, ytr)
    P["Half-life regression (ours)"] = hlr.predict(test[feats].values.astype(float), test["dt"].values)

    sc = Standardizer().fit(Xtr)
    Ztr, Zte = sc.transform(Xtr)[:, 1:], sc.transform(Xte)[:, 1:]
    P["Gaussian naive Bayes"] = GaussianNB().fit(Ztr, ytr).predict_proba(Zte)[:, 1]
    P["LDA"] = LinearDiscriminantAnalysis().fit(Ztr, ytr).predict_proba(Zte)[:, 1]
    P["QDA (reg 0.5)"] = QuadraticDiscriminantAnalysis(reg_param=0.5).fit(Ztr, ytr).predict_proba(Zte)[:, 1]
    k = choose_k(Xtr, ytr, train["date"].values)
    P[f"kNN (k={k})"] = KNeighborsClassifier(k).fit(Ztr, ytr).predict_proba(Zte)[:, 1]

    # FSRS, fit on the training period's full review histories (first reviews and same-session
    # repeats included, since FSRS updates its state on every review), scored on the same rows.
    if HAVE_FSRS:
        raw = load_wk() if kind == "wk" else load_vocab().assign(card=lambda d: d["item"].astype(str) + d["skill"])
        key = "subject_id" if kind == "wk" else "card"
        R, _ = fit_and_predict(raw, key, cutoff_timestamp(cutoff))
        P["FSRS-6 (fit on training period)"] = test["id"].map(R).values
        R0, _ = fit_and_predict(raw, key, default=True)
        P["FSRS-6 (default parameters)"] = test["id"].map(R0).values

    # Lagged response time (answer time at the item's previous review), centered on training.
    rt_tr, rt_te = add_response_time(train, kind), add_response_time(test, kind)
    mu = rt_tr["rt_prev_raw"].mean()
    for d in (rt_tr, rt_te):
        d["rt_prev"] = (d["rt_prev_raw"] - mu).fillna(0.0)
    rcols = feats + TIME + ["rt_prev", "rt_missing"]
    P["Logistic regression + response time"] = LogisticRegressionGD(lam=1e-2).fit(
        rt_tr[rcols].values.astype(float), ytr).predict(rt_te[rcols].values.astype(float))
    d, lo, hi = paired_bootstrap(yte, P["Logistic regression + response time"],
                                 P["Logistic regression (ours)"], groups=test["item_key"].values)
    print(f"response time vs. plain logistic regression: {d:+.3f} [{lo:+.3f}, {hi:+.3f}] "
          f"(previous review covered for {1 - rt_te['rt_missing'].mean():.0%} of test reviews)")

    # sanity check: our gradient ascent matches sklearn's solver on the same objective
    sk = LogisticRegression(C=1 / (1e-2 * len(ytr)), max_iter=5000).fit(Ztr, ytr)
    gap = np.max(np.abs(np.r_[sk.intercept_, sk.coef_[0]] - lr.theta))

    rows = []
    for m, p in P.items():
        d, lo, hi = paired_bootstrap(yte, p, P[BASELINE], groups=test["item_key"].values)
        rows.append(dict(log=name, model=m, log_loss=log_loss(yte, p), auc=auc(yte, p),
                         brier=brier(yte, p), diff_vs_scheduler=d, ci_low=lo, ci_high=hi))
    res = pd.DataFrame(rows)
    show = res.drop(columns="log").copy()
    show["vs scheduler (95% CI)"] = [f"{d:+.3f} [{l:+.3f}, {h:+.3f}]" for d, l, h in
                                     zip(res.diff_vs_scheduler, res.ci_low, res.ci_high)]
    print(show.drop(columns=["diff_vs_scheduler", "ci_low", "ci_high"]).round(3).to_string(index=False))
    print(f"(our logistic regression vs sklearn: max coefficient gap {gap:.1e}; "
          f"{len(ccols) + 1} clusters incl. 'unclustered')")
    coef = pd.Series(lr.theta[1:], index=feats + TIME).round(3)
    print("logistic coefficients (per 1 SD):", coef.to_dict())
    hl = hlr.half_life(test[feats].values.astype(float))
    print(f"half-life regression: median predicted half-life on test = {np.median(hl):.1f} days")
    return res, test, P


out, panels = [], []
for name, kind, (df, groups) in [("SM-2 vocab", "vocab", vocab_frame()),
                                 ("WaniKani", "wk", wk_frame())]:
    res, test, P = run(name, kind, df, groups)
    out.append(res)
    panels.append((name, test, P))
pd.concat(out).round(6).to_csv(RESULTS / "model_comparison.csv", index=False)
print("\nwrote", RESULTS / "model_comparison.csv")

fig, axes = plt.subplots(1, 2, figsize=(9.5, 4.2), sharey=True)
for ax, (name, test, P) in zip(axes, panels):
    y = test["y"].values
    for m in [BASELINE, "Logistic regression (ours)", "Half-life regression (ours)"]:
        p = P[m]
        q = pd.qcut(p, 5, duplicates="drop")
        g = pd.DataFrame({"p": p, "y": y}).groupby(q, observed=True).mean()
        ax.plot(g["p"], g["y"], marker="o", label=m.replace(" (ours)", ""))
    ax.plot([0.3, 1], [0.3, 1], "k--", lw=1, label="perfect calibration")
    ax.set_title(f"{name}, test period")
    ax.set_xlabel("predicted recall (mean of each fifth)")
    ax.grid(alpha=0.3)
axes[0].set_ylabel("observed recall")
axes[0].legend(fontsize=8)
fig.tight_layout()
fig.savefig(FIG / "calibration.png", dpi=160)
print("wrote", FIG / "calibration.png")
