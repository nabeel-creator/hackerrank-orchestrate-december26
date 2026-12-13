# Token Usage, Cost, and Performance Report

- **Execution Mode:** Mode B: Deterministic Offline Mode
- **Requests processed:** 500
- **Error count:** 0 (0.00%)

## Model Usage & Cost
- **Provider:** None (Deterministic Offline)
- **Configured Models:** `gemini-2.5-flash` (text), `gemini-2.5-flash` (vision)
- **Total Model Calls:** 0
- **Input Tokens:** 0
- **Output Tokens:** 0
- **Total Tokens:** 0
- **Average Tokens / Request:** 0.0
- **Estimated Total Cost (USD):** $0.000000
- **Estimated Cost / Request (USD):** $0.000000

### Per-Model Breakdown
- No external LLM/VLM API calls were made (Deterministic Offline Mode; 0 tokens, $0.00).

## System Performance (Measured)
- **Total Pipeline Time:** 2.966s
- **Average Time / Request:** 5.93 ms
- **Context Retrieval + Metrics + Creative Inspection:** 2.872s
- **Constrained Optimization (LP):** 0.037s
- **Synthesis & Pydantic Validation:** 0.057s

### Slowest 5 Requests
- `case_372`: 41.56 ms (context=41.21 ms, opt=0.12 ms, syn=0.23 ms)
- `case_361`: 41.40 ms (context=41.23 ms, opt=0.06 ms, syn=0.11 ms)
- `case_192`: 38.44 ms (context=38.26 ms, opt=0.06 ms, syn=0.12 ms)
- `case_71`: 37.87 ms (context=37.69 ms, opt=0.06 ms, syn=0.12 ms)
- `case_320`: 36.03 ms (context=35.82 ms, opt=0.08 ms, syn=0.12 ms)
