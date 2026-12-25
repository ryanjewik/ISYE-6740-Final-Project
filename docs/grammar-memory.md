# Grammar memory and confusable pairs

Design notes for step 6 of [TODO.md](../TODO.md). These notes are for the
[wanikanianiki](https://github.com/ryanjewik/wanikanianiki) app, and file paths refer to that repo.

Every part below has two labels:
- **Improves:** what changes for you as a learner.
- **From:** where the idea came from. That is one of these four: a project finding, the app's
  current code, your own idea, or a design choice. A design choice is a reasonable guess that nobody
  has tested yet. Those are worth checking in step 9.

## What happens today

- **Stored:** each grammar point is a row in `grammar_entries`, with a pattern, sense label,
  meaning, formation, style, JLPT level and a note. Example sentences live in `grammar_examples`.
  Each generated question can point to one grammar point (`questions.grammar_entry_id`).
- **Picked:** every generation run passes the 20 newest confirmed points (`list_confirmed_grammar`).
  The generator then uses one "where it fits naturally". Nothing records which points are fading,
  so a point you learned in October drops out of the 20 once you add newer ones. After that it
  never comes back.
- **Learned from answers:** nothing. No grammar state is updated when you answer.
- **Data so far:** 30 points and 63 grammar questions, but only 24 answers, spread across 11
  points. That is enough to build the system. It isn't enough yet to tune it or to say which pairs
  you confuse.

## The parts

### A. A memory for each grammar point

Each grammar point gets FSRS state (stability, difficulty, last review). The state is updated
whenever a question actually tests that point. The daily plan (TODO step 4) can then pick grammar
whose predicted recall has dropped below the target, the same way it picks vocab.

- New tables, mirroring vocab:
  - `grammar_srs_state`: one row per point, holding stability, difficulty, due date and lapses.
  - `grammar_review_log`: one row per graded answer.
- Use FSRS's default parameters at first. Grammar and vocab may forget at different rates, so once
  there are a few hundred grammar reviews, fit grammar's own parameters instead of sharing vocab's.

**Improves:** an old point comes back when it's fading, not only while it's among the newest 20.
Grammar is reviewed on the same budget as vocab.
**From:**
- The current code: `list_confirmed_grammar` is "newest 20" with no tracking.
- A project finding: FSRS uses elapsed time, so it handles breaks. The forecasting models
  don't decide timing (the report's simulation).
- A design choice: FSRS was built for flashcard items. It is an assumption that a grammar point
  behaves like one, and the refit is where that gets checked.

### B. Tested vs. merely seen

A grammar point can be in a question in two ways:
- **Target:** the question is built so that answering correctly needs that point. A graded review
  is recorded.
- **Exposure:** the point appears in the sentence but isn't what's being tested. This is logged and
  doesn't change FSRS state.

Each question stores its target(s) and role (TODO step 2), and only targets get graded.

**Improves:** a correct answer can't credit a grammar point you didn't need to understand. The FSRS
history stays honest.
**From:**
- The current code: the practice-answer bug (TODO step 1) is this same mistake for vocab. Every
  word linked to a question got credited, whether it was tested or not.
- A project finding: FSRS learned from those false events.

### C. Generator tests the point instead of decorating with it

- The planning run tells the generator which grammar point is the target.
- Each wrong option must be wrong because of one specific misunderstanding of that point (TODO
  step 2 tags, such as `grammar:<id>`).
- The verifier rejects questions that could be answered without the point.

**Improves:** grammar questions become real tests, so the answers are worth learning from.
**From:**
- The current code: the prompt says to use grammar "where it fits naturally".
- Your idea: wrong answers designed to show what was missed.

### D. Finding confusable pairs

This happens in two steps: suggest candidate pairs cheaply, then confirm them from your answers.

