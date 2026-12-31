"""Generate a synthetic ~100-page homeowners policy for testing the insurance-claim-assistant skill.

Fictional insurer and insured. Deterministic output (seeded). The clauses the evals depend on are placed
in the middle of the document on purpose, to exercise "lost in the middle" handling.

Usage: python make_policy.py > policy_HO-2291-7734.md
"""

import random

random.seed(7734)
WORDS_PER_PAGE = 420
pages: list[str] = []
buf: list[str] = []


def emit(text: str) -> None:
    buf.append(text)


def flush_pages() -> None:
    """Split buffered text into pages of roughly WORDS_PER_PAGE words, keeping paragraphs whole."""
    page: list[str] = []
    count = 0
    for para in "\n\n".join(buf).split("\n\n"):
        n = len(para.split())
        if count + n > WORDS_PER_PAGE and page:
            pages.append("\n\n".join(page))
            page, count = [], 0
        page.append(para)
        count += n
    if page:
        pages.append("\n\n".join(page))
    buf.clear()


STATES = ["Arizona", "California", "Colorado", "Connecticut", "Florida", "Georgia", "Illinois", "Indiana", "Iowa",
          "Kansas", "Kentucky", "Louisiana", "Maryland", "Michigan", "Minnesota", "Missouri", "Nevada", "New Jersey",
          "New York", "North Carolina", "Ohio", "Oregon", "Pennsylvania", "Tennessee", "Texas", "Utah", "Virginia",
          "Washington", "Wisconsin"]
TOPICS = ["cancellation notice periods", "nonrenewal notice", "appraisal procedure", "suit against us",
          "mortgage clause", "concealment or fraud", "loss payment timing", "premium refund method",
          "mediation of disputes", "right to inspect", "subrogation", "recovered property"]


def filler_paragraph(state: str, topic: str, k: int) -> str:
    days = random.choice([10, 15, 20, 30, 45, 60])
    return (f"{k}. With respect to {topic}, for property located in {state}, the provisions of the policy are "
            f"amended so that any period stated for {topic} is not less than {days} days where {state} law "
            f"requires a longer period. All other terms of the policy apply unchanged. This amendment does not "
            f"broaden coverage, create coverage for any excluded peril, or change any limit of liability, "
            f"deductible or sub-limit shown in the Declarations or in an attached endorsement.")


# ---------------------------------------------------------------- front matter (pages ~1-6)
emit("# NORTHWIND MUTUAL INSURANCE COMPANY\n\n## HOMEOWNERS POLICY — SPECIAL FORM (HO-NW 3) — EDITION 01/2026")
emit("**This document is fictional and synthetic. It was generated for training and testing only.**")
emit("## DECLARATIONS\n\n"
     "| Item | Value |\n|---|---|\n"
     "| Policy number | HO-2291-7734 |\n"
     "| Named insured | Dana R. Whitfield |\n"
     "| Residence premises | 418 Larkspur Lane, Dayton, Ohio 45419 |\n"
     "| Policy period | 12:01 a.m. 1 April 2026 to 12:01 a.m. 1 April 2027, standard time at the residence premises |\n"
     "| Coverage A — Dwelling | USD 420,000 |\n"
     "| Coverage B — Other Structures | USD 42,000 |\n"
     "| Coverage C — Personal Property | USD 210,000 |\n"
     "| Coverage D — Loss of Use | USD 84,000 |\n"
     "| Coverage E — Personal Liability | USD 300,000 each occurrence |\n"
     "| Coverage F — Medical Payments | USD 5,000 each person |\n"
     "| Section I deductible | USD 1,000 per loss, all perils |\n"
     "| Mortgagee | First Buckeye Savings Bank, loan 55-901-22 |\n")
emit("### Forms and endorsements attached at inception\n\n"
     "- HO-NW 3 (01/2026) Homeowners Special Form\n"
     "- NW-E04 (01/2026) Water Back-Up and Sump Discharge, limit USD 10,000\n"
     "- NW-E11 (01/2026) Scheduled Personal Property: one ring, USD 6,500\n"
     "- NW-E22 (01/2026) Ohio Amendatory Endorsement\n")
emit("### Optional coverages NOT purchased\n\n"
     "- NW-E30 Flood Coverage Endorsement — **not purchased**\n"
     "- NW-E31 Earth Movement Endorsement — not purchased\n"
     "- NW-E40 Home Business Endorsement — not purchased\n")
emit("Countersigned by the authorised representative. Premium and rating details are in Schedule R.")
for i in range(1, 9):
    emit(f"Notice {i}. " + " ".join(
        f"Please read your policy carefully. Coverage is subject to all terms, conditions, exclusions and "
        f"endorsements. Words in bold have special meaning (see DEFINITIONS). Notice paragraph {i}.{j}."
        for j in range(1, 7)))
flush_pages()

