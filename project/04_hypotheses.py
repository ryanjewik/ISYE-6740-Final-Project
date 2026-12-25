"""Hypothesis tests and feature ablation.

H2 production decays faster than recognition: in the vocab logistic model, the production x
   log(time since review) interaction should be negative.
H3 visually similar kanji cause more lapses: in a model of WaniKani kanji reviews, the number
   of look-alike kanji you have also studied should have a negative coefficient.
H1 and H4 are tested by out-of-sample comparisons in 02_models.py.

Coefficient intervals come from a cluster bootstrap over items (whole items resampled), which
respects repeated reviews of the same item. A plain likelihood-ratio p-value, which assumes
independent reviews, is printed alongside for comparison.

Writes results/hypotheses.csv and results/ablation.csv.
"""
import numpy as np
import pandas as pd
from scipy.stats import chi2

from common import HERE, date_split
from features import TIME, columns, vocab_frame, wk_frame
from models import LogisticRegressionGD, item_bootstrap_indices, paired_bootstrap, log_loss

RESULTS = HERE / "results"
RESULTS.mkdir(exist_ok=True)
B = 1000


def raw_coefs(model, names):
    """Coefficients per one raw unit of each feature (undo the internal standardization)."""
    return pd.Series(model.theta[1:] / model.scaler.sd, index=names)


def test_coef(df, feats, target, label, prediction):
    X, y = df[feats].values.astype(float), df["y"].values
    full = LogisticRegressionGD(lam=1e-4, method="newton").fit(X, y)
    est = raw_coefs(full, feats)[target]
    reduced = [f for f in feats if f != target]
    red = LogisticRegressionGD(lam=1e-4, method="newton").fit(df[reduced].values.astype(float), y)
    lr_p = chi2.sf(2 * (full.loglik - red.loglik), 1)
    boots = []
    for idx in item_bootstrap_indices(df["item_key"].values, B, seed=1):
        m = LogisticRegressionGD(lam=1e-4, method="newton").fit(X[idx], y[idx])
        boots.append(raw_coefs(m, feats)[target])
    lo, hi = np.percentile(boots, [2.5, 97.5])
    share_neg = np.mean(np.array(boots) < 0)
    supported = hi < 0 if prediction == "negative" else lo > 0
    print(f"{label}\n  coefficient {est:+.3f} per unit, 95% item-bootstrap CI [{lo:+.3f}, {hi:+.3f}], "
          f"{share_neg:.0%} of resamples negative; likelihood-ratio p = {lr_p:.3f} "
          f"(n = {len(df)} reviews, {df['item_key'].nunique()} items) -> "
          f"{'supported' if supported else 'not supported'}")
    return dict(hypothesis=label, feature=target, coef=est, ci_low=lo, ci_high=hi,
                lr_p=lr_p, n_reviews=len(df), n_items=df["item_key"].nunique(),
                supported=supported)


rows = []
v, vg = vocab_frame()
vf = columns(vg) + TIME
rows.append(test_coef(v, vf, "prod_x_log_dt",
                      "H2: production forgets faster with time than recognition (vocab)", "negative"))
print(f"  (main effect of production: {raw_coefs(LogisticRegressionGD(lam=1e-4, method='newton').fit(v[vf].values.astype(float), v['y'].values), vf)['production']:+.3f}; "
      f"raw recall: production {v[v.production == 1].y.mean():.3f}, recognition {v[v.production == 0].y.mean():.3f})")

w, wg = wk_frame()
k = w[w["type"] == "kanji"].copy()
kf = [c for c in columns(wg) + TIME if c not in ("is_kanji", "is_vocab")]
rows.append(test_coef(k, kf, "log_sim",
                      "H3: kanji with studied look-alikes are recalled less (WaniKani kanji)", "negative"))
km = k.assign(y=(k["inc_meaning"] == 0).astype(int))
rows.append(test_coef(km, kf, "log_sim",
                      "H3b: same, counting only meaning errors (look-alikes are confused by meaning)",
                      "negative"))
pd.DataFrame(rows).round(6).to_csv(RESULTS / "hypotheses.csv", index=False)

print("\n== Ablation: logistic regression with one feature group removed (test log loss change; "
      "positive = the group helps)")
abl = []
for name, (df, groups) in [("SM-2 vocab", (v, vg)), ("WaniKani", (w, wg))]:
    train, test, _ = date_split(df)
    yte = test["y"].values
    def fit_pred(cols):
        m = LogisticRegressionGD(lam=1e-2).fit(train[cols].values.astype(float), train["y"].values)
        return m.predict(test[cols].values.astype(float))
    full = fit_pred(columns(groups) + TIME)
    for g in list(groups) + ["time"]:
        cols = columns(groups, drop=(g,)) + ([] if g == "time" else TIME)
        p = fit_pred(cols)
        d, lo, hi = paired_bootstrap(yte, p, full, groups=test["item_key"].values)
        abl.append(dict(log=name, dropped=g, log_loss=log_loss(yte, p), change=d, ci_low=lo, ci_high=hi))
        print(f"  {name:10s} without {g:10s}: {log_loss(yte, p):.3f} ({d:+.3f}, 95% CI [{lo:+.3f}, {hi:+.3f}])")
pd.DataFrame(abl).round(6).to_csv(RESULTS / "ablation.csv", index=False)
print("\nwrote", RESULTS / "hypotheses.csv", "and", RESULTS / "ablation.csv")
