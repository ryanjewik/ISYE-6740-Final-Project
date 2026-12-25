# TODO: putting the findings to work in wanikanianiki

Running list of follow-ups from this project, for the
[wanikanianiki](https://github.com/ryanjewik/wanikanianiki) app. File paths refer to that repo.

## The plan in one paragraph

Generated questions become the repetition practice for **my own vocab and grammar**. My systems and
WaniKani's stay separate: no WaniKani items in generated questions, and nothing from generated
practice in WaniKani sessions. A scheduled job builds a **daily set of about 10 questions** chosen
by need. Each answer choice is tagged with the misunderstanding it reveals, so every answer updates
the right item. **FSRS** decides which items are ready (live from the start); a **ranking model**
runs in the background until the new data shows it helps.

## Build order

Steps are in the order to build them; each depends on the ones above it. Each step says what it
improves and where it came from.

### 1. Fix: practice answers shouldn't advance SM-2 (bug)
**Improves:** History stays accurate: SM-2 waits stop inflating, and FSRS isn't trained on false events.  
**From:** app code (`answer_question`) and the project's data checks (584 of 1,646 SM-2 updates came on practice-only days).

- [ ] In `answer_question` (`backend/app/api/routes.py`), stop running `next_schedule` on every card
      linked to the question. Until step 2 lands, record practice answers without touching SM-2.
- Why: each practice answer recorded a review on every card of every word in the question, both
  directions, due or not. That inflated SM-2's waits (174 reviews with stored waits over 30 days,
  median real gap 3 days) and gave FSRS false right/wrong events to learn from.

### 2. Tagged answer choices: know *what* was missed
**Improves:** Each answer updates the item it actually tested, and a wrong answer says which part was missed.  
**From:** your idea (answers built to reveal what was missed); the project's look-alike result showed wrong answers carry that information.

- [ ] Each multiple-choice option carries a tag for the misunderstanding that would lead to it, e.g.
      `correct`, `grammar:<grammar_entry_id>`, `vocab:<vocab_item_id>`, `reading:<vocab_item_id>`.
- [ ] Generator prompt: distractors that each isolate one misunderstanding. Verifier: check each tag
      is true (wrong *because of* that misunderstanding, and only that one).
- [ ] On answer, look up the tag from the already-logged `picked_index` and update that item only.
- [ ] Record each question's intended target(s) and skill (meaning, reading, production, grammar
      choice), so a correct answer credits the right item.
- [ ] Consider an "I don't know" option, so guesses don't pollute the data.
- Why first: every model downstream learns from these right/wrong events, so they must land on the
  item that was actually tested.

