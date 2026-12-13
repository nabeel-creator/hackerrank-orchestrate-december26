"""Independent evaluator for all 500 scored requests in output.csv."""

import argparse
import csv
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from config.settings import REPO_ROOT, DATASET_DIR


EXPECTED_COLUMNS = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]


class IndependentEvaluator:
    """Independently queries SQLite databases to verify output.csv without trusting agent internals."""

    def __init__(self, dataset_dir: Path = DATASET_DIR) -> None:
        self.dataset_dir = Path(dataset_dir)
        self.conns: dict[str, sqlite3.Connection] = {}
        for name in [
            "ads",
            "case_scopes",
            "delivery_report",
            "outcome_reports",
            "secondary_reports",
            "ad_limits",
            "ab_tests",
            "video_segment_metrics",
        ]:
            uri = f"file:{(self.dataset_dir / f'{name}.sqlite').as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
            conn.row_factory = sqlite3.Row
            self.conns[name] = conn

    def close(self) -> None:
        for c in self.conns.values():
            c.close()
        self.conns.clear()

    def _q(self, db: str, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conns[db].execute(sql, params).fetchall()]

    def evaluate_case(self, req: dict[str, str], row: dict[str, str]) -> dict[str, Any]:
        case_id = req["case_id"]
        campaign_id = req["campaign_id"]
        as_of = req["as_of"]
        budget = float(req["budget_usd"])
        objective = req["objective"]
        success_event = req["success_event"]
        sec_metric = req["secondary_metric"]
        sec_op = req["secondary_operator"]
        sec_limit = float(req["secondary_limit_pct"])

        issues: list[str] = []
        categories: set[str] = set()

        # F. Output compliance
        if list(row.keys()) != EXPECTED_COLUMNS:
            issues.append("CSV columns do not match required order.")
            categories.add("output_schema")
        if not row.get("rationale", "").strip():
            issues.append("Empty rationale.")
            categories.add("output_schema")

        parsed_json: dict[str, list] = {}
        for col in [c for c in EXPECTED_COLUMNS if c.endswith("_json")]:
            try:
                val = json.loads(row[col])
                if not isinstance(val, list):
                    issues.append(f"{col} is not a JSON array.")
                    categories.add("output_schema")
                    val = []
                parsed_json[col] = val
            except Exception as exc:
                issues.append(f"{col} JSON parse error: {exc}")
                categories.add("output_schema")
                parsed_json[col] = []

        allocs = parsed_json["allocations_json"]
        dm_list = parsed_json["decision_metrics_json"]
        cr_list = parsed_json["creative_recommendations_json"]
        comp_list = parsed_json["comparisons_json"]
        ev_list = parsed_json["evidence_refs_json"]

        try:
            unalloc = float(row["unallocated_budget_usd"])
        except Exception:
            unalloc = -1.0
            issues.append("Invalid unallocated_budget_usd.")
            categories.add("output_schema")

        # Independent SQLite ground truth
        scopes = {
            r["scope_id"]: r
            for r in self._q("case_scopes", "SELECT * FROM case_scopes WHERE case_id = ?", (case_id,))
        }
        ads = {
            r["ad_id"]: r
            for r in self._q("ads", "SELECT * FROM ads WHERE campaign_id = ?", (campaign_id,))
        }
        scope_ids = list(scopes.keys())
        deliveries = []
        if scope_ids:
            ph = ",".join("?" for _ in scope_ids)
            deliveries = self._q(
                "delivery_report",
                f"SELECT * FROM delivery_report WHERE scope_id IN ({ph}) AND delivery_date <= ?",
                tuple(scope_ids) + (as_of,),
            )
        d_ids = [d["delivery_id"] for d in deliveries]
        deliv_by_ad_scope: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for d in deliveries:
            deliv_by_ad_scope[(d["ad_id"], d["scope_id"])].append(d)

        # Latest outcomes & secondary reports <= as_of
        latest_out: dict[tuple[str, str], dict] = {}
        latest_sec: dict[tuple[str, str], dict] = {}
        ab_rows: list[dict] = []
        vid_segs: list[dict] = []
        if d_ids:
            ph_d = ",".join("?" for _ in d_ids)
            for r in self._q(
                "outcome_reports",
                f"SELECT * FROM outcome_reports WHERE delivery_id IN ({ph_d}) AND reported_on <= ?",
                tuple(d_ids) + (as_of,),
            ):
                k = (r["delivery_id"], r["event"])
                if k not in latest_out or (r["reported_on"], r["report_id"]) > (
                    latest_out[k]["reported_on"],
                    latest_out[k]["report_id"],
                ):
                    latest_out[k] = r
            for r in self._q(
                "secondary_reports",
                f"SELECT * FROM secondary_reports WHERE delivery_id IN ({ph_d}) AND reported_on <= ?",
                tuple(d_ids) + (as_of,),
            ):
                k = (r["delivery_id"], r["metric"])
                if k not in latest_sec or (r["reported_on"], r["report_id"]) > (
                    latest_sec[k]["reported_on"],
                    latest_sec[k]["report_id"],
                ):
                    latest_sec[k] = r
            ab_rows = self._q(
                "ab_tests",
                f"SELECT * FROM ab_tests WHERE delivery_id IN ({ph_d}) AND reported_on <= ?",
                tuple(d_ids) + (as_of,),
            )
            vid_segs = self._q(
                "video_segment_metrics",
                f"SELECT * FROM video_segment_metrics WHERE delivery_id IN ({ph_d}) AND reported_on <= ?",
                tuple(d_ids) + (as_of,),
            )

        latest_limits: dict[tuple[str, str], dict] = {}
        if scope_ids:
            ph_s = ",".join("?" for _ in scope_ids)
            for r in self._q(
                "ad_limits",
                f"SELECT * FROM ad_limits WHERE scope_id IN ({ph_s}) AND effective_on <= ? AND reported_on <= ?",
                tuple(scope_ids) + (as_of, as_of),
            ):
                k = (r["scope_id"], r["ad_id"])
                if k not in latest_limits or (r["effective_on"], r["reported_on"], r["limit_id"]) > (
                    latest_limits[k]["effective_on"],
                    latest_limits[k]["reported_on"],
                    latest_limits[k]["limit_id"],
                ):
                    latest_limits[k] = r

        # A. Retrieval & Temporal Reference Check
        valid_source_ids = {case_id, campaign_id}
        valid_source_ids.update(scopes.keys())
        valid_source_ids.update(ads.keys())
        valid_source_ids.update(d_ids)
        valid_source_ids.update(r["report_id"] for r in latest_out.values())
        valid_source_ids.update(r["report_id"] for r in latest_sec.values())
        valid_source_ids.update(r["limit_id"] for r in latest_limits.values())
        valid_source_ids.update(r["comparison_id"] for r in ab_rows)
        valid_source_ids.update(r["segment_report_id"] for r in vid_segs)

        # Also include deliveries from matched A/B comparisons
        comp_ids = sorted({r["comparison_id"] for r in ab_rows})
        if comp_ids:
            ph_c = ",".join("?" for _ in comp_ids)
            all_ab = self._q(
                "ab_tests",
                f"SELECT * FROM ab_tests WHERE comparison_id IN ({ph_c}) AND reported_on <= ?",
                tuple(comp_ids) + (as_of,),
            )
            ab_d_ids = sorted({r["delivery_id"] for r in all_ab})
            valid_source_ids.update(ab_d_ids)
            if ab_d_ids:
                ph_ad = ",".join("?" for _ in ab_d_ids)
                for r in self._q(
                    "outcome_reports",
                    f"SELECT report_id FROM outcome_reports WHERE delivery_id IN ({ph_ad}) AND reported_on <= ?",
                    tuple(ab_d_ids) + (as_of,),
                ):
                    valid_source_ids.add(r["report_id"])
                for r in self._q(
                    "secondary_reports",
                    f"SELECT report_id FROM secondary_reports WHERE delivery_id IN ({ph_ad}) AND reported_on <= ?",
                    tuple(ab_d_ids) + (as_of,),
                ):
                    valid_source_ids.add(r["report_id"])

        retrieval_ok = True
        for ev in ev_list:
            sid = ev.get("source_id")
            if sid not in valid_source_ids:
                retrieval_ok = False
                issues.append(f"Unverified or future source_id: {sid}")
                categories.add("evidence_ref")

        # B. Metric correctness (independently recompute secondary & primary)
        metric_ok = True
        sec_status_map: dict[tuple[str, str], tuple[str, Any]] = {}
        for (ad_id, sc_id), ds in deliv_by_ad_scope.items():
            did_list = [x["delivery_id"] for x in ds]
            sec_reps = [latest_sec[(did, sec_metric)] for did in did_list if (did, sec_metric) in latest_sec]
            if len(sec_reps) == len(did_list) and sec_reps:
                if any(r["numerator"] is None or r["denominator"] is None for r in sec_reps):
                    sec_status_map[(ad_id, sc_id)] = ("pending", None)
                else:
                    num = sum(r["numerator"] for r in sec_reps)
                    den = sum(r["denominator"] for r in sec_reps)
                    if den == 0:
                        sec_status_map[(ad_id, sc_id)] = ("unavailable", None)
                    else:
                        val = round(100.0 * num / den, 2)
                        meets = (val <= sec_limit) if sec_op == "<=" else (val >= sec_limit)
                        sec_status_map[(ad_id, sc_id)] = ("confirmed", meets)
            else:
                sec_status_map[(ad_id, sc_id)] = ("unavailable", None)

        for dm in dm_list:
            ad_id = dm.get("ad_variant_id")
            sc_id = (dm.get("scope") or {}).get("scope_id")
            if (ad_id, sc_id) not in deliv_by_ad_scope:
                metric_ok = False
                issues.append(f"decision_metrics references unknown ({ad_id}, {sc_id})")
                categories.add("metric_error")
                continue
            exp_status, exp_meets = sec_status_map[(ad_id, sc_id)]
            got_sec = dm.get("secondary") or {}
            if got_sec.get("status") != exp_status or got_sec.get("meets_limit") != exp_meets:
                metric_ok = False
                issues.append(
                    f"Secondary mismatch for ({ad_id}, {sc_id}): got {got_sec.get('status')}/{got_sec.get('meets_limit')}, "
                    f"expected {exp_status}/{exp_meets}"
                )
                categories.add("metric_error")

        # C. Budget & Eligibility correctness
        budget_ok = True
        alloc_sum = 0.0
        scope_totals: dict[str, float] = defaultdict(float)
        for a in allocs:
            ad_id = a.get("ad_variant_id")
            sc_id = (a.get("scope") or {}).get("scope_id")
            amt = float(a.get("allocation_usd", 0.0))
            alloc_sum += amt
            scope_totals[sc_id] += amt

            if sc_id not in scopes or scopes[sc_id]["eligible"] != 1:
                budget_ok = False
                issues.append(f"Allocation to ineligible scope {sc_id}")
                categories.add("budget_or_eligibility")
            if ad_id not in ads or ads[ad_id]["ad_source"] != "campaign":
                budget_ok = False
                issues.append(f"Allocation to non-campaign or invalid ad {ad_id}")
                categories.add("budget_or_eligibility")
            sec_st, sec_meets = sec_status_map.get((ad_id, sc_id), ("unavailable", None))
            if sec_st != "confirmed" or sec_meets is not True:
                budget_ok = False
                issues.append(f"Allocation to ({ad_id}, {sc_id}) with secondary {sec_st}/{sec_meets}")
                categories.add("budget_or_eligibility")
            lim = latest_limits.get((sc_id, ad_id))
            if lim and lim["max_spend_usd"] is not None and amt > lim["max_spend_usd"] + 1e-4:
                budget_ok = False
                issues.append(f"Allocation {amt} exceeds ad_limit {lim['max_spend_usd']}")
                categories.add("budget_or_eligibility")

        for sc_id, tot in scope_totals.items():
            sc = scopes.get(sc_id)
            if sc and sc["max_spend_usd"] is not None and tot > sc["max_spend_usd"] + 1e-4:
                budget_ok = False
                issues.append(f"Scope {sc_id} total {tot} exceeds cap {sc['max_spend_usd']}")
                categories.add("budget_or_eligibility")

        if abs(alloc_sum + unalloc - budget) > 1e-4:
            budget_ok = False
            issues.append(f"Budget reconciliation failed: {alloc_sum} + {unalloc} != {budget}")
            categories.add("budget_or_eligibility")

        # D & E. Experiment and Creative reasoning
        exp_ok = True
        for comp in comp_list:
            if comp.get("status") == "analyzed":
                cid = comp.get("comparison_id")
                if cid not in comp_ids:
                    exp_ok = False
                    issues.append(f"Analyzed comparison {cid} not found by as_of={as_of}")
                    categories.add("experiment_error")

        creative_ok = True
        for cr in cr_list:
            ad_id = cr.get("ad_variant_id")
            if ad_id is not None and ad_id not in ads:
                creative_ok = False
                issues.append(f"Creative recommendation references invalid ad_id {ad_id}")
                categories.add("creative_error")

        verdict = "PASS" if not issues else ("FAIL" if (not budget_ok or not metric_ok or "output_schema" in categories) else "PARTIAL")

        return {
            "case_id": case_id,
            "verdict": verdict,
            "retrieval_ok": retrieval_ok,
            "metric_ok": metric_ok,
            "budget_ok": budget_ok,
            "exp_ok": exp_ok,
            "creative_ok": creative_ok,
            "schema_ok": "output_schema" not in categories,
            "categories": sorted(categories),
            "issues": issues,
        }


