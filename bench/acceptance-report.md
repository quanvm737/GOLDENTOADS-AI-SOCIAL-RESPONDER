# Module 03 bench acceptance evidence

## 1. Existing pytest suite and new system tests

Command: `.venv\Scripts\python -m pytest`

Result after pinning dependencies: `105 passed in 4.19s` (Python 3.12.10, pytest 9.2.0). The bench's dedicated system test module is run by `bench.run_bench`: 12 passed on both benchmark runs.

## 2. Two benchmark runs and baseline

First command: `.venv\Scripts\python -m bench.run_bench --save-baseline`

```text
Data validation: PASS (0 failed checks)
Precision@10=0.1000 Recall@10=1.0000 F1@10=0.1818
Delta: precision@10=+0.0000 recall@10=+0.0000 f1@10=+0.0000
Tests: 12/12 passed; latency p50=2.147 ms p95=20.091 ms
```

Second command: `.venv\Scripts\python -m bench.run_bench`

```text
Data validation: PASS (0 failed checks)
Precision@10=0.1000 Recall@10=1.0000 F1@10=0.1818
Delta: precision@10=+0.0000 recall@10=+0.0000 f1@10=+0.0000
Tests: 12/12 passed; latency p50=2.861 ms p95=21.594 ms
Exit code: 0
```

## 3. Beginning of `bench/results/latest.json`

```json
{
  "run_id": "20261206T050327.694969Z",
  "started_at": "2026-12-06T05:03:27.694969+00:00",
  "config": {
    "llm_mode": "mock",
    "data_dir": "data/mock",
    "testset": "retrieval"
  },
  "data_validation": {
    "passed": true,
    "failed": 0,
    "checks": [
      {
        "name": "required_columns",
        "table": "films",
        "passed": true,
        "failed_count": 0,
        "detail": "The minimum value of the column **valid** is 1.0 The test threshold is gte=1."
      },
      {
        "name": "required_values",
        "table": "films",
        "passed": true,
        "failed_count": 0,
        "detail": "The minimum value of the column **valid** is 1.0 The test threshold is gte=1."
      },
```

## 4. Corrupt CSV validation proof

Copied `data/mock` to a temporary directory, then changed only those temporary CSVs: duplicated a `films.film_id`, blanked `episodes.film_id`, and set a knowledge row's `valid_to` earlier than `valid_from`. The validator returned `overall_passed False` and these failed checks:

```json
[
  {"table": "films", "name": "unique_keys", "passed": false, "failed_count": 1},
  {"table": "episodes", "name": "required_values", "passed": false, "failed_count": 1},
  {"table": "knowledge", "name": "validity_window", "passed": false, "failed_count": 1}
]
```

## 5. Frontend build and routes

Added the evaluation page at `/admin/evaluation` and the API routes `POST /bench/run` and `GET /bench/latest`. `npm run build` did not pass; the observed failure was:

```text
./src/components/admin-page.js:251:3444
Error: Expected ',', got ':'
Parsing ecmascript source code failed.
```

The failing `admin-page.js` was concurrently edited in the shared checkout and was left untouched as directed by the coordinator.

## 6. Files and deviations

Files created or modified for this bench task:

- Created: `bench/__init__.py`, `bench/data_validation.py`, `bench/retrieval_eval.py`, `bench/system_tests.py`, `bench/run_bench.py`, `bench/testsets/retrieval.json`, `bench/baseline.json`, `bench/acceptance-report.md`, `frontend/src/app/admin/evaluation/page.js`, `frontend/src/components/evaluation-page.js`.
- Generated and ignored by Git: `bench/results/latest.json` and the timestamped run JSON.
- Modified: `.gitignore`, `README.md` (appended the new Module 03 section only), `requirements.txt`, `pytest.ini` (registered the requested groups), `app/api.py` (added the two bench routes), and `frontend/src/app/globals.css`.

