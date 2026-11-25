# extraction-pipeline

Accurate extraction from scanned documents of any layout: contracts, tender bundles, court records.

![Pipeline flow](docs/figures/pipeline-flow.svg)

1. Each page becomes a 300 dpi image.
2. **Qwen3.8-27B** (Cloudflare Workers AI) writes out the whole page: headings, text, every table row, stamps.
3. **PaddleOCR** (PP-OCRv5) lists every word on the page. A word that Qwen left out is read again, then flagged.
4. Code turns every number, date and amount into a question, without the value.
5. **Clairic** (Cloudflare Workers AI) answers each question from the image, without seeing Qwen's answer.
6. Code compares the two answers: same → accepted; different → flagged.
7. Code checks every accepted value: the amount in figures equals the amount in words, PAN and TAN have the right format, dates are real.

A value is accepted only when two different model families agree and the checks pass. Nothing is guessed: everything else is flagged for a person. Open [`docs/pipeline.html`](docs/pipeline.html) for the full picture.

## Status

| Part | State |
|---|---|
| Steps 1 to 6, amount and word, PAN and TAN, and date checks, page-number check, cut-off reply check | built; 40 tests, including offline tests of both Cloudflare SDK clients |
| Coverage check (PaddleOCR) | built and tested on 11 pages: 3 flags, one a real Qwen error |
| Zoom on a difference, third vote, totals, repeated values | not built; differences are flagged |
| End-to-end check (pages 191 and 405) | 63 values: 54 accepted, all right; 9 flagged; 0 wrong accepted; 125 s, $0.021 |
| Full test on 20 pages | ready to run (Workers Paid is active) |
| Running on Cloudflare (Containers, R2, Worker) | not built; see `docs/setup.md` |

## Quick start

```sh
brew install poppler python@3.11
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e .                        # add '.[ocr]' for the PaddleOCR coverage check
cp .env.example .env                    # fill in CF_ACCOUNT_ID and CF_API_TOKEN, never commit it
extraction-pipeline check               # prints READY when credentials, models, Poppler and PaddleOCR work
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
    value_reader.py  Clairic: answers to the questions
  coverage.py        PaddleOCR: text that Qwen left out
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
