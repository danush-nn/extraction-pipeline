# Root cause analysis: ISRO 68-page test run (25 November 2026)

## 1. What happened

- **Command:** `python3 extract.py data/isro-68/isro-68.pdf --truth data/isro-68/truth`
- **Input:** 68 pages with 19 kinds of content.
- **Pages:** 65 read, 3 blank, 0 failed. **Cost:** $0.84.
- **Values:** 1,555. 1,142 accepted, 413 flagged (322 different, 87 no answer, 4 illegible).

| Goal | Result | Met |
|---|---|---|
| 100% of accepted values are right | **At least 5 wrong values accepted** (5 of the 7 checked on the scan) | No |
| 0 data loss | **46 distinct verified values not in the output**, 27 of them on one page; the OCR check flagged 2 | No |
| No failed pages | 0 failed | Yes |

## 2. Wrong values that were accepted (checked on the scan)

| Original page | Accepted (Qwen = Clairic) | PaddleOCR | Scan | Result |
|---|---|---|---|---|
| 27 | Fax 080 2**6**084155 | 2**6**084155 | 080 2**5**084155 | wrong |
| 469 | Fax 080 25259**08**0 | 25259**08**0 | 080 25259**06**0 | wrong |
| 447 | Date **01**-11-2015 | **00**-11-2015 | **06**-11-2015 | wrong |
| 156 | Phone 227**9**651 | 227**9**651 | 227**3**651 | wrong |
| 512 | Phone and fax 248184**8**0 | 248184**8**0 | 248184**6**0 | wrong |
| 718 | 136 29 32 269.00 | 136.2932.269.00 | 136 29 32 269.00 | right (the verified text leaves it out) |
| 446 | PAN AAACU1415Q | not readable | not readable | not settled |

Scan crops were made at 450 dpi. At that resolution every digit above is clear.

## 3. Root causes

### RC1. All readers misread the same faded digits (accuracy)

- **Mechanism:**
  - The page image is 300 dpi. On faded or speckled print, 5/6, 6/8, 3/9 and 6/1 look alike at that resolution.
  - Qwen, Clairic and PaddleOCR all read the same pixels. All three gave the same wrong digit in 4 of the 5 cases; on the date, PaddleOCR gave a different wrong value.
- **Design assumption that failed:** the comparison accepts a value when two readers agree. That is safe only if their errors are independent. Here they are not: they share the same unclear image.
- **Why no check caught it:** the code checks cover amounts in figures and words, the PAN and TAN format, and impossible dates. A phone number, a fax number or a possible date has no second source to check against.

### RC2. A sideways page was split across its columns (data loss)

- **Mechanism:**
  1. Original page 717 is the fixed-asset schedule: one table of 13 columns and 21 rows, printed sideways (270°).
  2. Qwen timed out on the whole page (Cloudflare HTTP 408).
  3. The pipeline then split the image into top and bottom halves. On a sideways page, top and bottom cut through the table's columns.
  4. Qwen returned 3 table fragments, with 3, 6 and 8 columns.
- **Root cause:** the split ignores the page orientation. PaddleOCR finds the orientation, but only after the page reader runs.
- **Effect:** 27 of the 46 missing values; most of the 138 flags in this kind of content.

### RC3. The OCR coverage check misses lost values (data loss not detected)

**Mechanism:** the check compares the OCR's words with the page text. Three design choices make it miss loss:
1. **Presence, not count.** A number counts as present if it appears anywhere in the page text. A dropped table cell is not seen when the same value appears elsewhere on the page.
2. **No position.** Numbers scattered over the broken fragments of page 717 still count as present.
3. **Thresholds tuned against false alarms.** Only OCR words with confidence 0.90 or more count. Words of letters count only when half their line is missing.

**Effect:** the check flagged 2 of the 46 missing values.

### RC4. The comparison trusts the page reader's table structure (wrong cells not detected)

- **Mechanism:**
  - A question names a cell by the page reader's own row label and column header.
  - When that structure is wrong, Clairic is asked about the wrong cell.
  - A mismatch is flagged, so no wrong value is accepted. But a value in the wrong row or column is not detected as a structure error.
- **Effect:** on page 717 the structure was wrong, and the comparison could only flag cells one by one.

## 4. Contributing factors (they make the numbers look worse; they are not pipeline errors)

| Factor | Effect on the measures |
|---|---|
| The verified transcription leaves out page stamps, folio numbers and footers | 111 page stamps, 27 folio and lone numbers, and most of the 35 values not yet checked show as "accepted, not in the verified text" |
| The verified transcription has its own errors and `[illegible]` marks | Example: the PAN on original page 446 |
| The score compares strictly, so the same number written another way counts as different | 58 accepted values, and 85 of the missing tokens, have the same digits in another form ("8 03 35 200.00" against "8.0335.200.00") |
| The test set is not a run of consecutive pages | All 30 `pages_not_in_pdf` findings are expected here |
| Questions for a number that stands alone (a folio) can be ambiguous | Flags such as Qwen "382" against Clairic "1" |
| Clairic drops a printed ₹ sign | Flags such as "₹ 123.00 crores" against "123.00 crores" |

## 5. What worked

- No page failed. Page 717 timed out and was still read (in parts); it was read wrongly (RC2), but it was not lost from the run.
- When Qwen and Clairic disagreed, the value was flagged, not accepted.
- Nothing was guessed. Every value is either accepted or flagged.

## 6. Not yet known

- Of the 42 accepted values that are not in the verified text, 35 are not yet checked on the scan. Most look like footers ("E-49", "25th Annual Report"), which the verified transcription leaves out. A few are TDS certificate codes.
- The 85 missing tokens "in the output, written differently" are not yet confirmed as format-only differences.
- What PaddleOCR read on each page. This run started before the OCR audit files (`pages/NNNN.ocr.json`) were added.

## 7. Corrective actions (proposed; not done)

| Root cause | Action | How to verify |
|---|---|---|
| RC1 | Zoomed re-read: crop every phone number, fax number, code, date and amount at 600 dpi where PaddleOCR found it. Both models read the crop. The value is accepted only if the zoomed readings match. | The 5 wrong values above become flags or correct values |
| RC2 | Turn a sideways page upright before the page reader reads it | Original page 717: one table of 13 columns and 21 rows, values in place |
| RC3 | Count each occurrence of a number. Lower the OCR confidence threshold for numbers. | Missing values on page 717 and in the TDS certificates are flagged |
| RC4 | Compare the page reader's table shape with the OCR's line layout; flag a table whose rows or columns do not match | Page 717 as it was read in this run gets a table-shape flag |
| Factors | Score format differences as matches (same digits); leave stamps and footers out of the accuracy count | `accepted_not_in_truth` lists only real disagreements |

After the actions:
1. Run the same 68 pages again.
2. Check every remaining accepted mismatch on the scan, not a sample.
