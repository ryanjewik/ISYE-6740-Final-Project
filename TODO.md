# TODO: putting the findings to work in wanikanianiki

Running list of follow-ups from this project, for the
[wanikanianiki](https://github.com/ryanjewik/wanikanianiki) app. File paths refer to that repo.

## How question generation works today (for reference)

- **Which words are eligible:** `get_generation_pools` (`backend/app/db/repository.py`) builds three
  pools: *review* (due now: imported words by SM-2 `srs_state.due_at`, WaniKani words by
  `study_progress.available_at`), *new* (learned in the last 14 days) and *continuing* (started, not
  mastered). Only vocabulary is in the pools; kanji and radicals are not.
- **Which of those get used:** `rotate_pools` (`backend/app/services/lessons.py`) keeps the 20 per
  pool asked about least in the last 14 days. The generator (Claude) then picks from the pools,
  told to use "mostly review, a few new, some continuing".
- **Grammar:** no schedule and no tracking. Every run passes the 20 newest confirmed grammar points
  (`list_confirmed_grammar`), and the generator uses one "where it fits naturally".
- **Look-alike kanji questions:** 2 per bundle, targets chosen at random from started kanji that have
  WaniKani look-alikes (`build_lookalike_questions`).
- **Answers:** WaniKani words are practice only. Imported words run a full SM-2 step on both
  directions' cards, even when not due (`answer_question` in `backend/app/api/routes.py`).

## The list

### 1. Fix: practice answers shouldn't advance SM-2 (bug)
- [ ] In `answer_question`, stop running `next_schedule` on cards that aren't due, and only update
      the direction that was actually practiced (recognition vs production), or don't touch SM-2
      from practice at all.
- Why: practice answers multiply each card's interval by its ease even when only days have passed.
  This is why 174 reviews show stored waits over 30 days with a median real gap of 3 days, and why
  SM-2's own state predicted worse than a coin flip (AUC 0.45).
- Do this first: the vocab forecasts mean nothing until it's fixed.

### 2. Forecast: rank pools by risk *(uses the logistic model)*
- [ ] Export the fitted logistic model's weights (about 15 numbers, plus feature means and SDs) to a
      JSON file in the backend.
- [ ] Compute each candidate word's predicted recall from data already in the DB (time since last
      review, prior right/wrong, last answer, after-lesson flag, type, level, strokes, look-alikes).
- [ ] In `rotate_pools`, sort by predicted risk of a miss, with recent times-asked as a penalty so the
      same weak words don't take over every bundle.
- [ ] Optionally: order due reviews riskiest-first (helps on backlog days and short sessions).
- [ ] Retrain weekly (a scheduled job running the analysis code).

### 3. Look-alikes: pick targets from real confusions *(uses the typed-answer data)*
- [ ] Replace the random choice in `build_lookalike_questions` with a weighted one: past confusions
      (a wrong answer that matched a look-alike's meaning or reading) plus predicted risk.
- [ ] Pair each target with the specific look-alike it was confused with.
- Current pairs to start from: 左/右 (11), 午/牛 (5), 万/方 (3), 去/先 (3), 止/正 (2), 水/氷 (1),
  先/生 (1).

### 4. Hints: tell the generator what kind of mistake to target *(uses the item clusters)*
- [ ] Pass each word's weak spot to the generator, from its meaning-miss and reading-miss rates or
      its H4 cluster: "this kanji: you miss the reading" → write a reading question.
- Why: 17.5% of kanji reviews had a wrong reading vs 5.6% a wrong meaning.

### 5. Grammar: give it a memory
- [ ] Track performance per grammar point: answers already link to `questions.grammar_entry_id`, so
      accuracy per point can be computed from `answer_events`.
- [ ] Give grammar a schedule (SM-2 or an FSRS-style model) and choose grammar by due/weak instead of
      "newest 20".
- [ ] Teach the generator to *use* the chosen grammar point, not just "where it fits".

### 6. Grammar: find similar patterns and test the difference
- [ ] Find confusable grammar pairs (e.g. ために / ように, てしまう / ておく, は / が). Options:
  - embed each point (pattern + meaning + examples) with a multilingual embedding model and take
    nearest neighbours, or cluster;
  - or have Claude label "easily confused with" when a grammar point is enriched (simpler, no new
    dependency; currently only about 30 grammar points, so nearest-neighbour pairs are more useful
    than clusters).
- [ ] New question type: a contrast question ("which pattern fits this sentence?") built from a pair,
      like the kanji look-alike questions.
- [ ] Check which pairs are *actually* confused using wrong answers, with the same chance-corrected
      test as the kanji look-alike analysis (`07_lookalike_confusion.py`).

### 7. One selection score for kanji, vocab and grammar
- [ ] Score every candidate (vocab, kanji, grammar point) on: predicted risk, confusability, and
      coverage (not asked recently). Give the generator a ranked list with required items instead of
      letting it choose freely from the pools.
- [ ] Bring kanji into the pools (today they only appear in look-alike questions).

### 8. Measure whether it helps
- [ ] Randomized check: for high-risk items, randomly include half in practice and hold out half;
      compare their next WaniKani review outcomes. This tells whether targeted practice helps.
- [ ] Randomize a small share of review timing to measure the spacing effect, which the report found
      the current data can't show; needed before letting any model set review times.
- [ ] Later: try FSRS for the vocab deck once item 1 has produced clean data.
