# Plan: correct accepted values, no lost data, shorter run time

Date: 25 November 2026. Basis: the ISRO 68-page run (`runs/isro-68`), its score against the verified text, and five tests on the failed cases. Every number in this plan comes from those outputs.

## 1. Where the pipeline is now

| Measure | Result on the 68 pages |
|---|---|
| Pages | 65 read, 3 blank, 0 failed |
| Verified numbers, dates and amounts found | 3,665 of 3,856 (95.05%) |
| Verified words found | 95.32% |
| Values | 1,555: 1,142 accepted, 413 flagged (26.6%) |
| Accepted values that differ from the verified text | 5 found: 3 probably wrong, 2 not settled |
| Time | 39.3 minutes (35 seconds for each page) |
| Cost | $0.84 |

## 2. Root causes

Each cause has its evidence. "Tested" means that a test in this session confirmed or refuted it.

### A. Wrong values that are accepted

| # | Root cause | Evidence |
|---|---|---|
| A1 | The readers look at the same degraded print, so their agreement is not proof. | 5 accepted values differ from the verified text. In 4 of them, Qwen, Clairic and PaddleOCR gave the same digits. |
| A2 | Clairic sees each page as a small image: 1,551 image tokens for every page, at 150 and at 300 dpi. That is about 1,056 × 1,504 pixels for an A4 page. It cannot read small print on a full page, but it still answers. | 113 flags where Qwen agrees with the verified text and Clairic does not (69 on the speckled financial pages). 34 flags where Clairic read a different cell. 67 values with no answer. |
| A3 | The code checks examine few kinds of value. There is no check of repeated values and no arithmetic check. | The ISRO fax number is "25084155" in 4 places and "26084155" in 1 place (page 27). Page 512 has "24618460" and "24818480" for the same number. No check compared them. |

Test of "read the value again from a 600 dpi crop" (tested, partly refuted):

| Page | Full-page reading | Qwen from the crop | Clairic from the crop | Verified text |
|---|---|---|---|---|
| 27 | 26084155 | 25084153 | 25084155 | 25084155 |
| 447 | 01-11-2015 | 06-11-2015 | no answer | 06-11-2015 |
| 156 | 2279651 | 2273651 | no answer | 2273651 |
| 469 | 25259080 | 25259080 (two times) | 25259080 | 25259060 |
| 512 | 24818480 | 24818480 (two times) | no answer | 24618460 |

- A crop changed Qwen's reading in 3 of 5 cases, so a crop reading is useful as one more opinion.
- A crop does not make the reading correct each time. Clairic gave no answer for 3 of 5 small crops.
- For pages 469 and 512, all machine readings agree and they differ from the verified text. The print is degraded. A person must settle these two values.

### B. Lost data

| # | Root cause | Evidence |
|---|---|---|
| B1 | A long reply that is not streamed gets a time-out from Cloudflare (error 408). | Original page 717: time-out for the full page in the run, for the upright full page (3 attempts), and for an upright half. The same upright page with a streamed reply: complete in 131 seconds (tested). |
| B2 | After a time-out, the pipeline cuts the page into a top half and a bottom half. It does not use the page angle. On a turned page, the cut goes across the table columns. | Page 717 in the run: 3 table parts with 3, 6 and 8 columns; 235 of 363 verified numbers found. Upright and streamed: one table of 13 columns; 340 of 363 found (tested). |
| B3 | The OCR check looks for each number anywhere on the page. It does not count occurrences, it does not use positions, and it ignores OCR words below a confidence of 0.90. | Of 135 verified numbers that the output does not match: 73 are in the output in a different format (no loss), 44 are misread, 16 are dropped. The OCR check flagged 2. |
| B4 | The OCR check does not read Hindi or Kannada. | The OCR model reads Latin script only. Lost Hindi or Kannada text is not detected. |
| B5 | The 4.7% of verified words that are not found have no analysis by cause yet. | `words_found_pct` 95.32%. |

### C. Too many flags (26.6% of values)

Only 14 of the 413 flags are cases where Clairic was right and Qwen was wrong.

