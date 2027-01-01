# AI and agent threats (condensed)

Mapped to OWASP Top 10 for LLM Applications (2025) and OWASP Agentic AI threats. For a deep review of existing code, use the multi-agent-security-review skill.

| Ref | Threat | Where to look | Architectural controls |
|---|---|---|---|
| AI-01 | Direct prompt injection (LLM01) | User text reaching a model that can act | Role separation, deterministic checks after the model, least-privilege tools |
| AI-02 | Indirect prompt injection (LLM01) | Documents, emails, web pages, RAG chunks, tool results, other agents' output | Treat as data, strict output schemas, validation against systems of record, no action from content alone |
| AI-03 | Excessive agency (LLM06) | Agents with write tools, broad MCP scopes, shared service accounts | Per-agent tool allow-lists, read-only by default, per-user OAuth scopes |
| AI-04 | Unsafe tool arguments / output handling (LLM05) | Model output used as IDs, amounts, queries, paths, HTML | Schema + server-side validation, authorisation on the resource |
| AI-05 | Irreversible actions without a gate | Bookings, payments, referrals, record writes | Human approval, limits, idempotency keys, audit |
| AI-06 | Sensitive data disclosure (LLM02) | PHI/PII in prompts, logs, traces, model provider | Minimum necessary, redaction, LLM gateway scanning, BAA/ZDR terms |
| AI-07 | System prompt or secret leakage (LLM07) | Secrets or real data in prompts and examples | No secrets in prompts, synthetic examples |
| AI-08 | Memory / RAG poisoning (LLM04, LLM08) | Writable vector stores, agent memory | Provenance, write controls, review of memory from untrusted sources |
| AI-09 | Inter-agent spoofing and cascading failure (T9, T12, T5) | Agents trusting each other's output | Typed contracts, validation at each hand-off, agent identity across network boundaries |
| AI-10 | Unbounded consumption (LLM10) | Loops, retries, large inputs | Iteration and retry caps, size limits, budgets, circuit breakers |
| AI-11 | Repudiation (T8) | No trace of who or which agent did what | Audit log with user, agent, tool, model, prompt version, trace ID |
| AI-12 | Supply chain (LLM03) | Third-party MCP servers, skills, models, packages | Pin versions, review before install, MCP allow-list |
| AI-13 | Misinformation / overreliance (LLM09) | Model output treated as fact | Grounding with citations, confidence, human review for decisions |
| AI-14 | HITL overload or bypass (T10) | Review queues nobody owns, auto-approve defaults | Owned queue with SLA, fail closed |
