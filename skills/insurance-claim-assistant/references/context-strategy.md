# Context strategy for long policies and multi-day claims

A homeowners or commercial policy with endorsements easily runs past 100 pages, and an adjuster may work one claim over days or weeks. Two problems follow: the document does not fit comfortably beside the conversation, and facts buried in the middle get missed. This file says how to handle both.

## 1. Document placement

- Put documents first and the question last. Models attend best to the start and the end of the context.
- Wrap each document in `<document source="..." pages="...">` so quotes can be traced back.
- Keep the policy text stable between turns (same file, same order). In an API deployment this lets the policy sit in the cached prefix (`cache_control` on the last policy block), so follow-up questions do not pay full price for it again.

## 2. Map the policy before reading it (clause index)

1. List headings and clause IDs with their page markers (for example `grep -nE '^#|^\*\*[A-Z0-9]+\.' policy.md` plus the page markers).
2. Save the index in the case memory: clause ID, title, page.
3. Read in full the sections that decide coverage: Declarations, relevant definitions, the insuring agreement, the **whole** exclusions section, conditions, and every attached endorsement.
4. Name what you skipped (rating tables, privacy notices, state amendments not attached).

Why not search for keywords only? Exclusions often use different words from the claim note ("surface water" vs "the river came in"), and endorsements at the back of the document can delete or restore an exclusion in the middle. Reading those sections whole is cheap compared with a wrong denial.

## 3. Quote-first map-reduce for very large documents

When even the decisive sections are too long to read together:

1. **Chunk** by section or clause, not by fixed size, so a clause is never split.
2. **Map**: for each chunk, extract verbatim quotes relevant to the question, with clause ID and page. Sub-agents can do this in parallel with clean contexts and return only the quotes.
3. **Reduce**: merge the quotes, remove duplicates, and flag conflicts (for example, an endorsement that changes an exclusion).
4. **Answer** only from the merged quotes, with citations.

## 4. Multi-day conversations

| Technique | What to do here |
|---|---|
| Prune | After a document is checked, keep only the facts and quotes you extracted, not the whole document or the tool output |
| Compact | At the end of a session, summarise into the case memory: facts, decisions, open questions; keep the last exchange in full if work is mid-step |
| Memory | The case memory file (`templates/case-memory.md`) is the source of truth across days. It holds the clause index so the next session reads only the pages it needs |
| Sub-agent isolation | Use separate sub-agents for heavy reading (one per document) so the main conversation holds results, not raw text |

"Stale" means: not needed by the next step. After validation, the next step needs the policy number, the facts established and the decisions, not the validation dialogue.

## 5. Budget (illustrative, per request)

| Part | Share |
|---|---|
| Skill instructions and examples | small and fixed; cached |
| Policy sections actually needed | largest share; cached when reused |
| Case memory | small |
| Claim documents for this turn | as needed |
| Output | reserve enough for JSON plus summary |
