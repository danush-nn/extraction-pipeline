# Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/target-map-dark.svg">
  <img alt="The extraction pipeline to build, from the request to the delivered page" src="figures/target-map-light.svg">
</picture>

The figure is the pipeline to build. The rest of this page is the code as it is today.

## Modules

All code is in `src/extraction_pipeline/`. Each stage is one module, and the stages pass plain data (see `models.py`).

| Module | Stage | What it does |
|---|---|---|
| `config.py` | – | The only place for model names, prompts, question wording, endpoints, limits, thresholds and prices. Every module receives `Settings` from here; a unit test checks that no model name or endpoint is written anywhere else. |
| `cloudflare.py` | – | Workers AI through the official SDKs: the OpenAI Python SDK on Cloudflare's OpenAI-compatible endpoint for the page reader, the Cloudflare Python SDK (`client.post` on the model-run path) for Clairic. The SDKs time out and retry 408, 429 and 5xx with backoff; a daily-quota refusal stops the run. |
| `render.py` | 1 | Page count, page size, 300 dpi grayscale PNG (pdftoppm), crops, ink share for blank pages |
| `readers/page_reader.py` | 2 | Qwen prompt, reply parsing (a reply that only lacks its closing brackets is closed), cut-off detection |
| `readers/ocr_reader.py` | 3 | Mistral OCR: reads the page image; each line of its reply with the box of its block |
| `coverage.py` | 3 | OCR words and numbers not in the page text, crop regions to read again |
| `questions.py` | 4 | One question for each number, date and amount, without the value: table row and column header, or the sentence with the value replaced by `___`, or for a lone number the text before it |
| `readers/value_reader.py` | 5 | Groups questions into Clairic object fields and reads the answers |
| `tokens.py` | 6 | Critical tokens (from the Ferrock extraction test kit) |
| `compare.py` | 6 | accepted / different / no_answer |
| `checks.py` | 9 | Amount in figures = amount in words (Indian numbering), PAN and TAN format, calendar dates |
| `pagecheck.py` | page check | Printed page labels and gaps between them |
| `pipeline.py` | all | Runs the stages for each page in parallel, records failures, resumes a run |
| `output.py` | 10 | Page JSON and Markdown, `values.jsonl`, `flagged.jsonl`, `summary.json`, cost estimate |
| `score.py` | – | Scores a run against verified page transcriptions |
| `cli.py` | – | `extraction-pipeline run` and `extraction-pipeline score` |

Not built yet: step 7 (zoom on a difference), step 8 (third vote), and the totals and repeated-value checks of step 9. Until they exist, a difference is flagged.

## Data between the stages

A page is a list of **blocks**, as the page reader writes them:

```json
{"type": "heading", "text": "SCHEDULE 'F' - REFERENCE TO GENERAL CONDITIONS OF CONTRACT"}
{"type": "text", "text": "..."}
{"type": "table", "rows": [["S. No", "Item", "Quantity"], ["1", "Unit A", "61200"]]}
{"type": "mark", "text": "Page No: 1025"}
{"type": "recovered", "text": "...", "box": [x, y, w, h]}
```

`recovered` blocks are added by the coverage check. `part: "top" | "bottom"` is added when a cut-off page was read in two halves.

A **question** (`models.Question`) carries the instructions for Clairic and the page reader's value, which is never sent. Questions are grouped into Clairic **object fields** of up to 20 properties, because Clairic bills about one image pass for each top-level field. Clairic rejects lists of plain text, so only objects are used.

## Output files

| File | Content |
|---|---|
| `pages/NNNN.json` | Page status, printed page label, notes, blocks |
| `pages/NNNN.md` | The same page as readable Markdown |
| `pages/NNNN.values.json` | The page's values, findings and usage (also used to resume a run) |
| `pages/NNNN.ocr.json` | Mistral OCR's lines (text, block box), and the comparison with the page text: words checked, missing before the re-read, recovered, still missing |
| `values.jsonl` | Every value: page, location, page reader value, value reader answer, status, checks |
| `flagged.jsonl` | Every value that is not accepted, and every finding (failed check, text not in the output, pages not in the PDF) |
| `summary.json` | Counts by status, findings by kind, which stages ran, Mistral OCR totals (`coverage`), token use, cost estimate, failed pages |

Value status: `accepted`, `different`, `no_answer`, `illegible` (the page reader wrote `[illegible]`), `check_failed`.

## Failure handling

| Failure | What happens |
|---|---|
| Not a PDF, damaged, or password-protected | `extract` stops before it starts: "Not started: cannot open ...", exit code 2. |
| `--pages` outside the PDF | "Not started", exit code 2. |
| Another run is writing to the same output folder | "Not started: another run (process N) is writing to ..."; a lock left by a finished run is taken over. |
| Cloudflare daily limit (free plan) | The run stops reading; pages not read are `failed`. The same command continues later. |
| Timeout, rate limit or server error | The SDK retries (3 attempts in total). If the whole page still fails, it is read in halves, then quarters. |
| Reply cut off, or not valid JSON | The page is read in halves, then quarters (`page_split_max_depth`). |
| Page larger than A3 | Read at a lower dpi so that its longer side is at most 4963 px; Clairic gets a copy of at most 3508 px or 4 MiB. |
| Clairic fails on a page | The page text is kept; its values are `no_answer` (flagged) and a `value_check_failed` finding is written. |
| Mistral OCR fails on a page after 4 tries | The page text is kept; a `coverage_check_failed` finding is written. |
| No Mistral key | The coverage check does not run; the summary and the report say so. |
| Any other error on one page | Only that page is `failed`; the run goes on. The traceback is in `pages/NNNN.error.txt`. |
| Pages still failed at the end | `extract` reads them once more by itself, then reports. Run the same command again to retry. |
| A check fails | The finding goes to `flagged.jsonl`. Values involved become `check_failed`. Nothing is changed. |
| Blank page | Logged as `blank` and not read. |

Exit code: 0 when every page was read, 1 when a page failed, 2 when the run did not start.
