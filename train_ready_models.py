#!/usr/bin/env python
"""
Batch Train All Ready-to-Train Models Missing Network Weights
=============================================================
Reads the latest `Project_Readiness_*.csv` (same source as the Web Dashboard's
Completion page), finds all models marked Complete / 10/10 boards whose `.pt`
weight file does NOT exist in the network weights directory, and trains them
sequentially using `training.py`'s `TrainingWorker` workflow:
  1. Network / Good Template Import (Project Learning / learning2 / learning3 / GOOD_SAMPLE)
  2. Optional CRD Capping (--max-per-crd > 0)
  3. Class Balancing (1:1 ratio via True Call template pool + strict cap)
  4. Dataset Split (70% train / 20% val / 10% test)
  5. YOLO Classification Training, Weights Deployment, Metrics & Archiving

Usage:
  yolo_env\\Scripts\\python.exe train_ready_models.py --dry-run
  yolo_env\\Scripts\\python.exe train_ready_models.py
  yolo_env\\Scripts\\python.exe train_ready_models.py --limit 10 --max-per-crd 4
"""

import argparse
import configparser
import csv
import datetime
import glob
import os
from pathlib import Path
import re
import sys
import time

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

DEFAULT_WEIGHTS_DIR = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\weights"
DEFAULT_METRICS_DIR = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Metrics"
DEFAULT_ARCHIVE_DIR = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training data"
EXCLUDED_MACHINES = {"MY13500075"}


def load_app_config(config_path: Path) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser()
    if config_path.is_file():
        cfg.read(config_path, encoding="utf-8")
    return cfg


def find_latest_readiness_csv() -> Path | None:
    """Locate the latest Project_Readiness_*.csv across root, yolo, and dashboard dirs."""
    search_dirs = [
        SCRIPT_DIR.parent,
        SCRIPT_DIR,
        SCRIPT_DIR / "Yolo web dashboard",
    ]
    candidates: list[str] = []
    for d in search_dirs:
        if d.is_dir():
            candidates.extend(glob.glob(str(d / "Project_Readiness_*.csv")))
    if not candidates:
        return None

    def _sort_key(p: str):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", os.path.basename(p))
        return (m.group(1) if m else "", os.path.getmtime(p))

    return Path(max(candidates, key=_sort_key))


def get_network_weights_set(weights_dir: str) -> set[str]:
    """Return lowercase base names of all .pt files in network weights directory."""
    if not os.path.isdir(weights_dir):
        raise FileNotFoundError(f"Network weights directory not reachable: {weights_dir}")
    return {
        f[:-3].lower().strip()
        for f in os.listdir(weights_dir)
        if f.lower().endswith(".pt") and os.path.isfile(os.path.join(weights_dir, f))
    }


