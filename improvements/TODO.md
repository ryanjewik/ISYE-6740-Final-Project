# TODO: putting the findings to work in wanikanianiki

Running list of follow-ups from this project, for the
[wanikanianiki](https://github.com/ryanjewik/wanikanianiki) app. File paths refer to that repo,
except those starting with `project/` or `improvements/`, which are in this one.

The whole planned system on one page: [wanikanianiki-architecture.png](wanikanianiki-architecture.png).

## The plan in one paragraph

Generated questions become the repetition practice for **my own vocab and grammar**. My systems and
WaniKani's stay separate: no WaniKani items in generated questions, and nothing from generated
practice in WaniKani sessions. A scheduled job builds a **daily set of about 10 questions** chosen
by need. Each answer choice is tagged with the misunderstanding it reveals, so every answer updates
the right item. **FSRS** decides which items are ready (live from the start); a **ranking model**
runs in the background until the new data shows it helps.

## Build order

Steps are in the order to build them; each depends on the ones above it.

### 0. Make generation failures visible (bug)
- What happened: the Anthropic API key ran out of credits on Nov 24. The 68 runs since then each
  drafted 0 questions in about 2 seconds, yet were recorded as `completed` ("no bundle had two
  verified questions"). Lambda's error metric stayed at 0 because the handler catches the
  exception. The only record was a CloudWatch warning, which is deleted after 14 days.
- [ ] When generation fails, mark the `generation_runs` row `failed` with the error (status code
      and message) instead of `completed`.
- [ ] CloudWatch metric filter on "Generation failed" in the `lessons` log group, plus an alarm
      that emails me (SNS). Also alarm when several runs in a row draft 0 questions.
- [ ] Set up a low-balance alert or auto-reload for API credits in the Anthropic Console.
- Tracing (trace IDs on runs and log lines) comes later, in step 11.

### 1. Fix: practice answers shouldn't advance SM-2 (bug)
- [ ] In `answer_question` (`backend/app/api/routes.py`), stop running `next_schedule` on every card
      linked to the question. Until step 2 lands, record practice answers without touching SM-2.
- Why: each practice answer recorded a review on every card of every word in the question, both
  directions, due or not. That inflated SM-2's waits (174 reviews with stored waits over 30 days,
  median real gap 3 days) and gave FSRS false right/wrong events to learn from.

### 2. Tagged answer choices: know *what* was missed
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
- [ ] Replace SM-2 for my own vocab and grammar with per-item FSRS state (stability, difficulty),
      updated on each tagged answer.
- [ ] Start with FSRS's default parameters (it works without training). Refit them on my own history
      once a few hundred clean reviews have built up, and check the fit (log loss, calibration)
      before switching to the refit. Scheduled refits and drift checks come in step 12.
- [ ] Measure elapsed time in fractional days (py-fsrs counts whole days, so same-day reviews get
      recall 1.0; see the report's pitfall 5).
- [ ] Pick the target recall (start around 85–90%) with the 10-a-day budget in mind.
- Why FSRS over SM-2: it uses time elapsed, so it knows how far each item has faded after a break,
  rewards reviews made after forgetting set in (spacing effect), and can be fit to my history.

### 4. Daily plan on the schedule
- [ ] A daily planning run at a fixed local time: pick today's ~10 targets, generate questions for
      them, build the bundle. Opening the app never waits on generation.
- [ ] Selection:
  - candidates: items whose FSRS recall has dropped below the target;
  - ranking: by FSRS recall at first (lowest first), until step 8 shows a better ranker;
  - a small quota of new items;
  - a cap on leeches (items failed repeatedly): send them to a mnemonic or contrast question
    instead of daily drilling;
  - a grammar minimum (e.g. 3 of 10) so the set never turns into all vocab (details in step 6).
- [ ] Until step 10: runs as the `lessons` function on its cron, moved to one run a day at a local
      time (`schedule_timezone`). Retire the `lesson_demand` event rule (`LessonBundleClaimed`,
      `VocabConfirmed`) so generation only happens in the daily run. Step 10 makes this the
      **Plan** state of the state machine.
- [ ] If a day's bundle goes unused, the next run replaces it rather than stacking a backlog.
- [ ] Start at 10 a day; revisit as the vocab and grammar banks grow.

### 5. Scope: keep my systems and WaniKani's separate
- [ ] Generated questions draw only from imported vocab and grammar. No WaniKani words (they already
      get WaniKani's reviews) and no WaniKani kanji look-alike questions.
- [ ] Remove the current WaniKani look-alike questions from generated bundles
      (`build_lookalike_questions` adds 2 per bundle today).
- [ ] Optionally let one question cover a vocab item and a grammar point together, credited
      separately through step 2's tags.
- Decided against: mixing vocab, grammar or look-alike items into WaniKani sessions.

### 6. Grammar: give it a memory, and find confusable patterns

**6a. Memory per grammar point**
- [ ] Tables `grammar_srs_state` and `grammar_review_log` (like `srs_state` / `vocab_review_log`),
      with FSRS (step 3) fed by step 2's tagged answers. Replaces `list_confirmed_grammar`'s
      "newest 20" with picking by need.
- [ ] Track each point by **skill**, like vocab's two directions:
  - **choose** (pick the pattern for a sentence): every point starts here;
  - **produce** (write the pattern yourself): unlocks once *choose* is stable (e.g. a wait of 3+
    weeks). Graded by Claude, with a "this grading was wrong" button; build last.
- [ ] Points with several meanings already have one row per meaning (`sense_label`), so each gets
      its own state.
- [ ] Only the question's target point and skill get an FSRS update. Other grammar in the sentence
      is logged as an exposure and changes nothing.
- [ ] Cold start: FSRS default parameters; an item's first answer in the app counts as its first
      review. Bring the existing ~30 points in at 2–3 a day so they don't all come due together. Fit
      grammar's own FSRS parameters (separate from vocab's) after a few hundred grammar answers.

**6b. Questions that test the point**
- [ ] The planning run tells the generator the target point and skill. The verifier rejects
      questions that can be answered without that point.
- [ ] Wrong-option tags for grammar (extends step 2):
  - `grammar:<other point>`: confused the pattern with another one (feeds pair confirmation, 6d);
  - `form:<point>`: right pattern, formed wrong (next questions target the form);
  - `vocab:<word>`: the miss belongs to a word, not the grammar.
- [ ] A wrong option is only a fair trap if it fits the same slot in the sentence (same formation),
      otherwise it can be ruled out by form alone.
- [ ] Question types: fill the blank (choose), contrast for a confusable pair (choose), rewrite
      using the pattern (produce).

**6c. Grammar in the daily plan (step 4)**
- [ ] **Grammar minimum:** at least ~3 of the 10 questions target grammar every day. If fewer points
      are due, fill the rest in order: due points (lowest recall first), then *produce* or contrast
      questions on known points, then the points closest to due, reviewed a little early. FSRS uses
      the real elapsed time, so an early review just strengthens the memory a little less.
- [ ] Combined vocab + grammar questions (step 5) put grammar into more of the set without taking
      vocab slots.
- [ ] 1–2 new points a day. When one point of a confirmed pair is due, its question becomes a
      contrast question (cap ~3 contrasts a day).
- [ ] Points missed repeatedly (e.g. 3 in a row): show the confirmed explanation and examples before
      the next question instead of drilling.

**6d. Confusable pairs: computed once per item, confirmed by answers** (shared with vocab, step 7)
- [ ] Compute three similarity features **once per item**, when it is embedded; never regenerate them.

| Kind | Grammar example | Vocab example | Feature stored | Neighbour lookup |
|---|---|---|---|---|
| Meaning | ために / ように | 始める / 開始する | Vector of English meaning + formation + one example | pgvector nearest neighbours |
| Sound | ばかり / ばかりに | 病院 / 美容院, 機会 / 機械 | Kana reading | `pg_trgm` trigram similarity |
| Slot or look | てしまう / ておく (both after the て-form) | 待つ / 持つ (both contain 寺) | Formation (grammar), kanji components (vocab) | Exact match or component overlap |

- [ ] Add a kana `reading` field to the grammar details step (handles patterns with kanji, like
      ～上で → うえで). Vocab already has readings.
- [ ] **Where the similarity data comes from:**
  - *Kanji components:* KRADFILE and KRADFILE2 from EDRDG (https://www.edrdg.org/krad/kradinf.html),
    which map each kanji to its parts. Convert once to a JSON file stored with the code, like
    `jlpt_kanji.json`. Licence (https://www.edrdg.org/edrdg/licence.html) is Creative Commons
    Attribution-ShareAlike: credit EDRDG, and the converted file stays under the same licence.
  - *WaniKani similar kanji:* already in the database. The sync job stores each subject's
    `visually_similar_subject_ids`, so there's nothing new to download. Covers WaniKani's kanji
    only, and is used as reference data only.
  - *Sound and slot:* no list needed; computed from readings and formations already in the database.
  - *Commonly confused (Claude):* the details-step field below.
- [ ] In the details call that already runs, also ask Claude for patterns or words *commonly* confused
      with this one (in general, not from my bank), stored as text and matched against the bank as
      items arrive. The prompt stays the same size however big the bank gets.
- [ ] Store each item's top ~3 neighbours per kind as **candidate** pairs, one row per pair, so old
      items never need recomputing when a new one arrives.
- [ ] **Confirm** a candidate when I pick the partner's option clearly more often than chance among
      the wrong options (the test in `project/07_lookalike_confusion.py`). Until then, candidates
      appear as contrast questions at a lower rate; strong confusions confirm within a few wrong
      answers.

**6e. Infra: the `embed` function (batch, before planning)**
- [ ] **Embedding model:** `intfloat/multilingual-e5-small` on Hugging Face (MIT licence, about 100
      languages including Japanese and English, 384-dimension vectors → `vector(384)` in pgvector).
      The official repo has an ONNX export (~470 MB, fp32); quantize it to int8 (~120 MB) with ONNX
      Runtime's quantization tool rather than relying on a third-party copy. Pin the Hugging Face
      commit, upload the model and tokenizer to S3 once, and use `repo@commit` as the stored
      `embedding_model` value. Inputs get the model's `query: ` prefix (same prefix on both sides,
      since this is item-to-item similarity). Check the vectors on known pairs (ために / ように should
      be close, ために / ばかり far) before trusting it: `improvements/embedding_check.py` does this.
- [ ] `embed` function, self-hosted model: **a fourth Lambda from a second zip.** `build_lambda.py`
      also writes `embed.zip` (app code + an `embed` dependency group: ONNX Runtime,
      `tokenizers<1`); the
      model downloads from S3 to `/tmp` on cold start. Its own
      resource (not the `api`/`sync`/`lessons` `for_each`), ~2 GB memory, reserved concurrency 1.
      Same python3.12 / x86_64 as the others.
- [ ] The handler first counts rows with `embedding IS NULL OR embedding_model <> :current` and
      returns before loading the model if there are none. Otherwise it embeds the whole batch,
      computes the features, finds neighbours and writes the pairs. Re-confirming an edited item
      clears its embedding; changing models re-embeds everything once.
- [ ] Embeddings in Supabase with pgvector; `pg_trgm` for readings. Check that `pg_trgm` treats kana
      as word characters in Supabase's database locale (it drops characters it doesn't count as
      alphanumeric); if not, compute the kana-bigram similarity in the `embed` function instead
      (as `embedding_check.py` does).
- [ ] Until step 10: the daily `lessons` run starts by invoking `embed` and waiting for it (a direct
      Lambda-to-Lambda call; on failure, log it and continue, since questions shouldn't wait on
      embeddings). IAM: `lessons`' role gets `lambda:InvokeFunction` on `embed`; `embed`'s role
      gets `s3:GetObject` on the model file. Uploads are embedded in the next daily batch, not one
      by one. Step 10 turns this into the **Embed** state of the state machine.
- Cost: well under $1/month (Lambda compute ~cents, S3 storage ~cents).

**6f. Check it works**
- [ ] Log per answer: target point and skill, option picked and its tag, response time, question type.
- [ ] Rerun the confirmation test on each pair over time: is the confused-pick rate falling? For a
      cleaner answer, randomly give half the confirmed pairs contrast questions and half plain ones
      (step 9).

### 7. Smarter picking within my own material
- [ ] **Look-alike and sound-alike vocab:** use step 6d's candidate pairs (same `embed` pipeline,
      kanji components plus WaniKani's `visually_similar_subject_ids` as reference data only, no
      WaniKani items or schedules) and build contrast questions where I actually confuse them, found
      with the wrong-answer test from `project/07_lookalike_confusion.py`. In WaniKani the
      confusion was strong: 26 wrong answers named the look-alike vs 0.70 expected by chance.
- [ ] **Mistake-type hints:** tell the generator each target's weak spot (meaning-miss vs reading-miss
      rate): "you miss the reading" → write a reading question. In WaniKani, 17.5% of kanji reviews
      had a wrong reading vs 5.6% a wrong meaning.
