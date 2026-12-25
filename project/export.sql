-- Exports for the ISYE 6740 analysis. Run in the Supabase SQL editor (project "wanikani"),
-- download each result as CSV (the last one as JSON), and save it under analysis/data/ with the
-- file name shown.
-- Time since last review (dt, in days) comes from timestamps, not the stored interval.

-- data/vocab_reviews.csv : one row per SM-2 vocab review
select l.id, s.vocab_item_id as item, left(s.skill_type, 1) as skill,
       extract(epoch from l.created_at)::bigint as ts, l.correct::int as y, l.grade,
       l.interval_before_days as ib, l.interval_after_days as ia,
       round((extract(epoch from l.created_at - lag(l.created_at) over w) / 86400.0)::numeric, 5) as dt,
       row_number() over w - 1 as n,
       coalesce(sum(l.correct::int) over (w rows between unbounded preceding and 1 preceding), 0) as nc,
       coalesce(v.jlpt_level, 0) as jlpt, coalesce(v.source, '') as src,
       coalesce(v.wanikani_subject_id, 0) as wk_subject
from vocab_review_log l
join srs_state s on s.id = l.srs_state_id
left join vocab_items v on v.id = s.vocab_item_id
window w as (partition by l.srs_state_id order by l.created_at, l.id)
order by ts, l.id;

-- data/wk_reviews.csv : one row per WaniKani review done in the app, with item features
with sv as (select subject_id from study_progress)
select l.id, p.subject_id, left(sb.type, 1) as type, coalesce(sb.level, 0) as level,
       coalesce(sb.jlpt_level, 0) as jlpt, extract(epoch from l.created_at)::bigint as ts,
       l.incorrect_meaning as inc_meaning, l.incorrect_reading as inc_reading,
       l.starting_srs_stage as stage_before, l.ending_srs_stage as stage_after,
       round((extract(epoch from l.created_at - lag(l.created_at) over w) / 86400.0)::numeric, 5) as dt,
       round((extract(epoch from l.created_at - p.started_at) / 86400.0)::numeric, 5) as dt_lesson,
       row_number() over w - 1 as n,
       coalesce(sum((l.incorrect_meaning + l.incorrect_reading = 0)::int)
                over (w rows between unbounded preceding and 1 preceding), 0) as nc,
       coalesce(jsonb_array_length(sb.component_subject_ids), 0) as n_components,
       coalesce(jsonb_array_length(sb.visually_similar_subject_ids), 0) as n_similar,
       (select count(*) from jsonb_array_elements_text(coalesce(sb.visually_similar_subject_ids, '[]')) e
         where e::int in (select subject_id from sv)) as n_similar_studied,
       coalesce(kf.stroke_count, 0) as strokes, coalesce(kf.frequency, 0) as freq,
       coalesce(kf.grade, 0) as kgrade, char_length(coalesce(sb.characters, '')) as nchar
from reviews_log l
join study_progress p on p.id = l.study_progress_id
left join subjects sb on sb.subject_id = p.subject_id
left join kanji_features kf on sb.type = 'kanji' and kf.character = sb.characters
window w as (partition by l.study_progress_id order by l.created_at, l.id)
order by ts, l.id;

-- data/vocab_word_features.csv : word features per vocab review. n_kanji_wk counts only the
-- word's kanji you had started on WaniKani before that review; frequency is KANJIDIC2's rank
-- (1 = most common), with 3000 for kanji outside the top 2500.
with items as (select distinct v.id, v.kanji_furigana w, v.furigana_only k, v.english e
               from vocab_items v join srs_state s on s.vocab_item_id = v.id),
known as (select sb.characters c, min(p.started_at) started
          from subjects sb join study_progress p on p.subject_id = sb.subject_id
          where sb.type = 'kanji' and p.started_at is not null group by 1),
ch as (select i.id, c from items i, regexp_split_to_table(i.w, '') c where c ~ '[一-鿿]'),
agg as (select ch.id, count(*) n_kanji, round(avg(coalesce(kf.frequency, 3000))) mean_freq,
               max(coalesce(kf.frequency, 3000)) max_freq, coalesce(max(kf.stroke_count), 0) max_strokes,
               coalesce(sum(kf.stroke_count), 0) sum_strokes
        from ch left join kanji_features kf on kf.character = ch.c group by ch.id),
rv as (select l.id rid, l.created_at, s.vocab_item_id item
       from vocab_review_log l join srs_state s on s.id = l.srs_state_id),
kn as (select rv.rid, count(known.c) n_known from rv join ch on ch.id = rv.item
       left join known on known.c = ch.c and known.started < rv.created_at group by rv.rid)
select rv.rid as id, char_length(i.k) as kana_len, coalesce(a.n_kanji, 0) as n_kanji,
       coalesce(a.mean_freq, 0) as mean_freq, coalesce(a.max_freq, 0) as max_freq,
       coalesce(a.max_strokes, 0) as max_strokes, coalesce(a.sum_strokes, 0) as sum_strokes,
       coalesce(kn.n_known, 0) as n_kanji_wk,
       array_length(regexp_split_to_array(i.e, '[;,]'), 1) as n_senses, char_length(i.e) as eng_len
from rv join items i on i.id = rv.item left join agg a on a.id = i.id left join kn on kn.rid = rv.rid
order by rv.rid;

-- data/answer_events.json : every logged answer since Oct 13 (typed text, timing), the studied
-- kanji with their meanings, readings and look-alikes, and lesson times. Save the single value
-- of the "payload" column as the file's contents.
select json_build_object(
 'events', (select json_agg(json_build_array(e.id, e.source, e.subject_id, e.subject_type, e.question_kind,
     e.srs_state_id, extract(epoch from e.answered_at)::bigint, e.correct::int, e.response_ms, e.think_ms,
     e.answer_given, e.expected, s.vocab_item_id, left(s.skill_type, 1)) order by e.answered_at)
   from answer_events e left join srs_state s on s.id = e.srs_state_id
   where e.source in ('wk_review', 'flashcard')),
 'kanji', (select json_agg(json_build_array(sb.subject_id, sb.characters, sb.meanings, sb.readings,
     sb.auxiliary_meanings, sb.visually_similar_subject_ids, sb.level))
   from subjects sb where sb.type = 'kanji'
     and sb.subject_id in (select subject_id from study_progress where started_at is not null)),
 'started', (select json_agg(json_build_array(p.subject_id, extract(epoch from p.started_at)::bigint))
   from study_progress p where p.started_at is not null)
) as payload;
