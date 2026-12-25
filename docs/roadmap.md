# Roadmap: what each update builds toward, and where it came from

The companion to [TODO.md](../TODO.md), which holds the checklist. This file explains each step:
what it builds toward, and which project analysis it came from. Section names refer to the report
and script names to this repo.

**End goal:** a daily set of about 10 questions on my own vocab and grammar. FSRS times them, the
most-needed come first, each answer updates exactly what it tested, and there's evidence that it
helps.

```
1 clean answers ─► 2 tagged answers ─► 3 FSRS timing ─► 4 daily plan ─┬─► 6 grammar
                                                    5 scope rules ───┤   7 smarter picking
                                                                     └─► 8 ranking model ─► 9 measure
```

## Steps

**1. Fix the practice-answer bug**
- *Builds toward:* a clean review history. Everything after this learns from it: FSRS (3), its
  refit, and the ranker (8).
- *From:*
  - H1, vocab: the scheduler's stored waits predicted worse than a constant (AUC 0.45). I traced
    that to practice answers advancing SM-2 (`answer_question`). 584 of 1,646 updates came on
    practice-only days.
  - Feature ablation (Which information matters most?): review history is the most useful input.
    Removing it costs +0.041 log loss, so it has to be right.

**2. Tagged answer choices**
- *Builds toward:* each right or wrong answer is credited to the item it actually tested, and a
  wrong answer records *why* it was wrong. This is what lets 6 and 7 count confusions.
- *From:*
  - H3: the typed wrong answers settled the look-alike question that the regression left
    uncertain ("the value of recording actual answers").
  - Your idea: options designed to reveal what was missed.

**3. FSRS for timing**
- *Builds toward:* when each item is due, and a recall estimate that 4 uses for picking and 8 has
  to beat.
- *From:*
  - The simulation (Does a better predictor make a better scheduler?): scheduling by the logistic
    model needed 58% more reviews than WaniKani's ladder for the same recall. Neither it nor
    half-life regression has a spacing effect, and FSRS does.
  - Pitfall 5: use fractional days.
  - Caveat: FSRS *predicted* poorly on WaniKani (log loss 0.443). Most of the reasons are specific
    to WaniKani: it has no item information, it treated items started before logging as new, and
    WaniKani's waits are 4 and 8 hours. They matter less for app items, but this is why 8 checks
    FSRS against other models.

**4. Daily plan on the schedule**
- *Builds toward:* the place where everything is used: picks targets, writes questions ahead of
  time, caps the load.
- *From:*
  - The data checks: generated practice on 19 scattered days and flashcards on 7, so the plan has
    to pick by need on any day, not assume a daily habit.
  - Your ideas: the cron job and 10 a day.

**5. Keep my systems and WaniKani's separate**
- *Builds toward:* clear boundaries for 4, 6 and 7. WaniKani's schedule is left alone, and generated
  practice only covers what WaniKani doesn't.
- *From:* your decision. It also keeps the data clean: answers from the two systems never mix, so
  each can be analyzed on its own.

**6. Grammar memory and confusable pairs**
- *Builds toward:* grammar picked by need (it's untracked today), plus contrast questions for
  patterns I mix up.
- *From:*
  - App code: the generator just gets the newest 20 points.
  - H3's chance-corrected confusion test, reused to confirm pairs.
  - H4 (clusters gave only a small gain even with 249 items): with about 30 grammar points, use
    nearest-neighbour pairs rather than clusters.
  - Your idea: embeddings to find similar grammar.
  - Details: [grammar-memory.md](grammar-memory.md).

**7. Smarter picking within my own material**
- *Builds toward:* questions aimed at the specific weakness: the look-alike I confuse, or the
  reading I miss.
- *From:*
  - H3: 26 wrong answers named the look-alike, against 0.70 expected by chance.
  - H4's groups: separate meaning-trouble and reading-trouble groups (17.5% reading misses vs 5.6%
    meaning misses across kanji).

**8. Ranking model in shadow mode**
- *Builds toward:* a better order for the 10 slots on days when more is due than fits. It's
  adopted only if it beats FSRS's recall estimate on the app's own data.
- *From:*
  - H1 and the rolling check: on WaniKani the logistic model ranked better than the stage (AUC
    0.84 vs 0.77) in 5 of 6 weeks.
  - `10_more_models.py`: the random forest tied, while boosted trees and the SVM did worse.
  - The population prior (Does a model of other learners transfer to me?): Duolingo's model didn't
    transfer, and neither do WaniKani results. Your point stands: the model has to be retrained on
    the new data.
  - Answer time helped a little, so it's worth adding as an input.

**9. Measure whether it helps**
- *Builds toward:* evidence that recall improves, not just better predictions. It also produces the
  data that could someday let a model schedule.
- *From:*
  - Conclusion and Limitations: I choose when to study, so gaps aren't random. The data can't show
    the spacing effect or whether practice *causes* better recall, and randomizing fixes that.
  - Answer timestamps (session, hour, weekday) for the study-habits analysis.

## Left off the list on purpose

- **Letting the forecasting model schedule:** the simulation showed it wastes reviews.
- **The Duolingo prior:** it didn't help on my data.
- **Clusters as model inputs:** a small gain on WaniKani, none on vocab.
- **A separate, faster schedule for production cards:** H2 found production isn't forgotten
  faster.
