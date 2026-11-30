# Accuracy: how the pipeline reaches 100% and loses no data

## What 100% means

No model reads scanned pages 100% correctly. In the tests, the best model captured 99.2% of the numbers, dates and amounts on 15 pages. The pipeline therefore does not trust one reading. It makes the **accepted** values 100% correct, and it flags everything else for a person. The final output is then right in full: accepted values by agreement and checks, flagged values by a person.

## When a value is accepted

A number, date or amount is accepted only when all of these are true:

1. **Two readers agree.** Qwen writes out the page. Clairic reads the value again from the image, and it does not see Qwen's answer. Qwen and Clairic are different model families, so the same wrong reading from both is rare.
2. **A first difference is settled.** *(Steps 7 and 8, not built yet.)* The spot is read again at 600 dpi. If the readers still differ, a third model votes, and 2 of 3 wins.
3. **Every code check passes.** Two models can make the same mistake, but they cannot make wrong figures equal the amount written in words. The checks today:
   - the amount in figures equals the amount in words (thousand, lakh, crore, paise);
   - PAN and TAN have the right format;
   - dates are calendar dates.

   Still to build: totals add up, and a value that appears twice is the same.

A value that fails any of these is flagged with the reason. It is never changed or guessed.

## How no data is lost

| Risk | Safeguard | Module |
|---|---|---|
| A page is skipped | Every page is counted. A blank page is logged as `blank`, not dropped. | `render.py`, `pipeline.py` |
| Pages are not in the PDF | Printed page labels must run in order. A jump is reported as `pages_not_in_pdf`. The earlier test kit found 42 such pages in the 910-page ISRO file. | `pagecheck.py` |
| The page reader's reply is cut off | The page is read again in two overlapping halves. | `pipeline.py` |
| The page reader leaves out text | Mistral OCR reads the page too and lists every word and number. A word that is not in the page text sends its area back to the page reader. If the word is still missing, it is flagged as `text_not_in_output`. | `coverage.py` |
| A value cannot be read | The page reader writes `[illegible]`, and the value is flagged as `illegible`. | `questions.py` |

## How it is proved

1. Two people type about 60 pages by hand. A third person settles each difference. This is the gold set.
2. The pipeline runs on the same pages.
3. Three numbers are counted:
   - **wrong values accepted:** must be 0;
   - **gold words that are not in the output and not flagged:** must be 0;
   - **share of values flagged:** keep it low, because it is the work for a person.
4. The count is repeated after every change of model, prompt, setting or check.

`extraction-pipeline score OUT --truth DIR` measures text coverage against verified page transcriptions. The gold-set score of accepted values is still to build, together with the gold set.

## Evidence so far

| Test | Result |
|---|---|
| 91 checked values on 6 ISRO pages (test kit gold set) | Qwen 91 right. Clairic 85 right, asked by row and column. They agree on 85, all right. 6 would be flagged. 0 wrong values accepted. |
| Hardest table: PDF page 191, turned 90 degrees, 40 values | Qwen 40 right. Clairic 39 right: 58650 read as 59650, the same on two runs. |
| 15 ISRO pages against our verified transcription | Qwen captured 519 of 523 numbers, dates and amounts (99.2%) and 98.3% of the words. |

Details: `research/model-evaluation.md`.