- [ ] Include confusable pairs (this step and step 6) in the daily plan when one of the pair is due.
- [ ] **Known words near the target:** a repository query for the known vocab closest in meaning to
      each target (pgvector, using the target's stored vector, so no embedding model runs at
      question time), passed to the generator so sentences use words I can read. Step 10 wraps it
      as a LangChain retriever.

### 8. Ranking model: run in the background, adopt when it wins
- [ ] Once clean data from steps 1–2 has built up, train candidate rankers on my own vocab and grammar:
      logistic regression, random forest, gradient-boosted trees (and FSRS's own recall as the
      baseline). Same setup as the project: date split, item-level bootstrap intervals.
- [ ] **Shadow mode:** each planning run logs every candidate model's predicted recall for the items
      it serves, without using them. After a few weeks, compare predictions with actual answers.
- [ ] Switch step 4's ranking to a model only if it beats FSRS's recall with an interval that excludes
      zero. Weekly retraining and drift checks come in step 12.
- Project results, for reference only (WaniKani data, which the app's ranker won't use):
  logistic regression 0.336 test log loss; random forest 0.335 (tie: −0.001 [−0.012, +0.009]);
  gradient-boosted trees 0.355; SVM 0.414. On vocab, none differed from logistic regression. The
  rerun on new data decides; `improvements/compare_models.py` is the comparison script.

