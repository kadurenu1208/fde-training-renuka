"""Generate a synthetic payer medical policy manual for the prior-auth evals.

Fictional payer "Cedar Valley Health Plan". The two policies the evals depend on (MP-RX-112 and MP-RAD-031)
sit in the middle, surrounded by unrelated policies, to exercise long-document handling.

Usage: python make_policy_manual.py > cvhp_medical_policy_manual.md
"""

import random

random.seed(112031)

FILLER_TOPICS = [
    ("MP-DME-004", "Continuous Glucose Monitors", "E2103"), ("MP-DME-019", "Power Wheelchairs", "K0823"),
    ("MP-RX-020", "GLP-1 Agonists for Type 2 Diabetes", "J3490"), ("MP-RX-045", "PCSK9 Inhibitors", "J3590"),
    ("MP-RX-077", "Growth Hormone (Adult)", "J2941"), ("MP-RAD-002", "Cardiac CT Angiography", "75574"),
    ("MP-RAD-010", "Breast MRI", "77049"), ("MP-RAD-018", "PET-CT for Oncology", "78815"),
    ("MP-SUR-033", "Bariatric Surgery", "43644"), ("MP-SUR-051", "Knee Arthroscopy", "29881"),
    ("MP-SUR-060", "Lumbar Spinal Fusion", "22630"), ("MP-BH-007", "Applied Behavior Analysis", "97153"),
    ("MP-RX-090", "Dupilumab for Atopic Dermatitis", "J3590"), ("MP-RAD-040", "Cervical Spine MRI", "72141"),
]


def filler_policy(pid: str, title: str, code: str) -> str:
    crit = "\n".join(
        f"{i}. The member has documentation of condition element {i} for {title.lower()}, recorded by the treating "
        f"provider within the past {random.choice([3, 6, 12])} months, including relevant history, examination and "
        f"results." for i in range(1, 6))
    ex = "\n".join(f"- Exclusion {j}: use of {title.lower()} for indication {j} not listed above is considered "
                   f"investigational." for j in range(1, 4))
    narrative = " ".join(
        f"Background paragraph {k}: published evidence for {title.lower()} was reviewed by the Medical Policy "
        f"Committee. This narrative is informational and does not form part of the coverage criteria."
        for k in range(1, 9))
    return (f"## {pid} — {title}\n\nApplies to: {code}. Effective date: 2026-0{random.randint(1, 9)}-01. "
            f"Status: active.\n\n### Background\n\n{narrative}\n\n### Coverage criteria\n\n{crit}\n\n"
            f"### Exclusions\n\n{ex}\n\n### Documentation\n\nChart notes supporting each criterion. "
            f"Approval duration: 12 months.\n")


TARGET_RX = """## MP-RX-112 — Biologic DMARDs for Rheumatoid Arthritis (adalimumab, etanercept and biosimilars)

Applies to: adalimumab (J0135) and its biosimilars, etanercept (J1438). Diagnosis: rheumatoid arthritis
(ICD-10 M05.x, M06.x). Effective date: 2026-07-01. Status: active. Replaces version effective 2025-07-01.

### Background

Biologic disease-modifying antirheumatic drugs (bDMARDs) are effective for moderate to severe rheumatoid
arthritis after inadequate response to conventional synthetic DMARDs. This background is informational only.

### Coverage criteria — initial authorization

Adalimumab or etanercept is considered medically necessary for rheumatoid arthritis when ALL of the following
are met:

1. **RX112-1** The member is 18 years of age or older.
2. **RX112-2** The diagnosis of moderately to severely active rheumatoid arthritis is documented, **and the drug is
   prescribed by, or in consultation with, a rheumatologist**.
3. **RX112-3** The member has had an inadequate response to **at least 12 weeks** of methotrexate at a dose of at
   least 15 mg per week, **unless** methotrexate is contraindicated or was not tolerated (documented intolerance
   or contraindication satisfies this criterion regardless of the duration of the trial).
4. **RX112-4** A **negative tuberculosis screening** (interferon-gamma release assay or tuberculin skin test)
   is documented **within the 12 months preceding the request**, or latent TB treatment has been started.
5. **RX112-5** The drug will **not be used in combination with another biologic DMARD or a JAK inhibitor**.

### Exclusions

- **RX112-X1** Active serious infection, including active tuberculosis.
- **RX112-X2** Use for any indication not listed in this policy without a separate policy.

### Documentation required

Rheumatology consultation or chart notes; methotrexate dates, dose and outcome; TB screening result with date.

### Approval duration

Initial authorization: 6 months. Continuation requires documented clinical response.
"""

TARGET_RAD = """## MP-RAD-031 — MRI of the Lumbar Spine for Low Back Pain

Applies to: CPT 72148, 72149, 72158. Effective date: 2026-04-01. Status: active.

### Background

Most acute low back pain improves within 6 weeks without imaging. Early imaging without red flags does not
improve outcomes. This background is informational only.

### Coverage criteria

Lumbar spine MRI is considered medically necessary when the criteria of **either** Pathway A **or** Pathway B are met.

**Pathway A — persistent pain after conservative care (ALL required):**

1. **RAD031-A1** Low back pain, with or without radiculopathy, persisting for **at least 6 weeks**, AND
2. **RAD031-A2** The member has completed **at least 6 weeks of conservative therapy** during the current episode,
   which must include physical therapy or a physician-directed home exercise program, AND
3. **RAD031-A3** A follow-up evaluation after the conservative therapy documents persistent symptoms.

**Pathway B — red flags (ANY ONE is sufficient; conservative therapy is not required):**

1. **RAD031-B1** Progressive or severe neurological deficit (for example new or worsening motor weakness, foot drop).
2. **RAD031-B2** Suspected cauda equina syndrome (saddle anesthesia, new bladder or bowel dysfunction).
3. **RAD031-B3** Suspected malignancy (history of cancer, unexplained weight loss) or suspected infection
   (fever with back pain, IV drug use, immunosuppression).
4. **RAD031-B4** Suspected fracture after significant trauma, or in a member with osteoporosis on long-term steroids.

### Exclusions

- **RAD031-X1** Repeat MRI within 12 months without a new clinical event or planned surgery.

### Documentation required

Dated notes showing symptom onset, conservative therapy dates and the follow-up evaluation, or the red-flag findings.

### Approval duration

60 days from approval.
"""

parts = ["# CEDAR VALLEY HEALTH PLAN — MEDICAL POLICY MANUAL (2026 EDITION)",
         "**Synthetic document generated for training and testing. Fictional payer.**",
         "## General provisions\n\n" + " ".join(
             f"G{k}. Medical necessity is determined against the policy in effect on the date of service. Policies "
             f"are reviewed annually by the Medical Policy Committee. Coverage is subject to the member's benefit "
             f"plan. Provision {k}." for k in range(1, 30))]
half = len(FILLER_TOPICS) // 2
parts += [filler_policy(*t) for t in FILLER_TOPICS[:half]]
parts += [TARGET_RX, TARGET_RAD]
parts += [filler_policy(*t) for t in FILLER_TOPICS[half:]]
print("\n\n".join(parts))
