# Root cause analysis: ISRO 68-page test run (25 November 2026)

## 1. Result

1. The pipeline read 68 pages. 65 pages had text. 3 pages were blank. 0 pages failed.
2. The cost was $0.84.
3. The pipeline found 1,555 values. It accepted 1,142 values. It flagged 413 values.
4. The pipeline did not meet the two goals:

| Goal | Result | Goal met |
|---|---|---|
| All accepted values are correct | 5 accepted values differ from the verified text: 3 are probably wrong, 2 are not settled | No |
| No lost data | 46 values are not in the output. The OCR check flagged only 2 of them. | No |
| No failed pages | 0 pages failed | Yes |

## 2. Accepted values that differ from the verified text

| Original page | Accepted value (Qwen = Clairic) | PaddleOCR | Verified text | Later evidence | Result |
|---|---|---|---|---|---|
| 27 | Fax 080 2**6**084155 | 2**6**084155 | 2**5**084155 | The same fax number is 25084155 in 4 other places (pages 3, 5, 12). A 600 dpi crop gave 25084153 (Qwen) and 25084155 (Clairic). | Probably wrong |
| 447 | Date **01**-11-2015 | **00**-11-2015 | **06**-11-2015 | A 600 dpi crop gave 06-11-2015 (Qwen). | Probably wrong |
| 156 | Phone 227**9**651 | 227**9**651 | 227**3**651 | A 600 dpi crop gave 2273651 (Qwen). | Probably wrong |
| 469 | Fax 080 25259**08**0 | 25259**08**0 | 25259**06**0 | Two 600 dpi crop readings by Qwen and one by Clairic gave 25259080. | Not settled |
| 512 | Phone and fax 24**8**184**8**0 | 24**8**184**8**0 | 24**6**184**6**0 | Two 600 dpi crop readings by Qwen gave 24818480. Qwen's page text has the two forms. | Not settled |
| 718 | 136 29 32 269.00 | 136.2932.269.00 | not in the verified text | The scan shows 136 29 32 269.00. | Correct |
| 446 | PAN AAACU1415Q | Not readable | `[illegible]` | None | Not known |

The print of these values is degraded. A larger image does not make each digit clear: for pages 469 and 512, all machine readings agree and they differ from the verified text. A person must settle these two values.

## 3. Root causes

### Cause 1: All readers read the same faded digit incorrectly

1. The pipeline sends a 300 dpi image to the readers.
2. On faded or speckled print, 5 and 6, 6 and 8, 3 and 9, and 6 and 1 look the same at 300 dpi.
3. Qwen, Clairic and PaddleOCR read the same image. In 4 of the 5 cases, all three readers gave the same wrong digit.
4. The pipeline accepts a value when Qwen and Clairic agree. This is safe only when the readers make different errors. Here, the readers made the same error.
5. The code checks do not examine phone numbers, fax numbers or possible dates. Thus, no check stopped these values.
6. Clairic gets each page as a small image (1,551 image tokens for each page, at 150 and at 300 dpi). It cannot read small print on a full page, but it gives an answer.

Result: the pipeline accepted values that are probably wrong.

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

## 7. Later tests and the plan

Tests on 25 November 2026, after this analysis:

1. A 600 dpi crop changed Qwen's reading in 3 of 5 cases. It did not make each reading correct. Clairic gave no answer for 3 of 5 small crops.
2. The upright page 717 also got a time-out as one request that was not streamed. With a streamed reply, Qwen read it in 131 seconds: one table of 13 columns, and 340 of 363 verified numbers (the run: 235).
3. A full sort of the 413 flags by cause shows that 14 are cases where Clairic was right and Qwen was wrong.

The causes and the test results led to the production design shown in the repository README.
