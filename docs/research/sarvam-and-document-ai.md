# Earlier trials: Sarvam Extract and Google Document AI OCR

Both were tested on the ISRO AITF contract bundle before the Cloudflare pipeline. Neither is used in the pipeline. This file records why. The full study, with every disputed value and its scan crop, is `study/sarvam-extract-trial/` in the Nyayanidhi workspace. It is not in this repository, because it holds client text.

## Sarvam Document AI Extract

- **Setup:** `POST https://api.sarvam.ai/doc-ai/v1/job/extract` in basic mode, at 1 credit for each page.
- **Scope:** 19 jobs, 68 pages, each job with its own JSON schema. The jobs covered the agreement, an 83-row approved-makes table, financial statements, an index, transformer data, drawings, formulas, bank guarantees, TDS certificates, award letters in Kannada, Hindi and English, pre-bid queries, complex tables, an auditor report, signatures, a fixed-asset table, a contact directory, a blank form, a Hindi and English page, and Schedule F.
- **Scoring:** every value Sarvam returned was compared with the verified page transcription. Every disagreement was settled on a 300 to 1,000 dpi scan crop.

| Measure | Sarvam |
|---|---|
| Values right | 95.2% (93 wrong of 1,964) |
| Content returned | 79% (513 of 649 rows, fields and items) |

Failures:
- **Content left out without a warning:**
  - brand names: 211 of 644;
  - drawings: 1 of 4;
  - Schedule F rows: 4 of 12;
  - form labels: 0 of 24.
- **Misread digits on speckled scans:** 44 of 189 amount cells.
- **Wrong codes:** TDS certificate number, TAN and PAN.
- **Wrong meaning:** ISRO attestation stamps reported as signatories of other organisations' letters.
- **Confidence 1.0 on wrong values:** 32 of 49 wrong values still had confidence 1.0.

Strong points: key fields from clean printed pages, Kannada, Hindi and English, and formulas.

## Google Document AI OCR

The OCR text already existed from earlier work. It was compared with the same truth values:

| Measure | Document AI | Sarvam |
|---|---|---|
| Short values read correctly | 93.2% | 97.2% |
| Brand names present in the text (approved-makes pages) | 640 of 644 | 211 |

Document AI gives plain text, so table structure is lost. Clairic, given this OCR text instead of the image of the Schedule F milestones page, filled 10 of 25 values. Given the image, it filled 25 of 25.

## Why neither is used

Qwen on Cloudflare was more accurate than both: 91 of 91 checked values, and 99.2% of numbers, dates and amounts on 15 pages. It keeps the table structure and runs on the same account as Clairic. Sarvam's silent gaps and its confidence of 1.0 on wrong values make it unsafe as a reader whose output is accepted.