# ---------------------------------------------------------------- definitions (pages ~7-14)
emit("## DEFINITIONS")
defs = [
    ("bodily injury", "bodily harm, sickness or disease, including required care, loss of services and death that results"),
    ("business", "a trade, profession or occupation engaged in on a full-time, part-time or occasional basis"),
    ("flood", "surface water, waves, tidal water, tsunami, overflow of a body of water or spray from any of these, "
              "whether or not driven by wind, including the release of water held by a dam, levee or seawall"),
    ("fungi", "any type or form of fungus, including mould or mildew, and any mycotoxins, spores, scents or "
              "by-products produced or released by fungi"),
    ("insured location", "the residence premises and any premises used by an insured in connection with it"),
    ("occurrence", "an accident, including continuous or repeated exposure to substantially the same harmful conditions"),
    ("property damage", "physical injury to, destruction of, or loss of use of tangible property"),
    ("residence premises", "the one-family dwelling where you reside, shown as the residence premises in the Declarations"),
    ("sudden and accidental", "happening abruptly and unexpectedly, and not over a period of time"),
]
for n, (term, meaning) in enumerate(defs, 1):
    emit(f"**D{n}. \"{term.title()}\"** means {meaning}.")
    for m in range(1, 7):
        emit(f"D{n}.{m} Interpretation note: for the purpose of \"{term}\", the meaning above applies in every "
             f"section of this policy unless an endorsement states a different meaning. Headings are for "
             f"convenience only and do not limit the meaning. Note {m} of {n}.")
flush_pages()

# ---------------------------------------------------------------- general filler (pages ~15-40)
emit("## SCHEDULE R — RATING AND PREMIUM INFORMATION")
for row in range(1, 120):
    emit(f"R{row}. Rating factor {row}: territory {random.randint(10, 99)}, protection class "
         f"{random.randint(1, 9)}, construction frame, factor {random.uniform(0.8, 1.3):.3f}. "
         f"This factor is used for premium calculation only and does not affect coverage.")
emit("## CLAIM SERVICE AND PRIVACY INFORMATION")
for k in range(1, 60):
    emit(f"P{k}. We collect and use personal information to underwrite and service your policy and to handle "
         f"claims. We may share it with adjusters, repairers and reinsurers as permitted by law. You may request "
         f"access to the information we hold about you. Service note {k}.")
flush_pages()

# ---------------------------------------------------------------- SECTION I core (middle of document)
emit("## SECTION I — PROPERTY COVERAGES")
emit("**I.1 Coverage A — Dwelling.** We cover the dwelling on the residence premises, including attached "
     "structures, and materials on the residence premises used to construct, alter or repair it.")
emit("**I.2 Coverage C — Personal Property.** We cover personal property owned or used by an insured while it "
     "is anywhere in the world. Special limits apply under I.2.a.")
emit("**I.2.a Special limits.** USD 1,500 for loss by theft of jewellery, watches and furs, unless scheduled under "
     "NW-E11. USD 2,500 for loss by theft of firearms. USD 3,000 for business property on the residence premises.")
emit("**I.3 Perils insured against — Coverages A and B.** We insure against direct physical loss to property "
     "described in Coverages A and B, except as excluded in I.4 and in SECTION I — EXCLUSIONS (I.6).")
emit("**I.3.b Sudden water discharge.** We cover sudden and accidental discharge or overflow of water or steam "
     "from within a plumbing, heating, air-conditioning or fire-protective sprinkler system or a household "
     "appliance, including the cost of tearing out and replacing any part of the building necessary to repair "
     "the system or appliance. We do not cover the system or appliance from which the water escaped.")
emit("**I.4 Losses not insured under Coverages A and B.** We do not insure loss:")
emit("**I.4.c Continuous seepage or leakage.** Caused by constant or repeated seepage or leakage of water or "
     "steam over a period of **14 or more days** from within a plumbing, heating or air-conditioning system or "
     "household appliance, which results in deterioration, rot or fungi. This exclusion does not apply if the "
     "seepage or leakage was hidden within walls or ceilings and unknown to all insureds.")
emit("**I.4.f Wear and tear.** Caused by wear and tear, marring, deterioration, mechanical breakdown, latent "
     "defect, smog, rust or corrosion.")
emit("**I.5 Fungi, wet rot and dry rot — limited coverage.** If loss by fungi, wet rot or dry rot results from "
     "a peril we insure, we will pay for remediation, removal and testing, **subject to a total limit of USD "
     "5,000** for all loss in the policy period, regardless of the number of claims. This limit is part of, "
     "not in addition to, the Coverage A limit.")
emit("## SECTION I — EXCLUSIONS")
emit("**I.6** We do not insure for loss caused directly or indirectly by any of the following. Such loss is "
     "excluded regardless of any other cause or event contributing concurrently or in any sequence to the loss.")
emit("**I.6.a Ordinance or law.** Enforcement of any ordinance or law regulating construction or repair, "
     "except as provided under Additional Coverages.")
