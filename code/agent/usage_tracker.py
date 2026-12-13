"""Token usage, latency, and cost tracking for LLM and VLM calls."""

from collections import defaultdict
from pydantic import BaseModel, Field


# Approximate per-1M token pricing (USD) for reporting; actuals come from API usage_metadata
MODEL_PRICING_PER_1M = {
    "gemini-2.5-flash": {"input": 0.15, "output": 0.60},
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
    "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
}


class ModelUsageStats(BaseModel):
    """Aggregated usage for one model."""

    model: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    retries: int = 0
    failures: int = 0
    total_latency_s: float = 0.0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def estimated_cost_usd(self) -> float:
        rates = MODEL_PRICING_PER_1M.get(self.model, {"input": 0.15, "output": 0.60})
        return round(
            (self.input_tokens / 1_000_000) * rates["input"]
            + (self.output_tokens / 1_000_000) * rates["output"],
            6,
        )


class UsageTracker:
    """Tracks real API token counts, calls, retries, and latency across a run."""

    def __init__(self) -> None:
        self._by_model: dict[str, ModelUsageStats] = {}
        self._by_purpose: dict[str, int] = defaultdict(int)

    def record(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        purpose: str = "synthesis",
        latency_s: float = 0.0,
        retries: int = 0,
    ) -> None:
        if model not in self._by_model:
            self._by_model[model] = ModelUsageStats(model=model)
        s = self._by_model[model]
        s.calls += 1
        s.input_tokens += int(input_tokens)
        s.output_tokens += int(output_tokens)
        s.retries += int(retries)
        s.total_latency_s += float(latency_s)
        self._by_purpose[purpose] += 1

    def record_failure(self, model: str) -> None:
        if model not in self._by_model:
            self._by_model[model] = ModelUsageStats(model=model)
        self._by_model[model].failures += 1

    def summary(self, num_requests: int) -> dict:
        total_calls = sum(s.calls for s in self._by_model.values())
        total_in = sum(s.input_tokens for s in self._by_model.values())
        total_out = sum(s.output_tokens for s in self._by_model.values())
        total_tok = total_in + total_out
        total_cost = round(sum(s.estimated_cost_usd for s in self._by_model.values()), 6)
        n = max(1, num_requests)
        return {
            "num_requests": num_requests,
            "total_calls": total_calls,
            "total_input_tokens": total_in,
            "total_output_tokens": total_out,
            "total_tokens": total_tok,
            "avg_tokens_per_request": round(total_tok / n, 2),
            "estimated_total_cost_usd": total_cost,
            "estimated_cost_per_request_usd": round(total_cost / n, 6),
            "models": [s.model_dump() | {"total_tokens": s.total_tokens, "estimated_cost_usd": s.estimated_cost_usd} for s in self._by_model.values()],
        }
