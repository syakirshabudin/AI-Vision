import os
import sys
import shutil
import random
import re
import datetime
import threading
import concurrent.futures
import warnings
import gc
import stat
import time
import csv
from collections import defaultdict
import xml.etree.ElementTree as ET
from xml.dom import minidom
from pathlib import Path
import yaml
import configparser

import torch

# pyrefly: ignore [missing-import]
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QTextEdit,
    QLabel,
    QProgressBar,
    QFileDialog,
    QLineEdit,
    QGroupBox,
    QGridLayout,
    QFormLayout,
    QSpinBox,
    QCheckBox,
    QComboBox,
    QTabWidget,
    QMessageBox,
    QScrollArea,
    QFrame,
    QSplitter,
    QSizePolicy,
)

# pyrefly: ignore [missing-import]
from PyQt5.QtCore import Qt, pyqtSignal, QObject, QTimer, QThread

# pyrefly: ignore [missing-import]
from PyQt5.QtGui import QFont, QIcon

# pyrefly: ignore [missing-import]
from ultralytics import YOLO

# ── Network Path Constants ─────────────────────────────────────────────────
WEIGHTS_DIR = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\weights"
TRAINING_METRICS_DIR = (
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Metrics"
)
PROJECT_LEARNING_PATHS = [
    r"\\mypenm0vdspc01\vdspc_image\Project Learning",
    r"\\mypenm0vdspc01\vdspc_image\Project learning2",
    r"\\mypenm0vdspc01\vdspc_image\Project learning3",
    r"\\mypenm0vdspc01\vdspc_image\pennypro03_Project Learning1",
]
ACTIVE_LEARNING = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Active Learning"
GOOD_TEMPLATE_BASE = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning"
GOOD_TEMPLATE = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning\GOOD_SAMPLE"
EXCLUDED_MACHINES = {"MY13500075", "MY13500074"}
BOARD_READINESS_TARGET = 10
PASS_LIKE_STATUSES = {
    "PASS",
    "P",
    "MANUAL_JEMMS_PASS",
    "PASS_MANUAL_JEMMS",
    "PASS_MANUAL_VERIFIED",
    "MANUAL PASS",
}

FC_FOLDER = "False Call"
TC_FOLDER = "True Call"
IMG_EXT = (".jpg", ".jpeg", ".png", ".bmp")
DEFAULT_MAX_IMAGES_PER_CRD = 15


def convert_results_csv_to_xml( 
    csv_path: str, xml_path: str, model_name: str = ""
) -> bool:
    """Parses YOLO training results.csv and writes a formatted, comprehensive XML document."""
    if not os.path.exists(csv_path):
        return False

    try:
        root = ET.Element("training_report")

        # Metadata
        meta = ET.SubElement(root, "metadata")
        ET.SubElement(meta, "model_name").text = str(model_name)
        ET.SubElement(meta, "generated_at").text = datetime.datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        ET.SubElement(meta, "source_file").text = os.path.basename(csv_path)

        rows = []
        with open(csv_path, mode="r", encoding="utf-8") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if not header:
                return False
            clean_headers = [h.strip() for h in header]
            for r in reader:
                if not r or not any(x.strip() for x in r):
                    continue
                row_dict = {
                    clean_headers[i]: r[i].strip()
                    for i in range(min(len(clean_headers), len(r)))
                }
                rows.append(row_dict)

        if not rows:
            return False

        # Summary calculation
        summary = ET.SubElement(root, "summary")
        ET.SubElement(summary, "total_epochs").text = str(len(rows))

        best_acc = -1.0
        best_epoch = None
        for r in rows:
            for k in ["metrics/accuracy_top1", "accuracy_top1", "metrics/accuracy"]:
                if k in r:
                    try:
                        acc_val = float(r[k])
                        if acc_val > best_acc:
                            best_acc = acc_val
                            best_epoch = r.get("epoch", "")
                    except ValueError:
                        pass

        if best_epoch is not None:
            ET.SubElement(summary, "best_epoch").text = str(best_epoch)
            ET.SubElement(summary, "best_accuracy_top1").text = f"{best_acc:.5f}"

        last_row = rows[-1]
        for key in [
            "train/loss",
            "val/loss",
            "metrics/accuracy_top1",
            "metrics/accuracy_top5",
        ]:
            if key in last_row:
                clean_tag = key.replace("/", "_").replace(" ", "_")
                ET.SubElement(summary, f"final_{clean_tag}").text = str(last_row[key])

        # Detailed epochs
        epochs_elem = ET.SubElement(root, "epochs")
        for r in rows:
            ep_num = r.get("epoch", "")
            ep_elem = ET.SubElement(epochs_elem, "epoch", attrib={"number": ep_num})
            for col_name, val in r.items():
                if col_name == "epoch":
                    continue
                tag_name = (
                    col_name.replace("/", "_")
                    .replace(" ", "_")
                    .replace("%", "pct")
                    .replace("-", "_")
                )
                if tag_name and not tag_name[0].isalpha():
                    tag_name = f"metric_{tag_name}"
                sub = ET.SubElement(ep_elem, tag_name)
                sub.text = str(val)

        raw_xml = ET.tostring(root, encoding="utf-8")
        parsed = minidom.parseString(raw_xml)
        pretty_xml = parsed.toprettyxml(indent="  ", encoding="utf-8")

        os.makedirs(os.path.dirname(os.path.abspath(xml_path)), exist_ok=True)
        with open(xml_path, "wb") as f:
            f.write(pretty_xml)
        return True
    except Exception:
        return False


def _normalize(name: str) -> str:
    """Normalize a folder/model name for fuzzy matching (strip separators, lowercase)."""
    return name.lower().replace("-", "").replace(" ", "").replace("_", "")


def find_model_folder(base_dir: str, model_name: str) -> str:
    """Find a subfolder inside base_dir whose name fuzzy-matches model_name.
    Returns the exact matching path, or '' if not found."""
    if not os.path.isdir(base_dir):
        return ""
    # 1. Exact match first
    exact = os.path.join(base_dir, model_name)
    if os.path.isdir(exact):
        return exact
    # 2. Fuzzy match using os.scandir (avoids per-entry SMB stat calls)
    target = _normalize(model_name)
    try:
        with os.scandir(base_dir) as it:
            for entry in it:
                if _normalize(entry.name) == target and entry.is_dir():
                    return entry.path
    except Exception:
        pass
    return ""


def count_images(folder: str) -> int:
    if not os.path.isdir(folder):
        return 0
    return sum(1 for f in os.listdir(folder) if f.lower().endswith(IMG_EXT))


def _normalize_class_folder(folder_name: str) -> "str | None":
    """Map class folder variants (e.g. 'False Call', 'FC', 'True Call', 'TC') to canonical class names."""
    norm = (
        (folder_name or "")
        .strip()
        .lower()
        .replace(" ", "")
        .replace("_", "")
        .replace("-", "")
    )
    if norm in ("falsecall", "fc"):
        return "falsecall"
    if norm in ("truecall", "tc"):
        return "truecall"
    return None


def extract_crd(filename: str) -> str:
    """
    Extract a normalized lowercase Component Reference Designator (CRD),
    e.g. 'cr200', 'u46', 'c180', 'r567', 'rp8', 'at32', 'j2', 'p5', 'r822', 'cr1',
    from AOI image filenames across Project Learning and Good Template Learning.
    """
    stem = Path(filename).stem.strip()
    if not stem:
        return "unknown"

    # Strip optional leading copied-folder prefixes (e.g. 'goodtpl_FalseCall_', 'FalseCall_', 'TrueCall_')
    stem = re.sub(
        r"^(?:goodtpl_(?:false\s*call|true\s*call|fc|tc)_|(?:false\s*call|true\s*call)_|goodtpl_)",
        "",
        stem,
        flags=re.IGNORECASE,
    )

    # Strip known verdict/SSM suffixes
    stem = re.sub(
        r"_(?:ssm_)?(?:unknown|true\s*call|false\s*call)(?:_.*)?$",
        "",
        stem,
        flags=re.IGNORECASE,
    )
    stem = re.sub(r"_ssm$", "", stem, flags=re.IGNORECASE)

    def _clean_token(tok: str) -> str:
        t = (tok or "").strip()
        t = re.sub(r"^\d+-", "", t)
        t = t.lower()
        return t or "unknown"

    def _pick_trailing_crd(segment: str) -> str:
        parts = [p for p in segment.split("_") if p]
        if not parts:
            return "unknown"
        while len(parts) > 1 and parts[-1].isdigit():
            parts.pop()
        return _clean_token(parts[-1])

    # Case 1: '#' delimiter (Project Learning AOI format)
    if "#" in stem:
        after_hash = stem.rsplit("#", 1)[1]
        if re.match(r"^[DE]_", after_hash, re.IGNORECASE):
            return _pick_trailing_crd(after_hash[2:])
        return _pick_trailing_crd(after_hash)

    # Case 2: '_D_' or leading 'D_' (Good Template Learning / AOI component image format)
    m_d = re.search(r"(?:^|_)D_(.+)$", stem, re.IGNORECASE)
    if m_d:
        return _pick_trailing_crd(m_d.group(1))

    # Case 3: '_E_<digits>_' or leading 'E_<digits>_' (ViTrox format)
    m_e = re.search(r"(?:^|_)E_(\d+_.+)$", stem, re.IGNORECASE)
    if m_e:
        return _pick_trailing_crd(m_e.group(1))

    # Case 4: General fallback
    return _pick_trailing_crd(stem)


def compute_crd_split_counts(n: int) -> tuple:
    """
    Compute (train_cnt, test_cnt, val_cnt) for a 70% train / 20% test / 10% val split.
      - n <= 0: (0, 0, 0)
      - n == 1: (1, 0, 0)
      - n == 2: (1, 1, 0)  (follows 70 > 20 > 10 priority)
      - n >= 3: guarantees at least 1 image in train, test, and val using
                largest-remainder apportionment on (0.70, 0.20, 0.10).
                e.g. n=10 -> (7, 2, 1), n=15 -> (11, 3, 1), n=3 -> (1, 1, 1).
    """
    if n <= 0:
        return 0, 0, 0
    if n == 1:
        return 1, 0, 0
    if n == 2:
        return 1, 1, 0

    raw = [n * 0.7, n * 0.2, n * 0.1]
    counts = [max(1, int(x)) for x in raw]

    while sum(counts) > n:
        idx = max(range(3), key=lambda i: (counts[i] > 1, counts[i] - raw[i]))
        counts[idx] -= 1

    while sum(counts) < n:
        idx = max(range(3), key=lambda i: raw[i] - counts[i])
        counts[idx] += 1

    return counts[0], counts[1], counts[2]


def _resolve_good_template_base(good_sample_dir: str = "") -> str:
    """Resolve the parent 'Good Template Learning' root from GOOD_SAMPLE or custom path."""
    raw = (good_sample_dir or GOOD_TEMPLATE).strip()
    norm = os.path.normpath(raw)
    if os.path.basename(norm).upper() == "GOOD_SAMPLE":
        parent = os.path.dirname(norm)
        if os.path.basename(parent).upper().startswith("BAY"):
            parent = os.path.dirname(parent)
        return parent
    return norm


def get_all_good_sample_roots(good_sample_dir: str = "") -> list:
    """
    Returns all GOOD_SAMPLE and machine-level directories across Good Template Learning,
    including GOOD_SAMPLE\\MY* and BAY*\\GOOD_SAMPLE\\MY* (configured by YOLO_Image_Labelling_Automation_v2).
    """
    base_root = _resolve_good_template_base(good_sample_dir)
    if not os.path.isdir(base_root):
        return [good_sample_dir] if good_sample_dir and os.path.isdir(good_sample_dir) else []

    candidates = []
    # 1. Read YOLO_Image_Labelling_Automation_v2/Config.ini [CreateFolder] if present
    labelling_ini = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "YOLO_Image_Labelling_Automation_v2",
        "Config.ini",
    )
    if os.path.isfile(labelling_ini):
        try:
            cp = configparser.ConfigParser(delimiters=("=",), strict=False)
            cp.optionxform = str
            cp.read(labelling_ini, encoding="utf-8")
            if cp.has_section("CreateFolder"):
                for mach, sub in cp.items("CreateFolder"):
                    mach_c = (mach or "").strip()
                    sub_c = (sub or "").strip().strip('"').strip("'").replace("/", "\\").strip("\\")
                    if mach_c and sub_c:
                        candidates.append(os.path.join(base_root, sub_c, mach_c))
                        candidates.append(os.path.join(base_root, sub_c))
        except Exception:
            pass

    # 2. Scan GOOD_SAMPLE and BAY*\\GOOD_SAMPLE tester subfolders (MY*)
    def _add_gs_dir(gs_dir: str):
        if not os.path.isdir(gs_dir):
            return
        try:
            with os.scandir(gs_dir) as it:
                for entry in it:
                    if entry.name.upper().startswith("MY") and entry.is_dir():
                        candidates.append(entry.path)
        except OSError:
            pass
        candidates.append(gs_dir)

    _add_gs_dir(os.path.join(base_root, "GOOD_SAMPLE"))
    try:
        with os.scandir(base_root) as root_it:
            for entry in root_it:
                if entry.name.upper().startswith("BAY") and entry.is_dir():
                    _add_gs_dir(os.path.join(entry.path, "GOOD_SAMPLE"))
    except OSError:
        pass

    seen = set()
    unique_roots = []
    for p in candidates:
        np = os.path.normpath(p)
        k = np.upper()
        if k not in seen and "\\BACKUP\\" not in k and os.path.isdir(np):
            seen.add(k)
            unique_roots.append(np)
    return unique_roots


