# Root cause analysis: run isro-68-t2 (25 November 2026)

## 1. The gap

1. The run gave 1,280 final values (1,133 accepted, 147 decided).
2. The scorer lists 44 final values that are not in the verified text. This is 3.4%. The reported accuracy was 96.6%.
3. Each of the 44 values was examined: the verified line, the reading of each reader, and for 22 of them a 600 dpi crop of the scan.

## 2. What the 44 values are

| Count | Group | Pipeline error |
|---|---|---|
| 18 | Footers and running titles that the verified text does not have ("E-49", "24th Annual Report 2014-2015") | No |
| 5 | The verified text has `[illegible]` for one digit. The pipeline value agrees with the scan. | No |
| 13 | Qwen read the value incorrectly. Clairic gave the same value because the question showed it. | Yes |
| 3 | The decision step chose or kept an incorrect value | Yes |
| 4 | Two or three readers gave the same value without help, and it is different from the verified text | Disputed |
| 1 | The date is below a stamp. A person cannot read it. The pipeline accepted "01-11-2015". | Yes |

Result: 23 of the 44 are not pipeline errors. 21 are incorrect or disputed. 21 of 1,280 is 1.6%.

## 3. Root causes

### Cause 1: The question to Clairic shows the value (13 of the 21)

1. The pipeline asks Clairic to read each value again. Clairic must not see the value that Qwen gave.
2. For a value in a text block, the request shows the value in two places:
   - The field instruction is `The text that starts "<the first 60 characters of the block>"`. These characters are not masked.
   - Each question shows the text around its value. The other numbers of the block are in that text, and their questions are in the same request.
3. Count: 782 of the 833 text questions had their value in the same request field. Table cells do not have this fault (1 of 698).
4. Thus, for text values, Clairic is not an independent second reader. "Qwen = Clairic" does not show that the value is correct.

Proof (a test on all 65 pages, same image, same questions):

| Arm | Clairic gives the same value as Qwen |
|---|---|
| The questions as the pipeline sends them | 791 of 833 |
| The same questions with each other number replaced by `#` | 669 of 833 |

Of the 753 text values that the run accepted: 638 stay the same when the value is hidden, 29 have the same digits with the next number joined (an effect of the test), and 86 change. 27 of the 86 are not in the verified text.

Two cases show the cause directly:

1. Original page 446. The scan shows "Certificate Number: MCYGZTJ". Qwen wrote "AJCYG9711". Clairic gave "9711". This value is not on the page. With the value hidden, Clairic gave "71".
2. Original page 27. Qwen wrote fax 26084155. With the value shown, Clairic gave 26084155. With the value hidden, Clairic gave 25084155. This is the verified value.

### Cause 2: The decision step uses a wrong place or a wrong pair (3 of the 21)

1. The step looks for the OCR line that has the digits of the value. For a number of 4 digits, it accepts a line where 2 digits are different.
2. Original page 448: the value was "0517" (part of a TAN). The step found "Page No: 1510" at the top of the page. Clef read that crop correctly as 1510. The pipeline replaced a value that the two readers had agreed on.
3. Original page 446: Qwen gave 0510306. Clairic gave 1960309.00, which is the next cell. Clef chose between these two. The choice does not examine the last digit. The pipeline recorded the value as decided. The verified value is 0510308.
4. Original page 898: the step decided a value in a line that is a second, damaged copy of the letterhead (see cause 4).

### Cause 3: Degraded print, and no check that uses the document (5 of the 21)

1. On 4 values the readers agree without help and differ from the verified text: 6 and 8, 5 and 6. Examples: fax 25259080 against 25259060 (page 469), membership number 006296 against 008296 (page 872).
2. The same membership number is 008296 on three other pages of the run. The repeated-value check did not find the difference, because it uses numbers of 7 digits or more and this number has 6.
3. The same fax number as on page 27 is in the run in only 2 other places. The check needs 3.
4. One date is below a stamp. The readers gave "01". The pipeline has no check that finds a stamp on a value.

### Cause 4: The re-read of an area adds a second copy (4 of the 21, also counted above)

