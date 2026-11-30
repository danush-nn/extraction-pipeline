# Usage

All commands run from `~/nyayanidhi/extraction-pipeline`.

## 1. Set up (once)

```sh
brew install poppler python@3.11
python3.11 -m venv .venv
.venv/bin/pip install -e .
cp .env.example .env && chmod 600 .env      # put CF_ACCOUNT_ID, CF_API_TOKEN and MISTRAL_API_KEY in .env
.venv/bin/extraction-pipeline check
```

Expected: six `ready` lines, last line `READY`.

## 2. Run

```sh
python3 extract.py FILE.pdf                    # every page; results in runs/<file name>/
python3 extract.py FILE.pdf --pages 1-5        # some pages: 1-5, 5,9,12
python3 extract.py FILE.pdf --truth DIR        # also score against verified pages
python3 extract.py FILE.pdf --fresh            # start again
```

The same command continues a run that stopped: finished pages are kept.

Expected:
- one line for each page, for example `page 405: read; values 9/13 accepted; findings 1`;
- then a report: pages, values accepted and flagged, findings, cost, output folder;
- exit code 0. Exit code 1 means a page failed; run the same command again.

About $0.01 and 1 minute for each page. The ISRO file (910 pages) takes about 4 hours and costs about $9.

## 3. Check the outputs

```sh
cat runs/FILE-NAME/summary.json
cat runs/FILE-NAME/flagged.jsonl
open runs/FILE-NAME/pages/0001.md
```

| File | Expected |
|---|---|
| `summary.json` | `pages_by_status.failed` = 0, `stages.coverage` = `"run"`, `coverage.still_missing` = 0 or each one in `flagged.jsonl`, `cost_usd_estimate` about $0.01 × pages |
| `flagged.jsonl` | Values not accepted, and findings. Check each one on the scan. |
| `values.jsonl` | Every number, date and amount: Qwen value, Clairic value, `status` |
| `pages/NNNN.md` | Full text of PDF page NNNN |
| `pages/NNNN.ocr.json` | What Mistral OCR read on the page (each line: text, block box) and the comparison: `words_checked`, `missing_before_reread`, `recovered`, `still_missing` |

`status` in `values.jsonl` and `flagged.jsonl`:

| status | Meaning |
|---|---|
| `accepted` | Qwen and Clairic agree, and the checks pass |
| `different` | Qwen and Clairic disagree |
| `no_answer` | Clairic gave no value |
| `illegible` | Qwen could not read it |
| `check_failed` | The readers agree, but a check failed (figures ≠ words) |

`kind` of a finding in `flagged.jsonl`:

| kind | Meaning |
|---|---|
| `text_not_in_output` | OCR found text that is not in the output |
| `pages_not_in_pdf` | Printed page numbers jump |
| `amount_words_mismatch`, `pan_format`, `tan_format`, `invalid_date` | A check failed |

## 4. Test accuracy and data loss (ISRO 68-page set)

```sh
python3 extract.py data/isro-68/isro-68.pdf --truth data/isro-68/truth
```

The report ends with `Accuracy` (accepted values not on the verified pages) and `Coverage` (numbers and words found).

Expected, from measurements so far:

| Measure | Expected |
|---|---|
| `accepted_not_in_truth` | Only page stamps and folios that the verified text leaves out. Wrong values: 0. |
| `critical_found_pct` | About 99%. Every missing value is in `flagged.jsonl`. |
| `words_found_pct` | 96 to 98% |
| Flagged values in `summary.json` | 7 to 15% of values |

The list behind `accepted_not_in_truth` is in `runs/isro-68/score.json`.

## 5. Make another test set

```sh
python3 tools/make_test_set.py ORIGINAL.pdf data/NAME --groups GROUPS.json --truth VERIFIED_DIR --name NAME.pdf
```

`GROUPS.json`: `{"kind_a": [1, 2], "kind_b": [10, 11]}`.

## 6. Change a setting

Edit `src/extraction_pipeline/config.py`. It holds every model name and value. Then:

```sh
.venv/bin/python -m unittest discover -s tests      # expected: OK
.venv/bin/extraction-pipeline check                 # expected: READY
```

## Notes

- `.env`, `data/` and `runs/` are never committed.
- The Cloudflare token expires on 25 December 2026. Put a new one in `.env` before then.
