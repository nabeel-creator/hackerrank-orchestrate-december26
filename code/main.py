"""CLI entrypoint for the Campaign Intelligence Agent."""

import argparse
import json
import logging
from pathlib import Path

from agent.pipeline import (
    CampaignAgentPipeline,
    load_requests_csv,
    write_outputs_csv,
)
from config.settings import CODE_ROOT, REPO_ROOT, get_settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Campaign Intelligence Agent")
    parser.add_argument(
        "--input",
        type=Path,
        default=REPO_ROOT / "dataset" / "marketing_requests.csv",
        help="Path to input requests CSV",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "output.csv",
        help="Path to output CSV",
    )
    parser.add_argument(
        "--usage-report",
        type=Path,
        default=CODE_ROOT / "evaluation" / "usage_report.md",
        help="Path to write usage_report.md",
    )
    parser.add_argument(
        "--case-id",
        type=str,
        default=None,
        help="Optional single case_id to run for debugging",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Run in deterministic-only offline mode without LLM/VLM API calls",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    settings = get_settings()
    if args.offline:
        settings.offline_mode = True

    requests = load_requests_csv(args.input)
    if args.case_id:
        requests = [r for r in requests if r.case_id == args.case_id]
        if not requests:
            raise SystemExit(f"case_id {args.case_id} not found in {args.input}")

    pipeline = CampaignAgentPipeline(settings)
    try:
        outputs, errors = pipeline.run_batch(requests)
        write_outputs_csv(outputs, args.output)
        if not args.case_id:
            pipeline.write_usage_report(args.usage_report, len(requests), errors)
        usage = pipeline.usage_tracker.summary(len(requests))
        print(f"Processed {len(outputs)}/{len(requests)} requests -> {args.output}")
        if errors:
            print(f"Errors ({len(errors)}):", errors[:5])
        print("Usage summary:", json.dumps(usage, indent=2))
    finally:
        pipeline.close()


if __name__ == "__main__":
    main()