1. When the OCR check reports missing text, Qwen reads that area again and the pipeline adds the text as a "recovered" block.
2. On original page 898, the letterhead foot was already correct in the page text. The re-read added two damaged copies ("98 8793 Fax 01 22 5738 0344"). Their values went to Clairic and were accepted through cause 1.
3. The stamp value "432" on original page 470 is also in a recovered block.

### Cause 5: The code checks miss the codes on these pages

1. The PAN and TAN check looks for "PAN" or "TAN" followed directly by the code.
2. The certificates say "TAN of Deductor: LHITF165170" and "PAN of the deductor". The check did not examine these codes.
3. "LHITF165170" and "CT1E7H0517H" do not have the TAN format. "AACCT92030" does not have the PAN format. No finding was made.
4. A code with letters and digits is compared only by its digits. No second reader checks the letters (B, 0 and Q; O and 0).

### Cause 6: The scorer counts text that the verified transcription does not have (23 of the 44)

1. The scorer sets apart a value only when Qwen gave its block the type "mark".
2. Qwen wrote the footers and running titles as text blocks. Thus 18 of them show as differences.
3. The scorer does not compare a value with a verified value that has `[illegible]` in it. Thus 5 correct values show as differences.

## 4. The 21 values

| Original page | Final value | Verified text | Evidence | Cause |
|---|---|---|---|---|
| 27 | Fax 26084155 | 25084155 | Clairic with the value hidden: 25084155 | 1 |
| 446 | 9711, 165170, 1485 (certificate number, TAN, PAN) | MCYGZTJ, C?ET1?D, AAACU?25Q | The scan shows MCYGZTJ and a TAN that ends 16517D | 1, 5 |
| 447 | PAN digits 92030 | AACCT9203B | The scan shows a letter at the end | 1, 5 |
| 470 | Stamp 432 | Not in the verified text | Clairic with the value hidden: 1932. Scan not examined. | 1, 4 |
| 830 | 21 | Not found | Clairic with the value hidden: 8. Scan not examined. | 1 |
| 833 | Date 29th June 2017 | 19th June 2017 | The OCR reads "19th" on page 871 for the same date | 1 |
| 871 | Firm registration 010835 | 010863 | The scan of page 872 shows 010863S | 1 |
| 872 | DIN 00109838 | 00109836 | Clairic with the value hidden: 00109938. Scan not examined. | 1 |
| 872 | Membership 006296 (block 13) | 008296 | Clairic with the value hidden: 004296 | 1 |
| 898 | 98, 01 | The line is one time on the scan | The values are in a damaged second copy | 1, 4 |
| 448 | 1510 in place of 0517 | TAN C?ET?D | Clef was shown "Page No: 1510" | 2 |
| 446 | BSR code 0510306 | 0510308 | The same code is 0510308 on page 447 | 2 |
| 898 | 91 22 | The line is one time on the scan | Decided in a damaged second copy | 2, 4 |
| 469 | Fax 25259080 | 25259060 | Qwen, Clairic and the OCR give 80. The crop is not clear. | 3 |
| 872 | Membership 006296 (block 8) | 008296 | Three readers give 006296. Other pages give 008296. | 3 |
| 833 | Stamp digits 56, 25 | The stamp has no digits in the verified text | Two readers give the digits. Scan not examined. | 3 |
| 447 | Date 01-11-2015 | 0?-11-2015 | The scan shows a stamp on the digit | 3 |

## 5. Corrections to earlier statements

1. `rca-isro-68.md`, cause 1, says that all readers read the same faded digit incorrectly. For text values this is not correct. Clairic saw the value. The fax number on page 27 is the proof.
2. An earlier estimate gave 9 or 10 real errors. The count is 21.

## 6. Not examined

1. 107 final values in page stamps and folio numbers. The verified text does not have them, so the scorer cannot check them. The hidden-value test changed some of them.
2. The 362 flagged values. They are not part of this gap.
3. The scan for 6 of the 21 values (see section 4).

## 7. Evidence

The files are in `runs/isro-68-t2/rca/` (not in Git, because they hold client text):

- `hidden_value_test.json`: the answer of Clairic to each of the 833 text questions, with the value shown and hidden.
- `ab_test.py`, `ab_report.py`: the test and its count.
- `A_phones.png` to `G_auditor.png`: the 600 dpi crops.
