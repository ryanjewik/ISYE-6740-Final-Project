"""Post-project exploration: do tree models or an SVM beat logistic regression?

Same date split, features and item-level bootstrap as ../project/02_models.py, whose modules it
imports; it reads the same ../project/data/. Each model's settings are chosen on the last quarter
of the training period (time-ordered), then it is refit on all training reviews and scored on the
test period. The SVM's scores are turned into probabilities with Platt scaling (sklearn's
probability=True), since log loss needs probabilities.

Writes improvements/results/more_models.csv.
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.svm import SVC

OUT = Path(__file__).resolve().parent / "results"
sys.path.insert(0, str(OUT.parent.parent / "project"))  # the course project's modules

from common import date_split  # noqa: E402
from features import TIME, columns, vocab_frame, wk_frame  # noqa: E402
from models import LogisticRegressionGD, Standardizer, auc, log_loss, paired_bootstrap  # noqa: E402

warnings.filterwarnings("ignore")

GRIDS = {
    "Gradient-boosted trees": (
        lambda p: HistGradientBoostingClassifier(random_state=0, **p),
        [dict(max_depth=d, learning_rate=lr, max_iter=n, min_samples_leaf=m, l2_regularization=1.0)
         for d in (2, 3) for lr in (0.03, 0.1) for n in (100, 300) for m in (20, 50)]),
    "Random forest": (
        lambda p: RandomForestClassifier(n_estimators=400, random_state=0, n_jobs=-1, **p),
        [dict(max_depth=d, min_samples_leaf=m, max_features=f)
         for d in (4, 8, None) for m in (10, 30) for f in ("sqrt", 0.5)]),
    "SVM (RBF, Platt-scaled)": (
        lambda p: SVC(kernel="rbf", probability=True, random_state=0, **p),
        [dict(C=c, gamma=g) for c in (0.1, 1, 10) for g in ("scale", 0.01, 0.1)]),
}


def tuned(name, Xtr, ytr, dates):
    make, grid = GRIDS[name]
    days = np.sort(np.unique(dates))
    cut = days[int(0.75 * len(days))]
    fit, val = dates < cut, dates >= cut
    sc = Standardizer().fit(Xtr[fit])
    zf, zv = sc.transform(Xtr[fit])[:, 1:], sc.transform(Xtr[val])[:, 1:]
    best = min(grid, key=lambda p: log_loss(ytr[val], make(p).fit(zf, ytr[fit]).predict_proba(zv)[:, 1]))
    return make, best


rows = []
for log, (df, groups) in [("WaniKani", wk_frame()), ("SM-2 vocab", vocab_frame())]:
    train, test, cutoff = date_split(df)
    feats = columns(groups) + TIME
    Xtr, Xte = train[feats].values.astype(float), test[feats].values.astype(float)
    ytr, yte = train["y"].values, test["y"].values
    items = test["item_key"].values
    lr = LogisticRegressionGD(lam=1e-2).fit(Xtr, ytr).predict(Xte)
    rows.append(dict(log=log, model="Logistic regression (ours)", settings="", log_loss=log_loss(yte, lr),
                     auc=auc(yte, lr), diff_vs_lr=0.0, ci_low=0.0, ci_high=0.0))
    sc = Standardizer().fit(Xtr)
    Ztr, Zte = sc.transform(Xtr)[:, 1:], sc.transform(Xte)[:, 1:]
    for name in GRIDS:
        make, best = tuned(name, Xtr, ytr, train["date"].values)
        p = make(best).fit(Ztr, ytr).predict_proba(Zte)[:, 1]
        d, lo, hi = paired_bootstrap(yte, p, lr, groups=items)
        rows.append(dict(log=log, model=name, settings=str(best), log_loss=log_loss(yte, p), auc=auc(yte, p),
                         diff_vs_lr=d, ci_low=lo, ci_high=hi))
    print(f"== {log}: test {len(test)} reviews after {cutoff}")
    for r in rows:
        if r["log"] == log:
            ci = "" if r["model"].startswith("Logistic") else f"  vs LR {r['diff_vs_lr']:+.3f} [{r['ci_low']:+.3f}, {r['ci_high']:+.3f}]"
            print(f"  {r['model']:28s} log loss {r['log_loss']:.3f}  AUC {r['auc']:.3f}{ci}  {r['settings']}")

pd.DataFrame(rows).round(6).to_csv(OUT / "more_models.csv", index=False)