| Flags | Cause |
|---|---|
| 113 | Qwen agrees with the verified text; Clairic does not (cause A2) |
| 83 | Neither reading agrees with the verified text; 66 are on the broken page 717 (causes B1, B2) |
| 67 | Clairic gave no answer |
| 44 | The question is unclear: a number that is alone on the page (folio, stamp) |
| 34 | Clairic read a different cell |
| 41 | Format only: the same digits, or a ₹ sign that Clairic did not give |
| 13 | The question does not fit: a long text cell, or Hindi or Kannada text |
| 14 | Clairic right, Qwen wrong: the flags that the design is for |
| 4 | Qwen wrote `[illegible]` |

### D. The measure is not exact

| # | Root cause | Evidence |
|---|---|---|
| D1 | The verified text does not have page stamps, folio numbers and footers. | 138 of the 238 "accepted, not in the verified text" values are stamps and folios; 39 more are footers, headers and codes. |
| D2 | The score does not accept the same number in a different format. | 58 accepted values and 73 unmatched verified numbers have the same digits. |
| D3 | On degraded print, a machine reading cannot be the judge. | Pages 469 and 512 (section A). |

### E. Run time (39.3 minutes; the models worked for 133 minutes in total)

| # | Root cause | Evidence |
|---|---|---|
| E1 | Qwen thinks before it writes. | First text after 75 seconds on page 717. Median page: 84 seconds of model time; 90% of pages: up to 257 seconds; slowest: 515 seconds. |
| E2 | A time-out costs 3 attempts, then the split reads. | Page 717. |
| E3 | PaddleOCR reads one page at a time, after Qwen. | About 15 seconds for each page, one after the other: about 16 minutes for 65 pages. |
| E4 | Clairic requests for one page go one after the other. | 96 requests; 21 of 65 pages need 2 to 4 requests. |
| E5 | Only 6 pages are in work at the same time. | Cloudflare permits 300 requests in a minute for text generation. |

## 3. Plan

Each phase ends with a test on the same 68 pages. The next phase starts only after the test passes.

### Phase 0: make the measure exact

1. Change the score: compare numbers by their digits. List stamps, folios and footers separately from the accuracy count.
2. Make a dispute sheet: one HTML page with each disputed value, its crop from the scan, and all readings.
3. The decision step (section 5) settles the disputed values. A person checks only the values that no machine step can settle (section 5, open problem 2).

Test: each item in `accepted_not_in_truth` is a real difference between the output and the gold set.

### Phase 1: no lost data (causes B1, B2, B3)

1. Stream the page reader's reply.
2. Find the page angle first. Turn a turned page upright before Qwen reads it.
3. Keep the split only as the last step, on the upright image, between rows.
4. OCR check: count each occurrence of a number; compare the number of table rows and columns with the OCR line layout; use a lower confidence limit for numbers.
5. Analyse the words that are not found (cause B5) and add a check for each cause.

Test: no time-out in the 68 pages. Page 717: one table of 13 columns and at least 340 of 363 numbers. Each verified number that is not in the output has a flag.

### Phase 2: no wrong accepted value (causes A1, A2, A3)

1. Check repeated values: the same number in the same context must have the same digits on each page and across pages. Flag the one that is different.
2. Add arithmetic checks: row and column totals, and the totals of TDS certificates.
3. Add a crop reading for values that no other check covers (phone, fax, codes, dates, long numbers). Accept the value only when the full-page readings and the crop reading agree.
4. Give Clairic a part of the page, not the full page, so that it sees the print large. Test this first on the speckled financial page 870: at least 90% of the 69 false flags must become agreements. If the test fails, test a different second reader (Llama 4 Scout, DeepSeek V4.1 Flash) with the same pass mark.

Test: 0 wrong accepted values against the gold set of Phase 0.

Limit: when all readings agree on a degraded digit and no other check applies (pages 469 and 512), no automatic step can find the error. The pipeline will flag such values when a legibility signal is low (crop reading different, OCR confidence low). The gold set measures how many are left.

### Phase 3: fewer flags (cause C)

1. Compare by digits; take the ₹ sign from Qwen's text when Clairic does not give it. (Decision 2 below.)
2. Do not send lone numbers (folios, stamps) to Clairic. Check them with the OCR digits.
3. For a long text cell, ask only for the number, with its words around it.

Test: flags that are not real differences are below 2% of values. Total flags are below 10%.

### Phase 4: run time (cause E)

