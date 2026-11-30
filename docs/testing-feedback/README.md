# Extraction pipeline production acceptance plan

**Build verdict: conditional go.** Start with the scorer and the known comparison failures. Release automatic decisions when the same pipeline configuration demonstrates accuracy, complete accounting and acceptable speed on the same workload. The immediate scope is scanned contracts, tender bundles and court records, including mixed-layout and partly digital PDFs. This is a planning and test record for the five stages in the [pipeline README](../../README.md#extraction-pipeline) and its [target diagram](../figures/target-map-light.svg). Baseline reviewed on 30 November 2026 at commit `7d742a1`.

## Three release criteria

| Objective | What to measure | Acceptance |
|---|---|---|
| Accuracy | Compare every automatically finalized value, including Clef decisions, with an independently checked transcription at its source occurrence. Include sign, decimal, scale, unit, identifier characters, row and column. | Zero wrong automatic finalizations on the held-out release set. Report correct, wrong, disputed and sent-to-review counts by document class. Record review share and reviewer time so flagging everything cannot earn a pass. |
| No data loss | Reconcile each requested PDF page ID against the backend. Within each gold page, reconcile expected text, cells, marks and unreadable regions against output or a correctly located review finding. Preserve the original and evidence. | Zero unaccounted pages, false blanks, unflagged material omissions or invented duplicate occurrences on the release set. A failed page is accounted for but keeps the run out of successful completion. On new documents the enforceable guarantees are page accounting, source retention and recoverable evidence. Shared OCR omissions require independent measurement. |
| Speed | Time from request to backend-confirmed completion. Also measure time until review is complete, delivered pages/hour, p50 and p95 page time, retry calls per page and reviewer minutes/100 pages. Separate ordinary pages, dense tables and escalations. | Before the volume trial, the product and operations owners must record the expected bundle size, concurrent runs, completion-time budget and review capacity. Pass the agreed budgets on a representative mixed volume while passing the other two gates. No production speed target has yet been verified. |

A **gold page** is a scan independently transcribed by two people, with disagreements settled against the image. A **source occurrence** is one specific field, row/column or text region on the upright page. A **silent omission** is an expected item with neither a transcription nor a finding pointing to its location. A **checkpoint** is a durable intermediate result sufficient to resume after interruption. See the [gold-set method](../accuracy.md#how-it-is-proved).

## Baseline evidence and its limits

- **Reproduced comparator results.** At the reviewed commit, the comparison function returned `accepted` for each pair below. The controls `4500` versus `4501` and `10 kg` versus `10 days` returned `different`. These are function-level results. A downstream check can change the ultimate route on a particular page. [Comparator](../../src/extraction_pipeline/compare.py)
- **Historical document failures.** An earlier 68-page run recorded zero failed pages, 46 omitted values and only two of those omissions flagged. A sideways table on page 717 accounted for 27 omissions. This run used the earlier OCR stack. A later investigation found 13 wrong readings repeated because Clairic saw the candidate in the request. It also documented a wrong-location decision and a stamped date accepted despite an obscured digit. Include these cases in regression testing and preserve disputed readings as disputed until adjudicated. [First investigation](../research/rca-isro-68.md) · [Follow-up and corrections](../research/rca-isro-68-t2.md)
- **Current scope of proof.** The README records 54 correct accepted values and nine flagged on two end-to-end pages in 125 seconds, plus a separate four-page Mistral coverage check. Those runs justify continuing with the architecture. They do not establish whole-volume accuracy, throughput, recovery or backend behavior. The current scorer iterates over emitted pages, skips blank and failed pages, and can credit accepted digits found anywhere on a page. [Measured status](../../README.md#status) · [Scorer](../../src/extraction_pipeline/score.py)

| Reader A | Reader B | Error the comparison should detect |
|---|---|---|
| 1.50 | 15.0 | Decimal position changes the amount tenfold |
| -10 | 10 | Sign reversed |
| (100) | 100 | Accounting negative becomes positive |
| 00123 | 123 | Leading zeros removed from an identifier |
| ABCDE1234F | ZZZZZ1234Z | Different PANs with the same digits, both valid in form |

## Acceptance scenarios

The IDs below are stable planning references. All 24 require end-to-end acceptance evidence. Historical examples and unit probes above supply regression inputs. They do not close a scenario. For each execution, record the scenario ID, fixture and source page, configuration revision, expected and actual outcome, evidence location and unresolved defect. Use approved storage for client scans and extracted text, as required by the [repository README](../../README.md#documentation).

### Stage 1 — Ingest and triage

| ID | Test input or fault | Pass condition |
|---|---|---|
| T01 | Request nonconsecutive pages, repeat one, then request an out-of-range page. | Reconcile exact PDF page IDs. Replays produce one logical page. An invalid range is reported before extraction. |
| T02 | Malformed or password-protected PDF, expired link before or after fetch, different file with the same name. | Report an unusable source explicitly. After fetch, retry from the stored original. A different hash cannot reuse the earlier results. |
| T03 | True blank beside a faint stamp, signature, folio or single pale line. Make one blank-detection service unavailable. | Deliver the true blank. Preserve or flag meaningful content. A missing signal cannot confirm a blank. Score every gold page, including pages labeled blank. |
| T04 | Mix native text, image-only pages and an incorrect hidden text layer within one bundle. | Preserve visible content. A conflicting text layer produces traceable evidence against the visible region. |

Keep the hash, per-requested-page ledger and three-signal blank design. The reviewed local implementation can mark a page blank from ink share before the readers run. [Target stages](../../README.md#extraction-pipeline) · [Local page processing](../../src/extraction_pipeline/pipeline.py)

### Stages 2–3 — Orientation, layout and splitting

| ID | Test input or fault | Pass condition |
|---|---|---|
| T05 | Upright control, 90°, 180° and 270° turns, PDF metadata versus physically rotated scans, and an unsettled orientation. | Verify orientation and overlay boxes on the stored upright image. If unresolved, allow a whole-page attempt, retain a review finding and prohibit directional splits and automatic acceptance. |
| T06 | Page 717, tiny print on a wide table and a ruled table without a safe row gap. Force a full-page timeout or truncation. | Split only on an identifiable safe boundary. Preserve header association, columns and all cells. If no safe split exists, mark the unread region and keep completed content. |
| T07 | Overlap a row at a crop boundary, include identical neighboring rows and repeated headers, then fail only one child crop. | Reassemble by physical occurrence. Keep genuine identical rows, remove overlap duplicates, retain the successful crop and locate the remaining failure. |
| T08 | Two-column prose, labeled form, drawing labels, marginal note, stamp crossing text and signature-only page. | Verify reading order, label association, marks and evidence in the delivered schema. Preserve uncertain regions for review. Drawing interpretation and signer identification are outside this transcription test. |

The current split routine cuts near the midpoint, appends overlapping results and abandons the assembled result if either child fails. Evaluate the target using image overlays and row-by-row reconstruction. [Split implementation](../../src/extraction_pipeline/pipeline.py) · [Supported page kinds](../../../ferrock-extended-backend/data/isro-aitf/contract/page.schema.json)

### Stage 3 — Content coverage and reader independence

| ID | Test input or fault | Pass condition |
|---|---|---|
| T09 | Drop one occurrence of a repeated amount, then swap two different amounts across cells. | Identify the exact missing or wrong cell even when page-wide digit counts match. |
| T10 | Both full-page readers miss the same pale line, table row or short material word such as “not.” | The independent scorer detects an omission unless a finding identifies that source region. Report shared omissions separately from items recovered by Mistral coverage. |
| T11 | Put a candidate in a neighboring question, field description or row label in a Clairic batch. Include the historical page 27 case. | Inspect the whole outbound request. No sibling question or surrounding instruction reveals the candidate to the second reader. |
| T12 | Missing finish reason, truncated JSON, syntactically valid reply missing a row, and a complete control. | Interrupted replies cannot act as full pages. Complete replies still undergo shape and coverage checks. Record unresolved regions when bounded retries end. |
| T13 | Mixed-script identifiers, one-digit quantities, %, units, “except” and “shall.” Include English, Hindi, Kannada and Tamil for releases claiming the linked schema's language scope. | Preserve the original script and critical meaning at the correct location. Publish results by claimed script. Keep unverified classes under review until validated. |

Keep occurrence counting, blinded questions and strict completion checks. Existing tests cover several component behaviors. Final output and the scorer must detect a dropped occurrence or lost polarity across the entire path. [Logic tests](../../tests/test_logic.py) · [Client tests](../../tests/test_cloudflare_client.py) · [Schema languages](../../../ferrock-extended-backend/data/isro-aitf/contract/page.schema.json)

### Stage 4 — Value verification and review

| ID | Test input or fault | Pass condition |
|---|---|---|
| T14 | Five reproduced mismatches above, plus Indian number grouping, lakh/crore, currency, percentages and units. | Use field-aware equivalence. Preserve amount, sign, scale and unit, and all meaningful identifier characters. Accept harmless grouping changes. Escalate ambiguity. |
| T15 | Swap rate and quantity, repeat a row heading, merge cells or put the candidate digits in a footer. | Independent readings must identify the same source occurrence. A whole-table box or matching dimensions cannot confirm a specific cell. Ambiguous candidates go to review. |
| T16 | Obscured date on page 447, faded digit, disputed membership number and an unreadable crop that attracts a confident vote. | Retain crop, readings and reason. Unreadable evidence cannot produce an automatic decision. Score Clef decisions alongside ordinary acceptances. |
| T17 | Invalid and valid-but-wrong dates, two valid PANs, subtotal and grand total, negative adjustment and arithmetic genuinely wrong in the scan. | Apply checks to the relevant rows and fields. Flag the discrepancy and preserve the source. A valid format cannot establish the identity of a PAN or the correctness of a date. |
| T18 | Continued table, repeated identifier differing by one digit, legitimate distinct references, printed numbering restarting, and a late finding on an already delivered page. | Distinguish PDF identity from printed folios. Preserve legitimate differences. Cross-page findings reach the reviewer for each affected page even after initial delivery. |

Keep deterministic checks. Gate automatic Clef decisions on a measured reduction in human review while maintaining the accuracy gate. [Routing design](../figures/target-map-light.svg) · [Observed decision failures](../research/rca-isro-68-t2.md)

### Stages 3–5 — Dependency failure, recovery, delivery and load

| ID | Test input or fault | Pass condition |
|---|---|---|
| T19 | One page repeatedly times out, then simulate sustained 429s, exhausted daily quota and provider-wide 5xx under concurrency. | Allow safe splits for a page-specific failure. Back off and bound work during provider failure. Preserve enough task time to checkpoint and report. Verify request counts do not multiply through splitting during throttling. |
| T20 | Missing Mistral key, OCR attempts exhausted, one Clairic batch fails, Clef cannot decide. | Keep successful reads. Mark the affected regions or values unverified with usable evidence. No automatic acceptance when required evidence is unavailable. |
| T21 | Kill the process between page and value writes, after evidence upload and before ledger update. Resume once with the same input and once with changed input or settings. | Resume from complete matching checkpoints. Recover a partial write, reject stale artifacts and preserve source identity and settings version. |
| T22 | Lose the response after a successful page PUT, duplicate a page or final task, deliver out of order, return 422 or 409. | Replay produces one logical page and matching evidence. Store the 422 reason, honor the stopped run on 409 and retry a callback without repeating OCR. |
| T23 | All pages delivered but structure missing, unsupported volume in page schema, or finish returns HTTP 200 with application status failed. | Declare the first release's supported schema and structure owner. Validate before delivery, retain reachable evidence and reconcile the returned status. Only accepted pages plus accepted required structure qualify for success. |
| T24 | Two concurrent runs, including a long mixed bundle with slow tables, escalation, a throttle interval and a restart. Compare with an uninterrupted control. | Reconcile every page and review item. Report elapsed time, p50/p95, delivered pages/hour, calls, cost, peak memory/disk and review minutes. Select an operating concurrency that passes all three release criteria. |

The documented SDK retries and individual failed-page path are useful foundations. Local page and values files are written separately. The backend can return HTTP 200 with a failed outcome when structure is missing. Both boundaries need injected-failure tests. [Failure handling](../architecture.md#failure-handling) · [Persistence code](../../src/extraction_pipeline/pipeline.py) · [Backend contract, calls 16–19](../../../study/contract-ingestion/contract-ingestion-spec.md)

## Build and optimization order

1. **Prove the scorer can fail.** Drive scoring from the requested-page manifest and independently annotated source locations. Seed a false blank, missing page, deleted row, swapped cells, duplicate overlap row and changed sign. Require each mutation to fail for its specific reason. Keep hard historical pages for regression and reserve separate held-out pages for release decisions.
2. **Close silent errors.** Prioritize typed comparison, blank detection, safe split/reassembly, grounded matching and complete-request blinding. Exercise T01–T18. Compare ordinary and automatically decided values separately. Inspect crop overlays and disputed gold by eye. Keep automatic decisions off for any class lacking evidence.
3. **Prove recovery and integration.** Exercise T19–T23 against the intended callback contract. Persist distinct outcomes for delivered, failed and awaiting review. Verify a reviewer can retrieve the original region, readings and reason after a restart. Use the existing ledger, checkpoints and per-page retries.
4. **Measure and optimize speed.** Run T24 with a fixed corpus and pinned configuration. Record a baseline and vary one factor at a time. If retries dominate, tune concurrency and backoff. If table pages dominate, improve row localization and selective crops. If human time dominates, inspect the most costly flag class. Repeat all three gates after any model, prompt, routing or concurrency change. Reject faster configurations that silently lower coverage or accuracy.

## Decisions to close during planning

1. **Product and QA, before freezing the gold set:** name supported document classes, languages and page kinds, and identify who adjudicates disputes. Include difficult real scans and ordinary pages in realistic proportions. Record denominators for each class.
2. **Backend and extraction owners, before the first integration run:** agree on schema scope, structure submission, evidence retrieval and the final callback outcome. The example schema restricts volume names. Decide whether the first release is ISRO-specific or needs the general contract. [Existing integration questions](../../../study/extraction-pipeline-production/extraction-pipeline-production.md#open-questions)
3. **Product and operations, before the volume trial:** record the service-time budget, concurrency, expected document mix and available reviewer minutes. Run extraction and review to completion to establish a sustainable operating rate.
4. **QA and release owner, before production sign-off:** attach versioned results for T01–T24, all three release metrics, remaining exceptions and the exact configuration approved for release. At the reviewed baseline, live fault injection, backend completion and representative volume results remain outstanding.

Links to the backend schema and production studies resolve in the shared Nyayanidhi workspace. Repository-local sources remain available in a standalone extraction-pipeline checkout.

## Reviews

- [Spec review, 30 November 2026](spec-review-2026-11-30.md): the README checked against this plan. Verdict NO-GO for the README as the production spec. Nine gaps, each traced from a scenario here to a README step, with measurements on volumes 6, 9 and 10 and the fix to write into the spec.