### 9. Measure whether it helps
- [ ] Study-habits analysis on existing data (`answer_events` has session, position, local hour,
      weekday): does accuracy drop late in long sessions, at certain hours, or after breaks? Feeds the
      planning-run time and the daily cap.
- [ ] Randomized check: for high-risk items, randomly include half in practice and hold out half;
      compare later outcomes.
- [ ] Randomize a small share of practice timing to measure the spacing effect, which the report
      found the current data can't show.

### 10. Generation pipeline: Step Functions outside, LangGraph and LangChain inside
A migration, not a new feature: steps 3–9 are built in today's loop and cron first, then this step
moves the working system into Step Functions, LangGraph and LangChain. Placed late on purpose, as a
learning project with a known-good baseline to compare against.
- [ ] **Baseline first:** before migrating, record a week of runs from the current pipeline (pass
      rate, rejection reasons, retries, time and tokens per run). After migrating, run the same
      days' inputs through the new pipeline and compare. The behaviour should match; the
      structure is what changes.

**Outside: jobs in order (EventBridge Scheduler → Step Functions)**
- [ ] EventBridge Scheduler starts a Step Functions state machine `daily-plan` once a day at a local
      time (`schedule_expression_timezone`), replacing step 4's daily `lessons` cron:
      1. **Embed** → `embed` fn (replaces the direct call from step 6e);
      2. **Plan** → pick today's targets (step 4);
      3. **Generate** → `lessons` fn running the LangGraph agent (below);
      4. **Record** → write the `generation_runs` row: `completed` or `failed` with the error
         (step 0).
