"""Item clustering: per-item performance statistics (static item features such as type or
stroke count are left to the models, since their discrete values make a GMM fit spikes),
from the TRAINING period only, a Gaussian mixture fit
by EM, and the number of clusters K chosen by BIC = k ln n - 2 ln L (lower is better).

The cluster label then becomes a one-hot feature. Items with fewer than MIN_REVIEWS
training reviews (including every item first seen in the test period) get their own
"unclustered" label, so no test-period outcome leaks into the feature.
"""
import numpy as np
import pandas as pd
from sklearn.mixture import GaussianMixture

MIN_REVIEWS = 2
K_RANGE = range(1, 9)


PRIOR_WEIGHT = 4  # pseudo-reviews pulling an item's rates toward the overall rate


def _shrunk_rate(hits, n, overall):
    """Beta-binomial style shrinkage: an item seen twice and right twice isn't a sure thing."""
    return (hits + PRIOR_WEIGHT * overall) / (n + PRIOR_WEIGHT)


def item_stats(train, kind):
    g = train.groupby("item_key")
    n = g.size()
    if kind == "wk":
        mm = (train["inc_meaning"] > 0).astype(int)
        rm = (train["inc_reading"] > 0).astype(int)
        s = pd.DataFrame({
            "accuracy": _shrunk_rate(g["y"].sum(), n, train["y"].mean()),
            "meaning_miss": _shrunk_rate(mm.groupby(train["item_key"]).sum(), n, mm.mean()),
            "reading_miss": _shrunk_rate(rm.groupby(train["item_key"]).sum(), n, rm.mean()),
            "mean_stage": g["stage_before"].mean(),
        })
    else:
        def skill_rate(skill):
            d = train[train["skill"] == skill]
            gs = d.groupby("item_key")["y"]
            return _shrunk_rate(gs.sum(), gs.size(), d["y"].mean()).reindex(n.index)
        s = pd.DataFrame({
            "acc_recognition": skill_rate("recognition"),
            "acc_production": skill_rate("production"),
            "relapse": _shrunk_rate(g["last_correct"].apply(lambda x: (1 - x).sum()), n,
                                    1 - train["last_correct"].mean()),
        })
        s = s.fillna(s.mean())
    return s[n.reindex(s.index) >= MIN_REVIEWS]


def fit_gmm(stats, seed=0):
    X = ((stats - stats.mean()) / stats.std().replace(0, 1)).values
    fits = {k: GaussianMixture(k, covariance_type="full", reg_covar=1e-3, n_init=5,
                               random_state=seed).fit(X) for k in K_RANGE}
    bic = pd.Series({k: m.bic(X) for k, m in fits.items()})
    best = int(bic.idxmin())
    labels = pd.Series(fits[best].predict(X), index=stats.index)
    return labels, bic, X


def add_cluster_features(train, test, kind):
    """Cluster items on the first half of the training period (A), then attach one-hot labels
    to the second half (B) and the test set. A model fit on B never sees a cluster label
    built from the outcome it is predicting; fitting on all of train would leak, because
    the clusters were found from those same answers.

    Returns (train_B, test, cluster columns, BIC by K).
    """
    days = np.sort(train["date"].unique())
    mid = days[len(days) // 2]
    part_a, part_b = train[train["date"] < mid], train[train["date"] >= mid]
    stats = item_stats(part_a, kind)
    labels, bic, _ = fit_gmm(stats)
    k = labels.nunique()
    out = []
    for df in (part_b, test):
        lab = df["item_key"].map(labels).fillna(k).astype(int)  # k = unclustered
        d = df.copy()
        for c in range(1, k + 1):  # cluster 0 is the reference level
            d[f"cluster_{c}"] = (lab == c).astype(int)
        out.append(d)
    cols = [f"cluster_{c}" for c in range(1, k + 1)]
    return out[0], out[1], cols, bic
