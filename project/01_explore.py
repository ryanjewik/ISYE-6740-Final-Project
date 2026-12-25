"""Exploration: dataset counts, empirical forgetting curves and data-quality checks.

Run from the analysis folder:  python 01_explore.py
Prints the numbers for the report and writes figures/forgetting_curves.png.
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import FIG, load_vocab, load_wk

FIG.mkdir(exist_ok=True)
v, w = load_vocab(), load_wk()


def section(title):
    print(f"\n== {title} ==")


section("Dataset")
for name, df, key in [("SM-2 vocab", v, "item"), ("WaniKani", w, "subject_id")]:
    print(f"{name:11s} reviews={len(df):5d} items={df[key].nunique():4d} "
          f"days={df['date'].nunique():3d} ({df['date'].min()} to {df['date'].max()}) "
          f"recall={df['y'].mean():.3f}")
print("vocab cards (item x skill) reviewed 3+ times:",
      (v.groupby(['item', 'skill']).size() >= 3).sum())
print("WaniKani items reviewed 3+ times:", (w.groupby('subject_id').size() >= 3).sum())

section("Usable for forgetting models (has a previous review)")
for name, df in [("SM-2 vocab", v), ("WaniKani", w)]:
    has = df[~df["first_review"]]
    print(f"{name:11s} with dt={len(has)}  same-session repeats={has['same_session'].sum()}  "
          f"spaced (dt >= 1h)={(~has['same_session']).sum()}")

section("Recall by skill (vocab) -- hypothesis 2 preview")
print(v.groupby("skill")["y"].agg(["mean", "size"]).round(3))
sp = v[~v["first_review"] & ~v["same_session"]]
print("spaced reviews only:")
print(sp.groupby("skill")["y"].agg(["mean", "size"]).round(3))

section("Recall by WaniKani subject type and stage")
print(w.groupby("type")["y"].agg(["mean", "size"]).round(3))
print(w.groupby("stage_before")["y"].agg(["mean", "size"]).round(3).T)

section("Cleaning check 1: SM-2 stored interval vs real elapsed time")
has = v[~v["first_review"]].copy()
print("reviews with stored interval > 30 days:", (v["ib"] > 30).sum(),
      "across", v.loc[v["ib"] > 30, "item"].nunique(), "items; > 180 days:", (v["ib"] > 180).sum())
has["early"] = has["dt"] < has["ib"] - 0.5
print("share of reviews done more than half a day before the stored interval:",
      round(has["early"].mean(), 3))
big = has[has["ib"] > 30]
if len(big):
    print("for stored interval > 30d: median real elapsed days =", round(big["dt"].median(), 2),
          " max real elapsed =", round(big["dt"].max(), 1))

section("Cleaning check 2: WaniKani reviews missing from the app log")
nf = w[~w["first_review"]]
print("reviews whose starting stage doesn't follow the previous logged review:",
      int(nf["chain_break"].sum()), "of", len(nf), f"({nf['chain_break'].mean():.1%})")
ratio = (nf["dt"] / nf["scheduled_wait"]).replace([np.inf, -np.inf], np.nan)
print("elapsed / scheduled wait, median:", round(ratio.median(), 2),
      " share elapsed > 3x scheduled:", round((ratio > 3).mean(), 3))

section("Similar kanji -- hypothesis 3 preview (kanji only)")
k = w[w["type"] == "kanji"].copy()
k["has_studied_lookalike"] = k["n_similar_studied"] > 0
print(k.groupby("has_studied_lookalike")["y"].agg(["mean", "size"]).round(3))
print("inc_reading vs inc_meaning share of misses (kanji):",
      round((k["inc_reading"] > 0).mean(), 3), round((k["inc_meaning"] > 0).mean(), 3))

# --- Figure: empirical forgetting curves -------------------------------------------
bins = [1 / 24, 0.5, 1, 2, 4, 8, 16, 45, 200]
labels = ["1–12h", "12h–1d", "1–2d", "2–4d", "4–8d", "8–16d", "16–45d", "45d+"]


def curve(df):
    d = df[~df["first_review"] & ~df["same_session"]].copy()
    d["bin"] = pd.cut(d["dt"], bins, labels=labels, right=False)
    g = d.groupby("bin", observed=False)["y"].agg(["mean", "size"])
    se = np.sqrt(g["mean"] * (1 - g["mean"]) / g["size"].clip(lower=1))
    return g.assign(lo=g["mean"] - 1.96 * se, hi=g["mean"] + 1.96 * se)


fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
series = [
    (axes[0], "SM-2 vocab", [("recognition", v[v.skill == "recognition"]),
                             ("production", v[v.skill == "production"])]),
    (axes[1], "WaniKani", [("radical", w[w.type == "radical"]), ("kanji", w[w.type == "kanji"]),
                           ("vocabulary", w[w.type == "vocabulary"])]),
]
section("Binned recall vs. days since last review (spaced reviews)")
for ax, title, groups in series:
    for lab, df in groups:
        g = curve(df)
        keep = g["size"] >= 10
        x = np.arange(len(labels))[keep.values]
        ax.errorbar(x, g["mean"][keep], yerr=[g["mean"][keep] - g["lo"][keep], g["hi"][keep] - g["mean"][keep]],
                    marker="o", capsize=3, label=lab)
        print(title, lab, dict(zip(g.index.astype(str), zip(g["mean"].round(2), g["size"]))))
    ax.set_xticks(range(len(labels)), labels, rotation=35, fontsize=8)
    ax.set_title(title)
    ax.set_xlabel("time since last review")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
axes[0].set_ylabel("observed recall rate (95% CI)")
fig.tight_layout()
fig.savefig(FIG / "forgetting_curves.png", dpi=160)
print("\nwrote", FIG / "forgetting_curves.png")
