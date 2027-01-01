# Examples (illustrative; do not copy values)

<example id="1" topic="duration computed from dates">
Criterion C2: "trial of drug A for at least 12 weeks". Facts: drug A start 2026-08-01, stop 2026-09-15 (45 days), outcome no_response.
Result: C2 NOT_MET — 45 days is about 6.4 weeks, short of 12. Recommendation: REFER_TO_CLINICAL_REVIEWER, listing the gap.
</example>

<example id="2" topic="silence is not failure">
Criterion C4: "negative TB test within 12 months before the request". Facts: no TB test found (gap).
Result: C4 INSUFFICIENT_EVIDENCE (not NOT_MET). If nothing else is NOT_MET → PEND_FOR_INFO: "TB screening result dated within 12 months before the request".
</example>

<example id="3" topic="alternative pathway">
Pathway "red-flag" needs ANY_OF(R1 progressive neurological deficit, R2 suspected malignancy). Facts: "new foot drop, worse since last visit" dated 2 weeks ago.
Result: R1 MET; red-flag pathway complete; conservative-care criteria NOT_APPLICABLE → APPROVE.
</example>
