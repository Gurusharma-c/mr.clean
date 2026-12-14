# Independent matching benchmark

## Purpose

Measure whether a pair represents the same underlying text example for dataset cleaning. The existing `starter_pairs.csv` is AI-written and must remain a separate smoke-test set. It is not independent evidence of accuracy.

## Pair design

Build balanced examples from real, permissioned text sources. Cover each language group:

- `Tamil-Tamil`
- `Tanglish-Tanglish`
- `English-English`
- `Tamil-Tanglish`

Use the following primary categories in `category`:

- `exact_duplicate`: identical text, including exact duplicates after normalization.
- `near_duplicate`: spelling, punctuation, or small wording change with the same meaning.
- `number_variation`: number formatting that keeps the same value, and changed values that must remain distinct.
- `negation_difference`: pairs where adding, removing, or changing negation changes meaning.
- `extra_words`: harmless additions and additions that change the claim.
- `timestamp_variation`: formatting-only timestamp changes and timestamps that identify a different event.
- `different_entity`: same wording with a different person, place, organization, or product.
- `hard_negative`: high text overlap but a different meaning or underlying record.

Assign one primary category per pair. Describe any overlapping factor in `notes`. Include both positive and negative examples in every applicable language group and category. Include cross-script transliterations in `Tamil-Tanglish`; do not assume two texts match only because their transliterations look alike.

## Human annotation

Use `independent_pairs_template.csv` as the annotation format. Create a separate copy for each annotator. Annotators must not see model predictions or each other's labels. Use only `yes` or `no` in `match`; leave it blank until annotation is complete.

Label `yes` only when both texts represent the same underlying example and can safely be reviewed as a duplicate. Label `no` when a changed number, negation, timestamp, entity, or other detail changes the meaning or record identity. Resolve disagreements through an independent adjudicator, then produce one final row per `pair_id`. Record the adjudicated label and decision rationale in `notes`.

Do not generate labels with Mr.clean, the long-vowel baseline, or another automatic matcher. Do not claim human validation until annotation and adjudication are complete.

## Tuning and final evaluation

Split by source record or duplicate cluster before creating pairs. Keep every pair derived from the same source record or cluster in one split. Use a development split for threshold selection and freeze the final test split before evaluation. Never tune thresholds or rules against final test labels.

Run the evaluator on the adjudicated CSV:

```text
cd core
python -m mrclean.evaluate ../data/benchmark/independent_pairs_labeled.csv
```

The report compares Mr.clean with the existing long-vowel baseline and includes precision, recall, F1, confusion counts, false positives, false negatives, and per-language and per-category metrics. The evaluator rejects missing or non-`yes`/`no` labels. It does not evaluate the header-only template.

## Required columns

`pair_id,text_a,text_b,language,category,match,notes`

Use stable unique IDs. `language` and `category` values must follow the names above for the reported slices to be comparable.
