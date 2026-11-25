# Model evaluation on Cloudflare Workers AI

Tests run on 25 November 2026 on the ISRO AITF contract bundle (910 scanned pages, no text layer). All images were 300 dpi grayscale PNG unless stated.

## 1. Image models available

The account's model search API listed 52 models. These take images:

| Model | Listed price (USD for each 1 million tokens) | Tested |
|---|---|---|
| `@cf/qwen/qwen3.8-27b` | $0.45 in, $3.20 out | yes |
| `@cf/cloudflare/clairic` | $0.10 in (from 1 December 2026: $0.24) | yes |
| `@cf/mistralai/mistral-small-3.1-24b-instruct` | $0.351 in, $0.555 out | yes |
| `@cf/google/gemma-4-26b-a4b-it` | $0.10 in, $0.30 out | yes |
| `@cf/meta/llama-4-scout-17b-16e-instruct` | $0.27 in, $0.85 out | no; third-vote candidate |
| `@cf/deepseek-ai/deepseek-v4.1-flash-1017` | $0.30 in, $1.20 out | no; third-vote candidate |
| `@cf/thinkingmachines/inkling-2-small` | $0.30 in, $1.00 out | no; third-vote candidate |
| `@cf/cloudflare/clairic-flash`, `clef`, `clef-flash`, `clef-omni` | $0.10, $0.24, $0.038, $0.15 in | no; same family as Clairic |
| `@cf/meta/llama-3.2-11b-vision-instruct`, `@cf/moondream/moondream3.1-9B-A2B`, `@cf/swiss-ai/apertus-v1.5-8b` | various | no |

No OCR model of the PaddleOCR kind is in the catalog.

## 2. Gold values: 91 values on 6 pages

The gold set comes from the Ferrock extraction test kit. All 91 typed values match our verified page transcription in `ferrock-extended-backend/data/isro-aitf/contract/pages/`. The pages are 5, 16, 325, 405, 407 and 191; page 191 is a table turned 90 degrees. Each model was asked for the same values with one prompt that requests a JSON object. Scoring compares critical tokens (`src/extraction_pipeline/tokens.py`).

| Model | Right | Seconds for each page | Neurons for 6 pages | Errors |
|---|---|---|---|---|
| Qwen3.8-27B | **91 of 91** | 17 to 47 | 3,389 | none |
| Mistral Small 3.1 | 86 of 91 | 7 to 13 | 620 | 123 read as 129; "480+/-10" written as "480+-10" four times |
| Clairic, fields named by row and column header | 85 of 91 | 2 to 5 | – | 58650 read as 59650 (the same on two runs); 2016-17 read as 2015-17; ₹ sign not given four times |
| Gemma 4 26B | 48 of 91 | 41 to 70 | 432 | 3 errors on page 405; no values for the turned table |

With Qwen and Clairic together, 85 values agree and all 85 are right. 6 values differ and would be flagged. No wrong value would be accepted.

## 3. Clairic findings

- **Field design decides accuracy.** On page 191, "column N counting from the left" gave 7 of 40 right, because the page is turned 90 degrees. Fields named by the printed column header gave 39 of 40.
- **Field design decides cost.** About 1,700 input tokens for each top-level field. The same 40 values cost 68,926 tokens as 40 text fields and 8,853 tokens as 4 object fields. One list field on another page cost 14,536 tokens.
- **Image size.** Every page cost 1,551 image tokens at both 150 and 300 dpi, so Clairic resizes the image. 300 dpi still gave a better result (39 against 38 of 40).
- **No positions.** For image input, `span` is null.
- **Confidence does not find errors.** The wrong 59650 had confidence 0.35, and the correct rows had 0.36 to 0.54. In the test-kit schema, correct values went down to 0.248 and wrong values up to 0.965.
- **Lists of plain text are rejected:** "structured items must be objects".
- **Text input against image input** (Schedule F milestones, PDF page 407): the OCR text from Google Document AI gave 10 of 25 values, and the page image gave 25 of 25 (9,505 tokens, about 86 Neurons).
- **Speed:** 2 to 5 seconds for each page.

## 4. Full-page transcription: 20 pages

Qwen and Mistral each wrote out 20 pages with different content: court cover, tender notice, Hindi page, brand table, drawing, turned table, formulas, Schedule F, bank guarantee, TDS certificate, Kannada letter, pre-bid queries, wide numeric table, signatures, auditor report and speckled financial statement. Each reading was compared with the verified transcription.

- Both readers finished 15 pages. On the other 5 (159, 447, 717, 743 and 870), the Cloudflare free daily limit stopped at least one reader.
- One Qwen reply (page 831) was valid except for a missing final `}`. The parser now closes such replies.

