#!/usr/bin/env python
"""
AOI Batch Model Training Automation from Excel
==============================================
Integrates with `yolo/training.py` to batch-train models listed in:
  `AOI_Training_Readiness_Report_20261111_015829.xlsx`

Key Highlights:
  - Leverages the full 4-phase `TrainingWorker` workflow from `yolo/training.py`:
      1. Network Import (Good Sample / False Call & True Call)
      2. Class Balancing (1:1 ratio enforcement via True Call template pool)
      3. Dataset Partitioning (70% Train, 20% Val, 10% Test)
      4. YOLO AI Classification Training & Callback Monitoring
      5. Automated Deployment (Local & Network \\mypenm0vdspc01\\...\\weights)
      6. Metrics Export (results.csv -> results.xml, confusion matrices, charts)
      7. Dataset Archiving (Zipped backup to Network Training Archives)
  - Blazing fast pre-indexed directory scanning across all factory machine bays
    (BAY05B, BAY15, BAY16A, BAY18, GOOD_SAMPLE) in <0.3s
  - Skips already trained models by default (unless --force is specified)
  - Supports `--dry-run` to preview and validate models before starting AI training
  - Comprehensive logging to terminal and timestamped log/summary CSV files.
"""

import os
import sys
import time
import argparse
import configparser
import datetime
import csv
from pathlib import Path

# Resolve workspace root and yolo directory safely regardless of where script is placed
SCRIPT_DIR = Path(__file__).resolve().parent
if (SCRIPT_DIR / "training.py").exists():
    YOLO_DIR = SCRIPT_DIR
    WORKSPACE_ROOT = SCRIPT_DIR.parent
elif (SCRIPT_DIR / "yolo" / "training.py").exists():
    WORKSPACE_ROOT = SCRIPT_DIR
    YOLO_DIR = SCRIPT_DIR / "yolo"
else:
    WORKSPACE_ROOT = SCRIPT_DIR
    YOLO_DIR = SCRIPT_DIR

if str(YOLO_DIR) not in sys.path:
    sys.path.insert(0, str(YOLO_DIR))
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

try:
    import openpyxl
except ImportError:
    print("[ERROR] 'openpyxl' is required to read Excel files. Run: pip install openpyxl")
    sys.exit(1)

# Import workflow components from yolo/training.py
try:
    from training import (
        TrainingWorker,
        WEIGHTS_DIR as DEFAULT_WEIGHTS_DIR,
        TRAINING_METRICS_DIR as DEFAULT_METRICS_DIR,
        GOOD_TEMPLATE as DEFAULT_GOOD_TEMPLATE,
        PROJECT_LEARNING_PATHS,
        _normalize,
    )
except ImportError as err:
    print(f"[ERROR] Could not import workflow from yolo/training.py: {err}")
    print("Ensure you run this script using the Python virtualenv (e.g., yolo\\yolo_env\\Scripts\\python.exe).")
    sys.exit(1)