def _find_good_template_folder_with_count(
    model_name: str, good_sample_dir: str = "", roots: list = None
) -> tuple:
    """Returns (best_folder_path, image_count) across all GOOD_SAMPLE and BAY*\\GOOD_SAMPLE roots."""
    search_roots = roots if roots is not None else get_all_good_sample_roots(good_sample_dir)
    best_path = ""
    best_count = -1
    for r_dir in search_roots:
        matched = find_model_folder(r_dir, model_name)
        if matched and not os.path.basename(matched).upper().startswith("MY"):
            c = count_images_recursive(matched)
            if c > best_count:
                best_count = c
                best_path = matched
    return best_path, max(0, best_count)


def find_good_template_folder(model_name: str, good_sample_dir: str = "") -> str:
    """
    Finds the model folder across GOOD_SAMPLE and all BAY*\\GOOD_SAMPLE\\MY* directories.
    If multiple machines have a folder for the same model, returns the one with the most images.
    """
    best_path, _ = _find_good_template_folder_with_count(model_name, good_sample_dir)
    return best_path


def count_images_recursive(folder: str) -> int:
    if not folder or not os.path.exists(folder):
        return 0
    count = 0
    for root, _, files in os.walk(folder):
        count += sum(1 for f in files if f.lower().endswith(IMG_EXT))
    return count