- [ ] Step Functions owns job-level retries and timeouts (retry each state ×2 with backoff; a failed
      Embed continues to Plan); LangGraph owns retries inside generation. Keep the two separate.
- [ ] IAM: the Scheduler role gets `states:StartExecution`; the state machine's role gets
      `lambda:InvokeFunction` on the functions it runs.
- [ ] Retire the `lessons` cron (step 4 already retired the `lesson_demand` event rule), so
      generation only runs inside the state machine.
- Cost: inside Step Functions' free tier (4,000 state transitions a month; a daily run of 4–5
  states with occasional retries is about 150).

**Inside: the agent loop (LangGraph in the generate Lambda)**
- [ ] Graph with a typed state, one node per step:
      load context → draft → gate → verify answer → verify tags and target → enough verified?
      → store. "Not enough" goes back to draft with only the rejected questions and the verifier's
      reasons, up to N passes (today's `lesson_retry_passes`).
  - **load context:** LangChain retrievers (below);
  - **draft:** Opus via `ChatAnthropic.with_structured_output(DraftBatch)`;
  - **gate:** today's Python checks (structure, repeats, variety), unchanged;
  - **verify answer:** Sonnet with `look_up_word`, run by LangGraph's `ToolNode`;
  - **verify tags and target:** Sonnet checks each wrong option's tag and that the question really
    tests its target (built in steps 2 and 6b as plain verifier calls; here they become nodes);
  - **store:** only verified questions, with their tags.
- [ ] Optional: a Postgres checkpointer, so a run that hits Lambda's 15-minute limit resumes where it
      stopped (uses the psycopg driver, alongside the app's asyncpg).

**Inside the api: grammar details and photo import as LangGraph flows that pause for me**
Both already have the same shape: a Claude call, a branch, a decision only I can make, sometimes
another Claude call, then my confirmation. Today they are separate stateless requests, with progress
kept in fields like `sense_label` and `enriched`.
- [ ] **Grammar details:** fill in (Claude; later also the kana reading and "commonly confused with"
      from step 6d) → filled in, or unclear?
  - unclear: not recognised → ⏸ I fix the pattern; several meanings (e.g. ～ものだ) → ⏸ I pick one,
    which sets `sense_label` → back to fill in;
  - filled in → ⏸ I review and edit → confirm → save (`enriched = true`). The embedding is made in
    the next daily batch (step 6e).
- [ ] **Photo import:** read the page (Claude vision) → check (ambiguous readings, duplicates already
      in my deck) → ⏸ I review, fix and drop rows → save the confirmed words.
- [ ] **How the pauses work on Lambda:** `interrupt()` stops the graph and saves its state with a
      Postgres checkpointer, keyed by the grammar entry or the upload; my next request resumes it
      with `Command(resume=...)`. Nothing runs while it waits. The graph's state replaces the
      hand-written status tracking; new steps are new nodes.
- [ ] Keep `api` fast: import LangGraph only inside these two routes, not when the function starts,
      and measure the cold start before and after. The checkpointer adds the psycopg driver next to
      asyncpg (shared with the optional checkpointer above).

**LangChain: retrieval and tools**
- [ ] Custom `BaseRetriever`s over my own tables (not LangChain's own pgvector table layout),
      wrapping the queries built earlier: a target's confusion partners (step 6d), its confirmed
      grammar explanation and examples, and the known words near the target (step 7).
- [ ] `look_up_word` as a LangChain `@tool`; model calls through `langchain-anthropic`'s
      `ChatAnthropic` (`with_structured_output` for drafts and verdicts, `bind_tools` for the
      verifier). Replaces today's `messages.parse` / `tool_runner`; same models.
- [ ] Which items to test stays SQL + FSRS (steps 3 and 4): that's scheduling, not retrieval.
- [ ] Check the Lambda zip still fits under 50 MB with `langgraph`, `langchain-core` and
      `langchain-anthropic` added (plus `langsmith[otel]` in step 11).

### 11. Observability: everything in X-Ray
Late on purpose: it doesn't make the questions better. It gives control, catches failures like
step 0's faster, and shows where time goes. All telemetry stays in AWS: no third-party tracing
service. Every part is within the free tier at this volume.

- [ ] **One instrumentation, OpenTelemetry.** Use the AWS Distro for OpenTelemetry (ADOT) Python
      Lambda layer, not the X-Ray SDK: the X-Ray SDKs and daemon entered maintenance mode on
      Feb 25, 2026 and reach end of support on Feb 25, 2027, and AWS recommends OpenTelemetry for
      sending traces to X-Ray. The layer sits outside the zip (it still counts toward Lambda's
      unzipped size limit).
- [ ] **X-Ray as the single place to follow a run:**
  - turn on tracing in Terraform: `tracing_config { mode = "Active" }` on the Lambdas and
    `tracing_configuration { enabled = true }` on the Step Functions state machine, so one trace
    covers Scheduler → Step Functions → embed → lessons;
  - auto-instrument the libraries the app already uses: `httpx` (WaniKani API, Anthropic SDK),
    `asyncpg` / SQLAlchemy (Supabase queries), `botocore` (S3, Parameter Store, EventBridge);
  - IAM: `AWSXRayDaemonWriteAccess` (or the equivalent permissions) on each Lambda role.
- [ ] **Agent steps into X-Ray, not LangSmith:** the `langsmith` package (`langsmith[otel]`) records
      each LangGraph run (nodes, model calls, tool calls, token counts) and, in OpenTelemetry-only
      mode, sends it as spans to the ADOT layer, which forwards them to X-Ray. Nothing goes to the
      LangSmith service, so no LangSmith account or API key:
      ```
      LANGSMITH_TRACING=true
      LANGSMITH_OTEL_ENABLED=true
      LANGSMITH_OTEL_ONLY=true
      OTEL_EXPORTER_OTLP_ENDPOINT=<the ADOT layer's local collector>
      ```
  - keep large prompt and response text out of the spans (X-Ray limits segment size). Text worth
    keeping goes to Supabase with the run, next to the existing `verifier_note`: e.g. each
    rejected draft and the verifier's reason.
- [ ] **Link the records:**
  - put the trace ID in every log line (OpenTelemetry logging instrumentation), so CloudWatch
    logs open from the X-Ray trace;
  - store the X-Ray trace ID on each `generation_runs` row.
  Logs stay in CloudWatch, run summaries stay in Supabase, and X-Ray is where they meet.
- [ ] **Watch the cold-start cost:** the ADOT layer adds start-up time and memory. Fine for the
      daily batch functions (`embed`, `lessons`); for `api`, which the phone waits on, measure
      before turning it on, or trace only a sample of requests.
- Cost: $0 at this volume. X-Ray's free tier is 100k traces recorded and 1M retrieved or scanned
  a month; traces are kept 30 days.
- Later, only if prompt iteration needs it: removing `LANGSMITH_OTEL_ONLY` and adding a key would
  also send runs to LangSmith, for reading full prompts and testing prompt changes against saved
  runs. Same code. Decided against for now: keep telemetry in AWS.

### 12. Model drift and retraining: weekly SageMaker pipeline
As I move to harder material (N3 → N2), models fitted on today's answers can go stale. Two things
are trained on my data, so only those two are monitored and retrained: **FSRS's 21 weights**
(step 3) and the **ranking model** (step 8). Embeddings and confusable-pair counts are left out.

- [ ] **Log predictions when they're made:** a `predictions` table (item, time, model version,
      predicted recall), joined to the answers that follow. Step 8's shadow mode writes it.
- [ ] **Pipeline `weekly-models`, started by EventBridge Scheduler** (SageMaker's
      `StartPipelineExecution` is a built-in Scheduler target):
      1. **Prepare data** (processing job): clean answers from Supabase, features (item history,
         FSRS difficulty, JLPT level, vocab vs grammar), date split with the last 4 weeks held out.
         Writes to S3, so the training jobs never need database credentials.
      2. **Refit and check FSRS first** (training job + check): `fsrs-rs-python`, the FSRS authors'
         Rust implementation (~2 MB, no PyTorch), installed via `requirements.txt` on AWS's prebuilt
         scikit-learn image, so no custom container. Input is just the review log (item, time,
         right/wrong); output is 21 weights. Compare new vs current weights on the held-out weeks
         (log loss, actual vs target retention) and keep the better. Check once that it agrees
         with the `fsrs` package used in the project.
      3. **Train the ranking models in parallel** (training jobs, same prebuilt image): logistic
         regression, random forest, gradient-boosted trees. FSRS difficulty is one of their inputs,
         so their features are computed with the FSRS weights kept in step 2.
      4. **Evaluate** (processing job): every ranking candidate and the current model on the same
         held-out weeks: log loss, AUC, calibration gap, item-level bootstrap intervals, as in the
         project. Broken down by JLPT level and vocab vs grammar.
      5. **Condition step:** promote a model (FSRS weights or ranker) only if it beats the current
         one with an interval that excludes zero, and only with at least ~200 answers in the window.
      6. **Register** each winner in the SageMaker Model Registry as a new approved version.
- [ ] **Drift checks, computed in steps 2 and 4 every week:**
  - FSRS: actual retention vs target (e.g. 90%); off by more than ~3 points for 2 weeks → refit;
  - ranking model: rolling log loss vs its value at training time, calibration gap (> ~5 points);
  - optional: input shift (population stability index on JLPT level, gap length, grammar share).
- [ ] **Run history:** each run's settings and metrics go to SageMaker's serverless MLflow (no
      extra charge), which doubles as the drift chart over time. The same numbers go to CloudWatch
      as custom metrics, with alarms that email me.
- [ ] **Serving stays in Lambda, no endpoints:** the app loads the latest approved model from S3
      (an `active_models` row points to the current version; cache it between warm invocations).
      FSRS weights are used by `api` on every answer and by the Plan step; the ranking model only by
      the Plan step, to score that day's candidate words and grammar.
      Logistic regression coefficients and FSRS weights are plain numbers. A winning tree model is
      exported to ONNX and run with ONNX Runtime (already in the `embed` function's zip, step 6e).
      After new FSRS weights are promoted, replay every item's history to recompute its stability,
      difficulty and due date.
- Cost: about $0.20 a month weekly (roughly 10–15 instance-minutes per run on `ml.m5.xlarge`).
  The free tier covers the first 2 months (50 training hours a month). Avoid endpoints, shut down
  Studio notebooks when done, and remember tuning jobs multiply the training cost.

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
