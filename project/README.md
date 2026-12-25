# Evaluating Memory Models for Personalized Spaced Repetition Scheduling

Final project for ISYE 6740 (Computational Data Analysis), Georgia Tech, Fall 2026.

Can a model trained on one learner's own flashcard history predict what they will forget better
than the scheduler already in the app? This folder holds the analysis code, results and report,
using ten weeks of my own Japanese reviews (1,946 WaniKani and 1,790 vocabulary reviews).

The data comes from **[wanikanianiki](https://github.com/ryanjewik/wanikanianiki)**, a study app
I built that mirrors my WaniKani reviews, runs its own SM-2 vocabulary deck, and logs every
answer to a Postgres (Supabase) database. The analysis only reads that data; it has no code
dependency on the app.

This folder is the project as submitted. Follow-up work for the app lives in
[`../improvements/`](../improvements/).

**The report is `report/report.pdf`** (source `report/report.tex`; compile with XeLaTeX for the
kanji). Every number in it comes from the scripts below and the CSVs in `results/`.

## Run

From this folder:

```
pip install pandas numpy scipy scikit-learn matplotlib
pip install "fsrs[optimizer]"   # FSRS baseline and simulation; pulls in PyTorch (optional for 02/08)

python 01_explore.py             # dataset numbers, forgetting curves, cleaning checks
python 03_clusters.py            # item clusters: BIC curve, profiles, PCA view
python 02_models.py              # model comparison on the Nov 23 split, incl. FSRS and response time
python 04_hypotheses.py          # H2, H3 coefficient tests and feature ablation
python 05_population.py          # Duolingo population prior (needs the Duolingo file, below)
python 07_lookalike_confusion.py # H3: do wrong answers name the look-alike? vs. chance
python 08_rolling.py             # weekly rolling-origin evaluation
python 09_simulation.py          # scheduler simulation (about 6 minutes; needs fsrs)
python 06_report_figures.py      # forest plot and simulation figure from saved results
```

| File | What it holds |
| --- | --- |
| `common.py` | loading, WaniKani stage waits, lesson-based first reviews, date split, shrunk scheduler baseline |
| `features.py` | model-ready rows (spaced reviews only), feature groups, lagged response time |
| `models.py` | our logistic regression (gradient ascent, or Newton), half-life regression (MLE), prior-centered logistic regression, metrics, item-level bootstrap |
| `clusters.py` | per-item statistics, GMM by EM, K by BIC, leak-free cluster features |
| `fsrs_model.py` | FSRS fit and replay, evaluated at fractional elapsed time |

scikit-learn supplies the comparison classifiers (naive Bayes, LDA, QDA, kNN), the GMM, and a
check that our logistic regression reaches the same optimum (within 5e-3; Newton within 1e-7).

## Data

`data/` is not included: it is my personal review history, including the text of every answer
I typed. To run the scripts on your own data, set up the
[wanikanianiki](https://github.com/ryanjewik/wanikanianiki) app, study for a while, then run the
queries in `export.sql` in the Supabase SQL editor and save each result in `data/` under the file
name shown above it. `results/` holds the outputs from my data, so every number in the report can
be checked without rerunning anything.

`05_population.py` also needs Duolingo's `learning_traces.13m.csv.gz` (361 MB, Settles & Meeder
2016) from https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/N8XJME in
`data/`, under that name or `settles_acl16_learning_traces_13m_csv.gz`.

## Findings (data through Dec 7, 2026)

1,946 WaniKani and 1,790 vocabulary reviews; 1,752 and 886 spaced reviews modeled. Details,
tables and figures are in the report; the short version:

- **H1, a fitted model beats the scheduler:** yes on WaniKani. Logistic regression 0.336 vs.
  0.360 test log loss, 95% item-bootstrap CI [−0.045, −0.002], AUC 0.84 vs. 0.77; better in 5 of
  6 rolling weeks, pooled −0.016 [−0.030, −0.001]. No on vocabulary (nothing beats a constant).
- **FSRS-6** is worse than the scheduler baseline here (WaniKani 0.443): no item features, no
  pre-logging history, and it was built for day-level reviews.
- **Response time** at the previous review adds a little on WaniKani (−0.005 [−0.010, +0.000]).
- **H2, production decays faster:** no; the interaction points the other way (+0.139
  [+0.047, +0.268]).
- **H3, look-alike kanji:** weak in recall (−0.358 [−0.876, +0.079]), but 26 of 53 wrong answers
  on kanji with a studied look-alike were the look-alike's meaning or reading, vs. 0.70 expected
  by chance; 10 of 16 such kanji vs. 0.69 when each kanji counts once.
- **H4, clusters:** BIC picks 8 WaniKani and 3 vocabulary clusters; they help slightly on
  WaniKani (−0.006 [−0.009, −0.002]) and not on vocabulary.
- **Population prior:** Duolingo's model is worse than mine and never helps as a prior; its
  recall barely depends on the gap (−0.045 vs. −0.202 for my WaniKani reviews).
- **Simulation:** a threshold scheduler built on the best-predicting model needs 58% more
  reviews than WaniKani's ladder for the same retention, because the model has no spacing
  effect; only FSRS scheduling an FSRS learner ties the ladder.

## Design decisions and pitfalls

These are written up in the report's sections 3, 4 and 6: timestamps instead of SM-2's stored
interval, spaced reviews only, lesson time as the first gap, item-level bootstrap, clusters from
the first half of training only (the first version leaked), shrinkage of cluster rates and
scheduler-stage rates, Newton refits for bootstrap tests, damped Newton for the prior, and
FSRS's whole-day clock.

## Next steps

Follow-ups for the app are tracked in [`../improvements/TODO.md`](../improvements/TODO.md).
