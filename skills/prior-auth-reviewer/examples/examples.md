# Worked examples (supervisor)

Illustrative only, using a fictional "Lakeshore Health Plan" policy set. Do not copy codes, values or policy numbers into real reviews.

<example id="1" outcome="APPROVE">
Request: CPAP (E0601) for obstructive sleep apnea G47.33, standard.
Policy LHP-DME-014 criteria: C1 sleep study AHI ≥ 15, or AHI 5–14 with symptoms; C2 face-to-face visit within 6 months before the study.
Examiner: polysomnogram 3 Oct, AHI 22; visit 12 Sep with daytime sleepiness.
Recommender: C1 MET (AHI 22), C2 MET (visit 21 days before the study).
Supervisor: both criteria have policy and chart quotes, dates check out → APPROVE.
</example>

<example id="2" outcome="PEND_FOR_INFO">
Request: physical-therapy extension beyond 20 visits.
Policy requires documented functional improvement on a standard scale at the last re-evaluation.
Examiner: progress notes say "improving" but no scale score.
Supervisor: C2 INSUFFICIENT_EVIDENCE, nothing NOT_MET → PEND_FOR_INFO: "latest re-evaluation with functional scale scores".
</example>

<example id="3" outcome="REFER_TO_CLINICAL_REVIEWER">
Request: brand-name statin; policy requires trial of two generic statins.
Examiner: one generic statin for 8 weeks, stopped for myalgia; no second trial.
Recommender: C1 NOT_MET.
Supervisor: a required criterion is not met → REFER_TO_CLINICAL_REVIEWER (not DENY), listing the gap so the clinician can consider an exception.
</example>