1. Run PaddleOCR at the same time as Qwen.
2. Send the Clairic requests of one page at the same time.
3. Read 12 pages at the same time (now 6).
4. The streamed reply of Phase 1 removes the time-out attempts.

Target: 68 pages in 15 minutes or less (now 39.3). The same accuracy numbers as before the change.

### Phase 5: proof

1. Run the 68 pages. A person examines each accepted value that differs from the gold set.
2. Run the 910 pages.

## 4. Cost

Now: about $0.012 for each page ($0.84 for 68). The crop readings and page parts of Phase 2 add model calls. Estimate after Phase 2: $0.02 for each page. The test of Phase 2 gives the measured number.

## 5. Decision step with Clef (decided 25 November 2026)

A model settles disputed values, not a person. The model is `@cf/cloudflare/clef` (27B). Cloudflare made it for decisions: it gets an image, a text and a list of options, and it gives a probability for each option.

### How the step works

1. **Collect the readings of a value:** Qwen (page), Clairic, the PaddleOCR digits, the same value in other places of the document, the arithmetic and format checks.
2. **All agree:** accepted.
3. **A rule settles it** (the value is the same in most other places; a total adds up; figures equal words): decided by rule.
4. **If not: Clef decides.** It gets a 600 dpi crop of the value and the different readings as options, plus the option "cannot be read". The pipeline asks two times, with the options in a different order. If the two answers are the same reading with a probability of 0.70 or more, that reading is the value.
5. **If not: not decided.** The value is flagged, with the crop and all readings.
6. Each value keeps a record: the method (agreement, rule or Clef), the probability, the readings and the crop.

### Test results

On the 5 accepted values that differ from the verified text:

| Page | Clef (two orders) | Result |
|---|---|---|
| 447 | verified value 0.94 and 0.97 | Decided: 06-11-2015 |
| 156 | verified value 0.72 and 0.97 | Decided: 2273651 |
| 27 | verified value 0.73 and 0.50 | Not decided by Clef. The repeated-value rule decides: 25084155 is in 4 other places. |
| 469 | pipeline value 0.74 and 0.75 | Decided: 25259080. All other models read the same. The verified text has 25259060. |
| 512 | pipeline value 0.73 and 0.89 | Decided: 24818480. The verified text has 24618460. |

On 17 real disputes between Qwen and Clairic from the run (those that PaddleOCR could find on the page):

| Clef result at 0.70 | Count |
|---|---|
| Decided for the value in the verified text | 14 |
| Not decided | 2 |
| Decided for the reading of Qwen and PaddleOCR; the verified text has a different digit (0510306 and 510308) | 1 |
| Decided for a value that is clearly wrong | 0 |

`clef-flash` changed its answer when the option order changed. It is not used.

### Other second readers (tested, not used)

| Model | 5 disputed crops equal to the verified text | Speckled page 870, read in 4 strips (194 numbers) |
|---|---|---|
| Qwen3.8-27B | 3 | 186 |
| Llama 4 Scout | 3 (the same answers as Qwen) | 29 |
| Mistral Small 3.1 | 2 | 23 |
| Inkling 2 small | 0 | 27 |
| DeepSeek V4.1 Flash | 1 | 0 |

No other Cloudflare model can read a dense page as well as Qwen. Thus Qwen stays the reader, Clairic stays the low-cost first check, and Clef is the judge.

### Open problems

1. **Find the value on the page.** Clef needs a crop. The small PaddleOCR models found 26 of 114 disputed values, and none on the speckled pages 870 and 871. Phase 2 must test: find the row by its label words; use the large OCR models for hard pages only; cut the page into row strips.
2. **Pages 469 and 512.** Each model, and Clef, reads "…80". The verified text has "…60". No machine step can show which is correct. To measure the pipeline, a person must check a small number of such values one time. This is for the measure only, not for the daily flow.

Cost: Clef uses at most 1,024 tokens for each image at $0.24 for each 1 million tokens. Two questions for each dispute cost about $0.0006. Estimate: $0.003 for each page.

## 6. Decisions (answered 25 November 2026)

1. Disputed values: a decision model settles them (section 5).
2. The ₹ sign: the pipeline takes it from Qwen when Clairic does not give it.
3. Second reader: none of the other tested models is used (section 5).
4. Start: Phase 0 and Phase 1.