def _extract_iso_date(raw_val: str) -> str:
    import re

    s = str(raw_val or "").strip()
    if not s:
        return ""
    m = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.match(r"^(\d{1,2})[-/](\d{1,2})[-/](20\d{2})", s)
    if m:
        return f"{int(m.group(3)):04d}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    m = re.match(r"^(20\d{2})(\d{2})(\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return ""


def _subtract_months(ref_date: datetime.date, months: int) -> datetime.date:
    import calendar

    total_months = ref_date.year * 12 + (ref_date.month - 1) - months
    year, month_zero = divmod(total_months, 12)
    month = month_zero + 1
    day = min(ref_date.day, calendar.monthrange(year, month)[1])
    return datetime.date(year, month, day)


def _is_excluded_machine(mach_name: str) -> bool:
    if not mach_name:
        return False
    clean = mach_name.replace("\x00", "").strip().upper()
    if clean.startswith("NA_"):
        clean = clean[3:].strip()
    return clean in {m.upper() for m in EXCLUDED_MACHINES}


def _load_active_models_from_excel(cutoff_str: str) -> tuple:
    """
    Loads (model, machine, last_used_date) from the latest AOI_Model_Mapping_Report_202511_202611_*.xlsx
    so Auto-Train applies the exact same 5-month active machine/model scope as completion.html.
    Returns (active_models_lower_set, excel_machines_upper_set, found_excel_bool).
    """
    import glob

    script_dir = os.path.dirname(os.path.abspath(__file__))
    parent_dir = os.path.dirname(script_dir)
    candidates = []
    for s_dir in [script_dir, parent_dir]:
        if os.path.isdir(s_dir):
            candidates.extend(glob.glob(os.path.join(s_dir, "AOI_Model_Mapping_Report_*.xlsx")))

    if not candidates:
        return set(), set(), False

    preferred = [
        p
        for p in candidates
        if os.path.basename(p).startswith("AOI_Model_Mapping_Report_202511_202611")
        and os.path.normcase(os.path.dirname(p)) == os.path.normcase(script_dir)
    ]
    excel_path = max(preferred, key=os.path.getmtime) if preferred else max(candidates, key=os.path.getmtime)

    try:
        import openpyxl
        import tempfile
        import ctypes

        wb = None
        temp_copy = os.path.join(tempfile.gettempdir(), "yolo_training_aoi_mapping_temp.xlsx")
        try:
            wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
        except PermissionError:
            if os.name == "nt":
                ctypes.windll.kernel32.CopyFileW(str(excel_path), str(temp_copy), False)
                wb = openpyxl.load_workbook(temp_copy, read_only=True, data_only=True)
            else:
                raise

        active_models = set()
        excel_machines = set()
        try:
            if "All_Models_Master" in wb.sheetnames:
                ws = wb["All_Models_Master"]
                first = True
                for row in ws.iter_rows(values_only=True):
                    if first:
                        first = False
                        continue
                    if not row or not row[0] or not row[1]:
                        continue
                    m_name = str(row[0]).strip()
                    mach = str(row[1]).strip()
                    if _is_excluded_machine(mach):
                        continue
                    excel_machines.add(mach.upper())
                    raw_dt = row[2] if len(row) > 2 else None
                    if isinstance(raw_dt, datetime.datetime):
                        d_str = raw_dt.strftime("%Y-%m-%d")
                    else:
                        d_str = _extract_iso_date(str(raw_dt or ""))
                    if d_str >= cutoff_str:
                        active_models.add(m_name.lower().replace(".pt", "").strip())
        finally:
            if wb is not None:
                wb.close()
        return active_models, excel_machines, True
    except Exception:
        return set(), set(), False


def scan_good_sample_models(
    good_sample_dir: str, weights_dir: str, min_images_threshold: int = 300
) -> list:
    """
    Centralized Auto-Train scanner aligned 1-to-1 with Web Dashboard completion.html:
      1. Discovers and merges all live project_dashboard_result.csv files across
         Good Template Learning (GOOD_SAMPLE\\MY* and BAY*\\GOOD_SAMPLE\\MY*).
      2. Identifies models that have reached 10/10 MES-TIS verified PASS boards
         (BOARD_READINESS_TARGET = 10) within the active 5-month machine scope.
      3. Filters out models that already have a .pt weight in weights_dir (case-insensitive).
      4. Resolves each ready model's physical image folder across all bays and counts images.
    Returns list of dicts: [{'model_name', 'folder', 'count', 'boards_qty', 'target_boards'}, ...]
    """
    base_root = _resolve_good_template_base(good_sample_dir)
    if not os.path.exists(base_root):
        return []

    # 1. Index existing .pt weights (case-insensitive)
    existing_weights_low = set()
    if os.path.isdir(weights_dir):
        try:
            for wf in os.listdir(weights_dir):
                if wf.lower().endswith(".pt"):
                    existing_weights_low.add(wf[:-3].lower().strip())
        except OSError:
            pass

    # 2. Discover shared & machine-level project_dashboard_result.csv files
    shared_csvs = []
    machine_csvs = []
    top_csv = os.path.join(base_root, "project_dashboard_result.csv")
    if os.path.isfile(top_csv):
        shared_csvs.append(top_csv)

    for r_dir in get_all_good_sample_roots(good_sample_dir):
        csv_p = os.path.join(r_dir, "project_dashboard_result.csv")
        if os.path.isfile(csv_p):
            if os.path.basename(r_dir).upper().startswith("MY"):
                machine_csvs.append(csv_p)
            else:
                shared_csvs.append(csv_p)

    def _dedup_sorted(paths, seen_set):
        out = []
        for p in paths:
            np = os.path.normpath(p)
            k = np.upper()
            if k not in seen_set and "\\BACKUP\\" not in k:
                try:
                    if os.path.getsize(np) > 3:
                        seen_set.add(k)
                        out.append(np)
                except OSError:
                    pass
        out.sort(key=lambda x: os.path.getmtime(x))
        return out

    seen_csv = set()
    ordered_csvs = _dedup_sorted(shared_csvs, seen_csv) + _dedup_sorted(machine_csvs, seen_csv)

    # 3. Merge board rows (machine-specific CSVs override older shared rows)
    combined_rows = {}
    for csv_path in ordered_csvs:
        try:
            with open(csv_path, "r", encoding="utf-8-sig", errors="ignore", newline="") as f:
                reader = csv.DictReader(f)
                fields = {str(c or "").lstrip("\ufeff").strip() for c in (reader.fieldnames or [])}
                if not ({"Project", "Machine"} <= fields):
                    continue
                for idx, raw in enumerate(reader):
                    if not raw:
                        continue
                    src = str(raw.get("SourceFolder") or "").replace("/", "\\").strip().upper()
                    if src:
                        rk = "SOURCE|" + src
                    else:
                        rk = f"ROW|{str(raw.get('Machine') or '').strip().upper()}|{str(raw.get('Project') or '').strip().upper()}|{str(raw.get('MESSerial') or raw.get('Barcode') or '').strip().upper()}|{str(raw.get('ScanTime') or '').strip()}|{idx}"
                    combined_rows[rk] = raw
        except Exception:
            continue

    # 4. Aggregate PASS boards per (Machine, Project)
    groups = {}
    for r in combined_rows.values():
        proj = str(r.get("Project") or "").strip()
        mach = str(r.get("Machine") or "").strip()
        if not proj or not mach or proj.upper() == "UNKNOWN" or mach.upper() == "UNKNOWN":
            continue
        if _is_excluded_machine(mach):
            continue
        gk = (mach.upper(), proj)
        g = groups.get(gk)
        if g is None:
            g = {
                "project": proj,
                "machine": mach,
                "pass_serials": set(),
                "copied_images": 0,
                "last_dt": "",
                "target_boards": BOARD_READINESS_TARGET,
            }
            groups[gk] = g

        final_st = str(r.get("FinalStatus") or "").strip().upper()
        if final_st in PASS_LIKE_STATUSES:
            ser = str(r.get("MESSerial") or r.get("Barcode") or "").strip()
            if ser:
                g["pass_serials"].add(ser)
        try:
            g["copied_images"] += int(float(r.get("CopiedImages") or 0))
        except (ValueError, TypeError):
            pass
        try:
            tb = int(float(r.get("ProjectBoardTarget") or 0))
            if tb > 0:
                g["target_boards"] = tb
        except (ValueError, TypeError):
            pass

        dt_cand = (
            _extract_iso_date(r.get("FolderCreationTime"))
            or _extract_iso_date(r.get("FolderModifiedTime"))
            or _extract_iso_date(r.get("ScanTime"))
            or _extract_iso_date(r.get("FolderDateTime"))
        )
        if dt_cand and dt_cand > g["last_dt"]:
            g["last_dt"] = dt_cand

    # 5. Match completion.html's 5-month active model scope
    cutoff_str = _subtract_months(datetime.date.today(), 5).strftime("%Y-%m-%d")
    active_models_low, excel_machines_up, has_excel = _load_active_models_from_excel(cutoff_str)
    if has_excel:
        # Also include models from machines not present in Excel (e.g. MY13500522, MY13500524A) within 5 months
        for (mach_up, proj), g in groups.items():
            if mach_up not in excel_machines_up and g["last_dt"] >= cutoff_str:
                active_models_low.add(proj.lower().replace(".pt", "").strip())

    ready_by_model = {}
    for (mach_up, proj), g in groups.items():
        p_clean = proj[:-3] if proj.lower().endswith(".pt") else proj
        p_low = p_clean.lower().strip()
        if p_low in existing_weights_low:
            continue
        if has_excel and p_low not in active_models_low:
            continue
        if (not has_excel) and g["last_dt"] < cutoff_str:
            continue

        target_b = g["target_boards"] or BOARD_READINESS_TARGET
        boards_qty = min(target_b, len(g["pass_serials"]))
        if boards_qty < target_b:
            continue

        prev = ready_by_model.get(p_low)
        if prev is None or g["copied_images"] > prev["csv_images"]:
            ready_by_model[p_low] = {
                "model_name": p_clean,
                "machine": g["machine"],
                "boards_qty": boards_qty,
                "target_boards": target_b,
                "csv_images": g["copied_images"],
            }

    # 6. Locate physical folder across all bays in parallel and verify real image count > 0
    search_roots = get_all_good_sample_roots(good_sample_dir)

    def _resolve_one(item):
        m_name = item["model_name"]
        folder_path, img_count = _find_good_template_folder_with_count(
            m_name, good_sample_dir, roots=search_roots
        )
        if folder_path and img_count > 0:
            return {
                "model_name": m_name,
                "folder": folder_path,
                "count": img_count,
                "boards_qty": item["boards_qty"],
                "target_boards": item["target_boards"],
                "weights_exist": False,
                "weights_file": os.path.join(weights_dir, f"{m_name}.pt"),
            }
        return None

    eligible = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        for res in ex.map(_resolve_one, ready_by_model.values()):
            if res is not None:
                eligible.append(res)

    eligible.sort(key=lambda x: x["count"], reverse=True)
    return eligible


class LogSignal(QObject):
    log_message = pyqtSignal(str)
    epoch_progress = pyqtSignal(int, int, float)
    finished = pyqtSignal(bool, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._alive = True

    def safe_log(self, msg):
        """Thread-safe log emit that won't crash if the UI is destroyed."""
        if not self._alive:
            return
        try:
            self.log_message.emit(msg)
        except RuntimeError:
            self._alive = False

    def safe_progress(self, e, t, p):
        """Thread-safe progress emit."""
        if not self._alive:
            return
        try:
            self.epoch_progress.emit(e, t, p)
        except RuntimeError:
            self._alive = False

    def safe_finished(self, success, name):
        """Thread-safe finished emit."""
        if not self._alive:
            return
        try:
            self.finished.emit(success, name)
        except RuntimeError:
            self._alive = False


class PyQtEpochCallback:
    def __init__(self, signal, total_epochs, start_offset=30, worker=None):
        self.signal = signal
        self.total_epochs = total_epochs
        self.start_offset = start_offset
        self.worker = worker

    def on_train_epoch_end(self, trainer):
        if self.worker and getattr(self.worker, "_is_stopped", False):
            trainer.stop = True
            self.signal.safe_log(
                "Stop signal received. Halting training safely after current epoch..."
            )
            return
        epoch = trainer.epoch + 1
        progress = self.start_offset + int(
            (epoch / self.total_epochs) * (100 - self.start_offset)
        )
        self.signal.safe_progress(epoch, self.total_epochs, float(progress))


def safe_rmtree(path, retries=5, delay=0.5):
    """Safely remove a directory tree on Windows, handling OneDrive sync locks and read-only files."""
    if not path or not os.path.exists(path):
        return

    def _handle_remove_readonly(func, p, exc_info):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except Exception:
            pass

    gc.collect()
    for attempt in range(retries):
        try:
            shutil.rmtree(path, onerror=_handle_remove_readonly)
            return
        except (PermissionError, OSError):
            gc.collect()
            time.sleep(delay)
        except Exception:
            break

    # Fallback to ignore errors so lingering locks never crash the training thread
    try:
        if os.path.exists(path):
            shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


class TrainingWorker(threading.Thread):
    def __init__(self, config, signal):
        super().__init__()
        self.config = config
        self.signal = signal
        self._is_stopped = False
        self.model_name = config["model_name"]
        self.dataset_path = config["dataset_path"]
        self.save_path = config.get("save_path", "")
        self.epochs = config["epochs"]
        self.base_model_type = config["base_model"]
        self.enable_import = config["enable_import"]
        self.enable_balancing = config["enable_balancing"]
        self.template_source = config["template_source"]
        self.workers = config["workers"]
        self.cache = config["cache"]
        self.early_stop = config["enable_early_stop"]
        self.local_weights_dir = config.get(
            "local_weights_dir", os.path.join(os.getcwd(), "weights")
        )
        self.network_weights_dir = config.get("network_weights_dir")
        self.enable_dataset_backup = config.get("enable_dataset_backup", True)
        self.training_archive_dir = config.get(
            "training_archive_dir",
            r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Archives",
        )
        self.training_metrics_dir = config.get(
            "training_metrics_dir",
            TRAINING_METRICS_DIR,
        )
        try:
            raw_cap = int(config.get("max_images_per_crd", DEFAULT_MAX_IMAGES_PER_CRD))
        except (TypeError, ValueError):
            raw_cap = DEFAULT_MAX_IMAGES_PER_CRD
        self.max_images_per_crd = max(0, raw_cap)

    def log(self, msg):
        self.signal.safe_log(msg)

    def stop(self):
        self._is_stopped = True

    def run(self):
        try:
            safe_rmtree(self.dataset_path)
            os.makedirs(self.dataset_path, exist_ok=True)

            # Phase 1: Import
            if self.enable_import:
                self.log("Phase 1/4: Importing from Network...")
                self.import_network_data()
            self.signal.safe_progress(0, 100, 10.0)

            # Phase 2: Balance
            if self.enable_balancing:
                self.log("Phase 2/4: Balancing Dataset...")
                self.balance_dataset()
            self.signal.safe_progress(0, 100, 20.0)

            # Phase 3: Split
            self.log("Phase 3/4: Splitting for Training...")
            self.split_dataset_logic()
            self.signal.safe_progress(0, 100, 30.0)

            # Phase 4: Train
            self.log("Phase 4/4: Starting AI Training...")
            model = YOLO(f"{self.base_model_type}-cls.pt")
            callback = PyQtEpochCallback(self.signal, int(self.epochs), 30, self)
            model.add_callback("on_train_epoch_end", callback.on_train_epoch_end)

            patience = int(self.epochs * 0.2) if self.early_stop else 0

            # Force workers=0 and cache=False for PyInstaller GUI stability on Windows
            safe_workers = 0

            # YOLO saves runs under: runs_project/model_name/weights/best.pt
            runs_project = str(Path(os.getcwd()) / "runs" / "train")

            try:
                model.train(
                    data=str(Path(self.dataset_path).resolve()),
                    epochs=int(self.epochs),
                    imgsz=224,
                    project=runs_project,
                    name=self.model_name,
                    verbose=False,
                    workers=0,
                    cache=False,
                    patience=patience,
                )
            except BaseException as crash_err:
                with open(r"C:\AI Vision\training_crash.txt", "w") as f:
                    f.write(f"CRASH IN YOLO TRAIN:\n{str(crash_err)}\n")
                raise crash_err

            # ── Find best.pt (handles exist_ok numbered dirs e.g. model_name2) ──
            best_model_src = self._find_best_pt(runs_project)
            if best_model_src and best_model_src.exists():
                self.log(f"Deploying trained model from: {best_model_src}")

                # 1. Copy to local weights folder
                local_weights = Path(self.local_weights_dir)
                os.makedirs(local_weights, exist_ok=True)
                local_dst = local_weights / f"{self.model_name}.pt"
                shutil.copy2(best_model_src, local_dst)
                self.log(f"Model saved locally: {local_dst}")

                # 2. Copy to network weights folder (always use hardcoded constant as ultimate fallback)
                net_dir = self.network_weights_dir or WEIGHTS_DIR
                try:
                    os.makedirs(net_dir, exist_ok=True)
                    net_dst = Path(net_dir) / f"{self.model_name}.pt"
                    shutil.copy2(best_model_src, net_dst)
                    self.log(f"Model auto-saved to network: {net_dst}")
                except Exception as ex:
                    self.log(f"Network auto-save failed: {ex}")
            else:
                self.log(
                    "best.pt not found after training. Model may not have been saved."
                )

            # Export training metrics (confusion matrix images, results.png, results.csv, results.xml)
            self.export_training_metrics(runs_project, best_model_src)

            self.signal.safe_progress(0, 100, 100.0)
            self.signal.safe_finished(True, self.model_name)
        except BaseException as e:
            import traceback

            err_str = traceback.format_exc()
            with open(r"C:\AI Vision\training_worker_crash.txt", "w") as f:
                f.write(err_str)
            self.log(
                f"FATAL Error during training: {str(e)}\nSaved log to C:\\AI Vision\\training_worker_crash.txt"
            )
            self.signal.finished.emit(False, str(e))
        finally:
            # Force cleanup of model references to release cached PyTorch/PIL image handles
            try:
                del model
            except Exception:
                pass
            gc.collect()

            # Archive dataset to zip on network before cleanup
            if getattr(self, "enable_dataset_backup", True):
                try:
                    self.archive_dataset_to_network()
                except Exception as arc_err:
                    self.log(f"Dataset archiving error: {arc_err}")

            safe_rmtree(self.dataset_path)

    def archive_dataset_to_network(self):
        """Compresses dataset folder to .zip and transfers to network backup path."""
        if not self.dataset_path or not os.path.exists(self.dataset_path):
            return

        # Check if there are any files to archive
        has_files = any(files for _, _, files in os.walk(self.dataset_path))
        if not has_files:
            return

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        archive_name = f"{self.model_name}_dataset_{timestamp}"
        temp_zip_dir = os.path.join(os.getcwd(), "runs", "archives")
        os.makedirs(temp_zip_dir, exist_ok=True)
        local_zip_base = os.path.join(temp_zip_dir, archive_name)

        try:
            self.log(f"Archiving dataset: Compressing to {archive_name}.zip...")

            # Copy training metrics from YOLO runs if available
            try:
                runs_train = Path(os.getcwd()) / "runs" / "train"
                if runs_train.exists():
                    candidates = [
                        p
                        for p in runs_train.glob(f"{self.model_name}*")
                        if p.is_dir()
                    ]
                    if candidates:
                        latest_run = max(candidates, key=lambda p: p.stat().st_mtime)
                        metrics_dir = os.path.join(self.dataset_path, "metrics")
                        for m_file in [
                            "results.png",
                            "results.csv",
                            "results.xml",
                            "confusion_matrix.png",
                            "confusion_matrix_normalized.png",
                            "args.yaml",
                        ]:
                            m_path = latest_run / m_file
                            if m_path.exists():
                                os.makedirs(metrics_dir, exist_ok=True)
                                shutil.copy2(m_path, os.path.join(metrics_dir, m_file))
            except Exception:
                pass

            created_zip = shutil.make_archive(
                base_name=local_zip_base,
                format="zip",
                root_dir=self.dataset_path,
            )

            zip_size_mb = os.path.getsize(created_zip) / (1024 * 1024)
            self.log(f"Compressed successfully: {zip_size_mb:.2f} MB")

            net_dir = (
                self.training_archive_dir.strip()
                if self.training_archive_dir
                else ""
            )
            if not net_dir:
                net_dir = (
                    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Archives"
                )

            try:
                os.makedirs(net_dir, exist_ok=True)
                dest_zip = os.path.join(net_dir, f"{archive_name}.zip")
                self.log(f"Uploading zipped dataset to network: {dest_zip}")
                shutil.copy2(created_zip, dest_zip)
                self.log(f"Dataset archive safely saved on network: {dest_zip}")

                # Remove temporary local zip after successful upload
                if os.path.exists(created_zip):
                    os.remove(created_zip)
            except Exception as net_ex:
                self.log(
                    f"Network upload failed ({net_ex}). Local archive kept at: {created_zip}"
                )

        except Exception as e:
            self.log(f"Failed to create dataset archive: {e}")

    def _find_best_pt(self, runs_project: str) -> "Path | None":
        """Robustly find best.pt — handles YOLO's numbered duplicate dirs (e.g. model2, model3)."""
        candidates = []
        runs_root = Path(runs_project)
        if not runs_root.exists():
            return None
        # Search all subdirs of runs_project for best.pt
        for pt in runs_root.rglob("weights/best.pt"):
            # Only accept if the parent model name matches
            model_dir = pt.parent.parent.name  # e.g. "KEN9122..." or "KEN9122...2"
            if model_dir == self.model_name or model_dir.startswith(self.model_name):
                candidates.append(pt)
        if not candidates:
            return None
        # Return the most recently modified best.pt
        return max(candidates, key=lambda p: p.stat().st_mtime)

    def export_training_metrics(
        self, runs_project: str, best_model_src: "Path | None" = None
    ):
        """
        Exports training metrics (confusion matrix images, results.png, results.csv, results.xml, args.yaml)
        to a local directory and the designated network metrics directory organized per model:
        <metrics_dir>/<model_name>/
        """
        try:
            # 1. Determine the latest YOLO run folder
            run_dir = None
            if best_model_src and best_model_src.exists():
                # best.pt is at <run_dir>/weights/best.pt
                run_dir = best_model_src.parent.parent
            else:
                runs_train = Path(runs_project)
                if runs_train.exists():
                    candidates = [
                        p
                        for p in runs_train.glob(f"{self.model_name}*")
                        if p.is_dir()
                    ]
                    if candidates:
                        run_dir = max(candidates, key=lambda p: p.stat().st_mtime)

            if not run_dir or not run_dir.exists():
                self.log("Could not locate YOLO run folder to export metrics.")
                return

            self.log(f"Gathering training metrics from run directory: {run_dir}")

            # 2. Generate XML version of results.csv
            csv_path = run_dir / "results.csv"
            xml_path = run_dir / "results.xml"
            if csv_path.exists():
                try:
                    if convert_results_csv_to_xml(
                        str(csv_path), str(xml_path), self.model_name
                    ):
                        self.log(
                            f"Converted results.csv to XML format: {xml_path.name}"
                        )
                except Exception as xml_err:
                    self.log(f"XML conversion note: {xml_err}")

            # Metric files to export
            metric_filenames = [
                "confusion_matrix.png",
                "confusion_matrix_normalized.png",
                "results.png",
                "results.csv",
                "results.xml",
                "args.yaml",
                "val_batch0_labels.jpg",
                "val_batch0_pred.jpg",
            ]

            files_to_copy = []
            for m_name in metric_filenames:
                src_file = run_dir / m_name
                if src_file.exists():
                    files_to_copy.append(src_file)

            if not files_to_copy:
                self.log("No metric files found in run directory to export.")
                return

            # 3. Always keep a local copy in runs/metrics/<model_name>/
            local_metrics_dir = os.path.join(
                os.getcwd(), "runs", "metrics", self.model_name
            )
            try:
                os.makedirs(local_metrics_dir, exist_ok=True)
                for src in files_to_copy:
                    shutil.copy2(src, os.path.join(local_metrics_dir, src.name))
                self.log(f"Metrics saved locally: {local_metrics_dir}")
            except Exception as loc_err:
                self.log(f"Local metrics save note: {loc_err}")

            # 4. Save to Network organized folder: <metrics_dir>/<model_name>/
            net_base = (
                self.training_metrics_dir.strip()
                if getattr(self, "training_metrics_dir", None)
                else ""
            )
            if not net_base:
                net_base = TRAINING_METRICS_DIR

            net_target_dir = os.path.join(net_base, self.model_name)
            try:
                self.log(
                    f"Saving training metrics & XML to network: {net_target_dir}"
                )
                os.makedirs(net_target_dir, exist_ok=True)
                for src in files_to_copy:
                    shutil.copy2(src, os.path.join(net_target_dir, src.name))
                self.log(
                    f"Training metrics safely saved to network: {net_target_dir}"
                )
            except Exception as net_err:
                self.log(
                    f"Network metrics save failed ({net_err}). Local copy preserved at: {local_metrics_dir}"
                )

        except Exception as e:
            self.log(f"Error exporting metrics: {e}")

    def _collect_project_learning_candidates(self, model_name: str) -> dict:
        """Scan Project Learning network path(s) and return candidate image metadata grouped by class."""
        candidates = {"falsecall": [], "truecall": []}
        source_base = self.config["network_source"]

        sources = []
        if "Auto-Scan" in source_base:
            for base in PROJECT_LEARNING_PATHS:
                matched = find_model_folder(base, model_name)
                if matched:
                    sources.append(matched)
        else:
            if not source_base.startswith(r"\\"):
                source_base = os.path.join(r"\\mypenm0vdspc01\vdspc_image", source_base)
            matched = find_model_folder(source_base, model_name) or os.path.join(
                source_base, model_name
            )
            if matched:
                sources.append(matched)

        matched_existing = [s for s in sources if os.path.exists(s)]
        if not matched_existing:
            self.log(
                f"Model folder '{model_name}' not found in network sources (Project Learning)."
            )
            return candidates

        logged_skip = set()
        for source in matched_existing:
            if self._is_stopped:
                break
            for root, _, f_list in os.walk(source):
                if self._is_stopped:
                    break
                rel_root = os.path.relpath(root, source)
                if rel_root == ".":
                    continue
                top_folder = rel_root.split(os.sep)[0]
                cls_name = _normalize_class_folder(top_folder)
                if cls_name is None:
                    if top_folder not in logged_skip:
                        self.log(f"Skipping unknown class folder: '{top_folder}'")
                        logged_skip.add(top_folder)
                    continue

                sub_prefix = os.path.basename(root).replace(" ", "")
                for f in f_list:
                    if self._is_stopped:
                        break
                    if f.lower().endswith(IMG_EXT):
                        candidates[cls_name].append(
                            {
                                "src": os.path.join(root, f),
                                "orig_name": f,
                                "sub_prefix": sub_prefix,
                                "source": "project_learning",
                            }
                        )

        self.log(
            f"Project Learning scan: matched {len(matched_existing)} folder(s) | "
            f"raw FC={len(candidates['falsecall'])}, TC={len(candidates['truecall'])}"
        )
        return candidates

    def _collect_good_template_candidates(self, model_name: str) -> dict:
        """Scan Good Template Learning source and return candidate image metadata grouped by class."""
        candidates = {"falsecall": [], "truecall": []}
        template_base = self.config.get("template_source", "")
        good_template_source = None

        if "Auto-Scan" in template_base:
            good_template_source = find_good_template_folder(model_name)
        elif template_base and "truecall" not in template_base.lower():
            # Check if template_base IS ALREADY the specific model directory (e.g. from Auto-Train batch worker)
            norm_base = _normalize(os.path.basename(os.path.normpath(template_base)))
            norm_model = _normalize(model_name)
            has_fc = any(
                os.path.isdir(os.path.join(template_base, x))
                for x in ["False Call", "falsecall", "FalseCall", "FC"]
            )
            has_tc = any(
                os.path.isdir(os.path.join(template_base, x))
                for x in ["True Call", "truecall", "TrueCall", "TC"]
            )
            if norm_base == norm_model or has_fc or has_tc:
                good_template_source = template_base
            else:
                good_template_source = find_model_folder(
                    template_base, model_name
                ) or os.path.join(template_base, model_name)

        if not good_template_source or not os.path.exists(good_template_source):
            return candidates

        for cls_name in ("falsecall", "truecall"):
            candidate_names = (
                ["False Call", "falsecall", "FalseCall", "FC"]
                if cls_name == "falsecall"
                else ["True Call", "truecall", "TrueCall", "TC"]
            )
            cls_path = None
            for c_name in candidate_names:
                p = os.path.join(good_template_source, c_name)
                if os.path.isdir(p):
                    cls_path = p
                    break
            if not cls_path:
                continue

            for root, _, f_list in os.walk(cls_path):
                if self._is_stopped:
                    break
                sub_prefix = f"goodtpl_{os.path.basename(root).replace(' ', '')}"
                for f in f_list:
                    if self._is_stopped:
                        break
                    if f.lower().endswith(IMG_EXT):
                        candidates[cls_name].append(
                            {
                                "src": os.path.join(root, f),
                                "orig_name": f,
                                "sub_prefix": sub_prefix,
                                "source": "good_template",
                            }
                        )

        self.log(
            f"Good Template scan: '{good_template_source}' | "
            f"raw FC={len(candidates['falsecall'])}, TC={len(candidates['truecall'])}"
        )
        return candidates

    def _select_candidates_by_crd(
        self, pl_candidates: dict, gt_candidates: dict
    ) -> dict:
        """Group candidates by CRD (from original filename) and enforce max_images_per_crd per class with source-balanced sampling."""
        selected = {"falsecall": [], "truecall": []}
        cap = self.max_images_per_crd

        for cls_name in ("falsecall", "truecall"):
            pl_items = pl_candidates.get(cls_name, [])
            gt_items = gt_candidates.get(cls_name, [])
            raw_pl = len(pl_items)
            raw_gt = len(gt_items)
            raw_total = raw_pl + raw_gt
            if raw_total == 0:
                continue

            pl_by_crd = defaultdict(list)
            gt_by_crd = defaultdict(list)
            for item in pl_items:
                pl_by_crd[extract_crd(item["orig_name"])].append(item)
            for item in gt_items:
                gt_by_crd[extract_crd(item["orig_name"])].append(item)

            all_crds = sorted(set(pl_by_crd.keys()) | set(gt_by_crd.keys()))
            capped_info = []
            kept_items = []

            for crd in all_crds:
                pl_list = pl_by_crd[crd]
                gt_list = gt_by_crd[crd]
                crd_total = len(pl_list) + len(gt_list)

                if cap <= 0 or crd_total <= cap:
                    kept_items.extend(pl_list)
                    kept_items.extend(gt_list)
                    continue

                # Source-balanced random sampling so neither source is starved
                if pl_list and gt_list:
                    pl_quota = min(len(pl_list), (cap + 1) // 2)
                    gt_quota = min(len(gt_list), cap - pl_quota)
                    rem = cap - (pl_quota + gt_quota)
                    if rem > 0:
                        pl_extra = min(len(pl_list) - pl_quota, rem)
                        pl_quota += pl_extra
                        rem -= pl_extra
                    if rem > 0:
                        gt_extra = min(len(gt_list) - gt_quota, rem)
                        gt_quota += gt_extra
                    picked = random.sample(pl_list, pl_quota) + random.sample(
                        gt_list, gt_quota
                    )
                elif pl_list:
                    picked = random.sample(pl_list, cap)
                else:
                    picked = random.sample(gt_list, cap)

                kept_items.extend(picked)
                capped_info.append((crd, crd_total, len(picked)))

            selected[cls_name] = kept_items
            skipped = raw_total - len(kept_items)
            cap_label = f"max {cap}/CRD" if cap > 0 else "unlimited"
            msg = (
                f"CRD filter ({cls_name}): {len(all_crds)} unique CRD(s) | "
                f"raw {raw_total} (PL: {raw_pl}, GoodTpl: {raw_gt}) -> "
                f"kept {len(kept_items)} ({cap_label}), skipped {skipped} excess."
            )
            if capped_info:
                capped_info.sort(key=lambda x: x[1], reverse=True)
                top_str = ", ".join(
                    f"{crd}: {orig}->{kept}" for crd, orig, kept in capped_info[:5]
                )
                msg += f" Top capped: {top_str}"
            self.log(msg)

        return selected

    def _copy_selected_candidates(self, selected_by_class: dict):
        """Copy only the CRD-selected candidate files into dataset_path/<class>/ with collision-safe filenames."""
        tasks = []
        for cls_name in ("falsecall", "truecall"):
            items = selected_by_class.get(cls_name, [])
            if not items:
                continue
            target_dir = os.path.join(self.dataset_path, cls_name)
            os.makedirs(target_dir, exist_ok=True)
            used_names = set()
            for item in items:
                base_dst_name = f"{item['sub_prefix']}_{item['orig_name']}"
                dst_name = base_dst_name
                if dst_name.lower() in used_names:
                    stem, ext = os.path.splitext(base_dst_name)
                    counter = 1
                    while f"{stem}_{counter}{ext}".lower() in used_names:
                        counter += 1
                    dst_name = f"{stem}_{counter}{ext}"
                used_names.add(dst_name.lower())
                tasks.append((item["src"], os.path.join(target_dir, dst_name)))

        if not tasks:
            return

        with concurrent.futures.ThreadPoolExecutor(max_workers=15) as ex:
            for future in concurrent.futures.as_completed(
                [ex.submit(shutil.copy2, p[0], p[1]) for p in tasks]
            ):
                if self._is_stopped:
                    ex.shutdown(wait=False, cancel_futures=True)
                    break

    def import_network_data(self):
        model_name = self.config["model_name"]

        # Step 1: Collect Project Learning candidates
        pl_candidates = self._collect_project_learning_candidates(model_name)

        # Step 2: Collect Good Template candidates
        gt_candidates = self._collect_good_template_candidates(model_name)

        total_raw = sum(len(v) for v in pl_candidates.values()) + sum(
            len(v) for v in gt_candidates.values()
        )
        if total_raw == 0:
            raise FileNotFoundError(
                f"No images found for '{model_name}' in both Project Learning and Good Images sources."
            )

        # Step 3: Filter and cap by CRD BEFORE copying over SMB
        selected_by_class = self._select_candidates_by_crd(pl_candidates, gt_candidates)

        # Step 4: Copy only selected images into the local training dataset folder
        self._copy_selected_candidates(selected_by_class)

    def balance_dataset(self):
        # 3. AUTO BALANCE WITH TRUECALL TEMPLATES
        fc_path = os.path.join(self.dataset_path, "falsecall")
        tc_path = os.path.join(self.dataset_path, "truecall")

        if not os.path.exists(fc_path):
            self.log("'falsecall' folder not found. Nothing to balance against.")
            return

        os.makedirs(tc_path, exist_ok=True)

        fc_imgs = [
            f for f in os.listdir(fc_path) if f.lower().endswith(IMG_EXT)
        ]
        tc_imgs = [
            f for f in os.listdir(tc_path) if f.lower().endswith(IMG_EXT)
        ]

        needed = len(fc_imgs) - len(tc_imgs)
        if needed <= 0:
            self.log("Dataset is already balanced.")
            # Still enforce strict cap in case truecall somehow exceeds falsecall
            self._enforce_class_cap(fc_path, tc_path)
            return

        self.log(f"Balancing: Adding {needed} images to 'truecall'...")

        truecall_source = None
        for path in [
            r"\\mypenm0tetky05\Users\Administrator\Documents\Syakir project\Dataset\truecall template",
            os.path.join(os.getcwd(), "truecall template"),
            os.path.join(os.getcwd(), "Dataset", "truecall template"),
        ]:  
            if os.path.exists(path):
                truecall_source = path
                break

        if not truecall_source:
            self.log(
                "External truecall template source not found. "
                "Skipping template augmentation — applying strict 1:1 class cap instead."
            )
            # Cap falsecall down to existing truecall count instead of aborting
            self._enforce_class_cap(fc_path, tc_path)
            return

        ext_imgs = []
        for root, _, f_list in os.walk(truecall_source):
            for f in f_list:
                if f.lower().endswith(IMG_EXT):
                    ext_imgs.append(os.path.join(root, f))

        if not ext_imgs:
            self.log(
                "No images found in truecall template source. "
                "Applying strict 1:1 class cap instead."
            )
            self._enforce_class_cap(fc_path, tc_path)
            return

        selected = random.sample(ext_imgs, min(needed, len(ext_imgs)))
        for i, img in enumerate(selected):
            if self._is_stopped:
                break
            dst = os.path.join(tc_path, f"tc_bal_{i}_{os.path.basename(img)}")
            shutil.copy2(img, dst)

        # ── Strict 1:1 cap: trim falsecall if it still exceeds truecall ──────
        # Template pool may be smaller than the deficit, leaving an imbalance.
        self._enforce_class_cap(fc_path, tc_path)

    def _enforce_class_cap(self, fc_path: str, tc_path: str):
        """
        Enforce a strict 1:1 ratio between falsecall and truecall classes.
        Randomly removes images from whichever class has MORE files until
        both classes contain exactly the same number of images.
        This prevents the model from being biased toward the majority class.
        """
        fc_imgs = (
            [f for f in os.listdir(fc_path) if f.lower().endswith(IMG_EXT)]
            if os.path.exists(fc_path)
            else []
        )
        tc_imgs = (
            [f for f in os.listdir(tc_path) if f.lower().endswith(IMG_EXT)]
            if os.path.exists(tc_path)
            else []
        )

        n_fc = len(fc_imgs)
        n_tc = len(tc_imgs)

        if n_fc == n_tc:
            self.log(
                f"Class cap: {n_fc} falsecall | {n_tc} truecall — already 1:1."
            )
            return

        if n_fc > n_tc:
            excess = n_fc - n_tc
            by_crd = defaultdict(list)
            for f in fc_imgs:
                by_crd[extract_crd(f)].append(f)
            for bucket in by_crd.values():
                random.shuffle(bucket)

            crd_keys = list(by_crd.keys())
            random.shuffle(crd_keys)

            to_remove = []
            while len(to_remove) < excess:
                largest_crd = max(crd_keys, key=lambda k: len(by_crd[k]))
                if not by_crd[largest_crd]:
                    break
                to_remove.append(by_crd[largest_crd].pop())

            preserved_crds = sum(1 for b in by_crd.values() if b)
            removed_from = fc_path
            self.log(
                f"Class cap (falsecall CRD-preserving): falsecall ({n_fc}) > truecall ({n_tc}). "
                f"Removing {excess} image(s) from largest CRD buckets first "
                f"(preserving {preserved_crds}/{len(by_crd)} CRDs)."
            )
        else:
            excess = n_tc - n_fc
            to_remove = random.sample(tc_imgs, excess)
            removed_from = tc_path
            self.log(
                f"Class cap: truecall ({n_tc}) > falsecall ({n_fc}). "
                f"Removing {excess} random truecall image(s) to enforce 1:1 ratio."
            )

        for f in to_remove:
            if self._is_stopped:
                break
            try:
                os.remove(os.path.join(removed_from, f))
            except Exception as e:
                self.log(f"Could not remove '{f}': {e}")

        final = min(n_fc, n_tc)
        self.log(
            f"Class cap complete: {final} falsecall | {final} truecall (strict 1:1)."
        )

    def _verify_falsecall_crd_split_gate(self, input_crd_counts: dict):
        """
        Verify that every falsecall CRD is distributed across splits on disk:
          - orig_cnt >= 1: must appear in train
          - orig_cnt >= 2: must appear in train and test
          - orig_cnt >= 3: must appear in train, test, AND val
        Raises RuntimeError if any gate invariant is violated.
        """
        split_files = {}
        split_crds = {}
        for sub in ("train", "test", "val"):
            d = os.path.join(self.dataset_path, sub, "falsecall")
            files = (
                [f for f in os.listdir(d) if f.lower().endswith(IMG_EXT)]
                if os.path.isdir(d)
                else []
            )
            split_files[sub] = files
            split_crds[sub] = {extract_crd(f) for f in files}

        violations = []
        small_crds = []
        for crd, orig_cnt in sorted(input_crd_counts.items()):
            if orig_cnt >= 1 and crd not in split_crds["train"]:
                violations.append(f"{crd}({orig_cnt}) missing from train")
            if orig_cnt >= 2 and crd not in split_crds["test"]:
                violations.append(f"{crd}({orig_cnt}) missing from test")
            if orig_cnt >= 3 and crd not in split_crds["val"]:
                violations.append(f"{crd}({orig_cnt}) missing from val")
            if orig_cnt < 3:
                small_crds.append((crd, orig_cnt))

        if violations:
            self.log(
                f"Split Gate (falsecall) FAILED with {len(violations)} violation(s): "
                + "; ".join(violations[:10])
            )
            raise RuntimeError(
                f"Falsecall CRD Split Gate FAILED: {'; '.join(violations[:10])}"
            )

        self.log(
            f"Split Gate (falsecall) PASSED: {len(input_crd_counts)} CRD(s) | "
            f"train={len(split_files['train'])} ({len(split_crds['train'])} CRDs), "
            f"test={len(split_files['test'])} ({len(split_crds['test'])} CRDs), "
            f"val={len(split_files['val'])} ({len(split_crds['val'])} CRDs)"
        )
        if small_crds:
            examples = ", ".join(f"{c}({cnt})" for c, cnt in small_crds[:8])
            suffix = ", ..." if len(small_crds) > 8 else ""
            self.log(
                f"Split Gate note: {len(small_crds)} CRD(s) had <3 images "
                f"(cannot fill all 3 splits): {examples}{suffix}"
            )

    def split_dataset_logic(self):
        # 4. SPLIT DATASET (Train 70%, Test 20%, Val 10%)
        all_items = [
            d
            for d in os.listdir(self.dataset_path)
            if os.path.isdir(os.path.join(self.dataset_path, d))
        ]
        classes = [item for item in all_items if item not in ["train", "val", "test"]]

        valid_classes = 0
        for cls in classes:
            src = os.path.join(self.dataset_path, cls)
            if not os.path.exists(src):
                continue
            imgs = [f for f in os.listdir(src) if f.lower().endswith(IMG_EXT)]
            if not imgs:
                continue

            valid_classes += 1
            for sub in ["train", "test", "val"]:
                os.makedirs(os.path.join(self.dataset_path, sub, cls), exist_ok=True)

            if cls == "falsecall":
                # Branch A: CRD-stratified 70/20/10 (train/test/val) split + Gate
                by_crd = defaultdict(list)
                for f in imgs:
                    by_crd[extract_crd(f)].append(f)
                input_crd_counts = {crd: len(files) for crd, files in by_crd.items()}

                tasks = []
                for crd in sorted(by_crd.keys()):
                    crd_imgs = by_crd[crd]
                    random.shuffle(crd_imgs)
                    train_cnt, test_cnt, val_cnt = compute_crd_split_counts(
                        len(crd_imgs)
                    )
                    for i, f in enumerate(crd_imgs):
                        if i < train_cnt:
                            sub = "train"
                        elif i < train_cnt + test_cnt:
                            sub = "test"
                        else:
                            sub = "val"
                        tasks.append(
                            (
                                os.path.join(src, f),
                                os.path.join(self.dataset_path, sub, cls, f),
                            )
                        )

                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                    list(ex.map(lambda x: shutil.move(x[0], x[1]), tasks))

                # Edge case: ensure val is not empty (required by YOLO-cls)
                val_dir = os.path.join(self.dataset_path, "val", cls)
                train_dir = os.path.join(self.dataset_path, "train", cls)
                if (
                    os.path.exists(val_dir)
                    and not os.listdir(val_dir)
                    and os.path.exists(train_dir)
                ):
                    t_imgs = [
                        f for f in os.listdir(train_dir) if f.lower().endswith(IMG_EXT)
                    ]
                    if t_imgs:
                        shutil.copy2(
                            os.path.join(train_dir, t_imgs[0]),
                            os.path.join(val_dir, t_imgs[0]),
                        )

                self._verify_falsecall_crd_split_gate(input_crd_counts)
            else:
                # Branch B: Standard random 70/20/10 (train/test/val) split, no CRD gate
                random.shuffle(imgs)
                n = len(imgs)
                if n == 1:
                    # Copy to train and move to val so both splits have at least 1 image for YOLO
                    dst_train = os.path.join(self.dataset_path, "train", cls, imgs[0])
                    dst_val = os.path.join(self.dataset_path, "val", cls, imgs[0])
                    shutil.copy2(os.path.join(src, imgs[0]), dst_train)
                    shutil.move(os.path.join(src, imgs[0]), dst_val)
                    train_out, test_out, val_out = 1, 0, 1
                elif n == 2:
                    shutil.move(
                        os.path.join(src, imgs[0]),
                        os.path.join(self.dataset_path, "train", cls, imgs[0]),
                    )
                    shutil.move(
                        os.path.join(src, imgs[1]),
                        os.path.join(self.dataset_path, "val", cls, imgs[1]),
                    )
                    train_out, test_out, val_out = 1, 0, 1
                else:
                    train_cnt, test_cnt, val_cnt = compute_crd_split_counts(n)
                    tasks = []
                    for i, f in enumerate(imgs):
                        if i < train_cnt:
                            sub = "train"
                        elif i < train_cnt + test_cnt:
                            sub = "test"
                        else:
                            sub = "val"
                        tasks.append(
                            (
                                os.path.join(src, f),
                                os.path.join(self.dataset_path, sub, cls, f),
                            )
                        )

                    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                        list(ex.map(lambda x: shutil.move(x[0], x[1]), tasks))
                    train_out, test_out, val_out = train_cnt, test_cnt, val_cnt

                # Edge case: ensure val is not empty (required by YOLO-cls)
                val_dir = os.path.join(self.dataset_path, "val", cls)
                train_dir = os.path.join(self.dataset_path, "train", cls)
                if (
                    os.path.exists(val_dir)
                    and not os.listdir(val_dir)
                    and os.path.exists(train_dir)
                ):
                    t_imgs = [
                        f for f in os.listdir(train_dir) if f.lower().endswith(IMG_EXT)
                    ]
                    if t_imgs:
                        shutil.copy2(
                            os.path.join(train_dir, t_imgs[0]),
                            os.path.join(val_dir, t_imgs[0]),
                        )
                        val_out += 1

                self.log(
                    f"Split ({cls}): {n} image(s) -> train={train_out}, "
                    f"test={test_out}, val={val_out} (standard 70/20/10, no CRD gate)"
                )

            # Clean up the original unsplit folder to save disk space
            safe_rmtree(src)

        if valid_classes < 2:
            self.log(
                f"Found only {valid_classes} valid class(es). Training will proceed with a single class."
            )


class AutoTrainScanWorker(QThread):
    scan_finished = pyqtSignal(list)
    scan_error = pyqtSignal(str)

    def __init__(self, good_sample_dir, weights_dir, min_images, parent=None):
        super().__init__(parent)
        self.good_sample_dir = good_sample_dir
        self.weights_dir = weights_dir
        self.min_images = min_images

    def run(self):
        try:
            eligible_models = scan_good_sample_models(
                self.good_sample_dir, self.weights_dir, self.min_images
            )
            self.scan_finished.emit(eligible_models)
        except Exception as e:
            import traceback

            self.scan_error.emit(str(e) + "\n" + traceback.format_exc())


def get_image_counts(model_name: str, network_source_text: str, template_text: str):
    """Count False Call and True Call images across Project Learning and Good Image sources."""
    al_fc = 0
    al_tc = 0
    if "Auto-Scan" in network_source_text:
        for base in PROJECT_LEARNING_PATHS:
            model_dir = find_model_folder(base, model_name)
            if model_dir:
                al_fc += count_images(os.path.join(model_dir, FC_FOLDER))
                al_tc += count_images(os.path.join(model_dir, TC_FOLDER))
    else:
        al_base = network_source_text.strip()
        model_dir = find_model_folder(al_base, model_name)
        if model_dir:
            al_fc = count_images(os.path.join(model_dir, FC_FOLDER))
            al_tc = count_images(os.path.join(model_dir, TC_FOLDER))

    if "Auto-Scan" in template_text:
        gt_dir = find_good_template_folder(model_name)
    else:
        gt_base = template_text.strip()
        if _normalize(os.path.basename(os.path.normpath(gt_base))) == _normalize(
            model_name
        ):
            gt_dir = gt_base
        else:
            gt_dir = find_model_folder(gt_base, model_name)

    gt_fc = 0
    gt_tc = 0
    if gt_dir and os.path.exists(gt_dir):
        for fc_candidate in ["False Call", "falsecall", "FalseCall", "FC"]:
            p = os.path.join(gt_dir, fc_candidate)
            if os.path.isdir(p):
                gt_fc = count_images_recursive(p)
                break
        for tc_candidate in ["True Call", "truecall", "TrueCall", "TC"]:
            p = os.path.join(gt_dir, tc_candidate)
            if os.path.isdir(p):
                gt_tc = count_images_recursive(p)
                break

    total_fc = al_fc + gt_fc
    total_tc = al_tc + gt_tc
    return al_fc, al_tc, gt_fc, gt_tc, total_fc, total_tc


class SourceScanWorker(QThread):
    """Background worker that scans network weights and image counts without blocking the UI."""

    scan_finished = pyqtSignal(int, object)

    def __init__(
        self,
        request_id: int,
        model_name: str,
        network_source_text: str,
        template_text: str,
        parent=None,
    ):
        super().__init__(parent)
        self.request_id = request_id
        self.model_name = model_name
        self.network_source_text = network_source_text
        self.template_text = template_text

    def run(self):
        weights_mtime = None
        w_path = os.path.join(WEIGHTS_DIR, f"{self.model_name}.pt")
        try:
            if os.path.exists(w_path):
                weights_mtime = os.path.getmtime(w_path)
        except OSError:
            weights_mtime = None

        counts = get_image_counts(
            self.model_name, self.network_source_text, self.template_text
        )
        self.scan_finished.emit(
            self.request_id,
            {
                "weights_mtime": weights_mtime,
                "counts": counts,
            },
        )


class AutoTrainingBatchWorker(threading.Thread):
    def __init__(self, candidate_models, base_config, signal):
        super().__init__()
        self.candidate_models = candidate_models
        self.base_config = base_config
        self.signal = signal
        self._is_stopped = False
        self.current_worker = None

    def log(self, msg):
        self.signal.safe_log(msg)

    def stop(self):
        self._is_stopped = True
        if self.current_worker and hasattr(self.current_worker, "stop"):
            self.current_worker.stop()

    def run(self):
        total = len(self.candidate_models)
        self.log(
            f"⚡ [Auto-Train Batch] Starting batch training for {total} missing model(s)..."
        )

        success_count = 0
        failed_count = 0

        for idx, item in enumerate(self.candidate_models, 1):
            if self._is_stopped:
                self.log("[Auto-Train Batch] Cancelled by user.")
                break

            model_name = item["model_name"]
            folder_path = item["folder"]
            img_count = item["count"]

            self.log(f"\n==================================================")
            self.log(f"[{idx}/{total}] Auto-Training Model: {model_name}")
            self.log(f"Good Sample Source: {folder_path} ({img_count} images)")
            self.log(f"==================================================")

            model_cfg = dict(self.base_config)
            model_cfg["model_name"] = model_name
            model_cfg["template_source"] = folder_path
            model_cfg["dataset_path"] = os.path.join(
                os.getcwd(), "training_data", model_name
            )

            self.current_worker = TrainingWorker(model_cfg, self.signal)
            self.current_worker.start()
            self.current_worker.join()

            if self._is_stopped:
                self.log(
                    f"[Auto-Train Batch] Stopped during training of {model_name}."
                )
                break

            net_weights = model_cfg.get("network_weights_dir") or WEIGHTS_DIR
            expected_pt = os.path.join(net_weights, f"{model_name}.pt")
            local_pt = os.path.join(
                model_cfg.get("local_weights_dir", "weights"), f"{model_name}.pt"
            )

            if os.path.exists(expected_pt) or os.path.exists(local_pt):
                success_count += 1
                self.log(
                    f"[{idx}/{total}] Successfully auto-trained and deployed weights for: {model_name}"
                )
            else:
                failed_count += 1
                self.log(
                    f"[{idx}/{total}] Completed training for {model_name}, but weight file was not found."
                )

        if not self._is_stopped:
            self.log(
                f"\n[Auto-Train Batch] Batch process complete! Success: {success_count}/{total}, Failed/Incomplete: {failed_count}"
            )
            self.signal.safe_finished(
                True, f"Auto-Train Batch ({success_count}/{total} trained)"
            )
        else:
            self.signal.safe_finished(False, "Auto-Train Batch Cancelled")


class TrainingUI(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("YOLOv8 Advanced Training System")
        self.resize(1000, 850)
        self.signal = LogSignal(self)
        self.signal.log_message.connect(self.append_log)
        self.signal.epoch_progress.connect(self.update_progress)
        self.signal.finished.connect(self.on_complete)
        self._scan_request_id = 0
        self._scan_workers = set()
        self._scan_debounce_timer = QTimer(self)
        self._scan_debounce_timer.setSingleShot(True)
        self._scan_debounce_timer.setInterval(400)
        self._scan_debounce_timer.timeout.connect(self._scan_sources)

        self.load_config_file()
        self.setup_ui()
        self.apply_industrial_theme()

        self.blink_state = False
        self.blink_timer = QTimer()
        self.blink_timer.timeout.connect(self.toggle_blink)

    def setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # --- Top Header Space Optimization ---
        header_spacer = QWidget()
        header_spacer.setFixedHeight(2)  # Minimal spacer
        layout.addWidget(header_spacer)

        main_tab = QWidget()
        # ============ Main Tab ============
        m_layout = QVBoxLayout(main_tab)
        m_layout.setContentsMargins(15, 15, 15, 15)
        m_layout.setSpacing(15)

        # 1. TOP CONTROL ROW (Buttons at the top, fill width)
        control_frame = QFrame()
        control_frame.setObjectName("controlFrame")
        control_layout = QHBoxLayout(control_frame)
        control_layout.setContentsMargins(12, 10, 12, 10)
        control_layout.setSpacing(15)

        self.status_indicator = QLabel(" OFFLINE")
        self.status_indicator.setObjectName("statusIndicator")
        self.status_indicator.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.status_indicator.setStyleSheet("color: #94a3b8; padding: 10px;")

        self.start_btn = QPushButton("Start")
        self.start_btn.setObjectName("startButton")
        self.start_btn.setMinimumHeight(45)
        self.start_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.setProperty("status", "idle")
        self.start_btn.clicked.connect(self.start_training)

        self.auto_train_btn = QPushButton("⚡ Auto-Train Missing")
        self.auto_train_btn.setObjectName("autoTrainButton")
        self.auto_train_btn.setMinimumHeight(45)
        self.auto_train_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.auto_train_btn.setCursor(Qt.PointingHandCursor)
        self.auto_train_btn.setToolTip(
            "Scan Good Template Learning (all Bays) and auto-train ready models (10/10 PASS boards, missing .pt weights)"
        )
        self.auto_train_btn.clicked.connect(self.start_auto_train_flow)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("stopButton")
        self.stop_btn.setMinimumHeight(45)
        self.stop_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setProperty("status", "idle")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_training)

        self.reset_session_btn = QPushButton("Reset Session")
        self.reset_session_btn.setObjectName("resetButton")
        self.reset_session_btn.setMinimumHeight(45)
        self.reset_session_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.reset_session_btn.setCursor(Qt.PointingHandCursor)
        self.reset_session_btn.clicked.connect(self.reset_session)

        control_layout.addWidget(self.status_indicator, 0, Qt.AlignVCenter)
        control_layout.addWidget(self.start_btn, 1)
        control_layout.addWidget(self.auto_train_btn, 1)
        control_layout.addWidget(self.stop_btn, 1)
        control_layout.addWidget(self.reset_session_btn, 1)
        m_layout.addWidget(control_frame)

        # 2. PIPELINE CONFIG
        p_group = QGroupBox("Pipeline Configuration")
        p_grid = QGridLayout(p_group)
        p_grid.setContentsMargins(15, 15, 15, 15)
        p_grid.setSpacing(10)

        p_grid.addWidget(QLabel("Model Name:"), 0, 0)
        self.model_name_entry = QLineEdit("Enter Model Name")
        p_grid.addWidget(self.model_name_entry, 0, 1)

        p_grid.addWidget(QLabel("Project Learning Source:"), 1, 0)
        self.network_source_combo = QComboBox()
        self.network_source_combo.addItems(["Auto-Scan All Paths (Recommended)"])
        self.network_source_combo.setEditable(True)
        p_grid.addWidget(self.network_source_combo, 1, 1)

        p_grid.addWidget(QLabel("Good Image Source:"), 2, 0)
        self.template_combo = QComboBox()
        self.template_combo.addItems(["Auto-Scan All Templates (Recommended)"])
        self.template_combo.setEditable(True)
        p_grid.addWidget(self.template_combo, 2, 1)
        btn_tpl = QPushButton("Browse")
        btn_tpl.clicked.connect(self.browse_tpl)
        p_grid.addWidget(btn_tpl, 2, 2)

        p_grid.addWidget(QLabel("Weights File Status:"), 3, 0)
        self.weights_status_lbl = QLabel("—")
        p_grid.addWidget(self.weights_status_lbl, 3, 1, 1, 2)

        m_layout.addWidget(p_group)

        # ── Data Sources Preview ───────────────────────────────────────
        src_group = QGroupBox("Data Sources (Auto-Detected by Model Name)")
        src_grid = QGridLayout(src_group)
        src_grid.setSpacing(8)

        for col, txt in enumerate(["Source", "Class", "Images Found"]):
            lbl = QLabel(f"<b>{txt}</b>")
            src_grid.addWidget(lbl, 0, col)

        src_grid.addWidget(QLabel("Project Learning"), 1, 0)
        src_grid.addWidget(QLabel("False Call"), 1, 1)
        self.al_fc_lbl = QLabel("—")
        src_grid.addWidget(self.al_fc_lbl, 1, 2)

        src_grid.addWidget(QLabel("Project Learning"), 2, 0)
        src_grid.addWidget(QLabel("True Call"), 2, 1)
        self.al_tc_lbl = QLabel("—")
        src_grid.addWidget(self.al_tc_lbl, 2, 2)

        src_grid.addWidget(QLabel("Good Images"), 3, 0)
        src_grid.addWidget(QLabel("False Call"), 3, 1)
        self.gt_fc_lbl = QLabel("—")
        src_grid.addWidget(self.gt_fc_lbl, 3, 2)

        src_grid.addWidget(QLabel("Good Images"), 4, 0)
        src_grid.addWidget(QLabel("True Call"), 4, 1)
        self.gt_tc_lbl = QLabel("—")
        src_grid.addWidget(self.gt_tc_lbl, 4, 2)

        src_grid.addWidget(QLabel("<hr>"), 5, 0, 1, 3)

        src_grid.addWidget(QLabel("<b>Total False Call:</b>"), 6, 0, 1, 2)
        self.total_fc_lbl = QLabel("—")
        src_grid.addWidget(self.total_fc_lbl, 6, 2)

        src_grid.addWidget(QLabel("<b>Total True Call:</b>"), 7, 0, 1, 2)
        self.total_tc_lbl = QLabel("—")
        src_grid.addWidget(self.total_tc_lbl, 7, 2)

        self.data_status_lbl = QLabel("")
        self.data_status_lbl.setWordWrap(True)
        src_grid.addWidget(self.data_status_lbl, 8, 0, 1, 3)

        refresh_btn = QPushButton("Refresh Scan")
        refresh_btn.setToolTip("Re-scan network folders for available images.")
        refresh_btn.clicked.connect(self._scan_sources)
        src_grid.addWidget(refresh_btn, 9, 0, 1, 3)

        m_layout.addWidget(src_group)

        self.model_name_entry.textChanged.connect(self._schedule_scan_sources)
        self.network_source_combo.currentTextChanged.connect(self._schedule_scan_sources)
        self.template_combo.currentTextChanged.connect(self._schedule_scan_sources)

        self.progress = QProgressBar()
        self.progress.setFormat("Overall Progress: %p%")
        self.progress.setMinimumHeight(25)
        m_layout.addWidget(self.progress)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 10))
        self.log_text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.log_text.setMinimumHeight(150)
        self.log_text.setPlaceholderText("Training logs will appear here...")
        m_layout.addWidget(self.log_text, 1)
        layout.addWidget(main_tab)

        self._scan_sources()

    def reset_session(self):
        """Clears the session state for a fresh start."""
        if hasattr(self, "log_text"):
            self.log_text.clear()
        if hasattr(self, "model_name_entry"):
            self.model_name_entry.clear()
        if hasattr(self, "progress"):
            self.progress.setValue(0)
        self._scan_sources()

    def _get_image_counts(self, model_name):
        return get_image_counts(
            model_name,
            self.network_source_combo.currentText(),
            self.template_combo.currentText(),
        )

    def _schedule_scan_sources(self):
        """Debounce rapid text edits before launching a background source scan."""
        if not self.model_name_entry.text().strip():
            self._scan_debounce_timer.stop()
            self._scan_request_id += 1
            self._reset_scan_labels()
            return
        self.data_status_lbl.setText("Scanning sources...")
        self.data_status_lbl.setStyleSheet("color: #64748b;")
        self._scan_debounce_timer.start()

    def _scan_sources(self):
        self._scan_debounce_timer.stop()
        model_name = self.model_name_entry.text().strip()
        if not model_name:
            self._scan_request_id += 1
            self._reset_scan_labels()
            return

        self._scan_request_id += 1
        req_id = self._scan_request_id
        self.weights_status_lbl.setText('<span style="color:#64748b;">Checking...</span>')
        self.data_status_lbl.setText("Scanning sources...")
        self.data_status_lbl.setStyleSheet("color: #64748b;")

        worker = SourceScanWorker(
            req_id,
            model_name,
            self.network_source_combo.currentText(),
            self.template_combo.currentText(),
            self,
        )
        self._scan_workers.add(worker)
        worker.scan_finished.connect(self._on_source_scan_finished)
        worker.finished.connect(lambda w=worker: self._scan_workers.discard(w))
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _on_source_scan_finished(self, request_id: int, result: dict):
        if request_id != self._scan_request_id:
            return

        weights_mtime = result["weights_mtime"]
        if weights_mtime is not None:
            dt_str = datetime.datetime.fromtimestamp(weights_mtime).strftime(
                "%Y-%m-%d %H:%M"
            )
            self.weights_status_lbl.setText(
                f'<span style="color:#16a34a;">Found (Updated: {dt_str})</span>'
            )
        else:
            self.weights_status_lbl.setText(
                '<span style="color:#ef4444;">Not Found</span>'
            )

        al_fc, al_tc, gt_fc, gt_tc, total_fc, total_tc = result["counts"]

        self.al_fc_lbl.setText(self._count_html(al_fc))
        self.al_tc_lbl.setText(self._count_html(al_tc))
        self.gt_fc_lbl.setText(self._count_html(gt_fc, warn_zero=False))
        self.gt_tc_lbl.setText(self._count_html(gt_tc, warn_zero=False))
        self.total_fc_lbl.setText(self._count_html(total_fc))
        self.total_tc_lbl.setText(self._count_html(total_tc))

        msgs = []
        color = "#16a34a"

        if al_fc == 0 and al_tc == 0:
            msgs.append("Project Learning is empty for this model.")
        if gt_fc == 0 and gt_tc == 0:
            msgs.append("Good Images: 0 images (not in good image source).")
        else:
            msgs.append(f"Good Images: {gt_fc} False Call | {gt_tc} True Call.")

        if total_fc == 0 and total_tc == 0:
            msgs.append("No data found in any source.")
            color = "#ef4444"
        elif total_fc == 0:
            msgs.append("No False Call images found.")
            color = "#f59e0b"
        elif total_tc == 0:
            msgs.append("No True Call images found.")
            color = "#f59e0b"
        else:
            msgs.append("Data found. Ready to train.")

        self.data_status_lbl.setText("\n".join(msgs))
        self.data_status_lbl.setStyleSheet(f"color: {color};")

    def _reset_scan_labels(self):
        for lbl in (
            self.al_fc_lbl,
            self.al_tc_lbl,
            self.gt_fc_lbl,
            self.gt_tc_lbl,
            self.total_fc_lbl,
            self.total_tc_lbl,
        ):
            lbl.setText("—")
        self.data_status_lbl.setText("")
        self.weights_status_lbl.setText("—")

    @staticmethod
    def _count_html(n, warn_zero=True):
        if warn_zero and n == 0:
            return f'<span style="color:#ef4444; font-weight:bold;">{n} images</span>'
        if n == 0:
            return f'<span style="color:#94a3b8;">{n} images</span>'
        return f'<span style="color:#16a34a; font-weight:bold;">{n} images</span>'

    def apply_industrial_theme(self):
        self.setStyleSheet("""
            QMainWindow { background-color: #f1f5f9; color: #000000; }
            QMessageBox { background-color: #ffffff; color: #000000; }
            QMessageBox QLabel { color: #000000; }
            QMessageBox QPushButton { background-color: #e0e0e0; color: #000000; border: 1px solid #808080; border-radius: 4px; padding: 6px 12px; }
            QMessageBox QPushButton:hover { background-color: #cccccc; border-color: #cbd5e1; }
            QFrame#controlFrame { background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 6px; }
            QTextEdit { background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 4px; }
            QGroupBox { font-weight: bold; border: 1px solid #cbd5e1; border-radius: 6px;
                        margin-top: 10px; padding: 10px; color: #1e3a8a; background-color: #ffffff; }
            QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left;
                               padding: 0 5px; left: 10px; }
            QPushButton { background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 4px;
                          padding: 8px 16px; color: #000000; font-weight: bold; }
            QPushButton:hover { background-color: #e2e8f0; border-color: #cbd5e1; }
            QPushButton#saveButton { background-color: #1d4ed8; color: #ffffff; font-weight: bold;
                                     border-radius: 4px; border: 1px solid #1e40af; }
            QPushButton#saveButton:hover { background-color: #1e40af; }
            
            /* Start Button - Blue */
            QPushButton#startButton { 
                background-color: #1d4ed8; color: #ffffff; border: 1px solid #1e40af;
            }
            QPushButton#startButton:hover { background-color: #1e40af; }
            QPushButton#startButton:disabled { 
                background-color: #cbd5e1; color: #94a3b8; border: 1px solid #cbd5e1; 
            }

            /* Auto-Train Button - Teal */
            QPushButton#autoTrainButton { 
                background-color: #0d9488; color: #ffffff; border: 1px solid #0f766e;
            }
            QPushButton#autoTrainButton:hover { background-color: #0f766e; }
            QPushButton#autoTrainButton:disabled { 
                background-color: #cbd5e1; color: #94a3b8; border: 1px solid #cbd5e1; 
            }
            
            /* Stop Button - Red */
            QPushButton#stopButton { 
                background-color: #dc2626; color: #ffffff; border: 1px solid #b91c1c;
            }
            QPushButton#stopButton[status="stopped"] { 
                background-color: #dc2626; color: #ffffff; border: 1px solid #b91c1c;
            }
            QPushButton#stopButton:hover { background-color: #b91c1c; }
            QPushButton#stopButton:disabled { 
                background-color: #cbd5e1; color: #94a3b8; border: 1px solid #cbd5e1; 
            }
            
            /* Reset Button */
            QPushButton#resetButton { 
                background-color: #ffffff; 
                color: #0f172a; 
                border: 1px solid #cbd5e1;
            }
            QPushButton#resetButton:hover { background-color: #f1f5f9; }
            QPushButton#resetButton:disabled { 
                background-color: #f8fafc; color: #94a3b8; border: 1px solid #e2e8f0; 
            }

            QProgressBar { border: 1px solid #cbd5e1; border-radius: 4px; text-align: center;
                           color: #000000; font-weight: bold; background-color: #e2e8f0; }
            QProgressBar::chunk { background-color: #10b981; border-radius: 4px; }
            QComboBox, QSpinBox, QLineEdit, QCheckBox { background-color: #ffffff; border: 1px solid #cbd5e1;
                                          border-radius: 4px; padding: 4px; color: #0f172a; }
            QComboBox:focus, QSpinBox:focus, QLineEdit:focus { border-color: #3b82f6; }
            QCheckBox { background: transparent; border: none; }
            QToolTip { background-color: #ffffff; color: #000000; border: 1px solid #000000;
                       padding: 5px; font-size: 11px; }
            QScrollBar:vertical { background: #f1f5f9; width: 16px; }
            QScrollBar::handle:vertical { background: #cbd5e1; border-radius: 8px; }
            QTabWidget::pane { border: 1px solid #cbd5e1; border-radius: 4px; background-color: #ffffff; }
            QTabBar::tab {
                background: #e2e8f0; color: #475569; border: 1px solid #cbd5e1;
                padding: 10px 20px; border-radius: 4px; margin-bottom: 2px; margin-right: 2px;
            }
            QTabBar::tab:selected { background: #ffffff; color: #1e3a8a; border: 1px solid #cbd5e1; border-bottom: none; font-weight: bold; }
        """)

    def browse_tpl(self):
        d = QFileDialog.getExistingDirectory(self, "Select Templates")
        if d:
            self.template_combo.setCurrentText(d)

    def browse_path(self, line_edit):
        d = QFileDialog.getExistingDirectory(self, "Select Folder")
        if d:
            line_edit.setText(d)

    def load_config_file(self):
        self.config_parser = configparser.ConfigParser()
        self.config_parser.optionxform = str
        config_path = os.path.join(os.getcwd(), "config.ini")
        if os.path.exists(config_path):
            self.config_parser.read(config_path)

    def save_config_to_file(self):
        config_path = os.path.join(os.getcwd(), "config.ini")
        if not self.config_parser.has_section("Paths"):
            self.config_parser.add_section("Paths")

        for key, edit in self.config_edits.items():
            self.config_parser.set("Paths", key, edit.text())

        try:
            with open(config_path, "w") as f:
                self.config_parser.write(f)
            QMessageBox.information(
                self, "Success", "Configuration saved and applied to config.ini"
            )
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save config: {e}")

    def toggle_blink(self):
        self.blink_state = not self.blink_state
        if self.blink_state:
            self.status_indicator.setStyleSheet("color: #10b981; padding: 10px;")
        else:
            self.status_indicator.setStyleSheet("color: #064e3b; padding: 10px;")

    def append_log(self, msg):
        self.log_text.append(msg)

    def update_progress(self, e, t, p):
        self.progress.setValue(int(p))

    def start_auto_train_flow(self):
        try:
            import configparser

            config_parser = configparser.ConfigParser()
            config_parser.read("config.ini")

            good_sample_fallback = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning\GOOD_SAMPLE"
            weights_fallback = (
                r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\weights"
            )

            good_sample_dir = config_parser.get(
                "ModelTraining",
                "auto_train_good_sample_dir",
                fallback=config_parser.get(
                    "Paths", "good_sample_dir", fallback=good_sample_fallback
                ),
            ).strip()
            weights_dir = config_parser.get(
                "Paths",
                "weights_dir",
                fallback=config_parser.get(
                    "Paths", "WEIGHTS_DIR", fallback=weights_fallback
                ),
            ).strip()
            min_images = config_parser.getint(
                "ModelTraining", "auto_train_min_images", fallback=300
            )

            base_gtl = _resolve_good_template_base(good_sample_dir)
            if not os.path.exists(base_gtl):
                QMessageBox.warning(
                    self,
                    "Directory Error",
                    f"Good Template Learning directory does not exist:\n{base_gtl}\n\nPlease update the path in Settings -> Model Training.",
                )
                return

            self.append_log(f"Scanning Good Template Learning (all Bays): {base_gtl}")
            self.append_log(f"Target Weights directory: {weights_dir}")
            self.append_log(
                f"Readiness rule: {BOARD_READINESS_TARGET}/{BOARD_READINESS_TARGET} MES-TIS PASS boards (Last 5 Months, synced with Web Dashboard)"
            )
            self.append_log("Checking live labelling CSVs and image folders...")

            self.start_btn.setEnabled(False)
            if hasattr(self, "auto_train_btn"):
                self.auto_train_btn.setEnabled(False)

            self.scan_thread = AutoTrainScanWorker(
                good_sample_dir, weights_dir, min_images
            )
            self.scan_thread.scan_finished.connect(
                lambda models: self.on_scan_finished(
                    models, good_sample_dir, weights_dir, min_images, config_parser
                )
            )
            self.scan_thread.scan_error.connect(self.on_scan_error)
            self.scan_thread.start() 

        except Exception as e:
            import traceback

            err_str = traceback.format_exc()
            self.append_log(f"Error in Auto-Train setup:\n{err_str}")
            QMessageBox.critical(
                self, "Error", f"Failed to setup Auto-Train:\n{str(e)}"
            )
            self.start_btn.setEnabled(True)
            if hasattr(self, "auto_train_btn"):
                self.auto_train_btn.setEnabled(True)

    def on_scan_error(self, err_str):
        self.append_log(f"Error during Auto-Train scan:\n{err_str}")
        QMessageBox.critical(self, "Error", f"Failed to scan Auto-Train:\n{err_str}")
        self.start_btn.setEnabled(True)
        if hasattr(self, "auto_train_btn"):
            self.auto_train_btn.setEnabled(True)

    def on_scan_finished(
        self, eligible_models, good_sample_dir, weights_dir, min_images, config_parser
    ):
        base_gtl = _resolve_good_template_base(good_sample_dir)
        if not eligible_models:
            QMessageBox.information(
                self,
                "Auto-Train Scan",
                f"No untrained models found with {BOARD_READINESS_TARGET}/{BOARD_READINESS_TARGET} PASS boards (Last 5 Months) across Good Template Learning.\n\n"
                f"Good Template Root: {base_gtl}\n"
                f"Weights Dir: {weights_dir}",
            )
            self.start_btn.setEnabled(True)
            if hasattr(self, "auto_train_btn"):
                self.auto_train_btn.setEnabled(True)
            return

        self.append_log(
            f"Found {len(eligible_models)} ready-to-train model(s) ({BOARD_READINESS_TARGET}/{BOARD_READINESS_TARGET} PASS boards, missing weights):"
        )
        for idx, item in enumerate(eligible_models, 1):
            b_prog = f"{item.get('boards_qty', BOARD_READINESS_TARGET)}/{item.get('target_boards', BOARD_READINESS_TARGET)}"
            self.append_log(
                f"  {idx:02d}. {item['model_name']} [{b_prog} boards, {item['count']} images] -> {item['folder']}"
            )

        max_preview = 20
        msg = (
            f"Found {len(eligible_models)} ready-to-train model(s) "
            f"({BOARD_READINESS_TARGET}/{BOARD_READINESS_TARGET} PASS boards, missing .pt weights):\n\n"
        )
        for item in eligible_models[:max_preview]:
            b_prog = f"{item.get('boards_qty', BOARD_READINESS_TARGET)}/{item.get('target_boards', BOARD_READINESS_TARGET)}"
            msg += f"• {item['model_name']} ({b_prog} boards, {item['count']} imgs)\n"
        if len(eligible_models) > max_preview:
            msg += f"\n... and {len(eligible_models) - max_preview} more model(s) (full list with paths printed in Training Log).\n"
        msg += f"\nWeights destination: {weights_dir}\n\nDo you want to start auto-training these {len(eligible_models)} models now?"

        reply = QMessageBox.question(
            self,
            "Confirm Auto-Training",
            msg,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply != QMessageBox.Yes:
            self.start_btn.setEnabled(True)
            if hasattr(self, "auto_train_btn"):
                self.auto_train_btn.setEnabled(True)
            return

        epochs = config_parser.getint("ModelTraining", "epochs", fallback=100)
        base_model = config_parser.get(
            "ModelTraining", "base_model", fallback="yolov8n"
        )
        enable_import = config_parser.getboolean(
            "ModelTraining", "import_network", fallback=True
        )
        enable_balancing = config_parser.getboolean(
            "ModelTraining", "auto_balance", fallback=True
        )
        enable_early_stop = config_parser.getboolean(
            "ModelTraining", "early_stopping", fallback=True
        )
        workers = config_parser.getint("ModelTraining", "workers", fallback=8)
        cache = config_parser.getboolean("ModelTraining", "cache_images", fallback=True)
        enable_dataset_backup = config_parser.getboolean(
            "ModelTraining", "enable_dataset_backup", fallback=True
        )
        training_archive_dir = config_parser.get(
            "Paths",
            "training_archive_dir",
            fallback=r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Archives",
        ).strip()
        training_metrics_dir = config_parser.get(
            "Paths",
            "training_metrics_dir",
            fallback=TRAINING_METRICS_DIR,
        ).strip()
        max_images_per_crd = config_parser.getint(
            "ModelTraining", "max_images_per_crd", fallback=DEFAULT_MAX_IMAGES_PER_CRD
        )

        base_config = {
            "network_source": "Auto-Scan All Paths (Recommended)",
            "epochs": epochs,
            "base_model": base_model,
            "enable_import": enable_import,
            "enable_balancing": enable_balancing,
            "enable_early_stop": enable_early_stop,
            "workers": workers,
            "cache": cache,
            "local_weights_dir": os.path.join(os.getcwd(), "weights"),
            "network_weights_dir": weights_dir,
            "enable_dataset_backup": enable_dataset_backup,
            "training_archive_dir": training_archive_dir,
            "training_metrics_dir": training_metrics_dir,
            "max_images_per_crd": max_images_per_crd,
        }

        self.start_btn.setEnabled(False)
        if hasattr(self, "auto_train_btn"):
            self.auto_train_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.start_btn.setProperty("status", "running")
        self.stop_btn.setProperty("status", "idle")
        self.update_button_styles()

        self.status_indicator.setText("ONLINE")
        self.blink_timer.start(500)

        try:
            self.worker = AutoTrainingBatchWorker(
                eligible_models, base_config, self.signal
            )
            self.worker.start()
        except Exception as e:
            import traceback

            err_str = traceback.format_exc()
            self.append_log(f"Error starting batch worker:\n{err_str}")
            QMessageBox.critical(
                self, "Error", f"Failed to start batch worker:\n{str(e)}"
            )
            self.start_btn.setEnabled(True)
            if hasattr(self, "auto_train_btn"):
                self.auto_train_btn.setEnabled(True)

    def start_training(self):
        try:
            model_name = self.model_name_entry.text().strip()
            if not model_name:
                QMessageBox.warning(
                    self, "Validation Error", "Please enter a model name."
                )
                return

            al_fc, al_tc, gt_fc, gt_tc, total_fc, total_tc = self._get_image_counts(
                model_name
            )
            if total_fc == 0 and total_tc == 0:
                QMessageBox.warning(
                    self,
                    "Validation Error",
                    "No images found in any source.\nTraining cannot proceed.",
                )
                return
            if total_fc == 0:
                QMessageBox.warning(
                    self,
                    "Validation Error",
                    "No False Call images found.\nNeed at least 1 image per class.",
                )
                return

            import configparser

            config_parser = configparser.ConfigParser()
            config_parser.read("config.ini")

            epochs = config_parser.getint("ModelTraining", "epochs", fallback=100)
            base_model = config_parser.get(
                "ModelTraining", "base_model", fallback="yolov8n"
            )
            enable_import = config_parser.getboolean(
                "ModelTraining", "import_network", fallback=True
            )
            enable_balancing = config_parser.getboolean(
                "ModelTraining", "auto_balance", fallback=True
            )
            enable_early_stop = config_parser.getboolean(
                "ModelTraining", "early_stopping", fallback=True
            )
            workers = config_parser.getint("ModelTraining", "workers", fallback=8)
            cache = config_parser.getboolean(
                "ModelTraining", "cache_images", fallback=True
            )
            enable_dataset_backup = config_parser.getboolean(
                "ModelTraining", "enable_dataset_backup", fallback=True
            )
            training_archive_dir = config_parser.get(
                "Paths",
                "training_archive_dir",
                fallback=r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Archives",
            ).strip()
            training_metrics_dir = config_parser.get(
                "Paths",
                "training_metrics_dir",
                fallback=TRAINING_METRICS_DIR,
            ).strip()
            max_images_per_crd = config_parser.getint(
                "ModelTraining",
                "max_images_per_crd",
                fallback=DEFAULT_MAX_IMAGES_PER_CRD,
            )
            cfg_net_dir = config_parser.get("Paths", "weights_dir", fallback="").strip()
            network_weights_dir = cfg_net_dir if cfg_net_dir else WEIGHTS_DIR
            local_weights_dir = os.path.join(os.getcwd(), "weights")

            config = {
                "model_name": model_name,
                "network_source": self.network_source_combo.currentText(),
                "template_source": self.template_combo.currentText(),
                "dataset_path": os.path.join(os.getcwd(), "training_data", model_name),
                "epochs": epochs,
                "base_model": base_model,
                "enable_import": enable_import,
                "enable_balancing": enable_balancing,
                "enable_early_stop": enable_early_stop,
                "workers": workers,
                "cache": cache,
                "local_weights_dir": local_weights_dir,
                "network_weights_dir": network_weights_dir,
                "enable_dataset_backup": enable_dataset_backup,
                "training_archive_dir": training_archive_dir,
                "training_metrics_dir": training_metrics_dir,
                "max_images_per_crd": max_images_per_crd,
            }
            self.start_btn.setEnabled(False)
            if hasattr(self, "auto_train_btn"):
                self.auto_train_btn.setEnabled(False)
            self.stop_btn.setEnabled(True)
            self.start_btn.setProperty("status", "running")
            self.stop_btn.setProperty("status", "idle")
            self.update_button_styles()

            self.status_indicator.setText("🟢 ONLINE")
            self.blink_timer.start(500)

            self.worker = TrainingWorker(config, self.signal)
            self.worker.start()
        except BaseException as e:
            import traceback

            err_str = traceback.format_exc()
            with open(r"C:\AI Vision\start_crash.txt", "w") as f:
                f.write(err_str)
            QMessageBox.critical(
                self,
                "Fatal Error",
                f"App crashed before starting training:\n{str(e)}\nSaved log to C:\\AI Vision\\start_crash.txt",
            )

    def stop_training(self):
        if hasattr(self, "worker") and self.worker.is_alive():
            self.worker.stop()
            self.append_log("Stop command sent. Aborting operations...")
            self.stop_btn.setEnabled(False)
            self.stop_btn.setProperty("status", "stopped")
            self.update_button_styles()
            self.blink_timer.stop()
            self.status_indicator.setText(" OFFLINE")
            self.status_indicator.setStyleSheet("color: #94a3b8; padding: 10px;")

    def on_complete(self, success, name):
        self.start_btn.setEnabled(True)
        if hasattr(self, "auto_train_btn"):
            self.auto_train_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.start_btn.setProperty("status", "idle")
        if not success and not getattr(self.worker, "_is_stopped", False):
            self.stop_btn.setProperty("status", "stopped")
        self.update_button_styles()
        self.blink_timer.stop()
        self.status_indicator.setText(" OFFLINE")
        self.status_indicator.setStyleSheet("color: #94a3b8; padding: 10px;")

        if hasattr(self, "worker") and getattr(self.worker, "_is_stopped", False):
            QMessageBox.warning(self, "Stopped", "Training was cancelled by the user.")
            return
        if success:
            QMessageBox.information(self, "Done", f"Trained: {name}")
        else:
            QMessageBox.critical(self, "Error", f"Failed: {name}")

    def update_button_styles(self):
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)
        if hasattr(self, "auto_train_btn"):
            self.auto_train_btn.style().unpolish(self.auto_train_btn)
            self.auto_train_btn.style().polish(self.auto_train_btn)
        self.stop_btn.style().unpolish(self.stop_btn)
        self.stop_btn.style().polish(self.stop_btn)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = TrainingUI()
    w.show()
    sys.exit(app.exec_())
