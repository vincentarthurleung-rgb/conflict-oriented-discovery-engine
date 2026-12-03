# System A machine dual review policy v1

Status: implemented opt-in policy, approved by the operator in this chat on 2026-11-30. This is machine review authority under an explicit system policy, not independent scientific validation or Human Gold.

## Authority and evidence

`machine-dual-review-v1` uses the same configured model in two separate requests. Each lane sees only the bound source evidence, the structured object, and the frozen rubric. Neither lane sees extractor reasoning, the other lane's result, or any System B review. This is procedural isolation; same-model errors may be correlated.

System A authenticates requests, exact raw responses, parsed decisions, policy/runtime versions, and native/source revisions using its local issuer and immutable authorization artifacts. The issuer key is outside run/report artifacts. Self-reported JSON flags, copied hashes, names, annotations and System B Gold are not credentials. Offline issuer namespaces cannot authorize live publication.

Core and Context need every required criterion to PASS in both lanes. Differences, insufficient evidence, invalid references and malformed responses remain pending in A's queue. Existing structural, component-linkage, canonical-identity, experimental-design, measurement, species/granularity and causal-direction gates still apply. Native projection uses the existing offline resolver and intervention semantics from cited source text; it cannot infer identities or causal authority from a review verdict. Positive/negative regulation share the direction-independent regulation variable during L3 alignment; their signs remain separate.

Literal raw component fields are kept separate from extracted semantic values. A paraphrase is retained as an extracted value, never relabeled as a verbatim quote. Extractor review reasons, confidence and eligibility verdicts are removed from review inputs. The unchanged native payload remains available for provenance and existing gates.

Two core reviewers may explicitly propose the same typed component links using existing component IDs and source citations. Every proposed endpoint must belong to that observation, and both endpoint evidence and the specific relation must be supported. A qualifying agreement creates a new immutable Core revision and a new Context binding; it never edits the original extraction, invents biological identities, or derives links from component counts. Structural and scientific gates run again on the revision.

## L4 and automatic publication

L4 executes qualification, authenticated Context entry, literal Context Difference, separate factor comparability and explanatory-power assessments, and a separate whole-pair direct-comparability/interaction assessment. Literal equality and missing-value shape never determine scientific severity or explanatory power. Existing staging adjudication remains staging-only.

Every required factor must have an explicit assessment. Formal confirmation requires dual agreement, `none` or `minor` comparability severity, explicit `not_explanatory`, and approved whole-pair direct comparability, interactions and factor coverage. A `minor` result requires a source-grounded caveat from each lane, and all caveats are published. Severity is never aggregated by maximum or averaged. `major/blocking`, unknown, not-applicable or incomplete assessments cannot automatically confirm a conflict. Potential or sufficient explanation yields its own non-conflict outcome; missing explanatory evidence never defaults to `not_explanatory`.

System A directly publishes eligible machine-reviewed decisions to its result store and read-only Atlas snapshots. Hypotheses reference the authenticated decision and caveats and remain unvalidated, with experimental-validation requirements. Publication is idempotent on scientific inputs and versions, independent of local replay paths. Changed source frontiers, source bytes, runtime/policy or credentials remove old results from the active set while preserving history. Snapshot readers omit changed-source results. No public internet publication is implied.

## Operator recovery and System B

Pending decisions are handled through A's local `a-review-queue` / `a-submit-review` commands, bound to the exact revision, explicit source references and a complete rubric. Local operator identity and the decision artifact are audited. A new resume is required; historical runs are not rewritten. These are explicit A operator resolutions, not fabricated second model reviews or Human Gold. Invalid or changed-source resolutions cannot be reused.

Automatic conflict confirmation still requires authentic two-lane machine agreement for both Core records, both Context records and the pair. An operator resolution cannot stand in for those receipts or trigger automatic formal publication. Corrected materials require the corresponding version-bound machine reviews before that path can complete.

System B remains a data-quality, annotation and quantitative evaluation system and a read-only consumer of A snapshots. Its scores, assignments, blind-review outputs, adjudication, Gold and development notes have no route into A's policy inputs. New machine-result endpoints deny blind-review roles and expose no issuer keys. No existing B account is granted A decision authority.

## Execution and acceptance

Configuration and spending approval bind the policy fingerprint, model/pricing and stage list. `machine-reviewed-v1` uses `case_stages_v7`; default development/V3 and immutable v5/v6 packages retain their semantics. V2 remains an explicit additional candidate pass, with production contract `not_activated`.

The raw/extracted separation is an explicit new-mode assembly contract. Existing development assembly remains byte-compatible with frozen records; old linkage and native-proposition proof packets are not silently upgraded. The new stage contract assesses applicability after reviewed Core revisions so downstream candidates bind the current revision.

The authorized acceptance budget is a single case-wide cumulative maximum of USD 20, USD 2 per request, 40 sends and at most two attempts per logical request. Resume does not reset the ledger. Only a bound HTTP 429 may use bounded automatic retry; unknown sends require reconciliation. The `accept-machine` command checks two pinned previously acquired source windows; this is bounded development acceptance and does not certify whole-publication coverage, Builder/Quality re-execution, fresh evaluation, or scientific success.
