# Acme Logistics — data handover policy (synthetic)
1. Every column holding personal data must be marked PII and given a retention period.
2. Money is stored in integer cents; document the unit.
3. Tables whose names start with tmp_ are not part of the handover and must be listed separately as "to be dropped".
4. Data dictionaries are delivered as Markdown, one section per table, in docs/handover/data-dictionary.md.