emit("**I.6.b Earth movement.** Earthquake, landslide, mudflow, subsidence or sinkhole, unless NW-E31 is attached.")
emit("**I.6.c Water.** (1) **Flood**, whether or not driven by wind; (2) water or water-borne material which "
     "backs up through sewers or drains or overflows from a sump, **except as provided by NW-E04 if attached**; "
     "(3) water below the surface of the ground seeping through foundations, walls or floors. This exclusion "
     "applies whether the water damage is caused by or results from human or animal forces or any act of "
     "nature. Direct loss by fire or explosion resulting from water damage is covered.")
emit("**I.6.d Neglect.** Neglect of an insured to use all reasonable means to save and preserve property at "
     "and after the time of a loss.")
emit("**I.6.e Intentional loss.** Any loss arising out of an act an insured commits or conspires to commit "
     "with the intent to cause a loss.")
emit("## SECTION I — CONDITIONS")
emit("**I.9 Duties after loss.** In case of a loss to covered property, you must see that the following are done: "
     "(a) give prompt notice to us; (b) **in case of theft, notify the police within 48 hours of discovering the "
     "loss and give us the police report number**; (c) protect the property from further damage and keep records "
     "of repair costs; (d) prepare an inventory of damaged personal property showing quantity, description, actual "
     "cash value and amount of loss, with bills or receipts; (e) **send us a signed, sworn proof of loss within 60 "
     "days after our request**.")
emit("**I.10 Loss settlement.** Covered property losses are settled at replacement cost for buildings under "
     "Coverage A and B, and at actual cash value for personal property unless the replacement-cost provision "
     "applies. We pay no more than the smallest of the limit of liability, the replacement cost or the amount "
     "actually and necessarily spent.")
emit("**I.11 Deductible.** Unless otherwise noted, we pay only the part of the total of all loss payable under "
     "Section I that exceeds the Section I deductible shown in the Declarations.")
emit("**I.12 Policy period.** This policy applies only to loss which occurs during the policy period.")
flush_pages()

# ---------------------------------------------------------------- Section II + amendatory filler (pages ~45-95)
emit("## SECTION II — LIABILITY COVERAGES")
for k in range(1, 40):
    emit(f"II.{k}. If a claim is made or a suit is brought against an insured for damages because of bodily "
         f"injury or property damage caused by an occurrence to which this coverage applies, we will provide a "
         f"defence at our expense by counsel of our choice. Liability provision {k}. Section II does not apply "
         f"to property damage to property owned by an insured.")
emit("## STATE AMENDATORY PROVISIONS (INFORMATION ONLY — ONLY NW-E22 OHIO IS ATTACHED TO THIS POLICY)")
k = 1
for state in STATES:
    emit(f"### Amendatory provisions — {state} (not attached to this policy)")
    for topic in TOPICS:
        emit(filler_paragraph(state, topic, k))
        k += 1
flush_pages()

# ---------------------------------------------------------------- endorsements (end of document)
emit("## ENDORSEMENTS ATTACHED TO THIS POLICY")
emit("### NW-E04 (01/2026) WATER BACK-UP AND SUMP DISCHARGE\n\n"
     "**E04.1** Exclusion I.6.c(2) is deleted for direct physical loss caused by water which backs up through "
     "sewers or drains or overflows from a sump pump, even if the overflow results from mechanical breakdown of "
     "the sump pump. **E04.2** The most we pay for all loss under this endorsement in the policy period is **USD "
     "10,000**. **E04.3** This endorsement does not cover loss caused by flood, as defined, even if the flood water "
     "enters through sewers or drains.")
emit("### NW-E11 (01/2026) SCHEDULED PERSONAL PROPERTY\n\n**E11.1** Scheduled item: one platinum ring, "
     "appraisal dated 12 February 2025, agreed value **USD 6,500**. Covered against risks of direct physical loss "
     "anywhere in the world, including mysterious disappearance. The I.2.a theft limit does not apply to this item. "
     "**E11.2** No deductible applies to scheduled property.")
emit("### NW-E22 (01/2026) OHIO AMENDATORY ENDORSEMENT\n\n**E22.1** Condition I.9(e) is amended: the proof of loss "
     "is due within 60 days after our written request, and we will provide the form. **E22.2** Nothing in this "
     "endorsement changes I.9(b).")
emit("### NW-E30 FLOOD COVERAGE ENDORSEMENT — SPECIMEN ONLY, NOT PURCHASED\n\n"
     "Specimen wording provided for information. If purchased, it would delete Exclusion I.6.c(1) up to a limit of "
     "USD 250,000. **This endorsement is not part of policy HO-2291-7734.**")
flush_pages()

out = []
for n, page in enumerate(pages, 1):
    out.append(f"<!-- Page {n} of {len(pages)} | Policy HO-2291-7734 -->\n\n{page}")
print("\n\n---\n\n".join(out))
