"""End-to-end Campaign Intelligence Agent pipeline with stage timing and safe checkpointing."""

import csv
import json
import logging
import time
from pathlib import Path
from typing import Optional

from agent.synthesis import SynthesisEngine
from agent.usage_tracker import UsageTracker
from config.settings import Settings, get_settings
from creative.inspector import CreativeInspector
from data.context_builder import ContextBuilder
from data.database import DatabasePool
from data.retrieval import EvidenceRetriever
from models.output import CampaignPlanOutput
from models.request import MarketingRequest
from optimization.budget_optimizer import optimize_budget


logger = logging.getLogger("campaign_agent")


OUTPUT_COLUMNS = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]


def load_requests_csv(csv_path: Path) -> list[MarketingRequest]:
    """Load and validate requests from a competition CSV file."""
    requests: list[MarketingRequest] = []
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            cleaned = {k: (None if v == "" else v) for k, v in row.items()}
            requests.append(MarketingRequest(**cleaned))
    return requests


def write_outputs_csv(outputs: list[CampaignPlanOutput], out_path: Path) -> None:
    """Write validated CampaignPlanOutput records atomically to UTF-8 LF CSV."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".csv.tmp")
    with tmp_path.open("w", encoding="utf-8", newline="\n") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for item in outputs:
            writer.writerow(item.to_csv_row())
    tmp_path.replace(out_path)


class CampaignAgentPipeline:
    """Orchestrates deterministic retrieval, metrics, optimization, creative inspection, and synthesis."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.usage_tracker = UsageTracker()
        self.db_pool = DatabasePool(self.settings.dataset_dir)
        self.retriever = EvidenceRetriever(self.db_pool, self.settings.dataset_dir)
        self.creative_inspector = CreativeInspector(self.settings, self.usage_tracker)
        self.context_builder = ContextBuilder(self.retriever, self.creative_inspector)
        self.synthesis_engine = SynthesisEngine(self.settings, self.usage_tracker)
        self.timings: list[dict] = []

    def run_single(self, request: MarketingRequest) -> CampaignPlanOutput:
        """Process a single MarketingRequest end-to-end with stage timing."""
        t0 = time.perf_counter()
        t_ctx0 = time.perf_counter()
        context = self.context_builder.build(request)
        t_ctx = time.perf_counter() - t_ctx0

        t_opt0 = time.perf_counter()
        opt_result = optimize_budget(request, context.performances)
        t_opt = time.perf_counter() - t_opt0

        t_syn0 = time.perf_counter()
        out = self.synthesis_engine.synthesize(context, opt_result)
        t_syn = time.perf_counter() - t_syn0

        total = time.perf_counter() - t0
        self.timings.append(
            {
                "case_id": request.case_id,
                "context_s": round(t_ctx, 5),
                "optimize_s": round(t_opt, 5),
                "synthesize_s": round(t_syn, 5),
                "total_s": round(total, 5),
            }
        )
        return out

    def run_batch(
        self, requests: list[MarketingRequest]
    ) -> tuple[list[CampaignPlanOutput], list[str]]:
        """Process a list of MarketingRequests, logging failures without losing the run."""
        outputs: list[CampaignPlanOutput] = []
        errors: list[str] = []
        self.timings.clear()
        for req in requests:
            try:
                outputs.append(self.run_single(req))
            except Exception as exc:
                logger.exception("Failed processing %s: %s", req.case_id, exc)
                errors.append(f"{req.case_id}: {exc}")
        return outputs, errors

    def write_usage_report(self, report_path: Path, num_requests: int, errors: list[str]) -> None:
        """Write real measured token usage, model breakdown, and stage timings to markdown."""
        summary = self.usage_tracker.summary(num_requests)
        mode = "Mode A: Live AI Mode (Gemini)" if self.settings.llm_enabled else "Mode B: Deterministic Offline Mode"

        total_t = sum(t["total_s"] for t in self.timings)
        avg_t = total_t / max(1, len(self.timings))
        ctx_t = sum(t["context_s"] for t in self.timings)
        opt_t = sum(t["optimize_s"] for t in self.timings)
        syn_t = sum(t["synthesize_s"] for t in self.timings)
        slowest = sorted(self.timings, key=lambda x: -x["total_s"])[:5]

        lines = [
            "# Token Usage, Cost, and Performance Report",
            "",
            f"- **Execution Mode:** {mode}",
            f"- **Requests processed:** {num_requests}",
            f"- **Error count:** {len(errors)} ({100.0 * len(errors) / max(1, num_requests):.2f}%)",
            "",
            "## Model Usage & Cost",
            f"- **Provider:** {'Google Gemini' if self.settings.llm_enabled else 'None (Deterministic Offline)'}",
            f"- **Configured Models:** `{self.settings.gemini_text_model}` (text), `{self.settings.gemini_vision_model}` (vision)",
            f"- **Total Model Calls:** {summary['total_calls']}",
            f"- **Input Tokens:** {summary['total_input_tokens']}",
            f"- **Output Tokens:** {summary['total_output_tokens']}",
            f"- **Total Tokens:** {summary['total_tokens']}",
            f"- **Average Tokens / Request:** {summary['avg_tokens_per_request']}",
            f"- **Estimated Total Cost (USD):** ${summary['estimated_total_cost_usd']:.6f}",
            f"- **Estimated Cost / Request (USD):** ${summary['estimated_cost_per_request_usd']:.6f}",
            "",
            "### Per-Model Breakdown",
        ]
        if summary["models"]:
            for m in summary["models"]:
                lines.append(
                    f"- `{m['model']}`: calls={m['calls']}, failures={m['failures']}, retries={m['retries']}, "
                    f"in={m['input_tokens']}, out={m['output_tokens']}, total={m['total_tokens']}, cost=${m['estimated_cost_usd']:.6f}"
                )
        else:
            lines.append("- No external LLM/VLM API calls were made (Deterministic Offline Mode; 0 tokens, $0.00).")

        lines.extend(
            [
                "",
                "## System Performance (Measured)",
                f"- **Total Pipeline Time:** {total_t:.3f}s",
                f"- **Average Time / Request:** {avg_t * 1000:.2f} ms",
                f"- **Context Retrieval + Metrics + Creative Inspection:** {ctx_t:.3f}s",
                f"- **Constrained Optimization (LP):** {opt_t:.3f}s",
                f"- **Synthesis & Pydantic Validation:** {syn_t:.3f}s",
                "",
                "### Slowest 5 Requests",
            ]
        )
        for s in slowest:
            lines.append(
                f"- `{s['case_id']}`: {s['total_s']*1000:.2f} ms "
                f"(context={s['context_s']*1000:.2f} ms, opt={s['optimize_s']*1000:.2f} ms, syn={s['synthesize_s']*1000:.2f} ms)"
            )

        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def close(self) -> None:
        """Release database connections."""
        self.db_pool.close()