def load_ready_models(csv_path: Path) -> list[dict]:
    """
    Parse Project_Readiness_*.csv using the same rules as the Web Dashboard:
    a model is ready when Boards (QTY) >= Target Boards or Readiness Status == 'Complete'.
    """
    by_model: dict[str, dict] = {}
    with csv_path.open("r", encoding="utf-8-sig", errors="ignore", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            proj = (row.get("Project / Model") or "").strip()
            if not proj:
                continue
            mach = (row.get("Machine") or "").strip()
            if mach.upper() in EXCLUDED_MACHINES:
                continue

            try:
                boards_qty = int(float(row.get("Boards (QTY)") or 0))
            except (ValueError, TypeError):
                boards_qty = 0
            try:
                target_boards = int(float(row.get("Target Boards") or 10))
            except (ValueError, TypeError):
                target_boards = 10

            status = (row.get("Readiness Status") or "").strip()
            is_ready = (target_boards > 0 and boards_qty >= target_boards) or (
                status.lower() == "complete"
            )
            if not is_ready:
                continue

            key = proj.lower().replace(".pt", "").strip()
            last_scan = (row.get("Last Scan Date") or "").strip()
            customer = (row.get("Customer") or "").strip()

            existing = by_model.get(key)
            if not existing:
                by_model[key] = {
                    "model_name": proj,
                    "key": key,
                    "boards_qty": boards_qty,
                    "target_boards": target_boards,
                    "machines": {mach} if mach else set(),
                    "customer": customer,
                    "last_scan": last_scan,
                }
            else:
                if mach:
                    existing["machines"].add(mach)
                if boards_qty > existing["boards_qty"]:
                    existing["boards_qty"] = boards_qty
                if last_scan > existing["last_scan"]:
                    existing["last_scan"] = last_scan

    models = list(by_model.values())
    models.sort(key=lambda x: (-x["boards_qty"], x["last_scan"], x["model_name"]))
    return models


def main() -> None:
    default_cfg = SCRIPT_DIR / "config.ini"

    parser = argparse.ArgumentParser(
        description="Train all 10/10 ready models from Project_Readiness_*.csv that are missing from network weights."
    )
    parser.add_argument("--csv", type=Path, default=None, help="Override Project_Readiness_*.csv path.")
    parser.add_argument("--config", type=Path, default=default_cfg, help="Path to config.ini.")
    parser.add_argument("--epochs", type=int, default=None, help="Override epochs from config.ini.")
    parser.add_argument("--base-model", type=str, default=None, help="Override base_model (e.g. yolov8n).")
    parser.add_argument(
        "--max-per-crd",
        type=int,
        default=0,
        help="Optional max images per CRD (0 = no CRD cap, use standard TrainingWorker).",
    )
    parser.add_argument("--limit", type=int, default=0, help="Max number of models to train in this run (0 = all).")
    parser.add_argument(
        "--models",
        nargs="+",
        default=None,
        help="Optional specific model name(s) to train from the ready queue.",
    )
    parser.add_argument("--force", action="store_true", help="Train even if .pt already exists in network weights.")
    parser.add_argument("--dry-run", action="store_true", help="List missing ready models without training.")
    args = parser.parse_args()

    csv_path = args.csv or find_latest_readiness_csv()
    if not csv_path or not csv_path.is_file():
        raise FileNotFoundError("No Project_Readiness_*.csv found. Pass --csv <path>.")

    cfg = load_app_config(args.config)
    weights_net_dir = cfg.get("Paths", "weights_dir", fallback=DEFAULT_WEIGHTS_DIR).strip()
    train_metrics_dir = cfg.get("Paths", "training_metrics_dir", fallback=DEFAULT_METRICS_DIR).strip()
    train_archive_dir = cfg.get("Paths", "training_archive_dir", fallback=DEFAULT_ARCHIVE_DIR).strip()
    local_weights_dir = str(SCRIPT_DIR / "weights")

    epochs = args.epochs or cfg.getint("ModelTraining", "epochs", fallback=100)
    base_model = args.base_model or cfg.get("ModelTraining", "base_model", fallback="yolov8n")
    auto_balance = cfg.getboolean("ModelTraining", "auto_balance", fallback=True)
    early_stop = cfg.getboolean("ModelTraining", "early_stopping", fallback=True)
    enable_backup = cfg.getboolean("ModelTraining", "enable_dataset_backup", fallback=True)

    ready_models = load_ready_models(csv_path)
    net_weights = get_network_weights_set(weights_net_dir)

    queue = []
    already_trained = []
    for item in ready_models:
        if not args.force and item["key"] in net_weights:
            already_trained.append(item)
        else:
            queue.append(item)

    if args.models:
        wanted = {m.lower().replace(".pt", "").strip() for m in args.models}
        queue = [item for item in queue if item["key"] in wanted]

    if args.limit and args.limit > 0:
        queue = queue[: args.limit]

    print(f"Readiness CSV       : {csv_path}")
    print(f"Network weights dir : {weights_net_dir}")
    print(f"Base model / Epochs : {base_model}-cls.pt / {epochs}")
    print(f"CRD cap             : {args.max_per_crd if args.max_per_crd > 0 else 'Disabled (full dataset)'}")
    print(f"Total 10/10 ready   : {len(ready_models)}")
    print(f"Already in weights  : {len(already_trained)}")
    print(f"Missing (to train)  : {len(queue)}")

    if args.dry_run:
        print("\n[DRY RUN] Ready models missing from network weights:")
        for idx, item in enumerate(queue, 1):
            mach_str = ",".join(sorted(item["machines"])) or "-"
            print(
                f"  {idx:>3}. {item['model_name']:<35} | Boards: {item['boards_qty']:>2}/{item['target_boards']} "
                f"| Machine(s): {mach_str:<22} | Last Scan: {item['last_scan']}"
            )
        return

    if not queue:
        print("All ready models already have weights in the network weights directory. Nothing to train.")
        return

    # Defer heavy ML imports until actual training starts
    from training import TrainingWorker
    from train_zero_image_models import CLISignalAdapter, CRDCappedTrainingWorker

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log_dir = SCRIPT_DIR / "runs" / "batch_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    batch_log_file = log_dir / f"ready_models_batch_{timestamp}.log"
    summary_csv_file = log_dir / f"ready_models_batch_{timestamp}_summary.csv"

    with summary_csv_file.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(
            ["No", "Model Name", "Status", "Boards", "Machines", "Start Time", "End Time", "Duration (s)", "Error"]
        )

    for idx, item in enumerate(queue, 1):
        m_name = item["model_name"]
        mach_str = ",".join(sorted(item["machines"])) or "-"
        print("\n" + "#" * 80)
        print(f"[{idx}/{len(queue)}] TRAINING: {m_name} (Boards: {item['boards_qty']}/{item['target_boards']}, Machine: {mach_str})")
        print("#" * 80)

        t_start = time.time()
        start_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        staged_dataset_dir = SCRIPT_DIR / "training_data" / m_name

        model_config = {
            "model_name": m_name,
            "dataset_path": str(staged_dataset_dir),
            "epochs": epochs,
            "base_model": base_model,
            "enable_import": True,
            "enable_balancing": auto_balance,
            "template_source": "",
            "network_source": "Auto-Scan",
            "workers": 0,
            "cache": False,
            "enable_early_stop": early_stop,
            "local_weights_dir": local_weights_dir,
            "network_weights_dir": weights_net_dir,
            "training_archive_dir": train_archive_dir,
            "training_metrics_dir": train_metrics_dir,
            "enable_dataset_backup": enable_backup,
        }

        signal = CLISignalAdapter(m_name, batch_log_file)
        status = "FAILED"
        err_msg = ""
        worker = None

        try:
            if args.max_per_crd > 0:
                worker = CRDCappedTrainingWorker(model_config, signal, max_per_crd=args.max_per_crd)
            else:
                worker = TrainingWorker(model_config, signal)
            worker.start()
            worker.join()

            net_saved = os.path.exists(os.path.join(weights_net_dir, f"{m_name}.pt"))
            if net_saved:
                status = "SUCCESS"
            elif signal.last_status:
                status = "FAILED"
                err_msg = signal.last_status
            else:
                status = "FAILED_NO_WEIGHTS"
                err_msg = "Training finished but output .pt weight file was not found in network weights dir."
        except KeyboardInterrupt:
            if worker and hasattr(worker, "stop"):
                worker.stop()
            status = "USER_CANCELLED"
            err_msg = "Interrupted by user"
            break
        except Exception as ex:
            status = "ERROR"
            err_msg = str(ex)
        finally:
            duration = round(time.time() - t_start, 2)
            end_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with summary_csv_file.open("a", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(
                    [idx, m_name, status, item["boards_qty"], mach_str, start_str, end_str, duration, err_msg]
                )

    print(f"\nBatch complete. Summary saved to: {summary_csv_file}")
    print(f"Detailed log saved to: {batch_log_file}")


if __name__ == "__main__":
    main()
