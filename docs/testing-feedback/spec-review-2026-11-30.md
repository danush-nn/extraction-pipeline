# Spec review against the acceptance plan, 30 November 2026

**Verdict: NO-GO for the README as the production spec.** The [README](../../README.md#extraction-pipeline) states outcomes ("three signals", "made upright", "tied to its place", "Clef decides") without the rules that make them true. In five places the code at commit `7d742a1` does the opposite of what the README says, and the measurements below show that these differences lose data. Building can continue against the [acceptance plan](README.md). The spec cannot be frozen for repeatable multi-volume runs until gaps 1 to 9 are written into it.

Reviewed: `README.md` and this folder's `README.md` at commit `040625b`. Code at `7d742a1`.

## How the measurements were made

- **Comparator:** `compare.compare` was called on the five pairs in the acceptance plan and on its two controls.
- **Blank pages and tables:** the pipeline runs `runs/vol-06`, `runs/vol-09` and `runs/vol-10` were compared page by page with the hand-corrected pages in `ferrock-extended-backend/data/isro-aitf/contract/volumes/` (vol-06, vol-09, vol-10). Those pages hold 288 corrected tables.
- **Mistral HTML tables:** Mistral OCR (`mistral-ocr-4-1`, `table_format="html"`, block confidence) was run at 300 dpi on all 243 pages that hold a corrected table.
- **Two-reader tests:** Qwen filled Mistral's table skeleton on 50 tables (48 usable). Qwen read 54 table crops as HTML on its own.
- The scripts and per-table results are in `study/table-extraction/` of the shared Nyayanidhi workspace.

## Gaps

### Gap 1: the agreement test accepts values with a different sign, decimal place, scale or identifier

- **Source:** acceptance plan, "Baseline evidence" and T14 → README step 4, "Three readings that agree are accepted".
- **Failure trace:**
  1. Qwen reads `1.50` and Clairic reads `15.0`; or `-10` and `10`; or `(100)` and `100`; or `00123` and `123`; or `ABCDE1234F` and `ZZZZZ1234Z`.
  2. `compare.compare` falls back to "same digits with the same units" (`compare.py:28`) and returns `accepted`. All five reproduced on 30 November. The controls `4500`/`4501` and `10 kg`/`10 days` return `different`.
  3. The value is finalized with no flag.
- **Production impact:** a silent wrong final value: an amount ten times off, a reversed sign, a wrong PAN.
- **Required spec fix:**
  - Agreement depends on the field type, and there is no digits-only fallback.
  - **Numbers:** sign, decimal position and scale must be equal. Only grouping may differ (Indian or Western commas, spaces).
  - **Identifiers:** every character must be equal, leading zeros included.
  - **Text:** critical tokens plus exact characters.
  - Anything else is `RETRY_ESCALATE`.
  - The five pairs become fixed regression tests.

### Gap 2: faint pages are dropped as blank before any reader sees them

- **Source:** T03, and the note under Stage 1 → README step 1, "A page is blank only when three signals are empty".
- **Failure trace:**
  1. `pipeline.process_page` computes the ink share at 30 dpi.
  2. A page under 0.2% ink becomes `blank`, is never read, and counts as handled (`pipeline.py:237-241`).
- **Measured:** 238 pages with real content were marked blank across volumes 6, 9 and 10 (38, 74 and 126 per volume). Their ink share was between 0.0001 and 0.002. They hold 71 of the 288 corrected tables. PDF page 27 of volume 9 is printed page 4982, a full page of text.
- **Production impact:** whole pages lost without a trace, about 1 page in 10 in these volumes.
- **Required spec fix:**
  - Name the three signals: ink share, the PDF's text layer, Mistral's text.
  - A page is blank only when all three are empty.
  - A missing or failed signal can never confirm blank.
  - Set the ink threshold from the 238 lost pages.
  - Every requested page is scored, blank ones included.

### Gap 3: the accuracy figures in the README come from a scorer that cannot fail

- **Source:** acceptance plan, "Current scope of proof" and build step 1 → README Status ("54 accepted, all right", "0 wrong accepted values").
- **Failure trace:**
  1. `score.py:59` skips every page that is not `read`, so false blanks and failed pages are never scored.
  2. `score.py:86` counts an accepted value as correct when its digits appear anywhere on the verified page.
  3. A swapped cell, a value in the wrong row or a dropped page all score as correct.
- **Production impact:** a release can pass while blind to the failures that matter, including the 238 lost pages.
- **Required spec fix:**
  - The scorer starts from the list of requested pages and checks each value at its own place (field, row, column).
  - It must fail, each for its own reason, on these seeded faults: a false blank, a missing page, a deleted row, swapped cells, a duplicate overlap row, a changed sign.
  - The accuracy claims in Status stay out of the README until that scorer exists.

### Gap 4: pages are no longer turned upright, but the README says they are

- **Source:** T05 and T06; page 717 in [rca-isro-68.md](../research/rca-isro-68.md), a sideways table with 27 values omitted → README step 2, "made upright before anything is cut".
- **Failure trace:**
  1. Commit `7d742a1` removed the PaddleOCR angle step. Only the PDF's own rotation is applied now.
  2. A physically rotated scan goes to Qwen sideways.
  3. If the reply is cut off, `_split` cuts horizontally across what are really columns.
  4. Cells and their headers come apart.
- **Production impact:** table structure is corrupted, and omissions can go unflagged.
- **Required spec fix:**
  - An orientation gate with a pass mark measured on the 68 test pages and on volume 9. The proposal is Clef, asked twice, both answers 0.70 or more; Clef has never been tested on this question.
  - A page whose turn is not settled may be read whole, but is never cut along a direction, and none of its values is accepted automatically.

### Gap 5: splitting and rejoining are not defined, and the code cuts at the midpoint

- **Source:** T06, T07, and the note under Stages 2–3 → README step 3, "a cut-off reply is cut again at a row gap".
- **Failure trace:**
  1. `pipeline._split` cuts at half the height with 6% overlap.
  2. It appends both halves, so overlapping rows are duplicated.
  3. If either half fails, it returns `None` (`pipeline.py:84-85`), throwing away the half that was read and failing the whole page.
- **Measured:** 10 of 64 whole-table reads by Qwen failed or were cut off on large tables.
- **Production impact:**
  - Duplicate rows are passed on as real.
  - A line or table row can be cut in two.
  - Whole pages fail because of one bad half.
- **Required spec fix:**
  - Cut only at a safe line: a white gap between layout blocks, or between table rows, found from the ink profile.
  - A table with no safe gap gets its unread region marked, and the rest is kept.
  - Rejoin by position on the page: remove overlap duplicates, keep rows that are really printed twice.
  - Keep the parts that were read when one part fails.
  - Limit splits while a service is throttling (T19).

### Gap 6: values in tables are "confirmed" against a box the size of the whole table

- **Source:** T15, and the wrong-place decision in [rca-isro-68-t2.md](../research/rca-isro-68-t2.md) → README step 4, "Each value is tied to its place on the page".
- **Failure trace:**
  1. Mistral gives boxes for whole blocks.
  2. In the 4-page run of 30 November, a table cell received the whole table's box `[233, 1106, 1964, 2795]`.
  3. `decide.find_on_page` matches the value's digits anywhere in that box.
  4. Swapped rate and quantity, or digits from a footer, still "confirm" the value.
- **Measured on the 288 hand-corrected tables:**

  | | Tables fully right | Cells exactly right | Tables with multi-row headers: right shape |
  |---|---|---|---|
  | Current pipeline (Qwen) | 81 | 63.5% | 16 of 48 |
  | Mistral HTML, 300 dpi | 78 | 76.0% | 25 of 54 |

  - Where the shape matched, Qwen read 94.8% of cells right and Mistral 90.6%.
  - Mistral was better at structure: merged cells in the right places in 137 of 240 tables.
- **Two-reader tests:**
  - **Cells:** Qwen filled Mistral's skeleton without seeing Mistral's text. On 48 tables (2,193 cells), the two agreed on 2,084 cells, and 2,076 of those were right. The other 5% of cells disagreed and need escalation.
  - **Structure:** Qwen read 54 tables on its own. Where its structure agreed with Mistral's, it was right in 44 of 45 tables. Where they disagreed, neither was right in 8 of 9.
- **Production impact:** wrong table shapes and cells, which today are corrected by hand after every run.
- **Required spec fix:** a table stage.
  - Two independent structure readings: Mistral HTML with merged cells, and Qwen reading the table crop on its own.
  - The structure is accepted only when the two agree. Otherwise the table is cut at row gaps and read again once; if they still disagree, the table is flagged with both renderings.
  - Qwen fills the agreed skeleton cell by cell without seeing Mistral's text.
  - A cell is accepted only when both readings agree at the same row and column; otherwise it is escalated or flagged.
  - A block-sized box never confirms a single cell.

### Gap 7: unreadable evidence can still produce a confident automatic decision

- **Source:** T16 (the obscured date on page 447, the stamped date in the RCA) → README step 4, "Clef decides; anything else is flagged".
- **Failure trace:** a faded or stamped digit is read with confidence by two readers, or by Clef, and is finalized.
- **Measured:** 8 of 2,193 cells were agreed on by both readers yet wrong. In 4 of those 8, the hand-corrected page marks the cell `[illegible]`, and both readers gave a confident value anyway.
- **Production impact:** a wrong value finalized without a flag on text nobody can read.
- **Required spec fix:**
  - Values in stamp, handwriting or low-confidence blocks never auto-accept. Mistral's block confidence is now available (`confidence_scores_granularity="block"`).
  - A "cannot be read" choice, or any reading containing `[illegible]`, always goes to review.
  - Clef decisions are scored separately from plain agreements, and stay off for any document class without evidence.

### Gap 8: recovery, idempotent delivery and the finish contract are not in the spec

- **Source:** T21, T22, T23, and the note under Stages 3–5 → README step 5 (one sentence).
- **Failure trace:**
  - **Crash between writes:** `save_page` writes the page file and the values file separately (`pipeline.py:288-295`). A crash between them leaves half a page on disk.
  - **Resume:** a resumed run demotes values that were already confirmed, because the page images are no longer there (`decide.py:234`).
  - **Delivery:** there is no ledger, no backend callback, and no handling of `422` or `409`.
  - **Finish:** the backend answers HTTP 200 with status `failed` when the structure (call 17) was not sent, and nothing in this design sends it.
- **Production impact:**
  - A multi-volume run cannot resume safely.
  - Pages can be delivered twice.
  - Every run ends `failed` at the backend.
- **Required spec fix:**
  - Checkpoint each stage, keyed by a hash of its input and the settings version; write files atomically.
  - Keep page images in the run store, so a resumed run crops the same pixels.
  - Keep a per-page ledger and a dead-letter handler.
  - Make delivery idempotent: store the `422` reason; stop the run on `409`.
  - Name who builds and sends the structure, and when a run counts as successful.

### Gap 9: no operating budget or concurrency for multi-volume runs

- **Source:** release criterion "Speed", T19, T24 → the README has no section on throughput, concurrency, quota or cost.
- **Failure trace:**
  - Throttling (429s) while pages are being split multiplies the number of requests.
  - The daily-quota stop fails all remaining pages, and nothing resumes them.
- **Measured:** whole-table Qwen reads ran at 64 tables in about 45 minutes, 8 at a time, with 10 of 64 calls failed or cut off.
- **Production impact:** batches fail or overrun with no defined limit.
- **Required spec fix:**
  - Record the page-time budget (p50 and p95), the number of concurrent runs, the request limits of each service, and reviewer capacity.
  - A quota stop pauses pages; it does not fail them.
  - Splits are limited while throttled.
  - Speed is reported separately for ordinary pages, dense tables and escalations.

## Closure of the acceptance plan's findings

**Resolved in the README spec:** none completely. The README states the right intent for the hash, the ledger and three-signal blank, but not the rules (gap 2).

**Patched in code, not verified, and not in the README:**
- **Clairic seeing the candidate value** (13 values in the RCA, T11): commit `f5bf7f5` hides digits in questions and field instructions. It has not been measured again, and the whole outbound request has not been inspected as T11 requires.
- **Cut-off replies** (T12): a reply without a finish reason is rejected. But `page_reader.parse_blocks` still repairs early-ending replies by adding closing brackets, so a reply that stopped early can pass as complete.
- **Coverage on Mistral:** shown on 4 pages only. Omissions both readers share are not measured (T10).

**Still open:**
- Comparator mismatches (T14, gap 1).
- False blanks (T03, gap 2).
- The scorer (build step 1, gap 3).
- Page 717 and orientation (T05, gap 4).
- Safe split and rejoin (T06, T07, gap 5).
- Wrong-place decisions and table cell identity (T15, gap 6).
- Stamped and obscured values (T16, gap 7).
- Text-layer conflicts (T04).
- Reading order, forms and marks (T08).
- Script and language scope (T13).
- Totals, subtotals and valid-but-wrong values (T17): totals are not built.
- Cross-page checks (T18): the page-order check still fires falsely around blank pages, in 267 of 302 page-order findings in volumes 6, 9 and 10.
- Dependency failure, recovery, delivery and load (T19 to T24, gaps 8 and 9).
- All four "Decisions to close during planning".
