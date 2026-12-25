"""Scheduler simulation (proposal extension i, done the way the proposal review asked).

Replaying my history can't say what would have happened on reviews that never took place,
so instead a model fitted to my WaniKani reviews plays the learner, and schedulers are
compared on it:
  * WaniKani's ladder: waits of 4h, 8h, 1d, 2d, 1w, 2w, 1mo, 4mo (faster for levels 1-2);
    a miss drops 1 stage below Guru and 2 from Guru up; stage 9 (burned) is never reviewed.
  * SM-2: intervals 1 day, 6 days, then interval x ease; ease 2.5, quality 4 on a pass
    (ease unchanged), 1 on a miss (interval back to 1 day, ease -0.54, floor 1.3).
  * Model-based: review when the scheduler's model predicts recall has fallen to a target
    r* (0.70 ... 0.95); the next time has a closed form under the logistic model.
  * FSRS's own scheduler: review when FSRS's predicted recall falls to r*.
The learner models use only scheduler-free features (no SRS stage). Three learners:
  LR learner   = the same logistic model the logistic scheduler uses (favors it);
  HLR learner  = half-life regression, a different functional form;
  FSRS learner = FSRS fitted to my reviews, the only one with a spacing effect.
150 real WaniKani items (10 new per day for 15 days), 90 days, 20 random seeds.
Retention = learner's recall probability averaged over every item and every day after its
lesson (noon each day); cost = reviews per item.

Writes results/simulation.csv and results/simulation_matched.csv (figure: 06_report_figures.py).
"""
import numpy as np
import pandas as pd

from common import HERE, WK_WAIT_DAYS, WK_WAIT_DAYS_FAST
from features import TIME, wk_frame
from fsrs import Card, Rating, Scheduler
from fsrs_model import fit_and_predict
from common import load_wk
from models import HalfLifeRegression, LogisticRegressionGD

HISTORY = ["log_nc", "log_nw", "last_correct", "after_lesson"]
ITEM = ["is_kanji", "is_vocab", "level", "log_strokes", "n_components", "nchar", "log_sim"]
FEATS = HISTORY + ITEM
N_DAYS, PER_DAY, NEW_DAYS, SEEDS = 90, 10, 15, 20
TARGETS = [0.70, 0.75, 0.80, 0.85, 0.88, 0.90, 0.91, 0.92, 0.93, 0.94, 0.95]
MIN_GAP, MAX_GAP = 1 / 24, 365.0

df, _ = wk_frame()
lr = LogisticRegressionGD(lam=1e-2).fit(df[FEATS + TIME].values.astype(float), df["y"].values)
hlr = HalfLifeRegression(lam=1e-2).fit(df[FEATS].values.astype(float), df["dt"].values, df["y"].values)
items = df.drop_duplicates("subject_id")[["subject_id"] + ITEM].reset_index(drop=True)

# FSRS fitted to all my WaniKani reviews: a learner model WITH a spacing effect (a review's
# stability gain grows the further recall had fallen), and also a scheduler (FSRS r*).
_, FSRS_PARAMS = fit_and_predict(load_wk(), "subject_id")
FS = Scheduler(parameters=FSRS_PARAMS, enable_fuzzing=False)
F_DECAY = -FSRS_PARAMS[20]
F_FACTOR = 0.9 ** (1 / F_DECAY) - 1
T0 = pd.Timestamp("2027-01-01", tz="UTC")


def fsrs_r(card, dt):
    return (1 + F_FACTOR * np.maximum(np.asarray(dt, float), 0) / card.stability) ** F_DECAY


def fsrs_review(card, day, correct):
    card, _ = FS.review_card(card, Rating.Good if correct else Rating.Again,
                             review_datetime=(T0 + pd.Timedelta(days=float(day))).to_pydatetime())
    return card

# logistic model in raw units: logit p = a(history, item) + b * log(dt)
theta_raw = lr.theta[1:] / lr.scaler.sd
b = theta_raw[-1]
assert b < 0, "time must lower recall for the closed-form schedule"


def lr_intercept(x):
    """a in logit p = a + b log dt, for a feature row x (FEATS order)."""
    return lr.theta[0] - np.sum(lr.theta[1:] * lr.scaler.mu / lr.scaler.sd) + x @ theta_raw[:-1]


def recall(learner, x, dt, card=None):
    dt = np.maximum(np.asarray(dt, float), 1 / 1440)
    if learner == "FSRS":
        return fsrs_r(card, dt)
    if learner == "LR":
        return 1 / (1 + np.exp(-(lr_intercept(x) + b * np.log(dt))))
    h = 2.0 ** (hlr.scaler.transform(x[None, :]) @ hlr.theta)[0]
    return 2.0 ** (-dt / h)


def features(nc, nw, last, lesson, item_row):
    return np.r_[np.log1p(nc), np.log1p(nw), last, lesson, item_row]


def next_gap(policy, state, x, card=None):
    if policy.startswith("FSRS"):  # FSRS's own rule: wait until its R falls to the target
        target = float(policy.split("=")[1])
        t = card.stability * (target ** (1 / F_DECAY) - 1) / F_FACTOR
        return float(np.clip(t, MIN_GAP, MAX_GAP))
    if policy == "WaniKani":
        s = state["stage"]
        if s >= 9:
            return None
        table = WK_WAIT_DAYS_FAST if state["level"] <= 2 and s in WK_WAIT_DAYS_FAST else WK_WAIT_DAYS
        return table[s]
    if policy == "SM-2":
        return state["interval"]
    target = float(policy.split("=")[1])  # logistic model: solve a + b log t = logit(target)
    t = np.exp((np.log(target / (1 - target)) - lr_intercept(x)) / b)
    return float(np.clip(t, MIN_GAP, MAX_GAP))


