# Check of the Ferrock extraction test kit

Date: 25 November 2026. Written in ASD-STE100 style.

The kit is the Ferrock extraction test kit (report of 24 November 2026), kept outside this repository. This check ran the kit's own scorers, compared its gold values with our verified transcription, and ran its Clairic step 1. It also tested three other vision models on Cloudflare Workers AI as second readers.

## 1. Answer

1. The kit's numbers are correct.
2. The kit's gold values are correct.
3. The kit's check parts are useful. Keep them: the page-number check, the gold set, the scorer, the accept rule and the validators.
4. The kit's reader parts are too much for now. Cloudflare models replace the self-hosted GPU readers, the layout models, the Hindi model, Reader D and Jev.
5. Do not use Clairic alone:
   - It made the same digit error on two runs.
   - Its confidence does not separate right values from wrong values.
6. Qwen3.8-27B on Cloudflare read all 91 typed gold values correctly. Clairic is a cheap second reader for named fields.

## 2. Kit numbers (run on the kit's saved outputs)

| Kit claim | Result of this check |
|---|---|
| Reader A (MiniCPM-OCR) 113 of 114 exact | 113 of 114 |
| Reader B (PaddleOCR-VL) 106 of 113 exact | 106 of 113 (5 amounts in Devanagari digits, 2 wrong) |
| A and B agree on 84 of 91, all 84 right | 84 agree, 0 wrong, 7 sent to a second reading |
| Cell by cell: A 21 of 21, B 15 of 21 (6 without the ₹ sign) | Same |
| 42 stamped pages are not in the PDF, in 4 gaps | 42 in 4 gaps (2, 2, 36, 2) |

## 3. Kit gold against our verified transcription

- 91 of 91 typed gold values are in `ferrock-extended-backend/data/isro-aitf/contract/pages/` for the same page.
- The other 23 gold items are the blank cells of one column on page 83.

## 4. Clairic on the kit gold (7 pages, 300 dpi)

| | Kit schema (column numbers) | Fields named by column headers on page 191 |
|---|---|---|
| Exact | 76 of 114 | 108 of 114 |
| Right value, ₹ sign not given | 4 | 4 |
| Wrong value | 34 (33 on page 191) | 2 |
| Invented value | 0 | 0 |
| Omitted | 0 | 0 |

Wrong values:
- **Page 191 (stamp 1215), AHU 15 to AHU 16, supply air:**
  - 58650 was read as 59650.
  - Two runs gave the same error.
  - Confidence 0.35. The correct rows had 0.36 to 0.54.
- **Page 405 (stamp 1465), schedule of rates:**
  - "2016-17" was read as "2015-17".
  - The table line cuts the "6".
  - Reader A also read this value wrong.

Kit pass marks for Clairic:
- **At least 113 of 114 exact:** fail (108).
- **133.00 on stamps 1025, 1036 and 1349:** pass.
- **Zero invented values on stamp 1107:** pass.
- **23 rows returned on stamp 1107:** fail. Clairic returned an empty list for a blank column. The meaning is correct.
- **Confidence as a gate:** fail. Correct values had confidence from 0.248. Wrong values had confidence up to 0.965.

Page 191 is turned 90 degrees on the scan. The kit asks for "column N counting from the left", and Clairic fails on this page with that schema. With fields named by the printed column headers, it read 39 of 40 values correctly.

## 5. Clairic cost and speed

- **Time:** 2 to 5 seconds for each page.
- **Image cost:**
  - Every page cost 1,551 image tokens at both 150 and 300 dpi, so Clairic resizes all pages.
  - On page 191, 300 dpi gave 39 of 40 and 150 dpi gave 38 of 40. Use 300 dpi; it costs no more.
- **Field cost:**
  - Each top-level field costs about 1,700 input tokens.
  - Group values into object fields. Page 191 with 40 text fields used 68,926 tokens. The same 40 values in 4 object fields used 8,853 tokens.
- **List fields cost more:** one list field on page 83 used 14,536 tokens.
- **Positions:** for image input, `span` is null. Clairic gives no position on the page.

## 6. Kit claims about Clairic

| Kit claim | Result |
|---|---|
| Each text field takes a pass, and each pass bills the image again | Partly wrong. Cost follows the number of top-level fields, not passes. Page 191 used 144 passes for 8,853 tokens. |
| No positions for image input | Correct. `span` is null. |
| 150 dpi is too low | Clairic resizes the image, but 300 dpi was a little better (39 against 38 of 40). |
| Confidence has no calibration | Correct. Confidence does not find errors. |
| `run_clairic.py` is not tested | It works for text fields. It fails for the blank-column list: Clairic requires object items in a list ("structured items must be objects"). Fix: `items: {"type": "object", "properties": {"value": {"type": "text"}}}`. |

## 7. Other Cloudflare vision models as second reader

Six gold pages (5, 16, 325, 405, 407 and 191), 91 typed values, 300 dpi, one prompt that asks for a JSON object with the same keys.

| Model | Right | Seconds for each page | Neurons for 6 pages | Errors |
|---|---|---|---|---|
| `@cf/qwen/qwen3.8-27b` | 91 of 91 | 17 to 47 | 3,389 | none |
| `@cf/mistralai/mistral-small-3.1-24b-instruct` | 86 of 91 | 7 to 13 | 620 | 123 read as 129; "480+/-10" written as "480+-10" four times |
| `@cf/google/gemma-4-26b-a4b-it` | 48 of 91 | 41 to 70 | 432 | 3 on page 405; no values for the turned table on page 191 |



## 8. Which kit parts to keep

| Part | Decision | Reason |
|---|---|---|
| Page render, page profile, page-number continuity | Keep | Runs on the CPU at no cost. It found 42 pages that are not in the PDF; no reader model can see that. |
| Gold set, `score_gold.py`, `critical_tokens` | Keep | Use them to test each model or schema change. |
| `reconcile.decide`, validators | Keep | Clairic repeats its own errors, and confidence does not find them. Two different readers and code are necessary. |
| Provenance tables | Keep | They store each value with its readings and decision. |
| MiniCPM-OCR and PaddleOCR-VL on your own GPU, vLLM and llama.cpp | Stop for now | Cloudflare models do this work without a GPU. |
| Table grid and cell anchor | Use only for disputed cells and source boxes | Cloudflare readers give no positions. |
| dots.mocr, Qwen as Reader D, Jev | Stop for now | Not tested. Add only if Hindi or review work needs them. |
| Flowchart scripts | Not part of the pipeline | Drawings only. |

## 9. Limits of this check

- 7 pages and 114 items. The gold set has one keyer, but all 91 typed values match our verified transcription.
- No Hindi page, drawing or speckled page was in this Clairic test.
- Clairic is a preview model. Its results can change.
- Clairic's price increases on 1 December 2026, from $0.10 to $0.24 for each 1 million input tokens.

## Where the run outputs are

The Clairic responses, second-reader answers and helper scripts are in `study/clairic-kit-check/` in the Nyayanidhi workspace. They are not in this repository, because they hold client text.