| On the 15 finished pages | Qwen | Mistral |
|---|---|---|
| Numbers, dates and amounts of the verified text that the reading has | 519 of 523 (99.2%) | 503 of 523 (96.2%) |
| Words of the verified text that the reading has | 98.3% | 94.8% |

- The tokens where Qwen and the verified text differ have these causes:
  - **Page 470:** Qwen has "clause 1.3", and the verified text has "1,3". Doubtful; not yet settled on the scan.
  - **Page 535:** Qwen has "13.1", and the verified text has "III.1.". Doubtful; not yet settled on the scan.
  - **Page 535:** the verified text has "Part 8". An earlier check on the scan found that it should be "Part B", so Qwen is right.
  - **Page 898:** "Erode - 638 001". The dash makes the tokeniser read the number as negative in one reading. This is not a reading error.
- Mistral as a second full-page reader caught 1 of Qwen's 5 gaps. It read both doubtful values the same as Qwen. About 60 of the 74 differences were Mistral errors, or page stamps that the two models put in different block types.
- Qwen cost: on average 8,826 input and 1,372 output tokens for each page, about $0.0084 and about 800 Neurons (median; 411 to 1,035). Time: median 62 seconds, up to 373 seconds on a dense page.

## 5. Coverage check with PaddleOCR

PP-OCRv5 was run on 11 of the 20 pages, and its words were compared with Qwen's saved transcription of the same pages. No Cloudflare calls were needed.

| | Server models | Small (mobile) models + page orientation |
|---|---|---|
| Peak memory | 10.3 GB | 2.2 to 3.3 GB |
| Time for each page | about 100 s | 11 to 22 s |
| Turned pages (191, 535) | not read | read, angle 270 found |

Flags on the 11 pages, small models:

| Rule | Words flagged |
|---|---|
| Exact word match | 53, nearly all OCR misspellings ("wlth", "thls", "faclity") |
| Final rules (numbers exact; words only when most of their line is missing; "not", "except", "shall" always) | **3** |

The 3 flags:

| Page | Flagged | What it is |
|---|---|---|
| 191 | 562 | The handwritten folio on the scan. Qwen wrote "395": a real Qwen error. |
| 14 | 290 | A number at the foot of the page, OCR score 0.99. It is in neither Qwen's text nor the verified transcription. |
| 405 | 201 | The table line cuts "2016-17". |

## 6. Qwen reasoning effort

Qwen3.8-27B reasons at effort `xhigh` by default. The same 5 verified pages (191, 405, 407, 5, 470) were written out at `low` and `medium` through the OpenAI SDK and compared with the saved `xhigh` readings.

| Effort | Numbers, dates and amounts of the verified text | Words | Seconds a page (median / slowest) |
|---|---|---|---|
| xhigh (model default) | 283 of 284 (99.6%) | 96.3% | 87 / 373 |
| **medium (chosen)** | 282 of 284 (99.3%) | 96.2% | **44 / 70** |
| low | 280 of 284 (98.6%) | 96.2% | 51 / 72 |

One run for each setting, so a difference of one value is within noise.

## 7. End-to-end run with the official SDKs (pages 191 and 405)

- Time: 125 s for both pages in parallel. Cost: $0.021.
- Values: 63. Accepted: 54. Flagged: 9.
- Wrong values accepted: **0**. All 54 accepted values match the verified transcription, except 8 page stamps and footers that the transcription leaves out and the scans show.

Flagged values:
- **Page 191, "50650" against "59650":** the scan has 58650. Both readers were wrong and different, so the value was flagged. The coverage check also reported 58650 as missing.
- **Page 191, folio "395":** Qwen was wrong. Clairic read 562, which the scan shows. Flagged.
- **Page 191:** 3 values that Clairic did not answer.
- **Page 405:** 3 values where Clairic dropped the ₹ sign.
- **Page 405:** Clairic read "2015-17" for "2016-17".

Findings:
- On page 405, the cut "201" in "2016-17".
- 36 printed pages are not in the PDF between PDF pages 191 and 405. The earlier test kit found the same gap.

## 8. Validation record

- All numbers in this file come from run outputs in `study/clairic-kit-check/` and `study/extraction-pipeline/test-run-20/` in the Nyayanidhi workspace. Those folders are not in this repository, because they hold client text.
- The 91 gold values were checked against the verified transcription by script: 91 of 91 match.
- The two Clairic errors on gold values were checked on the page image: 58650 is printed clearly, and in "2016-17" the table line cuts the "6".
- Not checked: Hindi and Kannada accuracy of Clairic; drawings and speckled pages with Clairic; the 5 pages that did not finish.