Evidence calibration and deviations: Evidently 0.7.23 initially could not import with pandas 3.1.2 (`infer_dtype_from_object` missing); after coordinator approval, pandas 2.3.3 was pinned and the Evidently data-quality tests, PrecisionTopK, RecallTopK, FBetaTopK, and JSON export were verified. The existing `app.validate` checker assumes the organizer's canonical CSV shape, so `bench.data_validation` reuses its findings for that schema and uses Evidently-threshold checks for the distinct mock CSV schema; no application engine or knowledge behavior was changed by this worker. The production frontend build remains blocked by the syntax error above.

## Follow-up acceptance evidence

### Retrieval cases, metrics and ceiling

Added 15 multi-source cases to `bench/testsets/retrieval.json`, raising the set from 38 to 53 cases; each new case has 2–3 relevant IDs read from `data/mock/knowledge.csv` (KN001/003/005 for plan prices and upgrades, KN004/005 for FREE and upgrades, and KN006/007 for payment and playback support). The two schedule cases now use the engine's schedule-specific lookup, grounded in `schedule_history.csv` (SCH001 before the announcement change and SCH002 after it); `data/mock/knowledge.csv` has no related schedule KN rows, so none were added as labels.
Checked all 53 labels against the matching runtime lookup path; none of the relevant sources were missing from its top ten.

Theoretical macro Precision@10 ceiling for the `retrieval` testset is `0.13773585`, computed as the mean over cases of `min(relevant_source_count, 10) / 10`. Both runs measured P@5 `0.2755`, R@5 `1.0000`, P@10 `0.1377`, R@10 `1.0000`, and F1@10 `0.2421`; the saved baseline now contains all five metrics.

### Requested reruns

`Test-Path data/real` returned `False`; the real-data validation run was not possible and no `data/real` files were read or changed.

`.venv\Scripts\python -m pytest` returned `105 passed in 3.23s`. First updated baseline run (`.venv\Scripts\python -m bench.run_bench --save-baseline`) returned exit 0, 12/12 system tests, and zero delta for all five metrics (latency p50 1.700 ms, p95 17.199 ms). The second run (`.venv\Scripts\python -m bench.run_bench`) also returned exit 0, 12/12 system tests, and zero delta for all five metrics (latency p50 2.595 ms, p95 32.645 ms).

`npm run build` now succeeds. Next.js generated these app routes: `/`, `/_not-found`, `/admin`, `/admin/evaluation`.

### Files changed in this follow-up

- Updated: `bench/testsets/retrieval.json`, `bench/retrieval_eval.py`, `bench/run_bench.py`, `bench/baseline.json`, `bench/acceptance-report.md`, `frontend/src/components/evaluation-page.js`, and appended a short update to `README.md`.
- Generated and Git-ignored: `bench/results/latest.json` and the timestamped run JSON.

The schedule cases exercise `KnowledgeBase.schedule` because that is the existing temporal schedule path; all other retrieval cases continue to use `KnowledgeBase.search(..., k=10)`. No engine, knowledge, validation, frontend admin page, `data/real`, or `data/raw` files were changed in this follow-up; no commit or staging was performed.

## Real-data isolation and evaluation follow-up (2026-12-06)

### Changes

- `bench/system_tests.py` now selects the same data directory passed to the runner. It covers the selected data in API, sources, facts, conversation, policy, fallback, and regression groups. Mock-only `eval/cases.json` is explicitly skipped on real data with reason `eval/cases.json is labeled for data/mock; real-data regression cases run separately`.
- Added `bench/testsets/retrieval_real.json` with 60 labeled questions and 14 multi-source cases. Relevant IDs and temporal applicability were checked against `data/real` CSV rows and their validity windows; answer labels were not generated from engine responses. Topics cover plan prices, THU20 active/expired periods, moved schedule, runtime, payments, and support.
- Bench baselines are isolated at `bench/baselines/mock.json` and `bench/baselines/real.json`; timestamped JSON and latest pointers are isolated under `bench/results/mock/` and `bench/results/real/`. A real baseline is only written when `--save-baseline` is supplied. API and `/admin/evaluation` accept/display the selected `mock` or `real` dataset.
- Fixed skipped pytest collection in the bench summary so skipped mock-only tests are reported as skipped, not failed.

