# Lecture 3: Claude API in practice, structured output, skills and Beads

## Setup
```bash
uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt
export ANTHROPIC_API_KEY=...   # set globally in ~/.bashrc, never in code
```

## 1. First Messages API call: `01_basic_message.py`
Haiku answers "main components of a RAG system". At `max_tokens=500` the answer is cut off (`stop_reason: max_tokens`); at 1,500 it ends with `end_turn`.

## 2. Reliable structured output: `invoice_extract.py`
```bash
.venv/bin/python invoice_extract.py samples/invoice_clean.txt samples/invoice_bad_totals.txt
```
The pipeline:
1. Strict tool schema with nullable fields.
2. Forced `tool_choice`.
3. Pydantic type checks.
4. Business rules: line items = subtotal, and subtotal + tax = total.
5. One retry with an `is_error` tool result, then `NEEDS_REVIEW`.

The system prompt is cached, and every call is logged as one JSON line to `logs/`.

| Sample | Result |
|---|---|
| `invoice_clean.txt` | ACCEPTED. Date normalised to ISO 8601, ₹ → INR, missing PO → `null`. |
| `invoice_bad_totals.txt` | NEEDS_REVIEW. The printed total is wrong by $10; the model re-recorded the printed figures instead of "fixing" them. |

## 3. Multi-agent travel booking with Beads: `travel_booking/`, `demo.py`
```bash
.venv/bin/python demo.py         # happy path + 3 failure scenarios
.venv/bin/python -m pytest -q    # 69 tests
```
1. A planner wrote the shared contract (`models.py`) and created Beads tasks with dependencies.
2. Four agents (flight, hotel, car rental, payment) each claimed a ready task and built it **in parallel**.
3. The orchestrator task unblocked once all four were closed.

The orchestrator searches in parallel, enforces the budget, authorises payment before booking, and rolls everything back if a booking or the payment capture fails.

Lesson: all four agents reported the same gap. `Option` carries no route, city or traveller count, so each one encoded those in its option ID. Make the shared contract complete before agents build against it in parallel.
