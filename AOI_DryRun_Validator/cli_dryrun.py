"""
Headless CLI entrypoint for AOI Historical Folder Discovery & Dry-Run Gate 2/3 Validation.

Examples:
    python cli_dryrun.py --discover --tier1 --max-per-model 10
    python cli_dryrun.py --discover --models KEE4981-66634-006-T,KEM9800-66610-030-T --tier1 --tier2
    python cli_dryrun.py --run --models KEE4981-66634-006-T --max-boards 5 --conf 0.98
    python cli_dryrun.py --export-excel report.xlsx --export-ini summary_dryrun.ini
"""
import os
import sys
import argparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import config
import db
import analyzer
import dry_run_engine


def main():
    parser = argparse.ArgumentParser(description="AOI Dry-Run Validator & Gate 2/3 CLI")
    parser.add_argument("--excel", help="Override path to AOI history Excel")
    parser.add_argument("--models", help="Comma-separated model names (omit for all trained)")
    parser.add_argument("--machines", help="Comma-separated machine names filter")
    parser.add_argument("--discover", action="store_true", help="Discover network board folders")
    parser.add_argument("--tier1", action="store_true", default=True, help="Use Tier 1 AOP Machine Summary index")
    parser.add_argument("--no-tier1", action="store_true", help="Disable Tier 1 index")
    parser.add_argument("--tier2", action="store_true", help="Enable Tier 2 direct network date-folder scan")
    parser.add_argument("--max-per-model", type=int, default=20, help="Max discovered folders per model")
    parser.add_argument("--run", action="store_true", help="Execute read-only YOLO dry-run inference")
    parser.add_argument("--max-boards", type=int, default=5, help="Max boards to dry-run per model")
    parser.add_argument("--conf", type=float, default=None, help="Confidence threshold override")
    parser.add_argument("--include-tested", action="store_true", help="Re-test already tested folders")
    parser.add_argument("--export-excel", help="Export Gate 2/3 Excel report to path")
    parser.add_argument("--export-ini", help="Export summary_dryrun.ini to path")
    args = parser.parse_args()

    db.init_db()
    stats = analyzer.reload_base_data(args.excel)
    print(f"[CLI] Loaded: {stats}")

    models_list = [m.strip() for m in args.models.split(",") if m.strip()] if args.models else None
    machines_list = [m.strip() for m in args.machines.split(",") if m.strip()] if args.machines else None

    if args.discover:
        res = analyzer.discover_folders_sync(
            model_names=models_list,
            machines_filter=machines_list,
            use_tier1=not args.no_tier1,
            use_tier2=args.tier2,
            max_per_model=args.max_per_model,
        )
        print(f"[CLI] Discovery summary: {res}")

    if args.run:
        if not models_list:
            catalog = analyzer.build_unified_model_catalog()
            models_list = [m["model"] for m in catalog if m["has_weights"] and m["discovered_folders"] > 0]
        ok, msg, job_id = dry_run_engine.runner.start_job(
            models_list=models_list,
            max_boards_per_model=args.max_boards,
            confidence_threshold=args.conf,
            skip_already_tested=not args.include_tested,
            run_async=False,
        )
        print(f"[CLI] Dry-run result: ok={ok}, job_id={job_id}, msg={msg}")

    if args.export_excel:
        out = dry_run_engine.export_gate_report_excel(args.export_excel)
        print(f"[CLI] Exported Excel report: {out}")

    if args.export_ini:
        out = dry_run_engine.export_summary_ini(args.export_ini)
        print(f"[CLI] Exported summary INI: {out}")


if __name__ == "__main__":
    main()
