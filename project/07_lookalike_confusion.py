"""Direct evidence for H3: when I miss a kanji, is my wrong answer the meaning or reading of
one of its look-alikes?

For each wrong answer to a kanji review (logged since Oct 13 with the text typed):
  M_i = 1 if the answer matches an accepted meaning (meaning questions) or reading (reading
        questions) of any look-alike kanji I had started before that answer.
Under the null, look-alikes are no more likely to match than any other studied kanji. With
N_i other studied kanji of which K_i match the answer, the chance that L_i of them picked at
random contain a match is the hypergeometric
        q_i = 1 - C(N_i - K_i, L_i) / C(N_i, L_i).
The test compares sum M_i with sum q_i; the p-value comes from simulating independent
Bernoulli(q_i) draws (a Poisson-binomial null).

Reads data/answer_events.json (export.sql); writes results/lookalike_confusion.csv.
"""
import json
from math import comb

import numpy as np
import pandas as pd

from common import DATA, HERE

payload = json.load(open(DATA / "answer_events.json", encoding="utf-8"))
ev = pd.DataFrame(payload["events"], columns=["id", "source", "subject_id", "subject_type", "kind",
                                              "srs_state_id", "ts", "correct", "response_ms",
                                              "think_ms", "answer", "expected", "vocab_item",
                                              "skill"])
started = dict(payload["started"])


def kana(s):
    """Lowercase, trim, and fold katakana to hiragana so readings compare cleanly."""
    s = (s or "").strip().lower()
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


kanji = {}
for sid, ch, meanings, readings, aux, similar, level in payload["kanji"]:
    m = {kana(x["meaning"]) for x in meanings or []}
    m |= {kana(x["meaning"]) for x in aux or [] if x.get("type") == "whitelist"}
    r = {kana(x["reading"]) for x in readings or []}
    kanji[sid] = dict(char=ch, meaning=m, reading=r, similar=set(similar or []))

wrong = ev[(ev.source == "wk_review") & (ev.subject_type == "kanji") & (ev.correct == 0)
           & ev.kind.isin(["meaning", "reading"]) & ev.subject_id.isin(list(kanji))].copy()

rows = []
for _, e in wrong.iterrows():
    ans = kana(e.answer)
    if not ans:
        continue
    known = [k for k in kanji if k != e.subject_id and started.get(k, 1e18) < e.ts]
    looks = [k for k in known if k in kanji[e.subject_id]["similar"]]
    others = [k for k in known if k not in kanji[e.subject_id]["similar"]]
    hit = lambda k: ans in kanji[k][e.kind]
    L, N, K = len(looks), len(others), sum(hit(k) for k in others)
    q = 1 - comb(N - K, L) / comb(N, L) if L and N >= L else np.nan
    rows.append(dict(event=e.id, kanji=kanji[e.subject_id]["char"], kind=e.kind, answer=e.answer,
                     n_lookalikes_known=L, lookalike_match=int(any(hit(k) for k in looks)) if L else np.nan,
                     matched=",".join(kanji[k]["char"] for k in looks if hit(k)),
                     other_kanji_known=N, other_matches=K, chance=q,
                     any_studied_match=int(any(hit(k) for k in known))))
d = pd.DataFrame(rows)
d.to_csv(HERE / "results" / "lookalike_confusion.csv", index=False)

print(f"Wrong kanji answers with text: {len(d)} "
      f"(meaning {int((d.kind == 'meaning').sum())}, reading {int((d.kind == 'reading').sum())})")
print(f"  ...that match some other studied kanji at all (intrusions): {d.any_studied_match.mean():.1%}")
t = d[d.n_lookalikes_known > 0]
print(f"Wrong answers on kanji with at least one known look-alike: {len(t)}")
rng = np.random.default_rng(0)
for kind, g in [("all", t), ("meaning", t[t.kind == "meaning"]), ("reading", t[t.kind == "reading"])]:
    if not len(g):
        continue
    obs, exp = g.lookalike_match.sum(), g.chance.sum()
    sims = (rng.random((100_000, len(g))) < g.chance.values).sum(1)
    p = (sims >= obs).mean()
    print(f"  {kind:8s} n={len(g):3d}  answer is a look-alike's {('meaning/reading' if kind == 'all' else kind)}: "
          f"{int(obs)} observed vs {exp:.2f} expected by chance (one-sided p = {p:.4f})")
print("\nMatches:")
print(t[t.lookalike_match == 1][["kanji", "kind", "answer", "matched"]].to_string(index=False))

# Robustness: repeated misses on the same kanji aren't independent (左 and 右 account for many),
# so collapse to one row per kanji: did ANY of its misses name a look-alike, versus the chance
# that at least one would by luck, 1 - prod(1 - q_i) over that kanji's misses.
per = t.groupby("kanji").agg(misses=("chance", "size"), hit=("lookalike_match", "max"),
                            chance=("chance", lambda q: 1 - np.prod(1 - q)))
sims = (rng.random((100_000, len(per))) < per.chance.values).sum(1)
p = (sims >= per.hit.sum()).mean()
print(f"\nPer kanji: {int(per.hit.sum())} of {len(per)} kanji with known look-alikes had at least one "
      f"miss naming a look-alike, vs {per.chance.sum():.2f} expected by chance (one-sided p = {p:.4f})")
pairs = t[t.lookalike_match == 1].apply(lambda r: "/".join(sorted([r.kanji, r.matched])), axis=1)
print("distinct confused pairs:", pairs.nunique(), dict(pairs.value_counts()))
per.to_csv(HERE / "results" / "lookalike_confusion_by_kanji.csv")