**1. Candidates.** Either of these sources works, and they can be combined:
- **Embeddings:** build a short text for each point (pattern + meaning + formation + a couple of
  examples) and embed it. Store the vector next to the point (pgvector in Supabase). Each point's
  top 3 nearest neighbours by cosine similarity become its candidates. Recompute when a point is
  added or enriched.
- **Claude at enrichment time:** when a point is confirmed and enriched, also ask for "easily
  confused with" patterns, such as ために ↔ ように, てしまう ↔ ておく, or は ↔ が. Save them as
  candidate pairs if both points are in your bank.

With about 30 points, a list of neighbours per point is more useful than clusters. Clustering
needs many more items to find stable groups, and what a question needs is "the one pattern this
gets mixed up with", not a group.

**2. Confirmation.** A candidate becomes a confirmed pair only when your answers show the
confusion. The check is the same chance-corrected test the project used for look-alike kanji:
- On questions testing A, count how often you picked the option tagged with B.
- Compare that with what random guessing among the wrong options would give. With 3 wrong
  options, each would be picked 1/3 of the time you're wrong.
- Many more B picks than chance means a real confusion.

Until there's enough data, candidates can still be used, just at lower priority.

**Improves:** practice goes to the distinctions you actually blur, not ones that only look similar
on paper.
**From:**
- Your idea: embeddings or clustering to find similar grammar.
- A project finding: in WaniKani, 26 wrong answers named the look-alike kanji, against 0.70
  expected by chance (`07_lookalike_confusion.py`). Look-alike confusion is real and measurable,
  and the same test carries over.
- The project's clustering work, and the small size of your bank: pairs rather than clusters.

### E. Contrast questions

Contrast questions are a new question type: a sentence with a blank where only one of a confirmed
pair fits, and both patterns among the options. For example: 「日本語が話せる___、毎日練習している。」
(ように fits; ために is the trap).

Grading:
- **Correct:** a pass for the target.
- **Picked the partner:** a fail for the target, plus one confusion count for the pair.
- **The partner's own FSRS state:** not changed. It's in the question, but not as the target.

**Improves:** you practice telling the two apart, which a question about one pattern on its own
never asks.
**From:**
- Your idea: questions that test the differentiation.
- A design choice: grading rules that keep each FSRS update about a single point.

### F. Pairs in the daily plan

When one point of a confirmed pair is due, the planning run can make its question a contrast
question with the partner, instead of a plain one. A cap (for example, at most 3 of the 10 daily
questions) keeps contrasts from crowding out everything else.

**Improves:** confusable points get practiced together at the moment one of them needs review, with
no extra daily load.
**From:** a design choice, built on parts A, D and E. Whether it reduces confusion is measured in
the next part.

### G. Checking that it works

Once contrast questions have run for a while, the confirmation test from part D can be rerun on
each pair: is the confused-pick rate falling? For a cleaner answer, randomly give contrast
questions to half the confirmed pairs and plain questions to the other half, then compare (TODO
step 9).

**Improves:** you find out whether contrast practice helps, instead of assuming it.
**From:** a project finding. The study data couldn't show cause and effect, because you choose
when to study. Randomizing is how to get that answer.

## Rough build order

1. Part B (target vs. exposure) and C (tests, tagged options): these need TODO step 2.
2. Part A (FSRS state): needs TODO step 3.
3. Part D, step 1 (candidates): can start any time, since it only needs the grammar text.
4. Part E (contrast questions), using candidate pairs.
5. Part D, step 2 (confirmation), once roughly 20 or more answers per pair exist.
6. Parts F and G.

## Open questions

- Should a point with several senses (one `sense_label` per row) be tracked per sense? Yes if the
  rows are already split by sense, which they appear to be.
- One grammar target per question (`questions.grammar_entry_id` holds one id), or allow two? Contrast
  questions fit one target plus one partner tag. Combined vocab + grammar questions need a separate
  target list (TODO step 2).
- How many answers count as "enough" to confirm a pair? 20 is a guess. With fewer, the test can
  only catch strong confusions.
