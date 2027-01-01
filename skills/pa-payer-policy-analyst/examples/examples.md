# Examples (illustrative; do not copy values)

<example id="1" topic="AND vs OR">
Policy text: "Coverage requires (a) a diagnosis of X confirmed by a cardiologist, and (b) either (i) failure of drug A after at least 8 weeks, or (ii) contraindication to drug A."
Output: C1 = diagnosis confirmed by cardiologist; C2 = drug A tried ≥ 8 weeks and failed; C3 = contraindication to drug A.
Pathway "standard": ALL_OF(C1) AND ANY_OF(C2, C3).
</example>

<example id="2" topic="time window">
Policy text: "a negative tuberculosis test within the 12 months preceding the request."
Output criterion: {"id": "C4", "text": "Negative TB test dated within 12 months before the request date", "time_window": "12 months before request"}.
</example>

<example id="3" topic="alternative pathway">
Policy text: "Imaging is not medically necessary before 6 weeks of conservative care unless any of the following red flags are present: ..."
Output: pathway "conservative-care": ALL_OF(C1 six weeks conservative care, C2 persistent symptoms); pathway "red-flag": ANY_OF(R1, R2, R3).
</example>
