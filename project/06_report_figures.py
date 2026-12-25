"""Report figures from saved results.

figures/model_forest.png  change in test log loss vs. the scheduler baseline (02_models.py)
figures/simulation.png    reviews vs. retention for each scheduler and learner (09_simulation.py)
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from common import FIG, HERE

res = pd.read_csv(HERE / "results" / "model_comparison.csv")
res = res[res["model"] != "Scheduler state"]
order = ["Constant (training recall)", "Logistic regression (ours)", "Half-life regression (ours)",
         "Logistic regression, 2nd half of training", "  + item clusters", "LDA", "QDA (reg 0.5)",
         "Gaussian naive Bayes"]
label = {"  + item clusters": "LR 2nd half + item clusters",
         "Logistic regression, 2nd half of training": "LR, 2nd half of training only"}

fig, axes = plt.subplots(1, 2, figsize=(10, 3.9), sharey=True)
for ax, log in zip(axes, ["WaniKani", "SM-2 vocab"]):
    d = res[res["log"] == log].copy()
    knn = d[d["model"].str.startswith("kNN")]["model"].iloc[0]
    rows = order + [knn]
    d = d.set_index("model").loc[rows]
    y = range(len(rows))[::-1]
    CAP = 0.16  # naive Bayes and some others sit far right; show them as arrows at the edge
    for yi, m in zip(y, rows):
        r = d.loc[m]
        mine = "ours" in m or "clusters" in m or m.startswith("Logistic")
        color = "C0" if mine else "C7"
        if r["diff_vs_scheduler"] >= CAP:
            ax.plot(CAP, yi, marker=">", color=color)
            continue
        ax.errorbar(r["diff_vs_scheduler"], yi, color=color, capsize=3, fmt="o" if mine else "s",
                    xerr=[[r["diff_vs_scheduler"] - r["ci_low"]],
                          [min(r["ci_high"], CAP) - r["diff_vs_scheduler"]]])
    ax.axvline(0, color="k", lw=1)
    ax.set_yticks(list(y), [label.get(m, "kNN (k chosen on validation)" if m.startswith("kNN") else m) for m in rows], fontsize=8)
    ax.set_xlim(-0.08, CAP + 0.01)
    ax.set_title(f"{log} (test period)")
    ax.set_xlabel("test log loss minus scheduler baseline\n(left of 0 = better; ▶ = off scale)")
    ax.grid(axis="x", alpha=0.3)
fig.tight_layout()
fig.savefig(FIG / "model_forest.png", dpi=170)
print("wrote", FIG / "model_forest.png")

# --- scheduler simulation -------------------------------------------------------------------
sim = pd.read_csv(HERE / "results" / "simulation.csv")
plt.rcParams.update({"font.size": 11})
fig, axes = plt.subplots(1, 3, figsize=(12, 4.6), sharey=True)
titles = {"LR": "Learner: logistic model\n(no spacing effect; = the LR scheduler's model)",
          "HLR": "Learner: half-life regression\n(no spacing effect; a different form)",
          "FSRS": "Learner: FSRS fitted to my reviews\n(spacing effect; = the FSRS scheduler's model)"}
for ax, learner in zip(axes, ["LR", "HLR", "FSRS"]):
    d = sim[sim.learner == learner]
    for fam, mk, lab, off in [("Model", "o-", "threshold on logistic model", (4, -10)),
                              ("FSRS", "d--", "threshold on FSRS", (-14, 5))]:
        m = d[d.policy.str.startswith(fam)]
        ax.plot(m.reviews_per_item, m.mean_retention, mk, ms=4, label=lab)
        for _, r in m.iterrows():
            if r.policy.split("=")[1] in ("0.70", "0.90"):
                ax.annotate("r*=" + r.policy.split("=")[1], (r.reviews_per_item, r.mean_retention),
                            textcoords="offset points", xytext=off, fontsize=8.5, color="C0" if fam == "Model" else "C1")
    for pol, mk, c in [("WaniKani", "s", "C2"), ("SM-2", "^", "C3")]:
        r = d[d.policy == pol].iloc[0]
        ax.errorbar(r.reviews_per_item, r.mean_retention, xerr=1.96 * r.reviews_per_item_se,
                    yerr=1.96 * r.mean_retention_se, fmt=mk, ms=8, color=c, label=pol)
    ax.set_xscale("log")
    ax.set_title(titles[learner], fontsize=10.5)
    ax.set_xlabel("reviews per item, 90 days (log)")
    ax.grid(alpha=0.3, which="both")
axes[0].set_ylabel("mean recall probability")
axes[0].legend(fontsize=9, loc="lower right")
fig.tight_layout()
fig.savefig(FIG / "simulation.png", dpi=170)
print("wrote", FIG / "simulation.png")
