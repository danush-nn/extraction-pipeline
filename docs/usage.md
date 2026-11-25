# How to use the extraction pipeline

Written in ASD-STE100 style.

## A. Before you start (one time only)

1. Open the Terminal app.
2. Go to the pipeline folder:
   ```
   cd ~/nyayanidhi/extraction-pipeline
   ```
3. Make sure that the file `.env` is in this folder. It holds the Cloudflare credentials.
4. Do not share `.env`. Do not put it in Git.

## B. Check that the pipeline is ready

1. Type this command:
   ```
   .venv/bin/extraction-pipeline check
   ```
2. Read the last line.
3. If the last line is `READY`, go to part C.
4. If a line starts with `NOT OK`, find the item on that line in this table:

   | Item | Do this |
   |---|---|
   | `credentials` | Make sure that `.env` has `CF_ACCOUNT_ID` and `CF_API_TOKEN`. |
   | `page reader` or `value reader` | Make sure that the token is not expired. Make sure that Workers Paid is active. |
   | `PaddleOCR` | Type `.venv/bin/pip install -e '.[ocr]'`. |
   | `pdftoppm` or `pdfinfo` | Type `brew install poppler`. |

5. Do the check again until the last line is `READY`.

## C. Extract a document

1. Find the full path of the PDF. Example: `~/Documents/contract.pdf`.
2. Try 5 pages first:
   ```
   .venv/bin/extraction-pipeline run ~/Documents/contract.pdf --out runs/contract --pages 1-5
   ```
3. Look at the results of the 5 pages (part E).
4. Then extract all pages:
   ```
   caffeinate -i .venv/bin/extraction-pipeline run ~/Documents/contract.pdf --out runs/contract
   ```
   `caffeinate -i` keeps the Mac awake until the command stops.
5. Use a new `--out` folder name for each document.
6. Keep the Terminal window open until the command stops.
7. The screen shows one line for each page, for example:
   `page 405: read; values 9/13 accepted; findings 1`
8. At the end, the screen shows a summary with the cost.

Page selection:

| You want | Type |
|---|---|
| Pages 1 to 20 | `--pages 1-20` |
| Pages 5, 9 and 12 | `--pages 5,9,12` |
| Pages 1 to 10 and page 50 | `--pages 1-10,50` |
| All pages | no `--pages` |

Time and cost (estimate): about $0.01 for each page. The pipeline reads 6 pages at the same time. The text check (PaddleOCR) reads one page at a time, so 910 pages take about 4 hours.

## D. If the run stops

1. A run can stop for these causes: no network, a Cloudflare problem, or a Mac that went to sleep.
2. Type the same command again. Add `--resume`:
   ```
   caffeinate -i .venv/bin/extraction-pipeline run ~/Documents/contract.pdf --out runs/contract --resume
   ```
3. The pipeline keeps the pages that are done. It reads only the other pages.
4. Do not change the `--out` folder name when you resume.

## E. Read the results

All results are in the `--out` folder, for example `runs/contract/`.

| File | Content | Open it |
|---|---|---|
| `summary.json` | Counts, cost, failed pages | first |
| `flagged.jsonl` | Values and problems that a person must check | second |
| `pages/0405.md` | The text of PDF page 405, easy to read | to read a page |
| `pages/0405.json` | The same page as data | for software |
| `values.jsonl` | Every number, date and amount, with both readings | for the full list |

1. Open `summary.json`.
2. Make sure that `failed_pages` is empty. If it is not empty, do part D.
3. Open `flagged.jsonl`. Each line is one item to check (part F).
4. To read a page, open `pages/NNNN.md`. NNNN is the PDF page number with 4 digits, for example `0405`.

## F. Check a flagged item

Each line of `flagged.jsonl` has a `type`.

For `"type": "value"`:

1. Find the PDF page number in `page`.
2. Find the place on the page in `where`.
3. Compare `page_reader` (Qwen's value) with `value_reader` (Clairic's value).
4. Open the PDF at that page. Read the value on the scan.
5. Write down the correct value.

| `status` | Meaning |
|---|---|
| `different` | Qwen and Clairic read different values. |
| `no_answer` | Clairic gave no value. |
| `illegible` | Qwen could not read the value. |
| `check_failed` | The readers agree, but a code check failed (for example, the amount in figures is not the amount in words). |

For `"type": "finding"`:

| `kind` | Meaning |
|---|---|
| `text_not_in_output` | The OCR found a word that is not in the page text. Read that area on the scan. |
| `amount_words_mismatch` | An amount in figures is not equal to the same amount in words. |
| `pan_format`, `tan_format` | A PAN or TAN does not have the correct format. |
| `invalid_date` | A date is not a calendar date. |
| `pages_not_in_pdf` | The printed page numbers jump. Some pages are not in the PDF. |
| `page_order` | The printed page numbers go back. |

## G. Measure accuracy (only with verified pages)

1. Get a folder with verified page transcriptions: one `NNNN.json` file for each page, in the same block format.
2. Type:
   ```
   .venv/bin/extraction-pipeline score runs/contract --truth PATH/TO/VERIFIED/PAGES
   ```
3. Read `critical_found_pct` and `words_found_pct`. Higher is better.
4. Read `accepted_not_in_truth`. It counts accepted values that are not on the verified page. Check each one on the scan: it is a wrong value, or text that the verified transcription left out (for example a page stamp).

## G2. Make a focused test set

1. Write a JSON file that lists the pages for each kind of content:
   ```
   {"T_schedule_f": [405, 407], "B_approved_makes": [149, 150, 151]}
   ```
2. Type:
   ```
   python3 tools/make_test_set.py ORIGINAL.pdf data/MY-TEST --groups GROUPS.json --truth VERIFIED_PAGES_DIR --name my-test.pdf
   ```
3. The tool writes a small PDF, a page map (test page → original page → kind) and the verified pages, numbered to match.
4. Run the pipeline on the small PDF (part C), then score it (part G) with `--truth data/MY-TEST/truth`.
5. In `score.json`, check `accepted_not_in_truth` first. Check each listed value on the scan.
6. Keep `data/` out of Git. It holds client material.

The ISRO test set of 68 pages (19 kinds of content, the same pages as the Sarvam trial) is in `data/isro-68/`. Its README has the commands.

## H. Change a setting

1. Open `src/extraction_pipeline/config.py`.
2. Change one value. Examples: `workers`, `page_reader_reasoning_effort`, `dpi`, `page_label_pattern`.
3. Do part B again.
4. Run the tests:
   ```
   .venv/bin/python -m unittest discover -s tests
   ```
5. Do not write model names or fixed values in other files.

Options for test runs only: `--no-coverage` skips the PaddleOCR text check, and `--no-values` skips the Clairic check. Do not use them for final work, because they remove safety checks.

## I. Rules

1. Do not put `.env`, PDF files or the `runs/` folder in Git. Git ignores them.
2. Do not share results outside the company. They contain client text.
3. Before 25 December 2026, make a new Cloudflare API token from the "Workers AI" template. Put it in `.env`.
4. Keep the Cloudflare Workers Paid plan active.
