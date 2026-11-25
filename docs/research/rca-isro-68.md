# Root cause analysis: ISRO 68-page test run (25 November 2026)

Written in ASD-STE100.

## 1. Result

1. The pipeline read 68 pages. 65 pages had text. 3 pages were blank. 0 pages failed.
2. The cost was $0.84.
3. The pipeline found 1,555 values. It accepted 1,142 values. It flagged 413 values.
4. The pipeline did not meet the two goals:

| Goal | Result | Goal met |
|---|---|---|
| All accepted values are correct | At least 5 accepted values are wrong | No |
| No lost data | 46 values are not in the output. The OCR check flagged only 2 of them. | No |
| No failed pages | 0 pages failed | Yes |

## 2. Wrong accepted values (checked on the scan)

| Original page | Accepted value (Qwen = Clairic) | PaddleOCR | Scan | Result |
|---|---|---|---|---|
| 27 | Fax 080 2**6**084155 | 2**6**084155 | 080 2**5**084155 | Wrong |
| 469 | Fax 080 25259**08**0 | 25259**08**0 | 080 25259**06**0 | Wrong |
| 447 | Date **01**-11-2015 | **00**-11-2015 | **06**-11-2015 | Wrong |
| 156 | Phone 227**9**651 | 227**9**651 | 227**3**651 | Wrong |
| 512 | Phone and fax 248184**8**0 | 248184**8**0 | 248184**6**0 | Wrong |
| 718 | 136 29 32 269.00 | 136.2932.269.00 | 136 29 32 269.00 | Correct. The verified text does not have it. |
| 446 | PAN AAACU1415Q | Not readable | Not readable | Not known |

On the scan at 450 dpi, all these digits are clear. At 300 dpi, they are not clear.

## 3. Root causes

### Cause 1: All readers read the same faded digit incorrectly

1. The pipeline sends a 300 dpi image to the readers.
2. On faded or speckled print, 5 and 6, 6 and 8, 3 and 9, and 6 and 1 look the same at 300 dpi.
3. Qwen, Clairic and PaddleOCR read the same image. In 4 of the 5 cases, all three readers gave the same wrong digit.
4. The pipeline accepts a value when Qwen and Clairic agree. This is safe only when the readers make different errors. Here, the readers made the same error.
5. The code checks do not examine phone numbers, fax numbers or possible dates. Thus, no check stopped these values.

Result: the pipeline accepted wrong values.

### Cause 2: The pipeline cut a turned page across its columns

1. Original page 717 has one table with 13 columns and 21 rows. The page is turned 270 degrees.
2. Qwen did not reply in time for the full page (Cloudflare error 408).
3. The pipeline then cut the image into a top half and a bottom half.
4. On a turned page, this cut goes across the columns of the table.
5. Qwen gave three parts of the table, with 3, 6 and 8 columns.
6. The pipeline finds the page angle with PaddleOCR, but only after Qwen reads the page. Thus, the cut did not use the angle.

Result: 27 of the 46 lost values are on this page.

### Cause 3: The OCR check does not find all lost values

1. The check looks for each OCR number anywhere in the page text. It does not count each occurrence. Thus, it does not find a lost table cell when the same number is in a different cell.
2. The check does not use the position of a value. Thus, the numbers in the three broken table parts of page 717 count as found.
3. The check uses only OCR words with a confidence of 0.90 or more. It reports a word only when half of its line is not in the text. These limits stop false alarms. They also stop some correct alarms.

Result: the check flagged 2 of the 46 lost values.

### Cause 4: The comparison uses Qwen's table structure

1. Each question to Clairic identifies a cell by Qwen's row label and column header.
2. When Qwen's table structure is wrong, the question points to the wrong cell.
3. The pipeline flags the difference, so it does not accept the value. But it does not report that the table structure is wrong.

Result: on page 717, the pipeline flagged many cells one at a time. It did not report the broken table.

## 4. Other factors

These factors make the numbers worse. They do not show errors in the pipeline.

| Factor | Effect |
|---|---|
| The verified text does not have page stamps, folio numbers and footers | 111 page stamps and 27 folio numbers show as "accepted, not in the verified text" |
| The verified text has its own errors and `[illegible]` marks | Example: the PAN on original page 446 |
| The score does not accept a different format of the same number | 58 accepted values and 85 lost values have the same digits in a different format. Example: "8 03 35 200.00" and "8.0335.200.00" |
| The test pages are not consecutive | All 30 `pages_not_in_pdf` findings are correct for this test set |
| A question about a number that is alone on the page (a folio) can be unclear | Flags such as Qwen "382" and Clairic "1" |
| Clairic does not give a printed ₹ sign | Flags such as "₹ 123.00 crores" and "123.00 crores" |

## 5. Parts that worked

1. No page failed. After the time-out, the pipeline read page 717 in parts.
2. When Qwen and Clairic gave different values, the pipeline flagged the value. It did not accept it.
3. The pipeline did not guess. It accepted or flagged each value.

## 6. Items not checked yet

1. 35 of the 42 accepted values that are not in the verified text. Most of these values are footers, for example "E-49" and "25th Annual Report". Some are TDS certificate codes.
2. 85 lost values that are in the output in a different format. They are possibly correct.
3. The OCR reading of each page. This run started before the pipeline kept the OCR files.

## 7. Recommended actions (not done)

| Cause | Action | Test |
|---|---|---|
| 1 | Cut each phone number, fax number, code, date and amount from the page at 600 dpi, at the position that PaddleOCR found. Send the cut image to Qwen and Clairic. Accept the value only when these readings agree. | The 5 wrong values become flags or correct values |
| 2 | Turn a turned page upright before Qwen reads it | Original page 717 gives one table with 13 columns and 21 rows |
| 3 | Count each occurrence of a number. Use a lower OCR confidence limit for numbers. | The pipeline flags the lost values on page 717 and in the TDS certificates |
| 4 | Compare the table shape from Qwen with the line layout from PaddleOCR. Flag a table when the rows or columns are different. | The broken table on page 717 gets a flag |
| Factors | Accept the same digits in a different format as a match. Do not count stamps and footers in the accuracy score. | `accepted_not_in_truth` shows only real differences |

After these actions:
1. Run the same 68 pages again.
2. Examine each remaining accepted difference on the scan. Do not use a sample.