def update(policy, state, correct):
    if policy == "WaniKani":
        s = state["stage"]
        state["stage"] = s + 1 if correct else max(1, s - (1 if s < 5 else 2))
    elif policy == "SM-2":
        if correct:
            state["reps"] += 1
            state["interval"] = 1 if state["reps"] == 1 else 6 if state["reps"] == 2 else state["interval"] * state["ease"]
        else:
            state["reps"], state["interval"] = 0, 1
            state["ease"] = max(1.3, state["ease"] - 0.54)  # SM-2 ease update for quality 1


def simulate(policy, learner, seed):
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(items), size=PER_DAY * NEW_DAYS, replace=False)
    total_reviews, ret_sum, ret_n, end_recall = 0, 0.0, 0, []
    for j, idx in enumerate(pick):
        row = items.loc[idx, ITEM].values.astype(float)
        start = j // PER_DAY + 0.5  # lesson at noon on its intro day
        state = dict(stage=1, level=items.loc[idx, "level"], reps=0, interval=1.0, ease=2.5)
        nc = nw = 0
        last, lesson = 1, 1
        t_last = start
        card = fsrs_review(Card(card_id=j + 1), start, True)  # the lesson counts as a Good review
        x = features(nc, nw, last, lesson, row)
        gap = next_gap(policy, state, x, card) if policy != "SM-2" else 1.0
        while True:
            t_next = N_DAYS if gap is None else min(t_last + gap, N_DAYS)
            grid = np.arange(np.ceil(t_last - 0.5) + 0.5, t_next, 1.0)  # noons in (t_last, t_next)
            grid = grid[grid > t_last]
            if len(grid):
                p = recall(learner, x, grid - t_last, card)
                ret_sum += p.sum()
                ret_n += len(p)
            if gap is None or t_last + gap >= N_DAYS:
                end_recall.append(float(recall(learner, x, N_DAYS - t_last, card)))
                break
            t_rev = t_last + gap
            correct = rng.random() < recall(learner, x, gap, card)
            total_reviews += 1
            nc, nw = nc + correct, nw + (not correct)
            last, lesson = int(correct), 0
            update(policy, state, correct)
            card = fsrs_review(card, t_rev, correct)
            t_last = t_rev
            x = features(nc, nw, last, lesson, row)
            gap = next_gap(policy, state, x, card)
    n = len(pick)
    return dict(reviews_per_item=total_reviews / n, mean_retention=ret_sum / ret_n,
                end_retention=float(np.mean(end_recall)))


policies = (["WaniKani", "SM-2"] + [f"Model r*={t:.2f}" for t in TARGETS]
            + [f"FSRS r*={t:.2f}" for t in TARGETS])
LEARNERS = ["LR", "HLR", "FSRS"]
rows = []
for learner in LEARNERS:
    for pol in policies:
        sims = pd.DataFrame([simulate(pol, learner, s) for s in range(SEEDS)])
        rows.append(dict(learner=learner, policy=pol, **sims.mean().to_dict(),
                         **{f"{c}_se": sims[c].std() / np.sqrt(SEEDS) for c in sims}))
res = pd.DataFrame(rows)
res.round(5).to_csv(HERE / "results" / "simulation.csv", index=False)
print(res[["learner", "policy", "reviews_per_item", "mean_retention", "end_retention"]].round(3).to_string(index=False))

# Matched-retention comparison: reviews the model-based scheduler needs to reach each fixed
# scheduler's mean retention (interpolating along the model-based curve).
print()
match = []
for learner in LEARNERS:
    for fam in ["Model", "FSRS"]:
        m = res[(res.learner == learner) & res.policy.str.startswith(fam)].sort_values("mean_retention")
        for pol in ["WaniKani", "SM-2"]:
            r = res[(res.learner == learner) & (res.policy == pol)].iloc[0]
            if m.mean_retention.min() <= r.mean_retention <= m.mean_retention.max():
                # interpolate log(reviews): costs grow geometrically near high targets
                need = float(np.exp(np.interp(r.mean_retention, m.mean_retention, np.log(m.reviews_per_item))))
                match.append(dict(learner=learner, scheduler=fam, vs=pol, retention=r.mean_retention,
                                  fixed_reviews=r.reviews_per_item, threshold_reviews=need,
                                  change=need / r.reviews_per_item - 1))
                print(f"{learner:4s} learner, {fam:5s} threshold vs {pol:8s}: same retention "
                      f"({r.mean_retention:.3f}) needs {need:.1f} vs {r.reviews_per_item:.1f} reviews/item "
                      f"({need / r.reviews_per_item - 1:+.0%})")
            else:
                print(f"{learner:4s} learner, {fam:5s} threshold: {pol}'s retention {r.mean_retention:.3f} out of range")
pd.DataFrame(match).round(4).to_csv(HERE / "results" / "simulation_matched.csv", index=False)

print("figure: run 06_report_figures.py")
