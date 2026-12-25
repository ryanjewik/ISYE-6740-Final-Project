"""Item clusters: BIC curve, cluster profiles and a PCA view (figures/clusters.png).

Uses only training-period reviews, the same split the models use.
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from clusters import fit_gmm, item_stats
from common import FIG, date_split
from features import vocab_frame, wk_frame

fig, axes = plt.subplots(2, 2, figsize=(10, 7.5))
for row, (name, kind, (df, _)) in enumerate([("WaniKani", "wk", wk_frame()),
                                              ("SM-2 vocab", "vocab", vocab_frame())]):
    train, _, cutoff = date_split(df)
    stats = item_stats(train, kind)
    labels, bic, X = fit_gmm(stats)
    k = labels.nunique()
    print(f"\n== {name}: {len(stats)} items with 2+ training reviews; BIC picks K = {k}")
    print("BIC by K:", bic.round(0).astype(int).to_dict())
    prof = stats.groupby(labels).mean().round(2)
    prof["items"] = labels.value_counts().sort_index()
    print(prof.to_string())

    ax = axes[row, 0]
    ax.plot(bic.index, bic.values, marker="o")
    ax.axvline(k, color="gray", ls="--", lw=1)
    ax.set_title(f"{name}: BIC by number of clusters")
    ax.set_xlabel("K")
    ax.set_ylabel("BIC (lower is better)")
    ax.grid(alpha=0.3)

    # PCA by SVD of the standardized item statistics
    Xc = X - X.mean(0)
    U, S, Vt = np.linalg.svd(Xc, full_matrices=False)
    pcs = Xc @ Vt[:2].T
    var = S ** 2 / np.sum(S ** 2)
    ax = axes[row, 1]
    sc = ax.scatter(pcs[:, 0], pcs[:, 1], c=labels.values, cmap="tab10", s=14, alpha=0.8)
    ax.set_title(f"{name}: items by first two PCs")
    ax.set_xlabel(f"PC1 ({var[0]:.0%} of variance)")
    ax.set_ylabel(f"PC2 ({var[1]:.0%})")
    ax.legend(*sc.legend_elements(), title="cluster", fontsize=7, title_fontsize=8)
    ax.grid(alpha=0.3)
    load = dict(zip(stats.columns, Vt[0].round(2)))
    print("PC1 loadings:", load)

fig.tight_layout()
fig.savefig(FIG / "clusters.png", dpi=160)
print("\nwrote", FIG / "clusters.png")
