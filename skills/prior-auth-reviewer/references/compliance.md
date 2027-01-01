# Compliance notes (US prior authorization)

These are working notes for a training project, not legal advice. Check the current federal rules, state law and the payer's contract before production use.

## Who decides

- AI may gather evidence and recommend. An adverse determination (denial, partial approval, reduction) on medical-necessity grounds must be made by a qualified clinician. That is why this system has no `DENY` output.
- Approvals can be issued under delegated rules when every criterion is documented, but the clinician owner of the policy approves those rules.

## Timelines

- Federal rules (CMS Interoperability and Prior Authorization final rule, CMS-0057-F) set decision timeframes for impacted payers from 2026: about 72 hours for expedited requests and 7 calendar days for standard requests. Some states and plan types set shorter limits.
- Record the date received and the deadline in the report, so a pend does not silently run out the clock.

## Reasons and transparency

- Every pend or referral lists the specific criteria and the documentation that would satisfy them, so the provider can respond.
- Every recommendation cites the policy (name, number, version or effective date) it used.

## PHI

- Use the minimum necessary: quote only the chart lines needed as evidence.
- No PHI in logs beyond the request ID; the audit record holds document hashes, not document text.
- Use only test data that is synthetic or properly de-identified. The evals in this repository are synthetic.
