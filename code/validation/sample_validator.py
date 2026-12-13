"""Automated validation suite against the 37 sample requests and worked plans."""

import csv
import json
from pathlib import Path

from agent.pipeline import (
    CampaignAgentPipeline,
    OUTPUT_COLUMNS,
    load_requests_csv,
    write_outputs_csv,
)
from agent.synthesis import collect_valid_source_ids
from config.settings import REPO_ROOT, Settings
from models.output import CampaignPlanOutput


def _load_reference_sample_output(path: Path) -> dict[str, dict]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return {row["case_id"]: row for row in csv.DictReader(f)}


def validate_sample_set(
    offline: bool = True,
    out_csv: Path = REPO_ROOT / "code" / "cache" / "sample_generated_output.csv",
) -> dict:
    """Run pipeline on all 37 sample requests and validate schema, financials, evidence, and reference match."""
    settings = Settings(offline_mode=offline)
    sample_req_path = settings.dataset_dir / "sample_marketing_requests.csv"
    sample_ref_path = settings.dataset_dir / "sample_output.csv"

    requests = load_requests_csv(sample_req_path)
    refs = _load_reference_sample_output(sample_ref_path)

    pipeline = CampaignAgentPipeline(settings)
    results = {
        "total": len(requests),
        "passed": 0,
        "failed": 0,
        "exact_allocation_matches": 0,
        "exact_unallocated_matches": 0,
        "metric_mismatches": [],
        "allocation_diffs": [],
        "failures": [],
    }

    outputs: list[CampaignPlanOutput] = []
    try:
        for req in requests:
            ctx = pipeline.context_builder.build(req)
            out = pipeline.run_single(req)
            outputs.append(out)
            row = out.to_csv_row()

            case_errors: list[str] = []
            # A. Output correctness
            if list(row.keys()) != OUTPUT_COLUMNS:
                case_errors.append("Invalid CSV column order.")
            for col in OUTPUT_COLUMNS:
                if col.endswith("_json"):
                    try:
                        parsed = json.loads(row[col])
                        if not isinstance(parsed, list):
                            case_errors.append(f"{col} is not a JSON list.")
                    except Exception as exc:
                        case_errors.append(f"{col} invalid JSON: {exc}")

            # B. Financial correctness
            alloc_sum = sum(a.allocation_usd for a in out.allocations)
            if abs(alloc_sum + out.unallocated_budget_usd - req.budget_usd) > 1e-4:
                case_errors.append(
                    f"Budget mismatch: {alloc_sum} + {out.unallocated_budget_usd} != {req.budget_usd}"
                )

            perf_map = {(p.ad_id, p.scope.scope_id): p for p in ctx.performances}
            scope_totals: dict[str, float] = {}
            for a in out.allocations:
                p = perf_map.get((a.ad_variant_id, a.scope.scope_id))
                if p is None or not p.eligible_for_allocation:
                    case_errors.append(
                        f"Ineligible allocation ({a.ad_variant_id}, {a.scope.scope_id})"
                    )
                elif p.effective_max_spend_usd is not None and a.allocation_usd > p.effective_max_spend_usd + 1e-4:
                    case_errors.append(
                        f"Allocation {a.allocation_usd} exceeds cap {p.effective_max_spend_usd}"
                    )
                scope_totals[a.scope.scope_id] = scope_totals.get(a.scope.scope_id, 0.0) + a.allocation_usd

            for s in ctx.eligible_scopes:
                if s.max_spend_usd is not None and scope_totals.get(s.scope_id, 0.0) > s.max_spend_usd + 1e-4:
                    case_errors.append(
                        f"Scope {s.scope_id} total {scope_totals[s.scope_id]} exceeds {s.max_spend_usd}"
                    )

            # C. Evidence correctness
            valid_ids = collect_valid_source_ids(ctx)
            for ref in out.evidence_refs:
                if ref.source_id not in valid_ids:
                    case_errors.append(f"Invalid source_id: {ref.source_id}")

            # D. Compare with reference sample_output.csv
            ref_row = refs.get(req.case_id)
            if ref_row:
                ref_allocs = {
                    (x["ad_variant_id"], x["scope"]["scope_id"]): float(x["allocation_usd"])
                    for x in json.loads(ref_row["allocations_json"])
                }
                gen_allocs = {
                    (a.ad_variant_id, a.scope.scope_id): float(a.allocation_usd)
                    for a in out.allocations
                }
                if ref_allocs == gen_allocs:
                    results["exact_allocation_matches"] += 1
                else:
                    results["allocation_diffs"].append(
                        {
                            "case_id": req.case_id,
                            "generated": gen_allocs,
                            "reference": ref_allocs,
                        }
                    )

                ref_unalloc = float(ref_row["unallocated_budget_usd"])
                if abs(ref_unalloc - out.unallocated_budget_usd) < 1e-4:
                    results["exact_unallocated_matches"] += 1

                # Compare decision_metrics values where both exist
                ref_dm = {
                    (m["ad_variant_id"], m["scope"]["scope_id"]): m
                    for m in json.loads(ref_row["decision_metrics_json"])
                }
                for m in out.decision_metrics:
                    rm = ref_dm.get((m.ad_variant_id, m.scope.scope_id))
                    if rm:
                        if rm["primary"]["value"] != m.primary.value or rm["secondary"]["value"] != m.secondary.value:
                            results["metric_mismatches"].append(
                                {
                                    "case_id": req.case_id,
                                    "ad_id": m.ad_variant_id,
                                    "scope_id": m.scope.scope_id,
                                    "gen_primary": m.primary.value,
                                    "ref_primary": rm["primary"]["value"],
                                    "gen_secondary": m.secondary.value,
                                    "ref_secondary": rm["secondary"]["value"],
                                }
                            )

            if case_errors:
                results["failed"] += 1
                results["failures"].append({"case_id": req.case_id, "errors": case_errors})
            else:
                results["passed"] += 1

        write_outputs_csv(outputs, out_csv)
    finally:
        pipeline.close()

    return results


if __name__ == "__main__":
    res = validate_sample_set(offline=True)
    print(json.dumps(res, indent=2))
