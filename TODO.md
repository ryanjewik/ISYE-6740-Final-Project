# TODO: putting the findings to work in wanikanianiki

Running list of follow-ups from this project, for the
[wanikanianiki](https://github.com/ryanjewik/wanikanianiki) app. File paths refer to that repo.

## The plan in one paragraph

Generated questions become the repetition practice for **my own vocab and grammar** (not WaniKani
items, and not mixed into WaniKani sessions). A scheduled job builds a **daily set of about 10
questions** chosen by need: items starting to slip, a few new ones, known confusions. Each wrong
answer choice is tagged with the misunderstanding it reveals, so every answer updates the right
item. Timing comes from **FSRS** (which items are ready for review), ranking from the **logistic
model** (which of those to do today).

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
- **When:** the `lessons` schedule in `infra/schedules.tf` (`cron(0 7,19 * * ? *)`, UTC by default)
  plus event-driven refills; 3 bundles of 8 questions per run. The app serves the oldest unused
  bundle.
- **Answers:** WaniKani words are practice only. Imported words run a full SM-2 step on both
  directions' cards, even when not due (`answer_question` in `backend/app/api/routes.py`).

## Data (through Dec 25, 2026)

| | Answers | Days active | Per active day | Longest break |
|---|---|---|---|---|
| WaniKani reviews | 2,521 | 49 of 91 | ~51 | 15 days |
| WaniKani lesson quizzes | 466 | 27 | ~17 | |
| Vocab flashcards | 1,117 | 7 | ~160 | 25 days |
| Generated practice | 281 | 19 (Oct 13 to Nov 29) | ~15 | none since Nov 29 |

- Grammar: 30 points, 63 grammar questions generated, only 24 answers across 11 points.
- 584 of 1,646 SM-2 vocab updates since Oct 13 (35%) came on practice-only days (the bug in item 1).

## The list

### 1. Fix: practice answers shouldn't advance SM-2 (bug)
- [ ] In `answer_question`, stop running `next_schedule` on every linked card. Once item 5 lands,
      update only the item and skill the chosen answer points to.
- Why: practice answers multiply each card's interval by its ease even when only days have passed
  (174 reviews with stored waits over 30 days, median real gap 3 days; SM-2's state had AUC 0.45).

### 2. Daily plan on the schedule, chosen by need
- [ ] Turn the `lessons` cron into a daily planning run at a fixed local time (set
      `schedule_timezone`): pick today's ~10 targets, generate questions for them, build the bundle.
      Opening the app then never waits on generation.
- [ ] Selection, in two steps:
  - **Timing (FSRS):** an item becomes a candidate when FSRS's predicted recall drops below a target
    (start around 85–90%). FSRS tracks each item's stability and difficulty, gives recall at any
    moment (so breaks are handled), rewards reviews made after forgetting set in (spacing effect),
    and is fit to my own history.
  - **Ranking (logistic model, item 3):** order today's candidates, then fill the ~10 slots:
  - mostly items in the "starting to slip" band (predicted recall around 70–85%), not simply the
    lowest, which keeps serving hopeless items;
  - a small quota of new items;
  - a cap on leeches (items failed repeatedly): send them to a mnemonic or contrast question instead
    of daily drilling;
  - include confusable pairs (item 4, item 7) when one of the pair is due for practice.
- [ ] If a day's bundle goes unused, the next run replaces it rather than stacking a backlog.
- [ ] Start at 10 a day; revisit once the vocab and grammar banks grow.

### 3. Forecast to rank items *(uses the logistic model)*
- [ ] Export the fitted logistic model's weights (about 15 numbers, plus feature means and SDs) to a
      JSON file in the backend; compute each candidate's predicted recall from data already in the
      DB (time since last review, prior right/wrong, last answer, type, length, kanji rarity,
      look-alikes).
- [ ] Retrain weekly (a scheduled job running the analysis code).
- Note: the model has no spacing effect, so it ranks *what* to practice; FSRS sets the timing.

### 3b. FSRS for timing
- [ ] Replace SM-2 for my own vocab and grammar with per-item FSRS state (stability, difficulty),
      updated on each answer via item 5's tags.
- [ ] Measure elapsed time in fractional days (py-fsrs counts whole days; same-day reviews otherwise
      get recall 1.0, see the report's pitfall 5).
- [ ] Wait for clean data after item 1, refit FSRS's parameters on my history, and check its
      predictions (log loss, calibration) before trusting its timing. In the project it predicted
      poorly, mostly because of the bug-distorted vocab data and missing early history.
- [ ] Pick the target recall with the 10-a-day budget in mind; revisit as the banks grow.

### 4. Look-alikes: pick targets from real confusions *(uses the typed-answer data)*
- [ ] Replace the random choice in `build_lookalike_questions` with a weighted one: past confusions
      (a wrong answer that matched a look-alike's meaning or reading) plus predicted risk, paired
      with the specific look-alike it was confused with.
- Current pairs: 左/右 (11), 午/牛 (5), 万/方 (3), 去/先 (3), 止/正 (2), 水/氷 (1), 先/生 (1).

### 5. Diagnostic answer choices: know *what* was missed
- [ ] Each multiple-choice option carries a tag for the misunderstanding that would lead to it, e.g.
      `correct`, `grammar:<grammar_entry_id>`, `vocab:<vocab_item_id>`, `reading:<vocab_item_id>`.
      Picking a tagged distractor is evidence against that item.
- [ ] Generator prompt: write distractors that each isolate one misunderstanding. Verifier: check each
      tag is true (that option is wrong *because of* that misunderstanding, and only that one).
- [ ] On answer, use the already-logged `picked_index` to look up the tag and update that item only.
- [ ] Record each question's intended target(s) and skill (meaning, reading, production, grammar
      choice), so a correct answer credits the right item.
- [ ] Consider an "I don't know" option: a guess that happens to be right is weak evidence, and an
      honest "don't know" is cleaner than a random pick.
- Build distractors from known confusions (item 4, item 7) where possible: one question then both
  drills and measures the confusion.

### 6. Hints: tell the generator what kind of mistake to target *(uses the item clusters)*
- [ ] Pass each target's weak spot (meaning-miss vs reading-miss rate, or its H4 cluster) to the
      generator: "you miss the reading" → write a reading question.
- Why: 17.5% of kanji reviews had a wrong reading vs 5.6% a wrong meaning.

### 7. Grammar: give it a memory, and find confusable patterns
- [ ] Add grammar state and review-log tables (like `srs_state` / `vocab_review_log`), fed by item 5's
      diagnostic answers. Choose grammar by need (item 2) instead of "newest 20".
- [ ] Have the generator *test* the chosen grammar point, not use one "where it fits".
- [ ] Log exposure without testing (a grammar point that appears in a question but isn't its target).
- [ ] Find confusable grammar pairs (e.g. ために / ように, てしまう / ておく, は / が): nearest neighbours
      of embeddings of each point (pattern + meaning + examples), or have Claude note "easily confused
      with" when a point is enriched. With about 30 points, pairs are more useful than clusters.
- [ ] Contrast question type ("which pattern fits this sentence?"), like the kanji look-alike ones.
- [ ] Check which pairs are actually confused with the chance-corrected test from
      `07_lookalike_confusion.py`.

### 8. Scope the generated questions to my own material
- [ ] Draw targets from imported vocab and grammar only. WaniKani words already get WaniKani's
      reviews, so including them spends the daily budget twice.
- [ ] Optionally let one question cover a vocab item and a grammar point together, credited
      separately through item 5's tags.

### 9. Measure whether it helps
- [ ] Study-habits analysis on existing data (`answer_events` has session, position, local hour,
      weekday): does accuracy drop late in long sessions, at certain hours, or after breaks? Feeds the
      forecast and the planning-run time.
- [ ] Randomized check: for high-risk items, randomly include half in practice and hold out half;
      compare later outcomes.
- [ ] Randomize a small share of practice timing to measure the spacing effect, which the report
      found the current data can't show.

## Decided against (for now)
- Mixing vocab, grammar or look-alike items into WaniKani sessions: generated questions stay a
  separate practice.