### 3. FSRS for timing (live from the start)
**Improves:** Review timing accounts for how far an item has faded, including after breaks.  
**From:** project findings: the simulation (a good forecast isn't a scheduler; logistic regression and HLR have no spacing effect), the FSRS comparison, and pitfall 5.

- [ ] Replace SM-2 for my own vocab and grammar with per-item FSRS state (stability, difficulty),
      updated on each tagged answer.
- [ ] Start with FSRS's default parameters (it works without training). Refit them on my own history
      once a few hundred clean reviews have built up, and check the fit (log loss, calibration)
      before switching to the refit.
- [ ] Measure elapsed time in fractional days (py-fsrs counts whole days, so same-day reviews get
      recall 1.0; see the report's pitfall 5).
- [ ] Pick the target recall (start around 85–90%) with the 10-a-day budget in mind.
- Why FSRS over SM-2: it uses time elapsed, so it knows how far each item has faded after a break,
  rewards reviews made after forgetting set in (spacing effect), and can be fit to my history.

### 4. Daily plan on the schedule
**Improves:** No waiting on generation, a fixed daily load, and the most-needed items first.  
**From:** your ideas (cron instead of on open, about 10 a day); the project's data on sparse, irregular practice (19 days of generated practice).

- [ ] Turn the `lessons` cron (`infra/schedules.tf`, `cron(0 7,19 * * ? *)`, UTC by default) into a
      daily planning run at a fixed local time (set `schedule_timezone`): pick today's ~10 targets,
      generate questions for them, build the bundle. Opening the app never waits on generation.
- [ ] Selection:
  - candidates: items whose FSRS recall has dropped below the target;
  - ranking: by FSRS recall at first (lowest first), until step 8 shows a better ranker;
  - a small quota of new items;
  - a cap on leeches (items failed repeatedly): send them to a mnemonic or contrast question
    instead of daily drilling.
- [ ] If a day's bundle goes unused, the next run replaces it rather than stacking a backlog.
- [ ] Start at 10 a day; revisit as the vocab and grammar banks grow.

### 5. Scope: keep my systems and WaniKani's separate
**Improves:** WaniKani's own schedule stays untouched; generated practice covers what WaniKani doesn't.  
**From:** your decision.

- [ ] Generated questions draw only from imported vocab and grammar. No WaniKani words (they already
      get WaniKani's reviews) and no WaniKani kanji look-alike questions.
- [ ] Remove the current WaniKani look-alike questions from generated bundles
      (`build_lookalike_questions` adds 2 per bundle today).
- [ ] Optionally let one question cover a vocab item and a grammar point together, credited
      separately through step 2's tags.
- Decided against: mixing vocab, grammar or look-alike items into WaniKani sessions.

### 6. Grammar: give it a memory, and find confusable patterns
**Improves:** Grammar is reviewed when it's fading, and confusable patterns get practiced against each other.  
**From:** your question and idea (embeddings for similar grammar); the app code (newest 20, untracked); the look-alike test. Full design: [docs/grammar-memory.md](docs/grammar-memory.md).

- [ ] Add grammar state and review-log tables (like `srs_state` / `vocab_review_log`), using FSRS
      (step 3) and fed by step 2's tagged answers. Choose grammar by need instead of "newest 20".
- [ ] Have the generator *test* the chosen grammar point, not use one "where it fits".
- [ ] Log exposure without testing (a grammar point that appears in a question but isn't its target).
- [ ] Find confusable grammar pairs (e.g. ために / ように, てしまう / ておく, は / が): nearest neighbours
      of embeddings of each point (pattern + meaning + examples), or have Claude note "easily confused
      with" when a point is enriched. With about 30 points, pairs are more useful than clusters.
- [ ] Contrast question type ("which pattern fits this sentence?").
- [ ] Check which pairs are actually confused with the chance-corrected test from
      `07_lookalike_confusion.py`.

### 7. Smarter picking within my own material
**Improves:** Questions aim at your actual weak spots: the look-alike you confuse, the reading you miss.  
**From:** project findings (26 look-alike wrong answers vs 0.70 by chance; 17.5% reading misses vs 5.6% meaning misses).

- [ ] **Look-alike kanji inside my own vocab:** for kanji that appear in my imported words, use a
      similarity list as reference data only (WaniKani's `visually_similar_subject_ids`, no WaniKani
      items or schedules) and build contrast questions where I actually confuse them, found with the
      wrong-answer test from `07_lookalike_confusion.py`. In WaniKani the confusion was strong: 26
      wrong answers named the look-alike vs 0.70 expected by chance.
- [ ] **Mistake-type hints:** tell the generator each target's weak spot (meaning-miss vs reading-miss
      rate): "you miss the reading" → write a reading question. In WaniKani, 17.5% of kanji reviews
      had a wrong reading vs 5.6% a wrong meaning.
- [ ] Include confusable pairs (this step and step 6) in the daily plan when one of the pair is due.

### 8. Ranking model: run in the background, adopt when it wins
**Improves:** Better use of the 10 slots when more items are due than fit, but only if it proves better than FSRS.  
**From:** the project's forecasting model and the tree/SVM comparison; your point that it must be re-decided on the app's own data.

- [ ] Once clean data from steps 1–2 has built up, train candidate rankers on my own vocab and grammar:
      logistic regression, random forest, gradient-boosted trees (and FSRS's own recall as the
      baseline). Same setup as the project: date split, item-level bootstrap intervals.
- [ ] **Shadow mode:** each planning run logs every candidate model's predicted recall for the items
      it serves, without using them. After a few weeks, compare predictions with actual answers.
- [ ] Switch step 4's ranking to a model only if it beats FSRS's recall with an interval that excludes
      zero; retrain weekly after that.
- Project results, for reference only (WaniKani data, which the app's ranker won't use):
  logistic regression 0.336 test log loss; random forest 0.335 (tie: −0.001 [−0.012, +0.009]);
  gradient-boosted trees 0.355; SVM 0.414. On vocab, none differed from logistic regression. The
  rerun on new data decides; `10_more_models.py` is the comparison script.

### 9. Measure whether it helps
**Improves:** You find out whether the changes improve recall, not just predictions.  
**From:** a project limitation: the data is observational (you choose when to study), so it can't show cause and effect.

- [ ] Study-habits analysis on existing data (`answer_events` has session, position, local hour,
      weekday): does accuracy drop late in long sessions, at certain hours, or after breaks? Feeds the
      planning-run time and the daily cap.
- [ ] Randomized check: for high-risk items, randomly include half in practice and hold out half;
      compare later outcomes.
- [ ] Randomize a small share of practice timing to measure the spacing effect, which the report
      found the current data can't show.

## Reference: how question generation works today

- **Which words are eligible:** `get_generation_pools` (`backend/app/db/repository.py`) builds three
  pools: *review* (due now: imported words by SM-2 `srs_state.due_at`, WaniKani words by
  `study_progress.available_at`), *new* (learned in the last 14 days) and *continuing* (started, not
  mastered). Only vocabulary is in the pools; kanji and radicals are not.
- **Which of those get used:** `rotate_pools` (`backend/app/services/lessons.py`) keeps the 20 per
  pool asked about least in the last 14 days. The generator (Claude) then picks from the pools,
  told to use "mostly review, a few new, some continuing".
- **Grammar:** no schedule and no tracking. Every run passes the 20 newest confirmed grammar points
  (`list_confirmed_grammar`), and the generator uses one "where it fits naturally".
- **Look-alike kanji questions:** 2 per bundle, targets chosen at random from started WaniKani kanji
  that have look-alikes (`build_lookalike_questions`).
- **When:** the `lessons` schedule plus event-driven refills; 3 bundles of 8 questions per run. The
  app serves the oldest unused bundle.
- **Answers:** WaniKani words are practice only. Imported words run a full SM-2 step on both
  directions' cards, even when not due (`answer_question`).

## Reference: data (through Dec 25, 2026)

| | Answers | Days active | Per active day | Longest break |
|---|---|---|---|---|
| WaniKani reviews | 2,521 | 49 of 91 | ~51 | 15 days |
| WaniKani lesson quizzes | 466 | 27 | ~17 | |
| Vocab flashcards | 1,117 | 7 | ~160 | 25 days |
| Generated practice | 281 | 19 (Oct 13 to Nov 29) | ~15 | none since Nov 29 |

- Grammar: 30 points, 63 grammar questions generated, only 24 answers across 11 points.
- 584 of 1,646 SM-2 vocab updates since Oct 13 (35%) came on practice-only days (the bug in step 1).