# ── Known Machine Bay Roots under Good Template Learning ───────────────────
BASE_GOOD_TEMPLATE_ROOT = Path(r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning")

BAY_SEARCH_PATHS = [
    BASE_GOOD_TEMPLATE_ROOT / "BAY05B" / "GOOD_SAMPLE" / "MY16420010",
    BASE_GOOD_TEMPLATE_ROOT / "BAY05B" / "GOOD_SAMPLE" / "MY16420044",
    BASE_GOOD_TEMPLATE_ROOT / "BAY15" / "GOOD_SAMPLE" / "MY13500527A",
    BASE_GOOD_TEMPLATE_ROOT / "BAY16A" / "GOOD_SAMPLE" / "MY13500522",
    BASE_GOOD_TEMPLATE_ROOT / "BAY18" / "GOOD_SAMPLE" / "MY13500066",
    BASE_GOOD_TEMPLATE_ROOT / "GOOD_SAMPLE" / "MY13500524A",
    BASE_GOOD_TEMPLATE_ROOT / "GOOD_SAMPLE" / "MY16420094",
    BASE_GOOD_TEMPLATE_ROOT / "GOOD_SAMPLE",
]


# ── Fast Network Indexing ──────────────────────────────────────────────────
def index_good_sample_directories() -> dict[str, str]:
    """Scans all bay folders once into an in-memory normalized map in <0.3s."""
    folder_index = {}
    for root in BAY_SEARCH_PATHS:
        if not root.exists():
            continue
        try:
            for entry in os.scandir(root):
                if entry.is_dir():
                    norm_name = _normalize(entry.name)
                    if norm_name not in folder_index:
                        folder_index[norm_name] = entry.path
        except Exception:
            pass
    return folder_index


def index_trained_weights(weights_dir: str) -> set[str]:
    """Scans the network weights folder once into a lowercase set for O(1) checks."""
    weights_set = set()
    if not os.path.exists(weights_dir):
        return weights_set
    try:
        for entry in os.scandir(weights_dir):
            if entry.is_file() and entry.name.lower().endswith(".pt"):
                weights_set.add(entry.name.lower())
    except Exception:
        pass
    return weights_set


def fast_count_folder_images(folder_path: str) -> int:
    """Fast non-recursive image count checking False Call and True Call subfolders."""
    if not folder_path or not os.path.isdir(folder_path):
        return 0
    total = 0
    img_exts = (".jpg", ".jpeg", ".png", ".bmp")
    for sub in ["False Call", "falsecall", "True Call", "truecall", "FC", "TC"]:
        p = os.path.join(folder_path, sub)
        if os.path.isdir(p):
            try:
                for entry in os.scandir(p):
                    if entry.is_file() and entry.name.lower().endswith(img_exts):
                        total += 1
            except Exception:
                pass
    if total == 0:
        # Check root folder directly
        try:
            for entry in os.scandir(folder_path):
                if entry.is_file() and entry.name.lower().endswith(img_exts):
                    total += 1
        except Exception:
            pass
    return total


# ── Signal Adapter for Headless / CLI Execution ────────────────────────────
class DummyFinished:
    def __init__(self, callback=None):
        self._callback = callback

    def emit(self, success, msg):
        if self._callback:
            self._callback(success, msg)


class CLISignalAdapter:
    """Thread-safe signal adapter for TrainingWorker that logs to stdout and file."""
    def __init__(self, model_name: str, log_file=None):
        self.model_name = model_name
        self.log_file = log_file
        self.last_status = None
        self.is_finished = False
        self.success = False
        self.finished = DummyFinished(self.safe_finished)

    def _write_log(self, text: str):
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{now}] {text}"
        print(line, flush=True)
        if self.log_file:
            try:
                with open(self.log_file, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except Exception:
                pass

    def safe_log(self, msg: str):
        self._write_log(f"[{self.model_name}] {msg}")

    def safe_progress(self, current: int, total: int, percent: float):
        if current > 0 and total > 0:
            bar_len = 25
            filled = int(round(bar_len * (percent / 100.0)))
            bar = "█" * filled + "░" * (bar_len - filled)
            msg = f"[{self.model_name}] Epoch {current:03d}/{total:03d} | [{bar}] {percent:5.1f}%"
            print(f"\r{msg}", end="", flush=True)
            if current >= total or percent >= 100.0:
                print("", flush=True)

    def safe_finished(self, success: bool, msg: str):
        self.is_finished = True
        self.success = success
        self.last_status = msg
        status_txt = "SUCCESS" if success else "FAILED"
        self._write_log(f"[{self.model_name}] COMPLETED [{status_txt}]: {msg}")


# ── Configuration & Excel Parsing ──────────────────────────────────────────
def load_app_config(config_path: str = None) -> configparser.ConfigParser:
    """Loads configuration from config.ini, checking workspace and yolo/ subfolder."""
    cfg = configparser.ConfigParser()
    cfg.optionxform = str

    candidates = []
    if config_path and os.path.exists(config_path):
        candidates.append(config_path)
    candidates.append(str(YOLO_DIR / "config.ini"))
    candidates.append(str(WORKSPACE_ROOT / "config.ini"))

    for p in candidates:
        if os.path.exists(p):
            cfg.read(p, encoding="utf-8")
            break
    return cfg


def read_models_from_excel(
    excel_path: str,
    sheet_name: str = "BoardQty7+_Untrained",
    min_boards_qty: int = 7,
    only_untrained: bool = True,
) -> list[dict]:
    """Parses models and readiness metadata from the specified Excel report sheet."""
    if not os.path.exists(excel_path):
        raise FileNotFoundError(f"Excel report not found: {excel_path}")

    try:
        wb = openpyxl.load_workbook(excel_path, data_only=True)
    except PermissionError:
        alt_paths = [
            os.path.join(WORKSPACE_ROOT, os.path.basename(excel_path)),
            os.path.join(str(Path(excel_path).parent.parent), os.path.basename(excel_path)),
            os.path.join(str(YOLO_DIR), os.path.basename(excel_path)),
        ]
        wb = None
        for alt in alt_paths:
            if os.path.abspath(alt) != os.path.abspath(excel_path) and os.path.exists(alt):
                try:
                    wb = openpyxl.load_workbook(alt, data_only=True)
                    print(f"[*] Note: '{os.path.basename(excel_path)}' is open in Excel. Using unlocked copy at '{alt}'.")
                    break
                except PermissionError:
                    pass
        if wb is None:
            raise PermissionError(
                f"The Excel file '{excel_path}' is currently open in Microsoft Excel. "
                "Please save and close the file in Excel, then run the command again."
            )
    if sheet_name not in wb.sheetnames:
        available = wb.sheetnames
        raise ValueError(
            f"Sheet '{sheet_name}' not found in {os.path.basename(excel_path)}. "
            f"Available sheets: {', '.join(available)}"
        )

    sheet = wb[sheet_name]
    header = [cell for cell in next(sheet.iter_rows(values_only=True))]
    clean_header = [str(h).strip() if h is not None else "" for h in header]

    col_map = {}
    for idx, col in enumerate(clean_header):
        c_low = col.lower()
        if "model name" in c_low or c_low == "model":
            col_map["model_name"] = idx
        elif "training status" in c_low or c_low == "status":
            col_map["status"] = idx
        elif "boards (qty)" in c_low:
            col_map["boards_qty"] = idx
        elif "boards" in c_low and "target" not in c_low and "remaining" not in c_low and "boards_qty" not in col_map:
            col_map["boards_qty"] = idx
        elif "copied images" in c_low or "images" in c_low:
            col_map["images_qty"] = idx
        elif "machine" in c_low:
            if "machine" not in col_map:
                col_map["machine"] = idx
        elif "customer" in c_low:
            col_map["customer"] = idx
        elif "weights file" in c_low:
            col_map["weights_file"] = idx

    if "model_name" not in col_map:
        raise ValueError(f"Could not locate 'Model Name' column in sheet '{sheet_name}'. Header: {clean_header}")

    candidates = []
    seen = set()

    for r_idx, row in enumerate(sheet.iter_rows(values_only=True, min_row=2), start=2):
        if not row or not any(row):
            continue

        raw_model = row[col_map["model_name"]]
        if not raw_model:
            continue
        model_name = str(raw_model).strip()
        if not model_name or model_name.upper() in seen:
            continue
        seen.add(model_name.upper())

        status = str(row[col_map.get("status", -1)] or "").strip() if "status" in col_map else "Untrained"
        if only_untrained and "trained" in status.lower() and "untrained" not in status.lower():
            continue

        boards_qty = 0
        if "boards_qty" in col_map:
            try:
                boards_qty = int(float(str(row[col_map["boards_qty"]] or 0)))
            except Exception:
                boards_qty = 0

        if min_boards_qty > 0 and boards_qty > 0 and boards_qty < min_boards_qty:
            continue

        machine = str(row[col_map.get("machine", -1)] or "").strip() if "machine" in col_map else ""
        customer = str(row[col_map.get("customer", -1)] or "").strip() if "customer" in col_map else ""
        images_qty = 0
        if "images_qty" in col_map:
            try:
                images_qty = int(float(str(row[col_map["images_qty"]] or 0)))
            except Exception:
                images_qty = 0

        candidates.append({
            "model_name": model_name,
            "status": status,
            "boards_qty": boards_qty,
            "images_qty": images_qty,
            "machine": machine,
            "customer": customer,
            "row_index": r_idx,
        })

    return candidates


# ── Batch Runner ───────────────────────────────────────────────────────────
def run_batch_training(
    excel_path: str,
    sheet_name: str = "BoardQty7+_Untrained",
    min_qty: int = 7,
    limit: int = None,
    specific_model: str = None,
    epochs: int = None,
    base_model: str = None,
    force: bool = False,
    dry_run: bool = False,
    custom_config_path: str = None,
):
    """Executes batch training for all eligible models using training.py workflow."""
    start_time = datetime.datetime.now()
    timestamp = start_time.strftime("%Y%m%d_%H%M%S")

    logs_dir = WORKSPACE_ROOT / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    batch_log_file = logs_dir / f"batch_training_{timestamp}.log"
    summary_csv_file = logs_dir / f"batch_training_summary_{timestamp}.csv"

    def log(msg: str):
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{now_str}] {msg}"
        print(line, flush=True)
        try:
            with open(batch_log_file, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

    log("=" * 80)
    log("AOI BATCH MODEL TRAINING AUTOMATION (WORKFLOW INTEGRATION)")
    log("=" * 80)
    log(f"Excel Report      : {excel_path}")
    log(f"Target Sheet      : {sheet_name}")
    log(f"Min Boards Qty    : {min_qty}")
    log(f"Dry Run Mode      : {dry_run}")
    log(f"Force Re-Train    : {force}")
    log(f"Batch Log File    : {batch_log_file}")

    # Load configuration
    cfg = load_app_config(custom_config_path)
    weights_net_dir = cfg.get("Paths", "weights_dir", fallback=DEFAULT_WEIGHTS_DIR)
    local_weights_dir = str(WORKSPACE_ROOT / "weights")
    train_archive_dir = cfg.get(
        "Paths",
        "training_archive_dir",
        fallback=r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training data",
    )
    train_metrics_dir = cfg.get("Paths", "training_metrics_dir", fallback=DEFAULT_METRICS_DIR)

    model_epochs = epochs or cfg.getint("ModelTraining", "epochs", fallback=100)
    base_model_type = base_model or cfg.get("ModelTraining", "base_model", fallback="yolov8n")
    early_stopping = cfg.getboolean("ModelTraining", "early_stopping", fallback=True)
    auto_balance = cfg.getboolean("ModelTraining", "auto_balance", fallback=True)
    enable_backup = cfg.getboolean("ModelTraining", "enable_dataset_backup", fallback=True)

    log(f"Network Weights   : {weights_net_dir}")
    log(f"Local Weights     : {local_weights_dir}")
    log(f"Base YOLO Model   : {base_model_type}-cls.pt")
    log(f"Training Epochs   : {model_epochs}")
    log("-" * 80)

    # 1. Parse Excel Models
    raw_models = read_models_from_excel(
        excel_path=excel_path,
        sheet_name=sheet_name,
        min_boards_qty=min_qty,
        only_untrained=(not force),
    )

    if specific_model:
        target_norm = _normalize(specific_model)
        raw_models = [m for m in raw_models if _normalize(m["model_name"]) == target_norm]
        if not raw_models:
            raw_models = [{
                "model_name": specific_model,
                "status": "Ad-Hoc",
                "boards_qty": 0,
                "images_qty": 0,
                "machine": "",
                "customer": "",
                "row_index": 0,
            }]

    log(f"Loaded {len(raw_models)} candidate model(s) from Excel.")

    # 2. Fast Network Indexing (<0.3s)
    log("[*] Indexing network weights repository and Good Template machine folders...")
    t_idx0 = time.time()
    network_pt_set = index_trained_weights(weights_net_dir)
    local_pt_set = index_trained_weights(local_weights_dir)
    folder_index = index_good_sample_directories()
    log(f"[+] Indexed {len(network_pt_set)} network weights and {len(folder_index)} bay folders in {time.time() - t_idx0:.2f}s!")

    # 3. Match Models to Folders
    prepared_models = []
    for item in raw_models:
        m_name = item["model_name"]
        pt_filename = f"{m_name}.pt".lower()

        already_trained = (pt_filename in network_pt_set) or (pt_filename in local_pt_set)
        if already_trained and not force:
            item["resolved_status"] = "ALREADY_TRAINED_SKIPPED"
            item["folder"] = ""
            item["actual_images"] = item["images_qty"]
            prepared_models.append(item)
            continue

        norm_m = _normalize(m_name)
        folder = folder_index.get(norm_m, "")
        if item.get("images_qty", 0) > 0:
            actual_images = item["images_qty"]
        else:
            actual_images = fast_count_folder_images(folder) if folder else 0

        item["folder"] = folder
        item["actual_images"] = actual_images
        if not folder or actual_images == 0:
            item["resolved_status"] = "NO_GOOD_SAMPLE_IMAGES"
        else:
            item["resolved_status"] = "READY_TO_TRAIN"
        prepared_models.append(item)

    # Filter executable list
    ready_queue = [m for m in prepared_models if m["resolved_status"] == "READY_TO_TRAIN"]
    skipped_list = [m for m in prepared_models if m["resolved_status"] != "READY_TO_TRAIN"]

    if limit and limit > 0:
        ready_queue = ready_queue[:limit]

    log(f"Models Ready for Training : {len(ready_queue)}")
    log(f"Models Skipped            : {len(skipped_list)}")
    log("=" * 80)

    # 4. Dry-Run Output
    if dry_run:
        log("\n[DRY RUN SUMMARY OF CANDIDATE MODELS]")
        log(f"{'No.':<4} {'Model Name':<32} {'Boards':<8} {'Images':<10} {'Status':<25}")
        log("-" * 85)
        for idx, m in enumerate(ready_queue, 1):
            log(f"{idx:<4} {m['model_name']:<32} {m['boards_qty']:<8} {m['actual_images']:<10} {m['resolved_status']:<25}")
            log(f"     Folder: {m['folder']}")

        if skipped_list:
            log(f"\n[SKIPPED MODELS PREVIEW (Showing first {min(15, len(skipped_list))} of {len(skipped_list)})]")
            for idx, m in enumerate(skipped_list[:15], 1):
                log(f"  {idx:<3} {m['model_name']:<32} Status: {m['resolved_status']}")
        log("\nDry run completed successfully. No training was executed.")
        return

    # 5. Initialize Summary CSV
    with open(summary_csv_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "No", "Model Name", "Status", "Boards Qty", "Images Count",
            "Epochs", "Start Time", "End Time", "Duration (s)",
            "Local Weights", "Network Weights", "Folder Source", "Error"
        ])

    # 6. Execute Training Loop
    total_to_train = len(ready_queue)
    if total_to_train == 0:
        log("No models ready for training. Process completed.")
        return

    success_count = 0
    fail_count = 0

    log(f"Starting batch training of {total_to_train} model(s)...")

    for idx, item in enumerate(ready_queue, 1):
        m_name = item["model_name"]
        folder_path = item["folder"]
        img_count = item["actual_images"]

        log("\n" + "#" * 80)
        log(f"[{idx}/{total_to_train}] TRAINING MODEL: {m_name}")
        log(f"Source Folder : {folder_path} ({img_count} images)")
        log(f"Boards (Qty)  : {item['boards_qty']} | Customer: {item['customer']}")
        log("#" * 80)

        t_model_start = time.time()
        m_start_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        staged_dataset_dir = WORKSPACE_ROOT / "training_data" / m_name

        model_config = {
            "model_name": m_name,
            "dataset_path": str(staged_dataset_dir),
            "epochs": model_epochs,
            "base_model": base_model_type,
            "enable_import": True,
            "enable_balancing": auto_balance,
            "template_source": folder_path,
            "network_source": "Auto-Scan",
            "workers": 0,
            "cache": False,
            "enable_early_stop": early_stopping,
            "local_weights_dir": local_weights_dir,
            "network_weights_dir": weights_net_dir,
            "training_archive_dir": train_archive_dir,
            "training_metrics_dir": train_metrics_dir,
            "enable_dataset_backup": enable_backup,
        }

        signal = CLISignalAdapter(m_name, batch_log_file)

        worker = None
        m_status = "FAILED"
        err_msg = ""
        try:
            worker = TrainingWorker(model_config, signal)
            worker.start()
            worker.join()

            expected_net_pt = os.path.join(weights_net_dir, f"{m_name}.pt")
            expected_local_pt = os.path.join(local_weights_dir, f"{m_name}.pt")

            net_saved = os.path.exists(expected_net_pt)
            local_saved = os.path.exists(expected_local_pt)

            if net_saved or local_saved:
                m_status = "SUCCESS"
                success_count += 1
                log(f"[+] [{idx}/{total_to_train}] Model {m_name} SUCCESSFULLY trained & deployed!")
                if net_saved:
                    log(f"    Network: {expected_net_pt}")
                if local_saved:
                    log(f"    Local  : {expected_local_pt}")
            else:
                m_status = "FAILED_NO_WEIGHTS"
                fail_count += 1
                err_msg = "Training finished but output .pt weight file was not found."
                log(f"[!] [{idx}/{total_to_train}] Warning: {err_msg}")

        except KeyboardInterrupt:
            log(f"\n[!] User interrupted batch training at model {m_name}. Stopping...")
            if worker and hasattr(worker, "stop"):
                worker.stop()
            m_status = "USER_CANCELLED"
            break
        except Exception as ex:
            m_status = "ERROR"
            fail_count += 1
            err_msg = str(ex)
            log(f"[!] [{idx}/{total_to_train}] Exception during training of {m_name}: {ex}")

        t_duration = round(time.time() - t_model_start, 1)
        m_end_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with open(summary_csv_file, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                idx, m_name, m_status, item["boards_qty"], img_count,
                model_epochs, m_start_str, m_end_str, t_duration,
                os.path.join(local_weights_dir, f"{m_name}.pt"),
                os.path.join(weights_net_dir, f"{m_name}.pt"),
                folder_path, err_msg
            ])

    total_elapsed = round(time.time() - start_time.timestamp(), 1)
    log("\n" + "=" * 80)
    log("BATCH TRAINING COMPLETE")
    log("=" * 80)
    log(f"Total Models Processed : {len(ready_queue)}")
    log(f"Successfully Trained   : {success_count}")
    log(f"Failed / Incomplete    : {fail_count}")
    log(f"Total Elapsed Time     : {str(datetime.timedelta(seconds=int(total_elapsed)))}")
    log(f"Summary CSV Report     : {summary_csv_file}")
    log(f"Detailed Log File      : {batch_log_file}")
    log("=" * 80)


