# Illustrative fragments (do not copy values)

<example id="1" topic="tagging">
Source: "Staff book rooms from their phones; bookings over 4 hours need a manager's OK."
- FR-03 [SOURCE] The system shall let staff book a meeting room from a mobile browser.
- BR-02 [SOURCE] Bookings longer than 4 hours require manager approval.
- NFR-05 [INFERRED] Mobile pages usable on screens from 360 px wide (follows from "from their phones").
- FR-07 [ASSUMED] The system shall send a calendar invite on confirmation. (Fill-gaps mode only; also listed under Assumptions.)
</example>

<example id="2" topic="measurable NFR">
Source: "Answers must be accurate and fast."
- NFR-01 [INFERRED] ≥ 95% agreement with expert answers on a 200-question eval set, reviewed monthly. Threshold to be confirmed (open question Q3).
- NFR-02 [INFERRED] p95 response time ≤ 3 s for single questions. To be confirmed (Q4).
Not acceptable: "The system shall be 100% accurate."
</example>

<example id="3" topic="contradiction">
Source page 2: "inventory updates in real time"; page 5: "stock feed loaded nightly".
Open question Q1: Is stock freshness real-time or nightly? It drives the integration design (event stream vs batch) and NFR-03. Owner: product owner.
</example>