### Verification evidence

`.venv\Scripts\python -m pytest -q` returned `105 passed in 3.04s` on the final run (the earlier full run also passed, 105 passed in 3.80s).

Mock runs: `.venv\Scripts\python -m bench.run_bench --data-dir data/mock --save-baseline` and `.venv\Scripts\python -m bench.run_bench` each returned 12 passed, 0 failed, 1 skipped; validation passed with 0 failures. Both reported P@5 `0.2755`, R@5 `1.0000`, P@10 `0.1377`, R@10 `1.0000`, F1@10 `0.2421`, with all five metric deltas `0.0000`. Retrieval ceiling P@10 was `0.1377` for `retrieval` and `0.1250` for `retrieval_real`.

Real runs: `.venv\Scripts\python -m bench.run_bench --data-dir data/real --save-baseline`, followed by the same command twice without `--save-baseline`. All three produced P@5 `0.2500`, R@5 `1.0000`, P@10 `0.1250`, R@10 `1.0000`, F1@10 `0.2222`, and zero delta against the real baseline on each run. Each reported 9 passed, 3 failed, 1 skipped among system tests. These failures are the genuine engine citation gaps below; the expected sources remain grounded in the real CSVs and were not changed to match engine output.

Real validation ran and failed 1 check: `QA / có ngày cụ thể nhưng không ghi hiệu lực`, failed rows `8; 12; 13` (3 rows). The real retrieval ceiling P@10 is `0.1250` because this 60-case set has the same 0.125 mean relevant-at-10 ceiling. The latest result at `bench/results/real/latest.json` contains:

```json
{
  "config": {"llm_mode": "mock", "data": "real", "data_dir": "data/real", "testset": "retrieval_real"},
  "data_validation": {"passed": false, "failed": 1},
  "retrieval": {
    "precision@5": 0.25,
    "recall@5": 1.0,
    "precision@10": 0.125,
    "recall@10": 1.0,
    "f1@10": 0.22222222222222218,
    "case_count": 60,
    "precision@10_theoretical_ceiling": {"retrieval": 0.13773585, "retrieval_real": 0.125},
    "delta": {"precision@5": 0.0, "recall@5": 0.0, "precision@10": 0.0, "recall@10": 0.0, "f1@10": 0.0}
  },
  "summary": {"total": 13, "passed": 9, "failed": 3, "skipped": 1}
}
```

Real engine citation failures, repeated in the latest run:

| Case ID | Question | Expected CSV sources | Actual engine sources |
|---|---|---|---|
| `REAL-SCHEDULE-AFTER` | Frost & Glow tập 3 khi nào chiếu? (2026-10-07) | `SCH0004`, `KB0069` | `SCH0004` |
| `REAL-CONVERSATION-EP3` | Tập đó khi nào chiếu? (history: Frost & Glow tập 3; 2026-10-07) | `SCH0004`, `KB0069` | `SCH0004` |
| `REAL-SCH-20261007` | Frost & Glow tập 3 khi nào chiếu? (regression, 2026-10-07) | `SCH0004`, `KB0069` | `SCH0004` |

The actual answer states 19:00 on 10/10/2026 and cites only `SCH0004`; it omits `KB0069`. `npm run build` in `frontend/` succeeded and generated `/`, `/_not-found`, `/admin`, and `/admin/evaluation`.

### Files changed for this follow-up

- Updated: `bench/run_bench.py`, `bench/system_tests.py`, `bench/retrieval_eval.py`, `app/api.py`, `frontend/src/components/evaluation-page.js`, `README.md` (append-only), and this report (append-only).
- Added: `bench/testsets/retrieval_real.json`, `bench/baselines/mock.json`, `bench/baselines/real.json`.
- Generated/ignored by Git: `bench/results/mock/` and `bench/results/real/`.
- No files under `data/real` or `data/raw` were changed, and no commit or staging was performed. No deviation from the requested scope; real-run validation and three schedule citation assertions report observed failures instead of hiding them.