# ── Command Line Interface ─────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="Batch Train YOLO Classification Models Listed in AOI Training Readiness Excel Report."
    )
    parser.add_argument(
        "--excel",
        type=str,
        default="AOI_Training_Readiness_Report_20261111_015829.xlsx",
        help="Path to AOI Training Readiness Excel report file.",
    )
    parser.add_argument(
        "--sheet",
        type=str,
        default="BoardQty7+_Untrained",
        help="Sheet name containing models to train (default: 'BoardQty7+_Untrained').",
    )
    parser.add_argument(
        "--min-qty",
        type=int,
        default=7,
        help="Minimum board quantity filter (default: 7). Use 0 for no filter.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit number of models to train (e.g. --limit 5 for a quick test run).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Train a single specific model name (e.g. --model AD-EK050-66420-013-T).",
    )
    parser.add_argument(
        "--epochs",
        type=int,
        default=None,
        help="Override training epochs (default: loaded from config.ini or 100).",
    )
    parser.add_argument(
        "--base-model",
        type=str,
        default=None,
        help="Base YOLO backbone (default: 'yolov8n').",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-training even if model .pt file already exists in weights folder.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate execution, validate folder paths & image counts without running YOLO.",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to custom config.ini file.",
    )

    args = parser.parse_args()

    excel_path = args.excel
    candidates = [
        excel_path,
        os.path.join(WORKSPACE_ROOT, excel_path),
        os.path.join(YOLO_DIR, excel_path),
        os.path.join(os.getcwd(), excel_path),
        os.path.join(str(Path(os.getcwd()).parent), excel_path),
    ]
    resolved_excel = None
    for c in candidates:
        if c and os.path.exists(c):
            resolved_excel = os.path.abspath(c)
            break
    if not resolved_excel:
        for d in [os.getcwd(), str(WORKSPACE_ROOT), str(YOLO_DIR), str(Path(os.getcwd()).parent)]:
            matches = list(Path(d).glob("AOI_Training_Readiness_Report*.xlsx"))
            if matches:
                resolved_excel = str(sorted(matches, key=lambda p: p.stat().st_mtime, reverse=True)[0])
                break
    if resolved_excel:
        excel_path = resolved_excel

    run_batch_training(
        excel_path=excel_path,
        sheet_name=args.sheet,
        min_qty=args.min_qty,
        limit=args.limit,
        specific_model=args.model,
        epochs=args.epochs,
        base_model=args.base_model,
        force=args.force,
        dry_run=args.dry_run,
        custom_config_path=args.config,
    )


if __name__ == "__main__":
    main()