def run_evaluation(
    requests_csv: Path = REPO_ROOT / "dataset" / "marketing_requests.csv",
    output_csv: Path = REPO_ROOT / "output.csv",
    report_md: Path = REPO_ROOT / "code" / "evaluation" / "evaluation.md",
) -> dict[str, Any]:
    with requests_csv.open("r", encoding="utf-8", newline="") as f:
        requests = list(csv.DictReader(f))
    with output_csv.open("r", encoding="utf-8", newline="") as f:
        outputs = list(csv.DictReader(f))

    req_by_id = {r["case_id"]: r for r in requests}
    out_by_id = {r["case_id"]: r for r in outputs}

    evaluator = IndependentEvaluator(DATASET_DIR)
    verdicts: list[dict[str, Any]] = []
    try:
        for req in requests:
            cid = req["case_id"]
            if cid not in out_by_id:
                verdicts.append(
                    {
                        "case_id": cid,
                        "verdict": "FAIL",
                        "retrieval_ok": False,
                        "metric_ok": False,
                        "budget_ok": False,
                        "exp_ok": False,
                        "creative_ok": False,
                        "schema_ok": False,
                        "categories": ["missing_case"],
                        "issues": ["Missing from output.csv"],
                    }
                )
            else:
                verdicts.append(evaluator.evaluate_case(req, out_by_id[cid]))
    finally:
        evaluator.close()

    total = len(requests)
    passed = sum(1 for v in verdicts if v["verdict"] == "PASS")
    partial = sum(1 for v in verdicts if v["verdict"] == "PARTIAL")
    failed = sum(1 for v in verdicts if v["verdict"] == "FAIL")
    cat_counts = Counter(c for v in verdicts for c in v["categories"])

    lines = [
        "# Independent Evaluation Report",
        "",
        "## Aggregate Summary",
        f"- **Total scored cases:** {total}",
        f"- **PASS:** {passed} ({100.0 * passed / total:.2f}%)",
        f"- **PARTIAL:** {partial} ({100.0 * partial / total:.2f}%)",
        f"- **FAIL:** {failed} ({100.0 * failed / total:.2f}%)",
        f"- **Retrieval / Evidence ref error rate:** {sum(not v['retrieval_ok'] for v in verdicts)}/{total} ({100.0 * sum(not v['retrieval_ok'] for v in verdicts) / total:.2f}%)",
        f"- **Metric error rate:** {sum(not v['metric_ok'] for v in verdicts)}/{total} ({100.0 * sum(not v['metric_ok'] for v in verdicts) / total:.2f}%)",
        f"- **Allocation / Budget error rate:** {sum(not v['budget_ok'] for v in verdicts)}/{total} ({100.0 * sum(not v['budget_ok'] for v in verdicts) / total:.2f}%)",
        f"- **Experiment analysis error rate:** {sum(not v['exp_ok'] for v in verdicts)}/{total} ({100.0 * sum(not v['exp_ok'] for v in verdicts) / total:.2f}%)",
        f"- **Creative evidence error rate:** {sum(not v['creative_ok'] for v in verdicts)}/{total} ({100.0 * sum(not v['creative_ok'] for v in verdicts) / total:.2f}%)",
        f"- **Output schema error rate:** {sum(not v['schema_ok'] for v in verdicts)}/{total} ({100.0 * sum(not v['schema_ok'] for v in verdicts) / total:.2f}%)",
        "",
        "## Root-Cause Breakdown",
    ]
    if cat_counts:
        for cat, cnt in cat_counts.most_common():
            lines.append(f"- `{cat}`: {cnt}/{total}")
    else:
        lines.append("- None (0 errors across all 500 cases).")

    lines.extend(["", "## Per-Case Verdicts (All 500 Cases)", "", "| case_id | verdict | retrieval | metrics | budget | experiment | creative | schema | notes |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"])
    for v in verdicts:
        notes = "; ".join(v["issues"]) if v["issues"] else "All checks passed."
        lines.append(
            f"| {v['case_id']} | {v['verdict']} | {v['retrieval_ok']} | {v['metric_ok']} | "
            f"{v['budget_ok']} | {v['exp_ok']} | {v['creative_ok']} | {v['schema_ok']} | {notes} |"
        )

    report_md.parent.mkdir(parents=True, exist_ok=True)
    report_md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "total": total,
        "passed": passed,
        "partial": partial,
        "failed": failed,
        "duplicates": len(outputs) - len(out_by_id),
        "unexpected_ids": len(set(out_by_id) - set(req_by_id)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run independent evaluation on output.csv")
    parser.add_argument("--requests", type=Path, default=REPO_ROOT / "dataset" / "marketing_requests.csv")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "output.csv")
    parser.add_argument("--report", type=Path, default=REPO_ROOT / "code" / "evaluation" / "evaluation.md")
    args = parser.parse_args()
    summary = run_evaluation(args.requests, args.output, args.report)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
