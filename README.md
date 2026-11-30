# extraction-pipeline

Accurate extraction from scanned documents of any layout: contracts, tender bundles, court records.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/target-map-dark.svg">
  <img alt="The extraction pipeline from the request to the delivered page: ingest and triage, pre-processing and layout, tiered extraction, verification and reconciliation, persistence and audit" src="docs/figures/target-map-light.svg">
</picture>

This is the pipeline to build. Under each step, in green, is what it hands on; below that, why it matters for the rest of the run.

1. **Ingest and triage.** The backend asks for the pages of one part. The file is stored with its sha256, and a ledger gets one row for each page. A page is blank only when three signals are empty, and a blank page is still delivered.
2. **Pre-processing and layout.** Each page becomes one stored image, made upright before anything is cut. **Mistral OCR** reads it: the independent reading, the block boxes and the tables.
3. **Tiered extraction.** **Qwen3.8-27B** (Cloudflare Workers AI) writes out the page; a cut-off reply is cut again at a row gap, never used as a whole page. Every word and number Mistral saw must be in Qwen's text, or it is read again, or flagged. **Clairic** reads every value again without seeing Qwen's.
4. **Verification and reconciliation.** Each value is tied to its place on the page and checked: table shape, totals, figures and words, dates, PAN and TAN. Three readings that agree are accepted; a difference is cut out and read again, then **Clef** decides; anything else is flagged.
5. **Persistence and audit.** Each page goes to the backend in `page.schema.json` format with an evidence file, one page at a time. The run finishes only when every page is delivered, or failed with a reason.

A value is accepted only when independent readers agree and the checks pass. Nothing is guessed: everything else is flagged for a person. The code does not do all of this yet: see Status. [`docs/architecture.md`](docs/architecture.md) describes the code as it is today.

## Status

| Part | State |
|---|---|
| Page images, Qwen page reader, questions, Clairic, compare; amount and word, PAN and TAN, and date checks; page-number check; cut-off reply check | built; 77 tests, including offline tests of the Cloudflare and Mistral SDK clients |
| Coverage check and decision step (Mistral OCR) | built; on 4 test pages: 358 words checked, 1 recovered, 0 missing; 3 differences decided; 0 wrong accepted values |
| Zoom on a difference, third vote, totals, repeated values | not built; differences are flagged |
| End-to-end check (pages 191 and 405) | 63 values: 54 accepted, all right; 9 flagged; 0 wrong accepted; 125 s, $0.021 |
| Full test on 20 pages | ready to run (Workers Paid is active) |
| Running on Cloudflare (Containers, R2, Worker) | not built; see `docs/setup.md` |

## Quick start

```sh
brew install poppler python@3.11
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e .
cp .env.example .env                    # fill in CF_ACCOUNT_ID, CF_API_TOKEN and MISTRAL_API_KEY, never commit it
extraction-pipeline check               # prints READY when credentials, models, Poppler and Mistral OCR work
python3 extract.py FILE.pdf             # one command: every page, report at the end, results in runs/<file name>/
```

Results in `runs/FILE/`:
- `pages/NNNN.json` and `pages/NNNN.md`: each page;
- `values.jsonl`: every value with both readings;
- `flagged.jsonl`: what a person must decide;
- `summary.json`: counts and cost.

Tests: `python -m unittest discover -s tests`.

## Code

```
src/extraction_pipeline/
  config.py          every model name, prompt and value; prices; credentials
  cloudflare.py      Workers AI client
  render.py          pages to images, blank pages
  readers/
    page_reader.py   Qwen: whole page to JSON blocks
    ocr_reader.py    Mistral OCR (official SDK): the page read again, with block boxes and confidence
    value_reader.py  Clairic: answers to the questions
  coverage.py        text that Qwen left out
  questions.py       one question for each number, date and amount
  tokens.py          critical tokens
  compare.py         accepted / different / no answer
  checks.py          figures and words, PAN and TAN, dates
  pagecheck.py       printed page numbers in order
  pipeline.py        runs the stages for each page
  output.py          files and summary
  score.py           score against verified transcriptions
  cli.py             command line
```

## Documentation

**New user: read [`docs/usage.md`](docs/usage.md)** for step-by-step instructions.

`docs/README.md` lists every document. Read these first:
- `accuracy.md`: how the pipeline reaches 100% and loses no data;
- `setup.md`: Cloudflare services, subscription, install and run;
- `research/`: every model and service tested, with results.

Client documents and their extracted text are never committed.
