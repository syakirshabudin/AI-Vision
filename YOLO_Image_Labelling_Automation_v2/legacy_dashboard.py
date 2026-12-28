from pathlib import Path
import re
import shutil
import csv
import json
import requests
import urllib3
import configparser
import threading
import time
import os
from datetime import datetime, timedelta

# Windows open dialog / input box
try:
    import tkinter as tk
    from tkinter import filedialog, simpledialog
except Exception:
    tk = None
    filedialog = None
    simpledialog = None
from flask import Flask, jsonify, render_template_string, request, render_template, send_file, send_from_directory, redirect, abort, Response

try:
    from Barcode0 import recover_barcode0_serial, get_barcode0_settings, barcode0_allowed_for_mes, write_barcode0_log
    print("Barcode0.py loaded successfully", flush=True)
except Exception as e:
    recover_barcode0_serial = None
    get_barcode0_settings = None
    barcode0_allowed_for_mes = None
    write_barcode0_log = None
    print("WARNING: Barcode0.py not loaded:", e, flush=True)

urllib3.disable_warnings()

# =========================================================
# CONFIGURATION
# =========================================================
# Put Config.ini in the same folder as this Python script.
CONFIG_FILE = Path(__file__).with_name("Config.ini")

# Station / tester folder will be selected at program startup.
# User flow:
# 1) Open dialog for SourceFile root. If cancel, use Config.ini [Directory_Set] SourceFile.
# 2) Input machine name. If blank/cancel, auto-search MY* folders.
# 3) Input year. If blank/cancel, auto-search available year folders.

MAX_BARCODE_LIMIT = 10
BOARD_TARGET = 10

# =========================================================
# DASHBOARD PERFORMANCE SETTINGS
# =========================================================
# CSV still keeps full history. APIs only send limited rows to browser.
MAX_TIS_ROWS_FOR_API = 200
DEFAULT_TIS_PAGE_SIZE = 100
MAX_TIS_PAGE_SIZE = 200
SUMMARY_REFRESH_MS = 30000
PROGRESS_REFRESH_MS = 10000

COMPLETE_STATUS_LABEL = "COMPLETE LABELLING PROCEED TO YOLO LEARNING"
MES_TIS_URL = "https://10.121.30.149/MES-TIS/TIS.asmx"

DEFAULT_CUSTOMER = "RESMED"
DEFAULT_DIVISION = "RESMED"

# Output category folders only. No Support Files folder will be created.
FALSE_CALL_FOLDER_NAME = "False Call"
TRUE_CALL_FOLDER_NAME = "True Call"

app = Flask(__name__)

# =========================================================
# CONFIG.INI
# =========================================================
def load_config():
    # IMPORTANT:
    # Use only "=" as Config.ini delimiter.
    # Default ConfigParser also treats ":" as a delimiter, which breaks Windows paths
    # such as C:\DashBoards_Python\... inside [AutoSet].
    config = configparser.ConfigParser(delimiters=("="), strict=False)
    config.optionxform = str
    if CONFIG_FILE.exists():
        config.read(CONFIG_FILE, encoding="utf-8")
    else:
        print(f"WARNING: Config.ini not found: {CONFIG_FILE}")
    return config


CONFIG = load_config()


def get_config_path(section, key, default=""):
    try:
        return CONFIG.get(section, key).strip()
    except Exception:
        return default


CONFIG_SOURCE_ROOT = Path(get_config_path(
    "Directory_Set",
    "SourceFile",
    r"C:\DashBoards_Python\Good_Sample_AI\AOITITLEIMAGES"
))

# Follow Config.ini [Directory_Set] FalseCall as GOOD_SAMPLE root
GOOD_SAMPLE_ROOT = Path(get_config_path(
    "Directory_Set",
    "FalseCall",
    r"C:\DashBoards_Python\Good_Sample_AI\GOOD_SAMPLE"
))

# XML backup root used by Barcode0.py to recover real serial number from BarCode0 AOI folders.
XML_SOURCE_BACKUP = Path(get_config_path(
    "Directory_Set",
    "XmlSource_Backup",
    r"C:\DashBoards_Python\Good_Sample_AI\AOI_BackupXML"
))


def normalize_auto_value(value):
    """
    Treat AUTO / blank / ALL as automatic selection.
    This allows the dashboard to display AUTO at startup but the backend still scans automatically.
    """
    value = (value or "").strip()
    if value.upper() in ["AUTO", "ALL", "ALL MACHINES", "ALL PROJECTS", "-"]:
        return ""
    return value


def ask_startup_scan_settings():
    """
    Web-dashboard version: no startup pop-up dialogs.
    Defaults are loaded from Config.ini. User can change Source / Machine / Year / Project on top of the dashboard.
    At startup the dashboard shows AUTO for Machine / Year / Project.
    """
    return CONFIG_SOURCE_ROOT, "", ""

def clean_config_path_value(value):
    """Clean paths read from Config.ini, including optional quotes."""
    return str(value or "").strip().strip('"').strip("'").strip()


def resolve_scan_roots(source_root, machine_name="", year_value=""):
    """
    Build final scan root(s), supporting both AOI folder structures:

    Structure A - with year folder:
        <source_root>\<machine>\2026\<report folders>

    Structure B - without year folder:
        <source_root>\<machine>\<report folders>

    Rules:
      - If Year is AUTO/blank and 20xx folders exist, use the latest year folder only.
      - If Year is AUTO/blank and no 20xx folders exist, scan the machine folder directly.
      - If a specific year is provided and that folder exists, scan it.
      - If a specific year is provided but the year folder does not exist, fallback to machine folder directly.
        This is important for machines such as MY16420094 where report folders are directly under the machine folder.
    """
    source_root = Path(clean_config_path_value(source_root))
    machine_name = normalize_auto_value(machine_name)
    year_value = normalize_auto_value(year_value)

    machine_dirs = []

    if machine_name:
        machine_dirs = [source_root / machine_name]
    else:
        if source_root.exists():
            machine_dirs = [
                p for p in source_root.iterdir()
                if p.is_dir() and p.name.upper().startswith("MY")
            ]
            if not machine_dirs:
                machine_dirs = [
                    p for p in source_root.iterdir()
                    if p.is_dir() and p.name.upper() not in ["GOOD_SAMPLE", "XML"]
                ]
        else:
            machine_dirs = [source_root]

    scan_roots = []

    for machine_dir in machine_dirs:
        # Specific year requested, example 2026.
        if year_value:
            year_path = machine_dir / year_value
            if year_path.exists() and year_path.is_dir():
                scan_roots.append(year_path)
            else:
                # Fallback for machine folders that do not have year subfolders.
                scan_roots.append(machine_dir)
            continue

        # Year AUTO: detect latest 20xx year folder, otherwise use machine folder.
        if machine_dir.exists() and machine_dir.is_dir():
            year_dirs = [
                p for p in machine_dir.iterdir()
                if p.is_dir() and re.fullmatch(r"20\d{2}", p.name)
            ]
            if year_dirs:
                # Use latest year only. This avoids scanning old year folders during AUTO mode.
                latest_year_dir = sorted(year_dirs, key=lambda p: int(p.name), reverse=True)[0]
                scan_roots.append(latest_year_dir)
            else:
                scan_roots.append(machine_dir)
        else:
            scan_roots.append(machine_dir)

    # Keep unique paths while preserving order.
    unique = []
    seen = set()
    for p in scan_roots:
        s = str(p).lower()
        if s not in seen:
            seen.add(s)
            unique.append(p)

    return unique

def normalize_month_value(value):
    """
    Month selection from dashboard.
    AUTO / blank means use latest modified month found in the selected scan root.
    Accepts 1, 01, JAN, JANUARY. Returns two-digit month string or blank.
    """
    v = (value or "").strip()
    if not v or v.upper() in ["AUTO", "ALL", "-"]:
        return ""

    month_map = {
        "JAN": "01", "JANUARY": "01",
        "FEB": "02", "FEBRUARY": "02",
        "MAR": "03", "MARCH": "03",
        "APR": "04", "APRIL": "04",
        "MAY": "05",
        "JUN": "06", "JUNE": "06",
        "JUL": "07", "JULY": "07",
        "AUG": "08", "AUGUST": "08",
        "SEP": "09", "SEPT": "09", "SEPTEMBER": "09",
        "OCT": "10", "OCTOBER": "10",
        "NOV": "11", "NOVEMBER": "11",
        "DEC": "12", "DECEMBER": "12",
    }

    vu = v.upper()
    if vu in month_map:
        return month_map[vu]

    m = re.search(r"(\d{1,2})", v)
    if m:
        n = int(m.group(1))
        if 1 <= n <= 12:
            return f"{n:02d}"

    return ""


def get_folder_modified_month(folder):
    try:
        return datetime.fromtimestamp(Path(folder).stat().st_mtime).strftime("%m")
    except Exception:
        return ""


def get_folder_modified_month_name(folder):
    try:
        return datetime.fromtimestamp(Path(folder).stat().st_mtime).strftime("%b %Y")
    except Exception:
        return "UNKNOWN"


def get_source_label_from_folder(folder):
    """
    Return Source label for Project Summary, example: July-2026.

    Priority:
      1) AOI report folder name datetime prefix: 202607011940_Rep... -> July-2026
      2) Folder Date Modified month/year
      3) UNKNOWN
    """
    try:
        name = Path(str(folder)).name
    except Exception:
        name = str(folder or "")

    m = re.match(r"^(20\d{2})(\d{2})", name)
    if m:
        year = int(m.group(1))
        month = int(m.group(2))
        if 1 <= month <= 12:
            return datetime(year, month, 1).strftime("%B-%Y")

    try:
        fp = Path(str(folder))
        if fp.exists():
            return datetime.fromtimestamp(fp.stat().st_mtime).strftime("%B-%Y")
    except Exception:
        pass

    return "UNKNOWN"


def filter_report_folders_by_month(report_folders, month_value):
    """
    Filters report folders using Windows Date Modified month.

    Important rule:
      - If month is AUTO/blank, DO NOT stop at the latest month only.
        Sort all folders by latest Date Modified first and continue scanning older folders
        until the selected project reaches the 10 PASS board target or no more folders exist.
      - If user manually selects a month, scan only that Date Modified month.
    """
    if not report_folders:
        return [], "", "-"

    selected = normalize_month_value(month_value)

    if not selected:
        # AUTO = latest first, not latest month only.
        # This prevents an INCOMPLETE project from stopping too early.
        ordered = sorted(report_folders, key=lambda p: p.stat().st_mtime, reverse=True)
        latest_label = get_folder_modified_month_name(ordered[0]) if ordered else "-"
        return ordered, "", f"AUTO - Latest First ({latest_label})"

    filtered = [p for p in report_folders if get_folder_modified_month(p) == selected]

    if filtered:
        filtered = sorted(filtered, key=lambda p: p.stat().st_mtime, reverse=True)
        latest_filtered = max(filtered, key=lambda p: p.stat().st_mtime)
        readable = get_folder_modified_month_name(latest_filtered)
    else:
        readable = selected or "-"

    return filtered, selected, readable


def normalize_date_value(value):
    """Return YYYY-MM-DD or blank. Accepts YYYY-MM-DD and YYYYMMDD."""
    value = str(value or "").strip()
    if not value or value.upper() in ["AUTO", "ALL", "-"]:
        return ""
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except Exception:
            pass
    return ""


def filter_report_folders_by_modified_date(report_folders, date_from_value="", date_to_value=""):
    """Filter report folders inclusively using Windows folder Date Modified.

    When both values are blank, keep all folders and sort latest modified first.
    When only one side is supplied, use it as both Date From and Date To.
    """
    if not report_folders:
        return [], "", "", "AUTO - Latest First"

    date_from_text = normalize_date_value(date_from_value)
    date_to_text = normalize_date_value(date_to_value)

    if not date_from_text and not date_to_text:
        ordered = sorted(report_folders, key=lambda p: p.stat().st_mtime, reverse=True)
        latest_label = datetime.fromtimestamp(ordered[0].stat().st_mtime).strftime("%Y-%m-%d") if ordered else "-"
        return ordered, "", "", f"AUTO - Latest First ({latest_label})"

    if not date_from_text:
        date_from_text = date_to_text
    if not date_to_text:
        date_to_text = date_from_text

    date_from = datetime.strptime(date_from_text, "%Y-%m-%d").date()
    date_to = datetime.strptime(date_to_text, "%Y-%m-%d").date()
    if date_from > date_to:
        date_from, date_to = date_to, date_from
        date_from_text, date_to_text = date_to_text, date_from_text

    filtered = []
    for folder in report_folders:
        try:
            modified_date = datetime.fromtimestamp(folder.stat().st_mtime).date()
            if date_from <= modified_date <= date_to:
                filtered.append(folder)
        except Exception:
            continue

    filtered.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    label = f"{date_from_text} to {date_to_text}"
    return filtered, date_from_text, date_to_text, label


SOURCE_ROOT, SELECTED_MACHINE, SELECTED_YEAR = ask_startup_scan_settings()
SCAN_ROOTS = resolve_scan_roots(SOURCE_ROOT, SELECTED_MACHINE, SELECTED_YEAR)
SELECTED_PROJECT = ""
SELECTED_MONTH = ""  # Backward compatibility for older Month filter.
SELECTED_DATE_FROM = "2026-07-30"  # Manual Date Modified filter (inclusive).
SELECTED_DATE_TO = "2026-07-30"    # Manual Date Modified filter (inclusive).
# Auto scan date filter. Blank for manual scan. Example: 20260706 means only scan folders starting with 20260706.
AUTO_SCAN_DATE_PREFIX = ""
# True only while scheduled/manual auto scan is running across multiple AutoSet targets.
# Used so scan_folders() will not mark the whole dashboard COMPLETED after target 1.
AUTO_SCAN_ACTIVE = False
RESULT_CSV = GOOD_SAMPLE_ROOT / "project_dashboard_result.csv"

# =========================================================
# CSV READ/WRITE SAFETY
# =========================================================
# Prevent dashboard APIs from reading project_dashboard_result.csv while the
# scanner is writing it. Also keep the last successful snapshot so the
# Analytics page does not suddenly show NO DATA during auto scan.
CSV_IO_LOCK = threading.RLock()
LAST_GOOD_DETAIL_ROWS = []
DASHBOARD_ROWS_CACHE = []
DASHBOARD_ROWS_CACHE_SIGNATURE = None
DASHBOARD_ROWS_CACHE_LOCK = threading.RLock()
LAST_GOOD_CSV_BYTES = b""
LAST_GOOD_CSV_MTIME = 0

FORCE_FULL_RESCAN_FLAG = GOOD_SAMPLE_ROOT / "force_full_rescan.flag"
SCAN_STATUS_FILE = GOOD_SAMPLE_ROOT / "scan_status.json"
AUTO_SCAN_CONFIG_FILE = CONFIG_FILE.with_name("auto_scan_config.json")  # Keep scheduler settings local for reliable save/reload

# =========================================================
# AUTO DAILY SCAN SETTINGS
# =========================================================
# Default is OFF so manual workflow remains unchanged.
# When enabled, dashboard server will automatically scan yesterday production after midnight.
DEFAULT_AUTO_SCAN_CONFIG = {
    "enabled": False,
    "run_time": "00:10",
    "scan_day_offset": -1,  # -1 = yesterday, 0 = today
    "project": "AUTO",
    "year": "AUTO",       # AUTO = detect current/latest year folder, or fallback to machine folder
    "month": "AUTO",      # AUTO = use scan date month; manual value allowed from Config.ini
    "targets": [
        {"source_root": r"\\pennypro07\AOITileImages", "machine": "MY13500524A"},
        {"source_root": r"\\mypenm0vdspc15\AOI-Tile", "machine": "MY16420094"},
    ],
    "last_auto_run_key": "",
    "last_auto_status": "IDLE",
    "last_auto_message": "",
    "last_auto_started_at": "",
    "last_auto_completed_at": "",
}


def read_autoset_targets_preserve_duplicates(config_file=None):
    """
    Read [AutoSet] directly from Config.ini while preserving repeated source paths.

    Supported formats:
        \\server\AOI = MY0001
        \\server\AOI = MY0002

    Multiple machines on one line are also supported:
        \\server\AOI = MY0001, MY0002
        \\server\AOI = MY0001;MY0002
        \\server\AOI = MY0001|MY0002

    ConfigParser cannot retain duplicate keys as separate entries, so this helper
    reads only the raw [AutoSet] section line by line.
    """
    path = Path(config_file or CONFIG_FILE)
    targets = []

    try:
        if not path.exists():
            print(f"WARNING: Config.ini not found: {path}")
            return []

        inside_autoset = False
        with path.open("r", encoding="utf-8-sig") as config_handle:
            for raw_line in config_handle:
                line = raw_line.strip()

                if not line or line.startswith(";") or line.startswith("#"):
                    continue

                section_match = re.match(r"^\[([^\]]+)\]\s*$", line)
                if section_match:
                    inside_autoset = section_match.group(1).strip().lower() == "autoset"
                    continue

                if not inside_autoset or "=" not in line:
                    continue

                source_root, machine_value = line.split("=", 1)
                source_root = clean_config_path_value(source_root)
                machine_value = str(machine_value or "").strip().strip('"').strip("'").strip()

                if not source_root or not machine_value:
                    continue

                machines = [
                    machine.strip()
                    for machine in re.split(r"[,;|]", machine_value)
                    if machine.strip()
                ]

                for machine in machines:
                    targets.append({"source_root": source_root, "machine": machine})

    except Exception as exc:
        print("WARNING: Unable to read raw Config.ini [AutoSet]:", exc)
        return []

    # Remove exact duplicate source/machine pairs while preserving order.
    unique_targets = []
    seen = set()
    for target in targets:
        key = (
            target.get("source_root", "").upper(),
            target.get("machine", "").upper(),
        )
        if key in seen:
            continue
        seen.add(key)
        unique_targets.append(target)

    return unique_targets


def get_auto_scan_targets_from_config_ini():
    """
    Return all auto-scan source/machine pairs from Config.ini [AutoSet].

    Repeated source paths are supported, allowing one tester per line.
    """
    return read_autoset_targets_preserve_duplicates(CONFIG_FILE)


def apply_auto_scan_settings_from_config_ini(cfg):
    """
    Apply Config.ini [AutoScan] settings on top of auto_scan_config.json.

    Supported keys:
        ENABLE = ON / OFF / TRUE / FALSE / 1 / 0
        RUN_TIME = 00:10
        RUN TIME = 00:10     ; supported for user-friendly Config.ini
        TIME = 00:10
        SCAN_DAY = YESTERDAY / TODAY
        PROJECT = AUTO
        YEAR = AUTO
        MONTH = AUTO

    Important:
      - Config.ini is reloaded every time this function runs, so changing Config.ini
        followed by server restart is safest. Dashboard Save still writes
        auto_scan_config.json, but Config.ini values will override when present.
    """
    cfg = dict(cfg or {})

    try:
        # Reload Config.ini every time so latest file values are used.
        latest_config = load_config()

        def cfg_get(section, key, default=""):
            try:
                return latest_config.get(section, key).strip()
            except Exception:
                return default

        # Dashboard Save is the master control after auto_scan_config.json exists.
        # Config.ini [AutoScan] is used only for first-time defaults, so the UI will not
        # flip back from ON to OFF (or OFF to ON) after refresh.
        auto_json_exists = AUTO_SCAN_CONFIG_FILE.exists() if "AUTO_SCAN_CONFIG_FILE" in globals() else False

        if latest_config.has_section("AutoScan") and not auto_json_exists:
            # ENABLE supports ON/OFF from Config.ini for first-time default only.
            enable_value = (
                cfg_get("AutoScan", "ENABLE", "")
                or cfg_get("AutoScan", "ENABLED", "")
                or cfg_get("AutoScan", "AUTO_ENABLE", "")
            )
            if str(enable_value).strip():
                ev = str(enable_value).strip().upper()
                if ev in ["ON", "TRUE", "YES", "Y", "1", "ENABLE", "ENABLED"]:
                    cfg["enabled"] = True
                elif ev in ["OFF", "FALSE", "NO", "N", "0", "DISABLE", "DISABLED"]:
                    cfg["enabled"] = False

            # Support both RUN_TIME and RUN TIME for first-time default only.
            run_time = (
                cfg_get("AutoScan", "RUN_TIME", "")
                or cfg_get("AutoScan", "RUN TIME", "")
                or cfg_get("AutoScan", "TIME", "")
            )
            if run_time:
                cfg["run_time"] = run_time

            scan_day = (
                cfg_get("AutoScan", "SCAN_DAY", "")
                or cfg_get("AutoScan", "SCAN MODE", "")
                or cfg_get("AutoScan", "SCAN_MODE", "")
            )
            scan_day = str(scan_day or "").strip().upper()
            if scan_day in ["TODAY", "TODAY_TEST", "TODAY TEST", "TEST", "TESTING", "0"]:
                cfg["scan_day_offset"] = 0
            elif scan_day in ["YESTERDAY", "PREVIOUS", "PREVIOUS_DAY", "PREVIOUS DAY", "-1"]:
                cfg["scan_day_offset"] = -1
            else:
                offset_value = (
                    cfg_get("AutoScan", "SCAN_DAY_OFFSET", "")
                    or cfg_get("AutoScan", "SCAN DAY OFFSET", "")
                    or cfg_get("AutoScan", "OFFSET", "")
                )
                if str(offset_value).strip():
                    try:
                        cfg["scan_day_offset"] = int(str(offset_value).strip())
                    except Exception:
                        pass

            project = cfg_get("AutoScan", "PROJECT", "")
            if project:
                cfg["project"] = project

            year = cfg_get("AutoScan", "YEAR", "")
            if year:
                cfg["year"] = year

            month = cfg_get("AutoScan", "MONTH", "")
            if month:
                cfg["month"] = month

        # Read [AutoSet] directly from the raw Config.ini so repeated paths are preserved.
        targets = read_autoset_targets_preserve_duplicates(CONFIG_FILE)
        if targets:
            cfg["targets"] = targets

    except Exception as e:
        print("WARNING: Unable to read Config.ini [AutoScan]/[AutoSet]:", e)

    return cfg

AUTO_SCAN_LOCK = threading.Lock()
AUTO_SCAN_THREAD = None
AUTO_SCAN_STOP_EVENT = threading.Event()

# =========================================================
# LIVE PROGRESS STATE
# =========================================================
SCAN_LOCK = threading.Lock()
SCAN_THREAD = None
SCAN_STATE = {
    "running": False,
    "done": False,
    "error": "",
    "message": "Idle",
    "percent": 0,
    "current_index": 0,
    "total": 0,
    "current_machine": "-",
    "current_project": "-",
    "current_month": "AUTO",
    "current_serial": "-",
    "current_folder": "-",
    "current_folder_path": "-",
    "current_check_time": "-",
    "current_status_detail": "Idle",
    "current_report_folder": "-",
    "folders_checked": 0,
    "stage": "Idle",
    "image_current": 0,
    "image_total": 0,
    "pass_count": 0,
    "fail_count": 0,
    "copied_images": 0,
    "started_at": "",
    "completed_at": "",
    "start_ts": 0,
    "finished_ts": 0,
    "elapsed_seconds": 0,
    "elapsed_text": "0 sec",
    "elapsed_minutes": "0.00",
    "eta_text": "-",
    "summary": [],
    "tis_rows": [],
    "auto_target_index": 0,
    "auto_target_total": 0,
    "auto_completed_targets": 0
}


def format_elapsed(seconds):
    try:
        seconds = int(max(0, seconds))
    except Exception:
        seconds = 0
    minutes = seconds // 60
    sec = seconds % 60
    if minutes <= 0:
        return f"{sec} sec"
    return f"{minutes} min {sec:02d} sec"

def get_elapsed_info(start_ts=None, finished_ts=None):
    try:
        st = float(start_ts or 0)
    except Exception:
        st = 0
    if st <= 0:
        return 0, "0 sec", "0.00"
    try:
        end = float(finished_ts or time.time())
    except Exception:
        end = time.time()
    elapsed_seconds = max(0, int(end - st))
    elapsed_text = format_elapsed(elapsed_seconds)
    elapsed_minutes = f"{elapsed_seconds / 60:.2f}"
    return elapsed_seconds, elapsed_text, elapsed_minutes



def read_scan_status_file():
    """Read last scan status saved on disk so dashboard can show last completed scan after browser/server restart."""
    try:
        if SCAN_STATUS_FILE.exists():
            with open(SCAN_STATUS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
    except Exception as e:
        print("WARNING: Unable to read scan status file:", e)
    return {}


def save_scan_status(status="IDLE", message="", extra=None):
    """Save persistent scan status to GOOD_SAMPLE root."""
    try:
        GOOD_SAMPLE_ROOT.mkdir(parents=True, exist_ok=True)
        state = get_progress_copy() if "get_progress_copy" in globals() else {}
        rows = read_detail_rows() if "read_detail_rows" in globals() else []
        summary = build_project_summary(rows) if rows and "build_project_summary" in globals() else []
        tis_stats = build_tis_stats(rows) if rows and "build_tis_stats" in globals() else {}

        total_projects = len(summary) if isinstance(summary, list) else 0
        complete_projects = 0
        if isinstance(summary, list):
            complete_projects = sum(1 for x in summary if str(x.get("STATUS", "")).upper() == "COMPLETE")

        payload = {
            "status": status,
            "message": message or state.get("message", ""),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "started_at": state.get("started_at", ""),
            "completed_at": state.get("completed_at", ""),
            "duration": state.get("elapsed_text", "0 sec"),
            "elapsed_seconds": state.get("elapsed_seconds", 0),
            "percent": state.get("percent", 0),
            "total_projects": total_projects,
            "complete_projects": complete_projects,
            "incomplete_projects": max(total_projects - complete_projects, 0),
            "boards_checked": int((tis_stats or {}).get("total", len(rows)) or 0),
            "images_copied": int((tis_stats or {}).get("images", 0) or 0),
        }
        if extra:
            payload.update(extra)
        with open(SCAN_STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        return payload
    except Exception as e:
        print("WARNING: Unable to save scan status file:", e)
        return {}




def save_auto_scan_status_light(status="IDLE", message="", extra=None):
    """Fast status writer for auto scan.

    This avoids reading/building the full CSV summary at the start of a scheduled
    scan. The normal save_scan_status() is still used at completion.
    """
    try:
        GOOD_SAMPLE_ROOT.mkdir(parents=True, exist_ok=True)
        payload = {
            "status": status,
            "message": message,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "started_at": "",
            "completed_at": "",
            "duration": "0 sec",
            "elapsed_seconds": 0,
            "percent": 0,
            "total_projects": 0,
            "complete_projects": 0,
            "incomplete_projects": 0,
            "boards_checked": 0,
            "images_copied": 0,
        }
        if extra:
            payload.update(extra)
        with open(SCAN_STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        return payload
    except Exception as e:
        print("WARNING: Unable to save light auto scan status file:", e, flush=True)
        return {}

def get_dashboard_scan_info():
    """Return live scan info when running, otherwise return saved last-scan info."""
    live = get_progress_copy()
    saved = read_scan_status_file()

    if live.get("running"):
        return {
            "status": "SCANNING",
            "message": live.get("message", "Scanning..."),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "started_at": live.get("started_at", ""),
            "completed_at": "",
            "duration": live.get("elapsed_text", "0 sec"),
            "elapsed_seconds": live.get("elapsed_seconds", 0),
            "percent": live.get("percent", 0),
            "current_project": live.get("current_project", "-"),
            "current_machine": live.get("current_machine", "-"),
            "current_folder": live.get("current_report_folder", live.get("current_folder", "-")),
            "eta": live.get("eta_text", "-"),
        }

    if saved:
        return saved

    rows = read_detail_rows() if "read_detail_rows" in globals() else []
    summary = build_project_summary(rows) if rows and "build_project_summary" in globals() else []
    complete_projects = sum(1 for x in summary if str(x.get("STATUS", "")).upper() == "COMPLETE") if isinstance(summary, list) else 0
    return {
        "status": "IDLE",
        "message": "No scan status saved yet.",
        "updated_at": "",
        "completed_at": "",
        "duration": live.get("elapsed_text", "0 sec"),
        "percent": live.get("percent", 0),
        "total_projects": len(summary) if isinstance(summary, list) else 0,
        "complete_projects": complete_projects,
        "incomplete_projects": max((len(summary) if isinstance(summary, list) else 0) - complete_projects, 0),
        "boards_checked": len(rows),
        "images_copied": sum(int(r.get("CopiedImages", 0) or 0) for r in rows) if rows else 0,
    }



def normalize_auto_scan_config(config):
    """Return safe auto-scan config with defaults."""
    base = json.loads(json.dumps(DEFAULT_AUTO_SCAN_CONFIG))
    if isinstance(config, dict):
        for k, v in config.items():
            if k == "targets" and isinstance(v, list):
                base["targets"] = []
                for t in v:
                    if not isinstance(t, dict):
                        continue
                    src = str(t.get("source_root", "")).strip()
                    mach = str(t.get("machine", "")).strip()
                    if src and mach:
                        base["targets"].append({"source_root": src, "machine": mach})
            elif k in base:
                base[k] = v
    base["enabled"] = bool(base.get("enabled", False))
    rt = str(base.get("run_time", "00:10") or "00:10").strip()
    if not re.fullmatch(r"\d{1,2}:\d{2}", rt):
        rt = "00:10"
    hh, mm = [int(x) for x in rt.split(":")]
    hh = max(0, min(23, hh))
    mm = max(0, min(59, mm))
    base["run_time"] = f"{hh:02d}:{mm:02d}"
    try:
        base["scan_day_offset"] = int(base.get("scan_day_offset", -1))
    except Exception:
        base["scan_day_offset"] = -1
    if base["scan_day_offset"] not in [-7, -6, -5, -4, -3, -2, -1, 0]:
        base["scan_day_offset"] = -1
    base["project"] = str(base.get("project", "AUTO") or "AUTO").strip() or "AUTO"
    base["year"] = str(base.get("year", "AUTO") or "AUTO").strip() or "AUTO"
    base["month"] = str(base.get("month", "AUTO") or "AUTO").strip() or "AUTO"
    if not base.get("targets"):
        base["targets"] = json.loads(json.dumps(DEFAULT_AUTO_SCAN_CONFIG["targets"]))

    # Config.ini [AutoSet] is the master list for auto scan targets.
    # This allows adding/removing machines without editing this Python script.
    base = apply_auto_scan_settings_from_config_ini(base)
    return base


def read_auto_scan_config():
    try:
        if AUTO_SCAN_CONFIG_FILE.exists():
            with open(AUTO_SCAN_CONFIG_FILE, "r", encoding="utf-8") as f:
                return normalize_auto_scan_config(json.load(f))
    except Exception as e:
        print(f"WARNING: Unable to read auto scan config {AUTO_SCAN_CONFIG_FILE}: {e}", flush=True)
    return normalize_auto_scan_config({})


def save_auto_scan_config(config):
    """Persist auto-scan settings locally and verify the saved value.

    The dashboard output can be a slow/read-only UNC folder. Scheduler settings are
    therefore stored beside this Python file so RUN TIME does not reset after refresh.
    Any write failure is raised to the API instead of being reported as a false success.
    """
    cfg = normalize_auto_scan_config(config)
    AUTO_SCAN_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp_file = AUTO_SCAN_CONFIG_FILE.with_suffix(AUTO_SCAN_CONFIG_FILE.suffix + ".tmp")

    try:
        with temp_file.open("w", encoding="utf-8", newline="") as f:
            json.dump(cfg, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(temp_file), str(AUTO_SCAN_CONFIG_FILE))

        with AUTO_SCAN_CONFIG_FILE.open("r", encoding="utf-8") as f:
            saved = normalize_auto_scan_config(json.load(f))
        if saved.get("run_time") != cfg.get("run_time"):
            raise RuntimeError(
                f"Run time verification failed: requested {cfg.get('run_time')} but saved {saved.get('run_time')}"
            )
        return saved
    except Exception as e:
        try:
            if temp_file.exists():
                temp_file.unlink()
        except Exception:
            pass
        print(f"ERROR: Unable to save auto scan config to {AUTO_SCAN_CONFIG_FILE}: {e}", flush=True)
        raise RuntimeError(f"Unable to save Auto Scan settings: {e}") from e


def get_next_auto_scan_datetime(config=None, now=None):
    """Return next scheduled auto scan datetime.

    Stable v23 behavior:
      - Before the run window, show today's scheduled time.
      - During the 30-minute run window, keep showing today's scheduled time ONLY
        if the run has not started yet.
      - After the scheduled run is triggered/completed for this run key, immediately
        show tomorrow's next run so the countdown does not stay at 00:00:00.
    """
    cfg = normalize_auto_scan_config(config or read_auto_scan_config())
    now = now or datetime.now()
    hh, mm = [int(x) for x in cfg.get("run_time", "00:10").split(":")]
    candidate = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    window_end = candidate + timedelta(minutes=30)
    run_key = candidate.strftime("%Y-%m-%d") + "|" + cfg.get("run_time", "00:10")
    already_ran = str(cfg.get("last_auto_run_key", "")).startswith(run_key)

    # If current run already triggered/completed, move the countdown to tomorrow.
    if already_ran and candidate <= now:
        candidate += timedelta(days=1)
        return candidate

    # Keep today's due time visible while backend is still allowed to trigger.
    if candidate <= now < window_end:
        return candidate

    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate


def get_auto_scan_date_for_run(run_dt=None, config=None):
    cfg = normalize_auto_scan_config(config or read_auto_scan_config())
    run_dt = run_dt or datetime.now()
    return (run_dt.date() + timedelta(days=int(cfg.get("scan_day_offset", -1))))


def get_auto_scan_runtime_info():
    cfg = read_auto_scan_config()
    next_run = get_next_auto_scan_datetime(cfg)
    scan_date = get_auto_scan_date_for_run(next_run, cfg)
    state = get_progress_copy()
    return {
        "enabled": bool(cfg.get("enabled", False)),
        "run_time": cfg.get("run_time", "00:10"),
        "scan_day_offset": int(cfg.get("scan_day_offset", -1)),
        "scan_mode": "Yesterday" if int(cfg.get("scan_day_offset", -1)) == -1 else ("Today (Testing)" if int(cfg.get("scan_day_offset", -1)) == 0 else f"Offset {cfg.get('scan_day_offset')} day(s)"),
        "project": cfg.get("project", "AUTO"),
        "targets": cfg.get("targets", []),
        "targets_source": "Config.ini [AutoSet]" if get_auto_scan_targets_from_config_ini() else "auto_scan_config.json default",
        "next_run": next_run.strftime("%Y-%m-%d %H:%M:%S"),
        "next_scan_date": scan_date.strftime("%Y-%m-%d"),
        "next_scan_year": scan_date.strftime("%Y"),
        "next_scan_month": scan_date.strftime("%m"),
        "configured_year": cfg.get("year", "AUTO"),
        "configured_month": cfg.get("month", "AUTO"),
        "last_auto_run_key": cfg.get("last_auto_run_key", ""),
        "last_auto_status": cfg.get("last_auto_status", "IDLE"),
        "last_auto_message": cfg.get("last_auto_message", ""),
        "last_auto_started_at": cfg.get("last_auto_started_at", ""),
        "last_auto_completed_at": cfg.get("last_auto_completed_at", ""),
        "scan_running": bool(state.get("running", False)),
        "current_machine": state.get("current_machine", "-"),
        "current_project": state.get("current_project", "-"),
        "current_stage": state.get("stage", "Idle"),
        "current_message": state.get("message", ""),
        "current_index": state.get("current_index", 0),
        "current_total": state.get("total", 0),
        "progress_percent": state.get("percent", 0),
        "auto_target_index": state.get("auto_target_index", 0),
        "auto_target_total": state.get("auto_target_total", 0),
        "auto_completed_targets": state.get("auto_completed_targets", 0),
    }


def update_auto_scan_config_runtime(**kwargs):
    cfg = read_auto_scan_config()
    cfg.update(kwargs)
    return save_auto_scan_config(cfg)


def auto_daily_scan_worker(trigger_source="TIMER"):
    """Run configured auto scan targets sequentially with visible progress."""
    global SOURCE_ROOT, SELECTED_MACHINE, SELECTED_YEAR, SELECTED_PROJECT, SELECTED_MONTH, SELECTED_DATE_FROM, SELECTED_DATE_TO, SCAN_ROOTS, AUTO_SCAN_DATE_PREFIX, AUTO_SCAN_ACTIVE

    AUTO_SCAN_ACTIVE = True
    run_dt = datetime.now()
    print(f"[AUTO WORKER] Started source={trigger_source} at {run_dt.strftime('%Y-%m-%d %H:%M:%S')}", flush=True)

    cfg = read_auto_scan_config()
    scan_date = get_auto_scan_date_for_run(run_dt, cfg)
    scan_date_text = scan_date.strftime("%Y-%m-%d")
    AUTO_SCAN_DATE_PREFIX = scan_date.strftime("%Y%m%d")

    run_key = f"{run_dt.strftime('%Y-%m-%d')}|{cfg.get('run_time','00:10')}|TIMER"

    reset_progress()
    update_progress(
        stage="Auto Scan Starting",
        running=True,
        percent=0,
        current_machine="AUTO",
        current_month=scan_date.strftime("%m"),
        current_project=cfg.get("project", "AUTO"),
        message=f"Auto scan started by {trigger_source}. Scan Date: {scan_date_text}. Folder filter: {AUTO_SCAN_DATE_PREFIX}*",
        auto_target_index=0,
        auto_target_total=0,
        auto_completed_targets=0
    )

    update_auto_scan_config_runtime(
        last_auto_run_key=run_key,
        last_auto_status="SCANNING",
        last_auto_message=f"Auto daily scan started for scan date {scan_date_text}",
        last_auto_started_at=run_dt.strftime("%Y-%m-%d %H:%M:%S"),
        last_auto_completed_at="",
    )
    save_auto_scan_status_light("SCANNING", f"Auto daily scan started for scan date {scan_date_text}", {
        "started_at": run_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "completed_at": "",
        "percent": 0,
        "auto_scan": True,
        "auto_scan_date": scan_date_text,
        "folder_filter": AUTO_SCAN_DATE_PREFIX + "*",
    })

    errors = []
    targets = cfg.get("targets", []) or []
    total_targets = len(targets)
    print(f"[AUTO WORKER] Targets={total_targets} scan_date={scan_date_text} folder_filter={AUTO_SCAN_DATE_PREFIX}*", flush=True)
    update_progress(auto_target_total=total_targets, auto_completed_targets=0)

    try:
        if not targets:
            raise RuntimeError("No auto scan targets configured. Check Config.ini [AutoSet] or dashboard Auto Targets.")

        for target_index, target in enumerate(targets, start=1):
            if AUTO_SCAN_STOP_EVENT.is_set():
                raise RuntimeError("Auto scan stopped by server shutdown")

            source_root = str(target.get("source_root", "")).strip()
            machine = str(target.get("machine", "")).strip()
            if not source_root or not machine:
                print(f"[AUTO WORKER] Target {target_index}/{total_targets} skipped: invalid target {target}", flush=True)
                continue

            SOURCE_ROOT = Path(clean_config_path_value(source_root))
            SELECTED_MACHINE = machine

            configured_year = str(cfg.get("year", "AUTO") or "AUTO").strip()
            SELECTED_YEAR = "" if configured_year.upper() in ["AUTO", "ALL", "-"] else configured_year

            configured_month = str(cfg.get("month", "AUTO") or "AUTO").strip()
            SELECTED_MONTH = scan_date.strftime("%m") if configured_month.upper() in ["AUTO", "ALL", "-"] else configured_month
            # Scheduled auto scan filters the Windows Date Modified to the production scan date.
            SELECTED_DATE_FROM = scan_date.strftime("%Y-%m-%d")
            SELECTED_DATE_TO = scan_date.strftime("%Y-%m-%d")

            SELECTED_PROJECT = normalize_auto_value(cfg.get("project", "AUTO"))
            SCAN_ROOTS = resolve_scan_roots(SOURCE_ROOT, SELECTED_MACHINE, SELECTED_YEAR)
            roots_text = " | ".join(str(x) for x in SCAN_ROOTS)

            print(f"[AUTO WORKER] Target {target_index}/{total_targets}: source={source_root} machine={machine} roots={roots_text}", flush=True)
            update_progress(
                stage="Auto Daily Scan",
                running=True,
                current_machine=machine,
                current_month=SELECTED_MONTH,
                current_project=SELECTED_PROJECT or "AUTO",
                current_folder_path=roots_text,
                percent=0,
                auto_target_index=target_index,
                auto_target_total=total_targets,
                auto_completed_targets=target_index - 1,
                message=(
                    f"Auto target {target_index}/{total_targets}: {source_root} | {machine} | "
                    f"Year {SELECTED_YEAR or 'AUTO'} | Month {SELECTED_MONTH} | "
                    f"Scan date {scan_date_text} | Folder filter {AUTO_SCAN_DATE_PREFIX}*"
                )
            )
            save_auto_scan_status_light("SCANNING", f"Auto target {target_index}/{total_targets}: {machine}", {
                "auto_scan": True,
                "auto_scan_date": scan_date_text,
                "folder_filter": AUTO_SCAN_DATE_PREFIX + "*",
                "auto_target_index": target_index,
                "auto_target_total": total_targets,
                "source_root": source_root,
                "machine": machine,
                "year": SELECTED_YEAR or "AUTO",
                "month": SELECTED_MONTH,
                "project": SELECTED_PROJECT or "AUTO",
            })

            try:
                print(f"[AUTO WORKER] Calling scan_folders() for {machine}", flush=True)
                scan_folders()
                print(f"[AUTO WORKER] scan_folders() completed for {machine}", flush=True)
                update_progress(
                    running=True,
                    done=False,
                    percent=100,
                    stage="Auto Target Completed",
                    current_machine=machine,
                    auto_completed_targets=target_index,
                    message=f"Auto target {target_index}/{total_targets} completed: {machine}"
                )
            except Exception as e:
                errors.append(f"{machine}: {e}")
                print("[AUTO WORKER] TARGET ERROR:", machine, e, flush=True)

        completed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        final_ts = time.time()
        if errors:
            msg = "Auto daily scan completed with error(s): " + "; ".join(errors)
            update_progress(
                running=False,
                done=True,
                error=msg,
                percent=100,
                stage="Auto Scan Completed With Error",
                current_machine="ALL TARGETS",
                auto_target_index=total_targets,
                auto_target_total=total_targets,
                auto_completed_targets=max(0, total_targets - len(errors)),
                message=msg,
                completed_at=completed_at,
                finished_ts=final_ts
            )
            update_auto_scan_config_runtime(last_auto_status="ERROR", last_auto_message=msg, last_auto_completed_at=completed_at)
            save_scan_status("ERROR", msg, {"completed_at": completed_at, "auto_scan": True, "auto_scan_date": scan_date_text})
            # Ensure UI state remains finalized even after save_scan_status() reads summary.
            update_progress(running=False, done=True, error=msg, percent=100, stage="Auto Scan Completed With Error", completed_at=completed_at, finished_ts=final_ts)
            print("[AUTO WORKER] Completed with errors:", msg, flush=True)
        else:
            msg = f"Auto daily scan completed for scan date {scan_date_text} ({total_targets} target(s))"
            update_progress(
                running=False,
                done=True,
                error="",
                percent=100,
                stage="Auto Scan Completed",
                current_machine="ALL TARGETS",
                auto_target_index=total_targets,
                auto_target_total=total_targets,
                auto_completed_targets=total_targets,
                message=msg,
                completed_at=completed_at,
                finished_ts=final_ts
            )
            update_auto_scan_config_runtime(last_auto_status="COMPLETED", last_auto_message=msg, last_auto_completed_at=completed_at)
            save_scan_status("COMPLETED", msg, {"completed_at": completed_at, "auto_scan": True, "auto_scan_date": scan_date_text})
            # Ensure UI state remains finalized even after save_scan_status() reads summary.
            update_progress(running=False, done=True, error="", percent=100, stage="Auto Scan Completed", completed_at=completed_at, finished_ts=final_ts)
            print("[AUTO WORKER] Completed:", msg, flush=True)
    except Exception as e:
        completed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        msg = f"Auto daily scan failed: {e}"
        print("[AUTO WORKER] FAILED:", msg, flush=True)
        update_progress(running=False, done=True, error=str(e), stage="Auto Scan Error", message=msg, completed_at=completed_at, finished_ts=time.time())
        update_auto_scan_config_runtime(last_auto_status="ERROR", last_auto_message=msg, last_auto_completed_at=completed_at)
        save_auto_scan_status_light("ERROR", msg, {"completed_at": completed_at, "auto_scan": True, "auto_scan_date": scan_date_text})
    finally:
        AUTO_SCAN_DATE_PREFIX = ""
        AUTO_SCAN_ACTIVE = False

def trigger_auto_scan_now(trigger_source="MANUAL_TEST"):
    global SCAN_THREAD
    state = get_progress_copy()
    if state.get("running") or (SCAN_THREAD and SCAN_THREAD.is_alive()):
        return False, "Manual/auto scan is already running. Auto scan skipped."
    SCAN_THREAD = threading.Thread(target=auto_daily_scan_worker, kwargs={"trigger_source": trigger_source}, daemon=True)
    SCAN_THREAD.start()
    return True, "Auto scan started."


def check_and_trigger_scheduled_auto_scan(trigger_source="SCHEDULER", verbose=True):
    """Check if auto scan is due and start the worker once."""
    global SCAN_THREAD

    cfg = read_auto_scan_config()
    now = datetime.now()

    info = {
        "enabled": bool(cfg.get("enabled", False)),
        "trigger_source": trigger_source,
        "now": now.strftime("%Y-%m-%d %H:%M:%S"),
        "triggered": False,
        "skipped": False,
        "reason": "",
    }

    if not cfg.get("enabled"):
        info["reason"] = "Auto scan disabled"
        if verbose and int(time.time()) % 60 < 5:
            print(f"[AUTO CHECK] Auto scan disabled. now={info['now']} source={trigger_source}", flush=True)
        return info

    try:
        hh, mm = [int(x) for x in cfg.get("run_time", "00:10").split(":")]
    except Exception:
        hh, mm = 0, 10

    due_dt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    run_key = due_dt.strftime("%Y-%m-%d") + "|" + cfg.get("run_time", "00:10")
    in_due_window = due_dt <= now < (due_dt + timedelta(minutes=30))
    already_ran = str(cfg.get("last_auto_run_key", "")).startswith(run_key)

    state = get_progress_copy()
    thread_alive = bool(SCAN_THREAD and SCAN_THREAD.is_alive())

    info.update({
        "due": due_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "run_key": run_key,
        "in_due_window": in_due_window,
        "already_ran": already_ran,
        "last_key": cfg.get("last_auto_run_key", ""),
        "thread_alive": thread_alive,
        "scan_running": bool(state.get("running")),
    })

    if verbose:
        print(
            f"[AUTO CHECK] source={trigger_source} now={info['now']} due={info['due']} "
            f"enabled={cfg.get('enabled')} in_window={in_due_window} already_ran={already_ran} "
            f"scan_running={state.get('running')} thread_alive={thread_alive} last_key={cfg.get('last_auto_run_key', '')}",
            flush=True
        )

    if not in_due_window:
        info["reason"] = "Not inside due window"
        return info

    if already_ran:
        info["reason"] = "Already ran for this run key"
        return info

    if state.get("running") or thread_alive:
        info["skipped"] = True
        info["reason"] = "Another scan is running"
        print("[AUTO SKIP] Another scan is running; not marking run as completed/skipped.", flush=True)
        return info

    print(f"[AUTO TRIGGER] Starting scheduled auto scan from {trigger_source}", flush=True)
    update_auto_scan_config_runtime(
        last_auto_status="TRIGGERED",
        last_auto_message=f"Scheduled auto scan triggered by {trigger_source}",
        last_auto_started_at=now.strftime("%Y-%m-%d %H:%M:%S"),
        last_auto_completed_at="",
    )
    SCAN_THREAD = threading.Thread(
        target=auto_daily_scan_worker,
        kwargs={"trigger_source": trigger_source},
        daemon=True
    )
    SCAN_THREAD.start()
    info["triggered"] = True
    info["reason"] = "Scheduled auto scan thread started"
    return info

def auto_scan_scheduler_loop():
    """Reliable background auto scan scheduler."""
    print("Auto scan scheduler started", flush=True)

    while not AUTO_SCAN_STOP_EVENT.is_set():
        try:
            check_and_trigger_scheduled_auto_scan(trigger_source="SCHEDULER", verbose=True)
            AUTO_SCAN_STOP_EVENT.wait(5)
        except Exception as e:
            print("Auto scan scheduler warning:", e, flush=True)
            AUTO_SCAN_STOP_EVENT.wait(10)

def update_progress(**kwargs):
    # Update live scan status. Whenever the current folder/stage/message changes,
    # also stamp the dashboard with the exact date/time so operators know the scan is active.
    if any(k in kwargs for k in ["current_folder", "current_folder_path", "stage", "message", "current_serial"]):
        kwargs.setdefault("current_check_time", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        folder_name = kwargs.get("current_folder")
        folder_path = kwargs.get("current_folder_path")
        if folder_name:
            kwargs.setdefault("current_report_folder", folder_name)
        elif folder_path:
            try:
                kwargs.setdefault("current_report_folder", Path(str(folder_path)).name)
            except Exception:
                kwargs.setdefault("current_report_folder", str(folder_path))
        status_parts = []
        stg = kwargs.get("stage")
        msg = kwargs.get("message")
        if stg:
            status_parts.append(str(stg))
        if msg:
            status_parts.append(str(msg))
        if status_parts:
            kwargs.setdefault("current_status_detail", " | ".join(status_parts))
    with SCAN_LOCK:
        SCAN_STATE.update(kwargs)


def get_progress_copy():
    with SCAN_LOCK:
        state = dict(SCAN_STATE)

    elapsed_seconds, elapsed_text, elapsed_minutes = get_elapsed_info(
        state.get("start_ts", 0),
        state.get("finished_ts", 0) or None
    )
    state["elapsed_seconds"] = elapsed_seconds
    state["elapsed_text"] = elapsed_text
    state["elapsed_minutes"] = elapsed_minutes

    percent = float(state.get("percent", 0) or 0)
    if state.get("running") and percent > 0:
        estimated_total = elapsed_seconds / (percent / 100.0)
        remaining = max(0, int(estimated_total - elapsed_seconds))
        state["eta_text"] = format_elapsed(remaining)
    elif state.get("done"):
        state["eta_text"] = "0 sec"
    else:
        state["eta_text"] = "-"
    return state


def reset_progress():
    update_progress(
        running=True,
        done=False,
        error="",
        message="Preparing scan...",
        percent=0,
        current_index=0,
        total=0,
        current_machine="-",
        current_project="-",
        current_month="AUTO",
        current_serial="-",
        current_folder="-",
        current_folder_path="-",
        current_check_time="-",
        current_status_detail="Preparing scan...",
        current_report_folder="-",
        folders_checked=0,
        stage="Preparing",
        image_current=0,
        image_total=0,
        pass_count=0,
        fail_count=0,
        copied_images=0,
        started_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        completed_at="",
        start_ts=time.time(),
        finished_ts=0,
        elapsed_seconds=0,
        elapsed_text="0 sec",
        elapsed_minutes="0.00",
        eta_text="-",
        summary=[],
        auto_target_index=0,
        auto_target_total=0,
        auto_completed_targets=0
    )


# =========================================================
# BASIC HELPERS
# =========================================================
def get_between(text, start_tag, end_tag):
    s = text.find(start_tag)
    e = text.find(end_tag)
    if s == -1 or e == -1:
        return ""
    s += len(start_tag)
    return text[s:e].strip()


def clean_xml_text(text):
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def clean_project_name(project_folder_name):
    # LM-810-028295-172-D-TRep3407 -> LM-810-028295-172-D-T
    return re.sub(r"Rep\d+$", "", project_folder_name).strip()


def get_project_base_name(project):
    """
    LM-810-028295-172-D-T -> LM-810-028295-172-D
    LM-810-028295-172-D-B -> LM-810-028295-172-D
    """
    p = clean_project_name(project).strip()
    return re.sub(r"-(T|B)$", "", p, flags=re.IGNORECASE).strip()


def project_matches_filter(project, project_filter):
    """
    If project filter is blank, scan all projects.
    If user enters base project, include both TOP and BOTTOM folders.
      LM-810-028295-172-D matches:
        LM-810-028295-172-D-T
        LM-810-028295-172-D-B
    If user enters exact project with -T or -B, scan that one only.
    """
    f = (project_filter or "").strip().upper()
    if not f:
        return True

    p = clean_project_name(project).strip().upper()
    base = get_project_base_name(project).upper()

    if p == f or base == f:
        return True

    # Also support partial typing, example LM-810 will include matching projects.
    return p.startswith(f) or base.startswith(f)


def get_project_prefix(project):
    p = project.strip().upper()
    m = re.match(r"^([A-Z0-9]{2})[-_]", p)
    if m:
        return m.group(1)
    return p[:2]


def get_customer_info(project):
    prefix = get_project_prefix(project)
    if CONFIG.has_section("CustomerList"):
        for key, value in CONFIG.items("CustomerList"):
            if key.strip().upper() == prefix:
                parts = [x.strip() for x in value.split("|")]
                customer = parts[0] if len(parts) >= 1 and parts[0] else DEFAULT_CUSTOMER
                division = parts[1] if len(parts) >= 2 and parts[1] else customer
                return customer, division, prefix
    return DEFAULT_CUSTOMER, DEFAULT_DIVISION, prefix


def format_serial_for_customer(serial_number, customer_name):
    """
    Customer-specific MES serial number formatting.

    LAMRESEARCH rule:
        810-028295-172_D_JABM26264238
        -> 810-028295-172 D JABM26264238

    RESMED rule:
        (90)R390-7692(91)AS003(21)3266S05603_None
        -> (90)R390-7692(91)AS003(21)3266S05603

        (90)R390-7692(91)AS003(21)3262G03880_RM-R390-7684R30_AS-3D-T
        -> (90)R390-7692(91)AS003(21)3262G03880

    KEYSIGHT / K_CTEC rule:
        N7764-66801_009_79_626_960282
        -> N7764-66801 009 79 626 960282

        E3648-66501_8_79_623_228114
        -> E3648-66501 8 79 623 228114
    """
    serial = (serial_number or "").strip()
    customer = (customer_name or "").upper().strip()

    if customer == "LAMRESEARCH":
        return serial.replace("_", " ")

    if customer == "RESMED":
        # Remove trailing _None first.
        serial = re.sub(r"_NONE$", "", serial, flags=re.IGNORECASE).strip()

        # Keep only the MES barcode pattern for ResMed:
        # (90)<part>(91)<assembly/site>(21)<serial>
        # This removes extra project text after the real serial, for example:
        # (90)R390-7692(91)AS003(21)3262G03880_RM-R390-7684R30_AS-3D-T
        # -> (90)R390-7692(91)AS003(21)3262G03880
        m = re.search(r"(\(90\).*?\(91\).*?\(21\)[A-Za-z0-9]+)", serial)
        if m:
            return m.group(1).strip()

        return serial

    if customer in ["KEYSIGHT", "K_CTEC"]:
        # Example Keysight:
        # N7764-66801_009_79_626_960282
        # -> N7764-66801 009 79 626 960282
        #
        # Example K_CTEC:
        # E3648-66501_8_79_623_228114
        # -> E3648-66501 8 79 623 228114
        return serial.replace("_", " ")

    return serial


def get_process_step(project):
    p = project.upper()
    if p.endswith("-T"):
        return "AOI TOP"
    if p.endswith("-B"):
        return "AOI BOTTOM"
    return "UNKNOWN"


def safe_windows_name(name):
    name = (name or "").strip()
    name = re.sub(r"[\\/:*?\"<>|]", "_", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name or "UNKNOWN"


def get_machine_name_from_path(folder):
    """
    Extract AOI machine folder name from path, example:
        C:\\DashBoards_Python\\Good_Sample_AI\\AOITITLEIMAGES\\MY13500066\\2026\\...
        -> MY13500066
    """
    try:
        parts = Path(folder).parts
        for part in parts:
            if part.upper().startswith("MY"):
                return part
    except Exception:
        pass
    return SELECTED_MACHINE or "UNKNOWN"


def extract_folder_datetime(parent):
    """
    Extract AOI report folder datetime from folder name.

    Example:
        202606302114_Rep3523_E50716660301479262600509
        -> 202606302114
    """
    try:
        name = Path(parent).name
    except Exception:
        name = str(parent or "")
    m = re.match(r"^(20\d{10,12})", name)
    if not m:
        return ""
    raw = m.group(1)
    # Dashboard only needs YYYYMMDDHHMM. If seconds are present, trim them.
    return raw[:12]


def normalize_datetime_yyyymmddhhmm(value):
    """
    Normalize TIS StartTime/StopTime to compact YYYYMMDDHHMM for dashboard.

    Accept examples:
        2026-06-30T21:14:30+08:00 -> 202606302114
        2026-06-30 21:14:30       -> 202606302114
        202606302114              -> 202606302114
    """
    v = str(value or "").strip()
    if not v:
        return ""

    # Already compact / contains compact digits.
    m = re.search(r"(20\d{10})", v)
    if m:
        return m.group(1)

    # ISO / normal datetime with separators.
    m = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})[T\s]+(\d{1,2}):(\d{2})", v)
    if m:
        y, mo, d, h, mi = m.groups()
        return f"{int(y):04d}{int(mo):02d}{int(d):02d}{int(h):02d}{int(mi):02d}"

    return ""


def get_result_stop_datetime(result):
    if not result:
        return ""
    for key in ["StopTime", "DateTimeStop", "DatetimeStop", "EndTime", "TestStopTime"]:
        dt = normalize_datetime_yyyymmddhhmm(result.get(key, ""))
        if dt:
            return dt
    return ""


def get_result_failure_label(result):
    if not result:
        return ""
    for key in ["FailureLabel", "FailureCode", "FailureMessage", "FailLabel", "DefectLabel"]:
        v = str(result.get(key, "") or "").strip()
        if v:
            return v
    return ""


def get_tis_time_diff_limit_sec():
    """Read [TIS] MAX_TIME_DIFF_SEC from Config.ini. Default 30 seconds."""
    try:
        value = get_config_path("TIS", "MAX_TIME_DIFF_SEC", "30")
        return max(0, int(float(str(value).strip())))
    except Exception:
        return 30


def parse_datetime_any(value):
    """Parse common MES-TIS / dashboard datetime values into a datetime object.

    Supports:
      - 2026-07-04T08:25:16+08:00
      - 2026-07-04 08:25:16
      - 20260704082516
      - 202607040825
    """
    v = str(value or "").strip()
    if not v:
        return None

    # ISO with timezone, example 2026-07-04T08:25:16+08:00
    try:
        iso_v = v.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_v)
        # Drop timezone info after converting to local wall time; MES and folder are both local plant time.
        if dt.tzinfo is not None:
            dt = dt.replace(tzinfo=None)
        return dt
    except Exception:
        pass

    # Compact with seconds: YYYYMMDDHHMMSS
    m = re.search(r"(20\d{12})", v)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y%m%d%H%M%S")
        except Exception:
            pass

    # Compact to minute: YYYYMMDDHHMM
    m = re.search(r"(20\d{10})", v)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y%m%d%H%M")
        except Exception:
            pass

    # Normal text datetime with seconds/minutes.
    for fmt in ["%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M"]:
        try:
            return datetime.strptime(v[:19], fmt)
        except Exception:
            pass

    return None


def format_dt_full(dt):
    if not dt:
        return ""
    try:
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def format_dt_compact_sec(dt):
    """Return compact datetime with seconds: YYYYMMDDHHMMSS."""
    if not dt:
        return ""
    try:
        return dt.strftime("%Y%m%d%H%M%S")
    except Exception:
        return ""


def format_diff_hms_from_sec(value):
    """Return HH:MM:SS from seconds."""
    try:
        sec = int(abs(float(value)))
    except Exception:
        return "-"
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def get_folder_modified_datetime(folder_path):
    """Return Windows folder Date Modified / LastWriteTime as local datetime."""
    try:
        return datetime.fromtimestamp(Path(folder_path).stat().st_mtime)
    except Exception:
        return None


def get_folder_creation_datetime(folder_path):
    """Return Windows folder CreationTime as local datetime.

    On Windows, pathlib/stat st_ctime is CreationTime. This is the AOI folder event time
    we compare against MES-TIS StopTime.
    """
    try:
        return datetime.fromtimestamp(Path(folder_path).stat().st_ctime)
    except Exception:
        return None


def get_result_stop_datetime_full(result):
    """Return MES-TIS StopTime as full readable datetime string when available."""
    if not result:
        return ""
    for key in ["StopTime", "DateTimeStop", "DatetimeStop", "EndTime", "TestStopTime"]:
        dt = parse_datetime_any(result.get(key, ""))
        if dt:
            return format_dt_full(dt)
    return ""


def validate_tis_stop_matches_folder(parent, result):
    """Validate PASS record by comparing AOI folder Date Modified vs MES-TIS StopTime.

    Returns a dict with:
      FolderCreationTime, FolderModifiedTime, TISStopTimeFull, TimeDiffSec, TimeDiffHMS, TimeValidation, TimeLimitSec
    """
    limit_sec = get_tis_time_diff_limit_sec()
    folder_dt = get_folder_modified_datetime(parent)
    tis_dt = None
    if result:
        for key in ["StopTime", "DateTimeStop", "DatetimeStop", "EndTime", "TestStopTime"]:
            tis_dt = parse_datetime_any(result.get(key, ""))
            if tis_dt:
                break

    info = {
        "FolderCreationTime": format_dt_full(get_folder_creation_datetime(parent)),
        "FolderModifiedTime": format_dt_full(folder_dt),
        "TISStopTimeFull": format_dt_full(tis_dt),
        "TimeDiffSec": "",
        "TimeDiffHMS": "",
        "TimeValidation": "UNKNOWN",
        "TimeLimitSec": str(limit_sec),
    }

    if not folder_dt:
        info["TimeValidation"] = "NO_FOLDER_MODIFIED_TIME"
        return info
    if not tis_dt:
        info["TimeValidation"] = "NO_TIS_STOP_TIME"
        return info

    diff_sec = int(abs((tis_dt - folder_dt).total_seconds()))
    info["TimeDiffSec"] = str(diff_sec)
    info["TimeDiffHMS"] = format_diff_hms_from_sec(diff_sec)
    info["TimeValidation"] = "MATCH" if diff_sec <= limit_sec else "MISMATCH"
    return info




def is_manual_jemms_pass_status(final_status):
    """Manual JEMMS PASS is treated as a valid collected board after images are copied."""
    return str(final_status or "").strip().upper() in ["MANUAL_JEMMS_PASS", "PASS_MANUAL_JEMMS", "PASS_MANUAL_VERIFIED"]

def is_pass_like_status(final_status):
    fs = str(final_status or "").strip().upper()
    return fs == "PASS" or is_manual_jemms_pass_status(fs)

def compact_report_folder_name(folder_name):
    """
    Keep source folder readable in table.
    Example:
        202606302114_Rep3523_E50716660301479262600509 -> 202606302114_Rep3523
    """
    name = str(folder_name or "").strip()
    m = re.match(r"^(20\d{10})_(Rep\d+)", name, flags=re.IGNORECASE)
    if m:
        return f"{m.group(1)}_{m.group(2)}"
    return name or "-"


# =========================================================
# FOLDER DETECTION
# =========================================================
def extract_barcode(parent_name):
    m = re.search(r"_Rep\d+_(.+)$", parent_name)
    if not m:
        return ""
    barcode = m.group(1).strip()
    barcode = re.sub(r"_99999$", "", barcode, flags=re.IGNORECASE).strip()
    return barcode


def is_invalid_barcode(barcode):
    b = barcode.strip().upper()
    if not b:
        return True
    if b in ["0", "BARCODE0", "BARCODE"]:
        return True
    if b.startswith("BARCODE"):
        return True
    return False


def is_parent_report_folder(folder):
    return bool(re.search(r"_Rep\d+_", folder.name, flags=re.IGNORECASE))


def find_report_folders_with_progress(scan_roots):
    """
    Find AOI report folders with live progress.

    For auto scan, AUTO_SCAN_DATE_PREFIX is used to scan only the selected
    production date, for example 20260706*. This makes Yesterday / Today Testing
    faster and easier to validate.
    """
    report_folders = []
    checked = 0
    skipped_by_date = 0
    last_ui_update = 0
    date_prefix = str(globals().get("AUTO_SCAN_DATE_PREFIX", "") or "").strip()

    for scan_root in scan_roots:
        scan_root = Path(scan_root)
        root_text = str(scan_root)

        update_progress(
            stage="Listing Year Folder",
            current_folder=scan_root.name,
            current_folder_path=root_text,
            folders_checked=checked,
            message=(
                f"Listing folders under: {root_text}" +
                (f" | Date filter: {date_prefix}*" if date_prefix else "")
            )
        )

        direct_found = 0
        direct_report_seen = 0

        # Fast path: report folders are normally direct children of machine/year folder.
        try:
            with os.scandir(scan_root) as it:
                for entry in it:
                    if not entry.is_dir():
                        continue

                    checked += 1
                    current_path = Path(entry.path)
                    now = time.time()

                    if checked <= 100 or checked % 5 == 0 or (now - last_ui_update) >= 0.5:
                        last_ui_update = now
                        update_progress(
                            stage="Checking Direct Report Folder",
                            current_folder=entry.name,
                            current_folder_path=str(current_path),
                            folders_checked=checked,
                            message=(
                                f"Checking folder {checked}: {entry.name}" +
                                (f" | Filter: {date_prefix}* | Matched: {direct_found} | Skipped date: {skipped_by_date}" if date_prefix else "")
                            )
                        )

                    if is_parent_report_folder(current_path):
                        direct_report_seen += 1
                        if date_prefix and not current_path.name.startswith(date_prefix):
                            skipped_by_date += 1
                            continue

                        report_folders.append(current_path)
                        direct_found += 1
                        update_progress(
                            stage="Report Folder Found",
                            current_folder=entry.name,
                            current_folder_path=str(current_path),
                            folders_checked=checked,
                            message=f"Found report folder {direct_found}: {entry.name}"
                        )

        except Exception as e:
            print("WARNING: Unable to scan direct children:", scan_root, e, flush=True)
            update_progress(
                stage="Direct Folder Scan Warning",
                current_folder=scan_root.name,
                current_folder_path=root_text,
                folders_checked=checked,
                message=f"Unable to list folders under {root_text}. Error: {e}"
            )

        # If this folder clearly uses the expected direct-child structure, do not
        # fall back to recursive search just because the date filter found 0.
        if direct_report_seen > 0:
            update_progress(
                stage="Direct Folder Scan Completed",
                current_folder=scan_root.name,
                current_folder_path=root_text,
                folders_checked=checked,
                message=(
                    f"Direct scan completed. Checked {checked} folders, "
                    f"found {direct_found} matching report folders"
                    + (f", skipped {skipped_by_date} by date filter {date_prefix}*." if date_prefix else ".")
                )
            )
            continue

        # Fallback: recursive search for unexpected nested structures.
        update_progress(
            stage="Recursive Search Started",
            current_folder=scan_root.name,
            current_folder_path=root_text,
            folders_checked=checked,
            message=(
                "No direct report folders found. Starting recursive search. "
                + (f"Date filter: {date_prefix}*. " if date_prefix else "")
                + r"Expected folder example: \\pennypro07\\AOITileImages\\MY16420115\\2026\\202601150902_Rep502_(90)R390-7692(91)AS003(21)3261D03842_99999"
            )
        )

        try:
            for dirpath, dirnames, filenames in os.walk(scan_root):
                checked += 1
                current_path = Path(dirpath)

                now = time.time()
                if checked <= 100 or checked % 10 == 0 or (now - last_ui_update) >= 0.5:
                    last_ui_update = now
                    update_progress(
                        stage="Recursive Folder Search",
                        current_folder=current_path.name,
                        current_folder_path=str(current_path),
                        folders_checked=checked,
                        message=(
                            f"Searching folder {checked}: {current_path.name}" +
                            (f" | Filter: {date_prefix}* | Matched: {len(report_folders)} | Skipped date: {skipped_by_date}" if date_prefix else "")
                        )
                    )

                if is_parent_report_folder(current_path):
                    if date_prefix and not current_path.name.startswith(date_prefix):
                        skipped_by_date += 1
                        dirnames[:] = []
                        continue

                    report_folders.append(current_path)
                    update_progress(
                        stage="Report Folder Found",
                        current_folder=current_path.name,
                        current_folder_path=str(current_path),
                        folders_checked=checked,
                        message=f"Found report folder {len(report_folders)}: {current_path.name}"
                    )
                    dirnames[:] = []

        except Exception as e:
            print("WARNING: Unable to walk scan root:", scan_root, e, flush=True)
            update_progress(
                stage="Folder Search Warning",
                current_folder=scan_root.name,
                current_folder_path=root_text,
                folders_checked=checked,
                message=f"Warning while checking {root_text}: {e}"
            )

    update_progress(
        stage="Folder Search Completed",
        folders_checked=checked,
        message=(
            f"Folder search completed. Checked {checked} folders and found {len(report_folders)} report folders."
            + (f" Date filter: {date_prefix}*. Skipped by date: {skipped_by_date}." if date_prefix else "")
        )
    )
    return report_folders

def find_project_folder(parent):
    for sub in parent.iterdir():
        if sub.is_dir():
            return sub, clean_project_name(sub.name)
    return None, ""


def find_component_image_folder(source_project_folder, project):
    exact_name = f"{project} component image".upper()
    for sub in source_project_folder.iterdir():
        if sub.is_dir() and sub.name.upper() == exact_name:
            return sub
    for sub in source_project_folder.iterdir():
        if sub.is_dir() and "COMPONENT IMAGE" in sub.name.upper():
            return sub
    return None


# =========================================================
# MES TIS SOAP
# =========================================================
def get_last_test_result(serial_number, process_step, customer_name, division):
    soap_body = f'''<?xml version="1.0" encoding="utf-8"?>
<soap12:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
xmlns:xsd="http://www.w3.org/2001/XMLSchema"
xmlns:soap12="http://www.w3.org/2003/05/soap-envelope">
<soap12:Body>
<GetLastTestResult xmlns="http://jabil.com/GMS/MES_TIS">
<SerialNumber>{serial_number}</SerialNumber>
<CustomerName>{customer_name}</CustomerName>
<Division>{division}</Division>
<ProcessStep>{process_step}</ProcessStep>
</GetLastTestResult>
</soap12:Body>
</soap12:Envelope>'''

    try:
        print("MES TIS CHECK:")
        print("  Serial      :", serial_number)
        print("  Customer    :", customer_name)
        print("  Division    :", division)
        print("  ProcessStep :", process_step)

        response = requests.post(
            MES_TIS_URL,
            data=soap_body.encode("utf-8"),
            headers={"Content-Type": "application/soap+xml; charset=utf-8"},
            verify=False,
            timeout=30
        )

        xml_text = response.text
        start = xml_text.find("<GetLastTestResultResult>")
        end = xml_text.find("</GetLastTestResultResult>")
        if start == -1 or end == -1:
            print("MES TIS: GetLastTestResultResult not found")
            return None

        result_xml = xml_text[start + len("<GetLastTestResultResult>"):end]
        result_xml = clean_xml_text(result_xml)
        return {"TestStatus": get_between(result_xml, "<TestStatus>", "</TestStatus>")}

    except Exception as e:
        print("SOAP Error:", e)
        return None




def get_tis_process_step_fallback(process_step):
    """
    MES-TIS process step fallback rule.

    Some MES-TIS records use AOI TOP / AOI BTM with space,
    while some models use AOITOP / AOIBTM without space.

    Rule:
      - First try the original process step.
      - If first result is not PASS / blank / not found, retry using no-space step.
    """
    step = (process_step or "").strip().upper()

    if step == "AOI TOP":
        return "AOITOP"

    if step in ["AOI BTM", "AOI BOTTOM"]:
        return "AOIBTM"

    return ""


def is_tis_pass(result):
    """Return True only when MES-TIS result exists and TestStatus is PASS/P."""
    if not result:
        return False
    return (result.get("TestStatus", "") or "").strip().upper() == "P"


def get_last_test_result_with_fallback(serial_number, process_step, customer_name, division):
    """
    Try MES-TIS using original process step first.
    If result is missing/blank/not PASS, retry with AOITOP/AOIBTM when applicable.

    Returns:
        result, final_process_step, retry_used
    """
    first_result = get_last_test_result(serial_number, process_step, customer_name, division)

    # If first process step is already PASS, use it.
    if is_tis_pass(first_result):
        return first_result, process_step, False

    retry_step = get_tis_process_step_fallback(process_step)

    # No fallback needed/available.
    if not retry_step or retry_step.upper() == (process_step or "").strip().upper():
        return first_result, process_step, False

    print("MES TIS RETRY:")
    print("  First ProcessStep  :", process_step)
    print("  First TestStatus   :", (first_result or {}).get("TestStatus", "NO RESULT"))
    print("  Retry ProcessStep  :", retry_step)

    retry_result = get_last_test_result(serial_number, retry_step, customer_name, division)

    # If retry PASS, use retry result and save retry step to CSV/dashboard.
    if is_tis_pass(retry_result):
        return retry_result, retry_step, True

    # If first result was missing but retry returned something, keep retry result for visibility.
    first_status = (first_result or {}).get("TestStatus", "").strip()
    retry_status = (retry_result or {}).get("TestStatus", "").strip()
    if not first_status and retry_status:
        return retry_result, retry_step, True

    # Otherwise keep original first result/status.
    return first_result, process_step, True




def normalize_tis_step_name(step):
    # Normalize MES-TIS step name for comparison only.
    s = (step or "").strip().upper()
    s = re.sub(r"[\s_\-]+", "", s)

    if s in ["AOITOP", "TOPAOI"]:
        return "AOITOP"

    if s in ["AOIBTM", "AOIBOTTOM", "BTMAOI", "BOTTOMAOI"]:
        return "AOIBTM"

    return s


def get_expected_tis_steps(process_step):
    # Return all acceptable TIS step names for one project side.
    normalized = normalize_tis_step_name(process_step)

    if normalized == "AOITOP":
        return ["AOI TOP", "AOITOP"]

    if normalized == "AOIBTM":
        return ["AOI BOTTOM", "AOI BTM", "AOIBTM"]

    return [process_step]


def get_expected_machine_suffix(process_step):
    # For AOI history, machine name can end with AT / AB.
    normalized = normalize_tis_step_name(process_step)
    if normalized == "AOITOP":
        return "T"
    if normalized == "AOIBTM":
        return "B"
    return ""


def normalize_aoi_side(value):
    """Normalize AOI side names for project/TIS comparison.

    Examples:
      AOI BTM / AOIBTM / AOI BOTTOM / BTM -> BOTTOM
      AOI TOP / AOITOP / TOP -> TOP
    """
    s = (value or "").upper().strip()
    s = re.sub(r"[\s_\-]+", "", s)

    if s in ["AOIBTM", "AOIBOTTOM", "BTMAOI", "BOTTOMAOI", "BTM", "BOTTOM"]:
        return "BOTTOM"

    if s in ["AOITOP", "TOPAOI", "TOP"]:
        return "TOP"

    return s


def get_project_side(project):
    """Return TOP/BOTTOM from project suffix.

    Project ending -B means BOTTOM/BTM.
    Project ending -T means TOP.
    """
    p = clean_project_name(project or "").upper().strip()

    if p.endswith("-B"):
        return "BOTTOM"

    if p.endswith("-T"):
        return "TOP"

    return ""


def tis_row_matches_project_side(project, row_step, row_status):
    """True when TIS row side and PASS status match the project side."""
    return (
        get_project_side(project)
        and get_project_side(project) == normalize_aoi_side(row_step)
        and (row_status or "").strip().upper() in ["P", "PASS"]
    )


def parse_tis_history_rows(result_xml):
    """
    Parse GetTestHistoryResult returned data into rows.

    MES-TIS can return history in different formats:
      1) XML dataset rows: <Table><MachineName>...</MachineName>...</Table>
      2) escaped XML inside the SOAP result
      3) plain text table like the popup:
             MachineName | StepOrTestName | TestStatus
             MY13500524AB | AOI BTM | P

    This parser supports all formats and also detects plain text rows even when
    the SOAP response is returned as one long line.
    """
    rows = []
    result_xml = clean_xml_text(clean_xml_text(result_xml or ""))

    def add_row(machine, step, status, start_time="", stop_time=""):
        machine = clean_xml_text(machine or "").strip()
        step = clean_xml_text(step or "").strip()
        status = clean_xml_text(status or "").strip().upper()
        if status == "PASS":
            status = "P"
        elif status == "FAIL":
            status = "F"
        if machine or step or status:
            row = {
                "MachineName": machine,
                "StepOrTestName": step,
                "TestStatus": status,
                "StartTime": clean_xml_text(start_time or "").strip(),
                "StopTime": clean_xml_text(stop_time or "").strip(),
            }
            # avoid duplicate rows
            key = (row["MachineName"].upper(), normalize_tis_step_name(row["StepOrTestName"]), row["TestStatus"].upper())
            existing_keys = {(r["MachineName"].upper(), normalize_tis_step_name(r["StepOrTestName"]), r["TestStatus"].upper()) for r in rows}
            if key not in existing_keys:
                rows.append(row)

    def tag_value(block, tag):
        patterns = [
            rf"<{tag}[^>]*>(.*?)</{tag}>",
            rf"<\w+:{tag}[^>]*>(.*?)</\w+:{tag}>",
        ]
        for pat in patterns:
            m = re.search(pat, block, flags=re.IGNORECASE | re.DOTALL)
            if m:
                return clean_xml_text(m.group(1)).strip()
        return ""

    # ---------------------------------------------------------
    # 1) XML dataset parsing. Do not depend only on <Table> tag,
    # because some services use Table1/NewDataSet/diffgram row names.
    # Split at every MachineName tag and parse the local block.
    # ---------------------------------------------------------
    xml_candidate_blocks = []

    table_blocks = re.findall(
        r"<(?:\w+:)?(?:Table\d*|TestHistory|Result|Row)\b[^>]*>(.*?)</(?:\w+:)?(?:Table\d*|TestHistory|Result|Row)>",
        result_xml,
        flags=re.IGNORECASE | re.DOTALL
    )
    xml_candidate_blocks.extend(table_blocks)

    if re.search(r"<(?:\w+:)?MachineName\b", result_xml, flags=re.IGNORECASE):
        parts = re.split(r"(?=<(?:\w+:)?MachineName\b)", result_xml, flags=re.IGNORECASE)
        xml_candidate_blocks.extend([p for p in parts if re.search(r"<(?:\w+:)?MachineName\b", p, flags=re.IGNORECASE)])

    for block in xml_candidate_blocks:
        machine = tag_value(block, "MachineName")
        step = tag_value(block, "StepOrTestName") or tag_value(block, "StepName") or tag_value(block, "TestName") or tag_value(block, "ProcessStep")
        status = tag_value(block, "TestStatus") or tag_value(block, "Status")
        start_time = tag_value(block, "StartTime")
        stop_time = tag_value(block, "StopTime")
        if machine or step or status:
            add_row(machine, step, status, start_time, stop_time)

    # ---------------------------------------------------------
    # 2) Plain text table parsing.
    # Supports both line-by-line and one-long-line SOAP/string response.
    # Example:
    #   MY13500524AB | AOI BTM | P
    # ---------------------------------------------------------
    plain_text = re.sub(r"<[^>]+>", "\n", result_xml)
    plain_text = clean_xml_text(plain_text)

    # Splitline parser for clean popup format.
    for line in plain_text.splitlines():
        if "|" not in line:
            continue
        parts = [x.strip() for x in line.split("|")]
        if len(parts) >= 3 and re.match(r"^MY[A-Z0-9]+", parts[0], flags=re.IGNORECASE):
            add_row(parts[0], parts[1], parts[2])

    # Regex parser for compressed text where rows are not nicely separated.
    # Stops the step field before the next pipe/status.
    row_pattern = re.compile(
        r"(MY[A-Z0-9]+)\s*\|\s*([^|\r\n<]+?)\s*\|\s*(P|F|PASS|FAIL)\b",
        flags=re.IGNORECASE
    )
    for m in row_pattern.finditer(plain_text):
        add_row(m.group(1), m.group(2), m.group(3))

    return rows


def get_test_history_result(serial_number, customer_name, division):
    """
    Call MES-TIS GetTestHistory only.

    This follows the working AutoIt method:
        <GetTestHistory> ... </GetTestHistory>
    and reads:
        <GetTestHistoryResult> ... </GetTestHistoryResult>

    Important: Do not use GetTestHistoryResult / GetLastTestResult here.
    """
    soap_body = f"""<?xml version="1.0" encoding="utf-8"?>
<soap12:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
xmlns:xsd="http://www.w3.org/2001/XMLSchema"
xmlns:soap12="http://www.w3.org/2003/05/soap-envelope">
<soap12:Body>
<GetTestHistory xmlns="http://jabil.com/GMS/MES_TIS">
<SerialNumber>{serial_number}</SerialNumber>
<CustomerName>{customer_name}</CustomerName>
<Division>{division}</Division>
</GetTestHistory>
</soap12:Body>
</soap12:Envelope>"""

    try:
        print("MES TIS HISTORY CHECK:")
        print("  Method   : GetTestHistory")
        print("  Serial   :", serial_number)
        print("  Customer :", customer_name)
        print("  Division :", division)

        response = requests.post(
            MES_TIS_URL,
            data=soap_body.encode("utf-8"),
            headers={
                # The internal MES SOAP endpoint requires the action parameter.
                "Content-Type": 'application/soap+xml; charset=utf-8; action="http://jabil.com/GMS/MES_TIS/GetTestHistory"'
            },
            verify=False,
            timeout=30
        )

        xml_text = response.text or ""
        cleaned_response = clean_xml_text(clean_xml_text(xml_text))

        # Correct response tag for GetTestHistory is <GetTestHistoryResult>.
        # Support both namespaced and non-namespaced SOAP responses.
        result_xml = ""
        for tag in ["GetTestHistoryResult", "GetTestHistoryResponse"]:
            m = re.search(
                rf"<(?:\w+:)?{tag}\b[^>]*>(.*?)</(?:\w+:)?{tag}>",
                cleaned_response,
                flags=re.IGNORECASE | re.DOTALL
            )
            if m:
                result_xml = m.group(1)
                break

        # Last fallback: parse the full SOAP body. This helps when MES returns
        # the NewDataSet/TestHistory block directly or with unexpected wrappers.
        if not result_xml:
            print("MES TIS: GetTestHistoryResult tag not found. Trying full SOAP response.")
            result_xml = cleaned_response

        result_xml = clean_xml_text(clean_xml_text(result_xml))
        rows = parse_tis_history_rows(result_xml)

        print("MES TIS HISTORY ROWS:", len(rows))
        for r in rows[:20]:
            print(
                "  ",
                r.get("MachineName", ""), "|",
                r.get("StepOrTestName", ""), "|",
                r.get("TestStatus", ""), "|",
                r.get("StopTime", "")
            )

        return rows

    except Exception as e:
        print("SOAP History Error:", e)
        return []


def get_lookup_cust_assy_history_rows(serial_number, customer_name, division):
    """
    Fallback MES-TIS history method.

    Some MES-TIS installations do not return usable data from GetTestHistoryResult,
    but LookupCustAssy returns the same table shown in the popup:
        MachineName | StepOrTestName | TestStatus
        MY13500524AB | AOI BTM | P

    This function calls LookupCustAssy and reuses the same parser.
    """
    soap_body = f"""<?xml version="1.0" encoding="utf-8"?>
<soap12:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
xmlns:xsd="http://www.w3.org/2001/XMLSchema"
xmlns:soap12="http://www.w3.org/2003/05/soap-envelope">
<soap12:Body>
<LookupCustAssy xmlns="http://jabil.com/GMS/MES_TIS">
<SerialNumber>{serial_number}</SerialNumber>
<CustomerName>{customer_name}</CustomerName>
<Division>{division}</Division>
</LookupCustAssy>
</soap12:Body>
</soap12:Envelope>"""

    try:
        print("MES TIS LOOKUP HISTORY FALLBACK:")
        print("  Serial   :", serial_number)
        print("  Customer :", customer_name)
        print("  Division :", division)

        response = requests.post(
            MES_TIS_URL,
            data=soap_body.encode("utf-8"),
            headers={"Content-Type": "application/soap+xml; charset=utf-8"},
            verify=False,
            timeout=30
        )

        xml_text = response.text
        cleaned_response = clean_xml_text(clean_xml_text(xml_text))

        result_xml = ""
        for tag in ["LookupCustAssyResult", "LookupCustAssyResponse", "GetTestHistoryResultResult"]:
            m = re.search(
                rf"<(?:\w+:)?{tag}\b[^>]*>(.*?)</(?:\w+:)?{tag}>",
                cleaned_response,
                flags=re.IGNORECASE | re.DOTALL
            )
            if m:
                result_xml = m.group(1)
                break

        if not result_xml:
            # Last fallback: parse entire SOAP body as text.
            result_xml = cleaned_response

        rows = parse_tis_history_rows(result_xml)
        print("MES TIS LOOKUP HISTORY ROWS:", len(rows))
        for r in rows[:20]:
            print("  ", r.get("MachineName", ""), "|", r.get("StepOrTestName", ""), "|", r.get("TestStatus", ""))
        return rows

    except Exception as e:
        print("SOAP Lookup History Error:", e)
        return []

def get_test_history_result_matching_project(serial_number, process_step, customer_name, division, machine_name="", project=""):
    """
    Read MES-TIS history / LookupCustAssy and choose PASS row by PROJECT SIDE.

    Main rule requested:
      - Project ending with -B means BOTTOM.
      - Accept TIS row if StepOrTestName is AOI BTM / AOIBTM / AOI BOTTOM and TestStatus is P.
      - Project ending with -T means TOP.
      - Accept TIS row if StepOrTestName is AOI TOP / AOITOP and TestStatus is P.

    Important:
      - Do NOT fallback to GetLastTestResult when history/lookup rows exist but latest test is fail.
      - Latest test can be unrelated to the AOI report folder.
    """
    project_side = get_project_side(project)
    process_side = normalize_aoi_side(process_step)
    expected_side = project_side or process_side
    expected_suffix = "B" if expected_side == "BOTTOM" else ("T" if expected_side == "TOP" else "")
    machine_base = (machine_name or "").strip().upper()

    history_rows = get_test_history_result(serial_number, customer_name, division)

    # If GetTestHistoryResult returns no parseable rows, use LookupCustAssy fallback.
    if not history_rows:
        history_rows = get_lookup_cust_assy_history_rows(serial_number, customer_name, division)

    print("MES TIS PROJECT SIDE COMPARE:")
    print("  Project       :", project)
    print("  Project Side  :", project_side or "-")
    print("  Process Step  :", process_step)
    print("  Expected Side :", expected_side or "-")
    print("  Rows Found    :", len(history_rows))

    pass_candidates = []
    fail_candidates = []

    for row in history_rows:
        row_step = row.get("StepOrTestName", "")
        row_status = (row.get("TestStatus", "") or "").strip().upper()
        row_machine = (row.get("MachineName", "") or "").strip().upper()
        row_side = normalize_aoi_side(row_step)

        print("  ROW:", row_machine, "|", row_step, "|", row_status, "=>", row_side)

        if expected_side and row_side != expected_side:
            continue

        machine_side_ok = True
        if row_machine and expected_suffix:
            # AOI machine history normally ends with AB for BOTTOM or AT for TOP.
            if row_machine.endswith("AT") or row_machine.endswith("AB"):
                machine_side_ok = row_machine.endswith("A" + expected_suffix) or row_machine.endswith(expected_suffix)

        machine_base_ok = True
        if machine_base and row_machine:
            base_candidates = {machine_base}
            if machine_base.endswith("A"):
                base_candidates.add(machine_base[:-1])
            machine_base_ok = any(row_machine.startswith(b) or b.startswith(row_machine) for b in base_candidates if b)

        is_best_match = machine_side_ok and machine_base_ok

        if row_status in ["P", "PASS"]:
            pass_candidates.append((row, is_best_match))
        else:
            fail_candidates.append((row, is_best_match))

    # PASS is priority. If project -B and history has AOI BTM | P, return PASS immediately.
    for row, is_best_match in pass_candidates:
        if is_best_match:
            return {
                "TestStatus": "P",
                "MachineName": row.get("MachineName", ""),
                "StepOrTestName": row.get("StepOrTestName", ""),
                "StartTime": row.get("StartTime", ""),
                "StopTime": row.get("StopTime", ""),
                "HistoryMatched": "YES",
                "MatchRule": "PROJECT_SIDE_PASS"
            }, row.get("StepOrTestName", "") or process_step, True

    if pass_candidates:
        row = pass_candidates[0][0]
        return {
            "TestStatus": "P",
            "MachineName": row.get("MachineName", ""),
            "StepOrTestName": row.get("StepOrTestName", ""),
            "StartTime": row.get("StartTime", ""),
            "StopTime": row.get("StopTime", ""),
            "HistoryMatched": "YES",
            "MatchRule": "PROJECT_SIDE_PASS"
        }, row.get("StepOrTestName", "") or process_step, True

    # Only return fail if same project side found but no PASS found.
    for row, is_best_match in fail_candidates:
        if is_best_match:
            return {
                "TestStatus": "F" if (row.get("TestStatus", "") or "").strip().upper() in ["F", "FAIL"] else row.get("TestStatus", ""),
                "MachineName": row.get("MachineName", ""),
                "StepOrTestName": row.get("StepOrTestName", ""),
                "StartTime": row.get("StartTime", ""),
                "StopTime": row.get("StopTime", ""),
                "HistoryMatched": "YES",
                "MatchRule": "PROJECT_SIDE_FAIL"
            }, row.get("StepOrTestName", "") or process_step, True

    if fail_candidates:
        row = fail_candidates[0][0]
        return {
            "TestStatus": row.get("TestStatus", ""),
            "MachineName": row.get("MachineName", ""),
            "StepOrTestName": row.get("StepOrTestName", ""),
            "StartTime": row.get("StartTime", ""),
            "StopTime": row.get("StopTime", ""),
            "HistoryMatched": "YES",
            "MatchRule": "PROJECT_SIDE_FAIL"
        }, row.get("StepOrTestName", "") or process_step, True

    # No matching project side in history/lookup. Return no result.
    # Do not use GetLastTestResult because latest test can be unrelated and caused false FAIL.
    print("MES TIS HISTORY: No matching project side PASS/FAIL found. No GetLastTestResult fallback used.")
    return None, process_step, False


# =========================================================
# IMAGE COPY / CSV
# =========================================================
def get_output_base_root():
    """Read the common dashboard output root from the latest Config.ini."""
    try:
        latest_config = load_config()
        for key in ("FalseCall", "TrueCall"):
            value = clean_config_path_value(latest_config.get("Directory_Set", key, fallback=""))
            if value:
                return Path(value)
    except Exception as e:
        print(f"WARNING: Unable to read dashboard output root: {e}", flush=True)
    return Path(GOOD_SAMPLE_ROOT)


def get_createfolder_destination_roots():
    """Return unique machine-specific output folders configured under [CreateFolder].

    Config.ini stores the base group only, for example:
        MY13500524A = GOOD_SAMPLE
        MY16420094 = GOOD_SAMPLE
        MY16420010 = BAY05B\GOOD_SAMPLE
        MY16420044 = BAY05B\GOOD_SAMPLE
        MY13500527A = BAY15\GOOD_SAMPLE

    Final machine roots become:
        <base>\GOOD_SAMPLE\MY13500524A
        <base>\GOOD_SAMPLE\MY16420094
        <base>\BAY05B\GOOD_SAMPLE\MY16420010
        <base>\BAY05B\GOOD_SAMPLE\MY16420044
        <base>\BAY15\GOOD_SAMPLE\MY13500527A
    """
    base_root = get_output_base_root()
    roots = []
    seen = set()
    try:
        latest_config = load_config()
        if latest_config.has_section("CreateFolder"):
            for machine, folder_value in latest_config.items("CreateFolder"):
                machine_name = safe_windows_name(str(machine or "").strip())
                cleaned = clean_config_path_value(folder_value).replace("/", "\\")
                safe_parts = []
                for part in cleaned.split("\\"):
                    part = part.strip()
                    if not part or part in (".", ".."):
                        continue
                    safe_part = safe_windows_name(part)
                    if safe_part:
                        safe_parts.append(safe_part)
                if not safe_parts or not machine_name:
                    continue
                root = base_root.joinpath(*safe_parts, machine_name)
                key = str(root).replace("/", "\\").rstrip("\\").upper()
                if key not in seen:
                    seen.add(key)
                    roots.append(root)
    except Exception as e:
        print(f"WARNING: Unable to resolve [CreateFolder] machine destinations: {e}", flush=True)

    return roots

def get_machine_result_csv_path(machine):
    """Return the CSV path assigned to one tester."""
    return get_output_base_root() / get_machine_output_subfolder(machine) / "project_dashboard_result.csv"


def get_all_result_csv_paths(include_existing_discovered=True):
    """Return all possible result CSVs used by the combined dashboard.

    Primary locations come directly from [CreateFolder]. Existing CSV files below
    those folders and the common output root are also discovered for compatibility.
    """
    base_root = get_output_base_root()
    destination_roots = get_createfolder_destination_roots()
    paths = []

    for root in destination_roots:
        paths.append(root / "project_dashboard_result.csv")

        # Compatibility: accept an existing differently named CSV only when it
        # has the expected project-dashboard header. This helps migrate older runs.
        if include_existing_discovered and root.exists():
            try:
                for candidate in root.glob("*.csv"):
                    paths.append(candidate)
            except Exception:
                pass

    # Previous single-root location.
    paths.append(base_root / "project_dashboard_result.csv")

    if include_existing_discovered and base_root.exists():
        try:
            for candidate in base_root.rglob("project_dashboard_result.csv"):
                paths.append(candidate)
        except Exception as e:
            print(f"WARNING: CSV discovery failed below {base_root}: {e}", flush=True)

    unique = []
    seen = set()
    for path in paths:
        path = Path(path)
        key = str(path).replace("/", "\\").rstrip("\\").upper()
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def read_csv_rows_from_path(csv_path):
    """Read one valid dashboard CSV. Invalid/unrelated CSV files are ignored."""
    csv_path = Path(csv_path)
    try:
        if not csv_path.is_file() or csv_path.stat().st_size <= 3:
            return []
        with CSV_IO_LOCK:
            with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                fieldnames = [str(x or "").strip() for x in (reader.fieldnames or [])]
                required_any = {"SourceFolder", "Machine", "Project", "FinalStatus"}
                if not required_any.intersection(fieldnames):
                    return []
                rows = []
                for raw in reader:
                    clean_row = {}
                    for key, value in (raw or {}).items():
                        if key is None:
                            continue
                        clean_row[str(key).lstrip("\ufeff").strip()] = "" if value is None else value
                    if clean_row:
                        rows.append(clean_row)
                return rows
    except Exception as e:
        print(f"WARNING: Cannot read result CSV {csv_path}: {e}", flush=True)
        return []


def print_result_csv_diagnostics():
    """Print CSV paths once at startup to make network/path problems visible."""
    print("Dashboard output root:", get_output_base_root(), flush=True)
    print("Dashboard CSV locations:", flush=True)
    for csv_path in get_all_result_csv_paths(include_existing_discovered=False):
        try:
            exists = csv_path.is_file()
            size = csv_path.stat().st_size if exists else 0
            print(f"  - {csv_path} | exists={exists} | bytes={size}", flush=True)
        except Exception as e:
            print(f"  - {csv_path} | ERROR: {e}", flush=True)


def get_machine_output_subfolder(machine):
    """Return the mandatory machine-specific output subfolder.

    [CreateFolder] defines the base group. The tester name is always appended.
    Example:
        MY16420044 = BAY05B\GOOD_SAMPLE
    Result:
        BAY05B\GOOD_SAMPLE\MY16420044

    A missing mapping raises an error so a project can never be copied into the
    wrong/common folder.
    """
    machine_text = str(machine or "").strip()
    safe_machine = safe_windows_name(machine_text)
    configured_value = ""

    if not safe_machine:
        raise ValueError("Machine name is blank; output folder cannot be resolved.")

    try:
        latest_config = load_config()
        if latest_config.has_section("CreateFolder"):
            for configured_machine, folder_value in latest_config.items("CreateFolder"):
                if str(configured_machine).strip().upper() == machine_text.upper():
                    configured_value = clean_config_path_value(folder_value)
                    break
    except Exception as e:
        raise RuntimeError(f"Unable to read [CreateFolder] for {machine_text}: {e}") from e

    if not configured_value:
        raise ValueError(
            f"Tester {machine_text} is missing from Config.ini [CreateFolder]. "
            "Project copy stopped to prevent writing into the wrong folder."
        )

    configured_value = configured_value.replace("/", "\\")
    safe_parts = []
    for part in configured_value.split("\\"):
        part = part.strip()
        if not part or part in (".", ".."):
            continue
        cleaned = safe_windows_name(part)
        if cleaned:
            safe_parts.append(cleaned)

    if not safe_parts:
        raise ValueError(
            f"Invalid [CreateFolder] path for tester {machine_text}: {configured_value!r}"
        )

    return Path(*safe_parts, safe_machine)

def get_output_category_paths(machine, project):
    """Return tester-specific output paths without creating folders.

    Destination structure:
        <FalseCall root>\<CreateFolder value>\<machine>\<project>\False Call
        <TrueCall root>\<CreateFolder value>\<machine>\<project>\True Call

    In the current workflow FalseCall and TrueCall normally point to the
    same common root, so both category folders are created below that root.
    """
    safe_project_folder = safe_windows_name(project)
    machine_output_subfolder = get_machine_output_subfolder(machine)
    output_root = get_output_base_root()
    project_out = output_root / machine_output_subfolder / safe_project_folder
    false_call = project_out / FALSE_CALL_FOLDER_NAME
    true_fail = project_out / TRUE_CALL_FOLDER_NAME
    return project_out, false_call, true_fail


def ensure_output_category_folders(machine, project):
    """Create output folders only when images are ready to be copied."""
    project_out, false_call, true_fail = get_output_category_paths(machine, project)
    false_call.mkdir(parents=True, exist_ok=True)
    true_fail.mkdir(parents=True, exist_ok=True)
    return project_out, false_call, true_fail


def get_unique_target_path(target_folder, filename):
    """Return a non-conflicting target path while keeping original filename meaning."""
    target_file = target_folder / filename
    if not target_file.exists():
        return target_file

    stem = target_file.stem
    suffix = target_file.suffix
    counter = 2
    while True:
        candidate = target_folder / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1



def extract_panel_up_serial_from_image_name(filename):
    """
    Return PCB/up serial from AOI component image filename when available.

    Panel examples:
        5067695100679262601004_D_ba1901-2007_1_cr1.jpg -> 5067695100679262601004
        5067695100679262601012_D_ba1901-2007_1_cr1.jpg -> 5067695100679262601012

    If no reliable PCB serial prefix is found, return None.
    """
    stem = Path(filename).stem

    # Most AOI panel images use <PCB_SERIAL>_D_<component...>
    marker = "_D_"
    upper_stem = stem.upper()
    if marker in upper_stem:
        idx = upper_stem.find(marker)
        serial = stem[:idx].strip()
        if serial:
            return serial

    # Fallback for filenames beginning with a long numeric serial followed by underscore.
    m = re.match(r"^(\d{8,})_", stem)
    if m:
        return m.group(1)

    return None



def extract_view_group_from_image_name(filename):
    """
    Extract AOI multi-view grouping information.

    Example source images:
        5067695100679262601004_D_ba1254-3976_1_p5_3246.jpg
        5067695100679262601004_D_ba1254-3976_2_p5_3246.jpg
        5067695100679262601016_D_ba1254-3976_1_p5_3245.jpg

    We want to keep only the lowest view number for each serial/component/position group.
    For the example above, this keeps:
        serial1004 ... _1_p5_3246.jpg
        serial1016 ... _1_p5_3245.jpg

    Returns:
        (group_key, view_number) or (None, None)
    """
    stem = Path(filename).stem

    # Common AOI pattern:
    # <serial>_D_<component>_<view>_<camera_or_component_group>
    # Examples:
    #   ..._D_ba1254-3976_1_p5_3246.jpg
    #   ..._D_ba1810-2872_1_r822_3246.jpg
    #   ..._D_ba1901-2007_1_cr1.jpg
    #
    # Rule: keep only the lowest view number for the same
    # serial + CRD/component + camera/group, regardless of whether
    # the camera/group is p5, r822, cr1, u15, c120, etc.
    # The group key is the full name without the view number.
    m = re.match(r"^(?P<prefix>.+)_(?P<view>\d+)_(?P<suffix>[A-Za-z][A-Za-z0-9_\-]*)$", stem, flags=re.IGNORECASE)
    if m:
        group_key = f"{m.group('prefix')}__VIEW__{m.group('suffix')}"
        return group_key.upper(), int(m.group('view'))

    return None, None


def filter_images_keep_one_view_per_serial(images):
    """
    Panel / multi-view rule for YOLO dataset:

    - Keep all PCB serials from a panel.
    - For each serial + component + position/camera group, copy only one image view.
    - The selected image is the lowest view number, normally _1_:
          Serial1_..._1_p5_3246.jpg
          Serial2_..._1_p5_3246.jpg
          Serial3_..._1_p5_3246.jpg
    - This removes repeated AOI angle images (_2_, _3_, _4_) while keeping each panel PCB serial.

    Returns:
        selected_images, board_type_text, panel_size, selected_rule_text
    """
    serial_order = []
    serial_set = set()

    # group_key -> (view_number, Path)
    best_by_group = {}
    multi_view_groups = 0

    for img in images:
        up_serial = extract_panel_up_serial_from_image_name(img.name)
        if up_serial and up_serial not in serial_set:
            serial_set.add(up_serial)
            serial_order.append(up_serial)

        group_key, view_no = extract_view_group_from_image_name(img.name)
        if group_key is None:
            # No multi-view pattern detected; keep it as unique item.
            group_key = f"NO_VIEW_RULE__{str(img).upper()}"
            view_no = 999999
        else:
            multi_view_groups += 1

        current = best_by_group.get(group_key)
        if current is None or view_no < current[0]:
            best_by_group[group_key] = (view_no, img)

    selected = [item[1] for item in best_by_group.values()]
    selected.sort(key=lambda x: str(x).upper())

    panel_size = len(serial_order) if serial_order else 1

    if panel_size > 1:
        board_type_text = f"PANEL BOARD ({panel_size}-UP | VIEW-1 ONLY PER SERIAL/COMPONENT)"
    elif multi_view_groups > 0:
        board_type_text = "SINGLE BOARD (VIEW-1 ONLY)"
    else:
        board_type_text = "SINGLE BOARD / NO MULTI-VIEW PATTERN"

    rule_text = "Copy lowest view only per serial/component/camera group"
    return selected, board_type_text, panel_size, rule_text




def is_bad_component_image_filename(filename):
    """Return True when AOI component image filename is missing component name/location.

    Good example:
        N12246800961057920262700229_D_ba0181-0625a_1_c293_4811.jpg

    Bad example:
        N12246800961057920262700229_D__2_c293_4811.jpg

    Rule: if filename contains double underscore "__", skip it and do not copy
    to GOOD_SAMPLE because component information is blank/missing.
    """
    return "__" in str(filename or "")

def copy_component_images(source_project_folder, barcode, mes_serial_number, machine, project, category_folder):
    """
    Copy all component images into one merged folder.

    Output filename rule:
        <MES_SERIAL>_<ORIGINAL_SOURCE_IMAGE_FILENAME>

    Example:
        Source image:
            D_bla607-901291-103_rp8_3407.jpg

        Output image:
            810-028295-172 D JABM26264231_D_bla607-901291-103_rp8_3407.jpg

    No generic Component_001 naming is used, so the component name such as rp8 is preserved.
    No Support Files folder is created.
    """
    component_source_folder = find_component_image_folder(source_project_folder, project)
    if component_source_folder is None:
        print("SKIP IMAGE COPY: component image folder not found:", source_project_folder)
        update_progress(
            image_current=0,
            image_total=0,
            stage="Component Image Folder Missing",
            message="Skipped image copy because no folder name contains 'component image'."
        )
        return None

    safe_serial_name = safe_windows_name(mes_serial_number or barcode)
    image_exts = {".jpg", ".jpeg", ".png", ".bmp"}

    images = []
    skipped_bad_images = 0
    skipped_bad_examples = []

    for f in component_source_folder.rglob("*"):
        if not f.is_file():
            continue
        if f.suffix.lower() not in image_exts:
            continue
        if f.name.upper().endswith(".TILE.JPG"):
            continue

        # Do not copy AOI images with missing component name/location.
        # Example bad filename: N12246800961057920262700229_D__2_c293_4811.jpg
        # The double underscore means the component field is blank.
        if is_bad_component_image_filename(f.name):
            skipped_bad_images += 1
            if len(skipped_bad_examples) < 5:
                skipped_bad_examples.append(f.name)
            print(f"SKIP BAD IMAGE: {f.name}")
            continue

        images.append(f)

    images.sort(key=lambda x: str(x).upper())

    original_total_images = len(images)

    if original_total_images <= 0:
        if skipped_bad_images > 0:
            print("SKIP IMAGE COPY: all component image files were invalid/missing component name:", component_source_folder)
            update_progress(
                image_current=0,
                image_total=0,
                stage="Component Images Invalid",
                message=(
                    f"Skipped image copy because all {skipped_bad_images} image(s) contain '__' "
                    "which means component name/location is missing. "
                    + ("Examples: " + ", ".join(skipped_bad_examples) if skipped_bad_examples else "")
                )
            )
        else:
            print("SKIP IMAGE COPY: no component image files found:", component_source_folder)
            update_progress(
                image_current=0,
                image_total=0,
                stage="Component Images Missing",
                message="Skipped image copy because the component image folder has no valid image files."
            )
        return None

    images, board_type_text, panel_size, selected_rule_text = filter_images_keep_one_view_per_serial(images)
    total_images = len(images)

    if total_images <= 0:
        print("SKIP IMAGE COPY: no selected component images after filtering:", component_source_folder)
        update_progress(
            image_current=0,
            image_total=0,
            stage="Component Images Missing",
            message="Skipped image copy because no images remained after filtering."
        )
        return None

    # IMPORTANT: create output folders only after valid images exist.
    # This prevents empty folders for INVALID_BARCODE, TIS_NOT_FOUND,
    # NO_COMPONENT_IMAGE_FOLDER, and TIS not-pass records.
    _, false_call, true_fail = ensure_output_category_folders(machine, project)
    target_folder = false_call if category_folder == FALSE_CALL_FOLDER_NAME else true_fail

    copied_count = 0

    if panel_size > 1:
        panel_message = (
            f"Panel detected: {panel_size}-Up. "
            f"Keeping all serials but copying VIEW-1 only per component/position. "
            f"Copying {total_images}/{original_total_images} images only."
        )
    else:
        panel_message = f"{board_type_text}. Copying {total_images} images."

    if skipped_bad_images > 0:
        panel_message += f" Skipped {skipped_bad_images} bad image(s) with '__' in filename."

    update_progress(
        stage=f"Copying Images to {category_folder}",
        image_current=0,
        image_total=total_images,
        message=panel_message
    )

    for idx, img in enumerate(images, start=1):
        # Preserve original AOI source filename because it contains component name/reference.
        # Example original: D_bla607-901291-103_rp8_3407.jpg
        # Output: 810-028295-172 D JABM26264231_D_bla607-901291-103_rp8_3407.jpg
        original_name = safe_windows_name(img.name)
        new_name = f"{safe_serial_name}_{original_name}"
        target_file = target_folder / new_name
        if not target_file.exists():
            shutil.copy2(img, target_file)
        copied_count += 1

        if idx == 1 or idx % 5 == 0 or idx == total_images:
            state = get_progress_copy()
            total_serial = max(int(state.get("total", 0) or 0), 1)
            current_index = int(state.get("current_index", 0) or 0)
            image_fraction = idx / total_images if total_images else 1
            percent = int((((current_index - 1) + image_fraction) / total_serial) * 100)
            update_progress(
                image_current=idx,
                image_total=total_images,
                percent=max(0, min(100, percent)),
                message=f"{board_type_text} | Copying images to {category_folder}: {idx}/{total_images} ({percent}%)"
            )

    state = get_progress_copy()
    update_progress(copied_images=int(state.get("copied_images", 0) or 0) + copied_count)

    print("COPY COMPONENT IMAGES:")
    print("  Config FalseCall root :", GOOD_SAMPLE_ROOT)
    print("  Machine folder        :", safe_windows_name(machine))
    print("  Project folder        :", safe_windows_name(project))
    print("  Category folder       :", target_folder)
    print("  Source folder         :", component_source_folder)
    print("  Serial in filename    :", safe_serial_name)
    print("  Image count           :", copied_count)
    print("  Bad image skipped     :", skipped_bad_images)
    if skipped_bad_examples:
        print("  Bad image examples    :", "; ".join(skipped_bad_examples))
    return copied_count



def normalize_source_key(path_value):
    """Normalize a source folder path for CSV cache comparison."""
    return str(path_value or "").replace("/", "\\").strip().upper()


def get_folder_signature(folder_path):
    """
    Lightweight cache signature based on folder Date Modified.
    If unchanged, the previous MES result and copy result can be reused.
    """
    try:
        p = Path(folder_path)
        st = p.stat()
        return str(getattr(st, "st_mtime_ns", int(st.st_mtime * 1000000000)))
    except Exception:
        return ""


def build_existing_cache(rows):
    cache = {}
    for r in rows:
        key = normalize_source_key(r.get("SourceFolder", ""))
        if key:
            cache[key] = r
    return cache


def is_force_full_rescan_active():
    """
    Clear Cache creates this flag file.
    When active, the next scan MUST ignore:
      - source-folder cache skip
      - old completed PASS counter
    This guarantees the next Run Scan is a real re-read/re-check.
    """
    try:
        return FORCE_FULL_RESCAN_FLAG.exists()
    except Exception:
        return False


def set_force_full_rescan_flag():
    try:
        GOOD_SAMPLE_ROOT.mkdir(parents=True, exist_ok=True)
        FORCE_FULL_RESCAN_FLAG.write_text(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    except Exception as e:
        print("WARNING: Unable to create force rescan flag:", e)


def clear_force_full_rescan_flag():
    try:
        if FORCE_FULL_RESCAN_FLAG.exists():
            FORCE_FULL_RESCAN_FLAG.unlink()
    except Exception as e:
        print("WARNING: Unable to clear force rescan flag:", e)


def build_existing_pass_counter(rows):
    """
    Count existing PASS boards per machine/project so completed projects are not scanned again.

    Important rule for Clear Cache:
    - Clear Cache blanks SourceMTime in the CSV.
    - Rows with blank SourceMTime are treated as expired cache and are NOT counted here.
    - This allows the next scan to perform a real full re-read/re-check instead of skipping
      completed projects because old PASS rows still exist in the dashboard CSV.

    Uses unique MES serial numbers to avoid over-counting duplicate CSV rows.
    """
    serials = {}
    for r in rows:
        # If cache was cleared, do not use old rows to stop scanning.
        if not str(r.get("SourceMTime", "")).strip():
            continue

        final_status_for_counter = str(r.get("FinalStatus", "")).strip().upper()
        if not is_pass_like_status(final_status_for_counter):
            continue

        # Auto MES-TIS PASS is counted only when timestamp validation is available and matched.
        # Manual JEMMS PASS is counted when the user has verified it and images were copied.
        if final_status_for_counter == "PASS" and str(r.get("TimeValidation", "")).strip().upper() != "MATCH":
            continue
        if is_manual_jemms_pass_status(final_status_for_counter) and str(r.get("ManualVerify", "")).strip().upper() != "PASS":
            continue

        machine = r.get("Machine", "").strip() or "UNKNOWN"
        project = r.get("Project", "").strip() or "UNKNOWN"
        mes_serial = r.get("MESSerial", "").strip() or r.get("Barcode", "").strip()
        if not mes_serial:
            continue

        key = f"{machine}|{project}"
        serials.setdefault(key, set()).add(mes_serial)

    return {k: len(v) for k, v in serials.items()}


def enrich_rows_with_project_status(rows):
    """
    Add project-level status columns into every detail CSV row.

    Purpose:
      - Live Dashboard already decides project completion by grouping Machine + Project.
      - Analytics must not recalculate with a different rule.
      - These columns become the single source of truth for management reports.

    Added columns:
      - ProjectPassBoards
      - ProjectBoardTarget
      - ProjectStatus   (COMPLETE / INCOMPLETE)

    Completion rule matches build_project_summary():
      unique MESSerial/Barcode with FinalStatus PASS or manual-JEMMS PASS >= BOARD_TARGET.
    """
    if not rows:
        return rows

    pass_serials = {}
    for r in rows:
        try:
            machine = str(r.get("Machine", "") or "").strip() or "UNKNOWN"
            project = str(r.get("Project", "") or "").strip() or "UNKNOWN"
            final_status = str(r.get("FinalStatus", "") or "").strip().upper()
            if not is_pass_like_status(final_status):
                continue

            mes_serial = str(r.get("MESSerial", "") or r.get("Barcode", "") or "").strip()
            if not mes_serial:
                continue

            key = f"{machine}|{project}"
            pass_serials.setdefault(key, set()).add(mes_serial)
        except Exception:
            continue

    for r in rows:
        try:
            machine = str(r.get("Machine", "") or "").strip() or "UNKNOWN"
            project = str(r.get("Project", "") or "").strip() or "UNKNOWN"
            key = f"{machine}|{project}"
            pass_qty = len(pass_serials.get(key, set()))
            status = "COMPLETE" if pass_qty >= BOARD_TARGET else "INCOMPLETE"
            r["ProjectPassBoards"] = str(pass_qty)
            r["ProjectBoardTarget"] = str(BOARD_TARGET)
            r["ProjectStatus"] = status
        except Exception:
            r["ProjectPassBoards"] = "0"
            r["ProjectBoardTarget"] = str(BOARD_TARGET)
            r["ProjectStatus"] = "INCOMPLETE"

    return rows


def save_detail_rows(rows):
    """Save rows into the CSV assigned by [CreateFolder].

    Each tester writes to:
        <Directory_Set FalseCall>\<CreateFolder value>\project_dashboard_result.csv

    Rows are grouped by tester, so machines sharing the same CreateFolder value
    also share one CSV. Existing unrelated rows in that CSV are preserved.
    """
    headers = [
        "ScanTime", "SourceFolder", "SourceMTime", "SourceLabel", "Machine", "Project", "ProjectPrefix", "CustomerName", "Division",
        "Barcode", "MESSerial", "ProcessStep", "FolderDateTime", "DateTimeStop", "FailureLabel",
        "FolderCreationTime", "FolderModifiedTime", "TISStopTimeFull", "TimeDiffSec", "TimeDiffHMS", "TimeValidation", "TimeLimitSec",
        "ManualVerify", "ManualVerifiedBy", "ManualVerifiedTime", "ManualRemark",
        "TestStatus", "CopiedImages", "OutputFolder", "FinalStatus",
        "ProjectPassBoards", "ProjectBoardTarget", "ProjectStatus"
    ]

    def row_key(r):
        return str(r.get("SourceFolder", "")).replace("/", "\\").strip().upper()

    grouped = {}
    for row in rows:
        machine = str(row.get("Machine", "") or "").strip()
        csv_path = get_machine_result_csv_path(machine)
        grouped.setdefault(csv_path, []).append(row)

    for csv_path, new_rows in grouped.items():
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        existing_rows = read_csv_rows_from_path(csv_path)
        new_keys = {row_key(r) for r in new_rows if row_key(r)}
        merged_rows = [r for r in existing_rows if row_key(r) not in new_keys]
        merged_rows.extend(new_rows)
        merged_rows = enrich_rows_with_project_status(merged_rows)
        write_csv_rows_atomic(csv_path, headers, merged_rows)
        print(f"CSV SAVED: {csv_path} | Rows: {len(merged_rows)}", flush=True)


def make_row(scan_time, parent, machine, project, prefix, customer, division, barcode,
             mes_serial, process_step, test_status, copied_images, output_folder, final_status,
             datetime_stop="", failure_label="", time_info=None, manual_info=None):
    source_mtime = get_folder_signature(parent)
    source_label = get_source_label_from_folder(parent)
    folder_modified_dt = get_folder_modified_datetime(parent)
    folder_dt = format_dt_compact_sec(folder_modified_dt) or extract_folder_datetime(parent)
    dts_dt = parse_datetime_any(datetime_stop)
    dts = format_dt_compact_sec(dts_dt) or normalize_datetime_yyyymmddhhmm(datetime_stop) or folder_dt
    time_info = time_info or {}
    if not time_info:
        # Still record folder date modified and TIS StopTime for failed / invalid rows if available.
        folder_creation = get_folder_creation_datetime(parent)
        folder_modified = folder_modified_dt
        tis_stop_dt = dts_dt
        diff_sec = ""
        diff_hms = ""
        validation = "NOT_CHECKED"
        if folder_modified and tis_stop_dt:
            diff_sec_int = int(abs((tis_stop_dt - folder_modified).total_seconds()))
            diff_sec = str(diff_sec_int)
            diff_hms = format_diff_hms_from_sec(diff_sec_int)
            validation = "MATCH" if diff_sec_int <= get_tis_time_diff_limit_sec() else "MISMATCH"
        time_info = {
            "FolderCreationTime": format_dt_full(folder_creation),
            "FolderModifiedTime": format_dt_full(folder_modified),
            "TISStopTimeFull": format_dt_full(tis_stop_dt),
            "TimeDiffSec": diff_sec,
            "TimeDiffHMS": diff_hms,
            "TimeValidation": validation,
            "TimeLimitSec": str(get_tis_time_diff_limit_sec()),
        }
    manual_info = manual_info or {}
    return {
        "ScanTime": scan_time,
        "SourceFolder": str(parent),
        "SourceMTime": source_mtime,
        "SourceLabel": source_label,
        "Machine": machine,
        "Project": project,
        "ProjectPrefix": prefix,
        "CustomerName": customer,
        "Division": division,
        "Barcode": barcode,
        "MESSerial": mes_serial,
        "ProcessStep": process_step,
        "FolderDateTime": folder_dt,
        "DateTimeStop": dts,
        "FailureLabel": failure_label or "-",
        "FolderCreationTime": time_info.get("FolderCreationTime", ""),
        "FolderModifiedTime": time_info.get("FolderModifiedTime", ""),
        "TISStopTimeFull": time_info.get("TISStopTimeFull", ""),
        "TimeDiffSec": time_info.get("TimeDiffSec", ""),
        "TimeDiffHMS": time_info.get("TimeDiffHMS", format_diff_hms_from_sec(time_info.get("TimeDiffSec", "")) if time_info.get("TimeDiffSec", "") else ""),
        "TimeValidation": time_info.get("TimeValidation", ""),
        "TimeLimitSec": time_info.get("TimeLimitSec", str(get_tis_time_diff_limit_sec())),
        "ManualVerify": manual_info.get("ManualVerify", ""),
        "ManualVerifiedBy": manual_info.get("ManualVerifiedBy", ""),
        "ManualVerifiedTime": manual_info.get("ManualVerifiedTime", ""),
        "ManualRemark": manual_info.get("ManualRemark", ""),
        "TestStatus": test_status,
        "CopiedImages": copied_images,
        "OutputFolder": output_folder,
        "FinalStatus": final_status
    }



def commit_scan_row(row):
    """
    Save every finished board immediately to RESULT_CSV.

    AUTO scan optimization:
      During scheduled multi-target scanning, do NOT rebuild the full dashboard
      summary after every board. Rebuilding the full CSV summary can make target 1
      look stuck at 100% and delay moving to target 2. The summary is refreshed
      at the end of all targets instead.
    """
    try:
        save_detail_rows([row])
        source_name = Path(str(row.get('SourceFolder',''))).name
        if globals().get("AUTO_SCAN_ACTIVE", False):
            update_progress(tis_rows=[], message=f"Saved board result to CSV: {source_name}")
            return

        all_rows = read_detail_rows()
        summary = build_project_summary(all_rows)
        # Do not push the full Live TIS table through progress state.
        # The browser loads Live TIS separately using /api/tis_rows with pagination.
        update_progress(summary=summary, tis_rows=[], message=f"Saved board result to CSV: {source_name}")
    except Exception as e:
        print("WARNING: Failed to commit board row:", e)


def append_and_commit(rows, row):
    rows.append(row)
    commit_scan_row(row)



# =========================================================
# SUMMARY
# =========================================================
def _get_dashboard_csv_signature(paths):
    """Return a cheap signature so unchanged network CSV files are not reread."""
    signature = []
    for path in paths:
        path = Path(path)
        try:
            st = path.stat()
            signature.append((str(path).upper(), int(st.st_mtime_ns), int(st.st_size)))
        except Exception:
            signature.append((str(path).upper(), 0, 0))
    return tuple(signature)


def invalidate_dashboard_rows_cache():
    global DASHBOARD_ROWS_CACHE_SIGNATURE
    with DASHBOARD_ROWS_CACHE_LOCK:
        DASHBOARD_ROWS_CACHE_SIGNATURE = None


def read_detail_rows(force_reload=False):
    """Read and merge destination CSVs, using an mtime/size cache for fast refresh."""
    global LAST_GOOD_DETAIL_ROWS, LAST_GOOD_CSV_MTIME
    global DASHBOARD_ROWS_CACHE, DASHBOARD_ROWS_CACHE_SIGNATURE

    csv_paths = get_all_result_csv_paths()
    signature = _get_dashboard_csv_signature(csv_paths)

    with DASHBOARD_ROWS_CACHE_LOCK:
        if not force_reload and DASHBOARD_ROWS_CACHE_SIGNATURE == signature:
            return [dict(r) for r in DASHBOARD_ROWS_CACHE]

    combined = {}
    newest_mtime = 0.0
    readable_csv_count = 0

    for csv_path in csv_paths:
        rows = read_csv_rows_from_path(csv_path)
        if not rows:
            continue
        readable_csv_count += 1
        try:
            newest_mtime = max(newest_mtime, Path(csv_path).stat().st_mtime)
        except Exception:
            pass

        for index, row in enumerate(rows):
            source = str(row.get("SourceFolder", "") or "").replace("/", "\\").strip().upper()
            if source:
                key = "SOURCE|" + source
            else:
                key = "ROW|{}|{}|{}|{}|{}".format(
                    str(row.get("Machine", "")).strip().upper(),
                    str(row.get("Project", "")).strip().upper(),
                    str(row.get("MESSerial", "") or row.get("Barcode", "")).strip().upper(),
                    str(row.get("ScanTime", "")).strip(),
                    index,
                )
            combined[key] = row

    rows = list(combined.values())
    if rows:
        rows = enrich_rows_with_project_status(rows)
        snapshot = [dict(r) for r in rows]
        with DASHBOARD_ROWS_CACHE_LOCK:
            DASHBOARD_ROWS_CACHE = snapshot
            DASHBOARD_ROWS_CACHE_SIGNATURE = signature
        LAST_GOOD_DETAIL_ROWS = snapshot
        LAST_GOOD_CSV_MTIME = newest_mtime or time.time()
        return [dict(r) for r in snapshot]

    if LAST_GOOD_DETAIL_ROWS:
        return [dict(r) for r in LAST_GOOD_DETAIL_ROWS]

    if readable_csv_count == 0:
        print("DASHBOARD CSV: No readable result CSV was found.", flush=True)
        for candidate in get_all_result_csv_paths(include_existing_discovered=False):
            print(f"  EXPECTED: {candidate}", flush=True)
    with DASHBOARD_ROWS_CACHE_LOCK:
        DASHBOARD_ROWS_CACHE = []
        DASHBOARD_ROWS_CACHE_SIGNATURE = signature
    return []


def write_csv_rows_atomic(path, headers, rows):
    """Write CSV safely using temp file then atomic replace.

    This prevents the browser/API from reading a half-written CSV and avoids
    ERR_CONTENT_LENGTH_MISMATCH / NO DATA during scan.
    """
    global LAST_GOOD_DETAIL_ROWS, LAST_GOOD_CSV_BYTES, LAST_GOOD_CSV_MTIME
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")

    safe_rows = []
    for row in rows or []:
        safe_rows.append({str(k): ("" if v is None else str(v)) for k, v in dict(row).items() if k is not None})

    with CSV_IO_LOCK:
        with open(tmp_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=headers, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(safe_rows)
            f.flush()
            try:
                os.fsync(f.fileno())
            except Exception:
                pass
        os.replace(tmp_path, path)
        invalidate_dashboard_rows_cache()

        # Refresh memory cache immediately after a successful atomic write.
        LAST_GOOD_DETAIL_ROWS = [dict(r) for r in safe_rows]
        try:
            LAST_GOOD_CSV_BYTES = path.read_bytes()
            LAST_GOOD_CSV_MTIME = path.stat().st_mtime
        except Exception:
            LAST_GOOD_CSV_BYTES = b""




def backup_result_csv(reason="manual_jemms"):
    """Create a safety backup of project_dashboard_result.csv before manual update."""
    try:
        if not RESULT_CSV.exists():
            return ""
        backup_dir = RESULT_CSV.parent / "backup"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = backup_dir / f"project_dashboard_result_{reason}_{stamp}.csv"
        shutil.copy2(RESULT_CSV, backup_path)
        return str(backup_path)
    except Exception as e:
        print("WARNING: Unable to create CSV backup:", e)
        return ""


def write_detail_rows_exact(rows):
    """Write all CSV rows back exactly, preserving every project after manual update."""
    GOOD_SAMPLE_ROOT.mkdir(parents=True, exist_ok=True)
    rows = enrich_rows_with_project_status(rows)
    headers = get_detail_csv_headers(rows) if "get_detail_csv_headers" in globals() else []
    if not headers:
        for row in rows:
            for key in row.keys():
                if key and key not in headers:
                    headers.append(key)
    safe_rows = []
    for row in rows:
        safe_rows.append({str(k): ("" if v is None else str(v)) for k, v in row.items() if k is not None})
    with open(RESULT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(safe_rows)

def build_project_summary(rows):
    summary = {}
    for r in rows:
        machine = r.get("Machine", "").strip() or "UNKNOWN"
        project = r.get("Project", "").strip() or "UNKNOWN"
        barcode = r.get("Barcode", "").strip()
        mes_serial = r.get("MESSerial", "").strip() or barcode
        final_status = r.get("FinalStatus", "").strip().upper()
        test_status = r.get("TestStatus", "").strip().upper() or "-"
        process_step = r.get("ProcessStep", "").strip() or "-"
        source_folder_name = compact_report_folder_name(Path(r.get("SourceFolder", "")).name) if r.get("SourceFolder", "") else "-"
        customer = r.get("CustomerName", "").strip()
        division = r.get("Division", "").strip()
        prefix = r.get("ProjectPrefix", "").strip()
        source_label = r.get("SourceLabel", "").strip()
        if not source_label or source_label.upper() == "UNKNOWN":
            source_label = get_source_label_from_folder(r.get("SourceFolder", ""))
        try:
            copied_images = int(r.get("CopiedImages", 0) or 0)
        except Exception:
            copied_images = 0

        summary_key = f"{machine}|{project}"

        if summary_key not in summary:
            summary[summary_key] = {
                "MACHINE": machine,
                "PROJECT": project,
                "PREFIX": prefix,
                "CUSTOMER": customer,
                "DIVISION": division,
                "PASS_SERIAL": [],
                "FAILED_SERIAL": [],
                "SOURCE_SET": set(),
                "RECOVERABLE": 0,
                "RECOVERABLE_DETAILS": [],
                "TIS_NOT_FOUND_COUNT": 0,
                "TOTAL_IMAGES": 0
            }

        if source_label and source_label.upper() != "UNKNOWN":
            summary[summary_key]["SOURCE_SET"].add(source_label)
        summary[summary_key]["TOTAL_IMAGES"] += copied_images

        # Recoverable = failed/incomplete CSV rows that can be repaired by Resume Project / Resume All Projects.
        recover_keywords = [
            "TIS_NOT_FOUND", "TIS_NOT_PASS", "NO_COMPONENT_IMAGE_FOLDER",
            "TIS_FAIL", "FAILED", "NO_COPY", "NOT_FOUND"
        ]
        skip_recover_keywords = ["INVALID_BARCODE", "BARCODE_NOT_FOUND", "SKIP_MORE_THAN_10", "NO_PROJECT_FOLDER", "UNKNOWN_PROCESS", "MANUAL_JEMMS_PASS", "PASS_MANUAL_VERIFIED"]
        if final_status != "PASS" and not any(x in final_status for x in skip_recover_keywords) and any(x in final_status for x in recover_keywords):
            summary[summary_key]["RECOVERABLE"] += 1
            if final_status == "TIS_NOT_FOUND":
                summary[summary_key]["TIS_NOT_FOUND_COUNT"] = summary[summary_key].get("TIS_NOT_FOUND_COUNT", 0) + 1
            detail = {
                "SERIAL": mes_serial or barcode or "N/A",
                "TEST_STATUS": test_status,
                "FINAL_STATUS": final_status or "-",
                "PROCESS_STEP": process_step,
                "SOURCE_FOLDER": source_folder_name,
                "FOLDER_DATETIME": r.get("FolderDateTime", "").strip() or extract_folder_datetime(Path(r.get("SourceFolder", "")).name if r.get("SourceFolder", "") else ""),
                "DATETIME_STOP": r.get("DateTimeStop", "").strip() or "-",
                "FOLDER_CREATION_TIME": r.get("FolderCreationTime", "").strip() or "-",
                "FOLDER_MODIFIED_TIME": r.get("FolderModifiedTime", "").strip() or "-",
                "TIS_STOP_TIME_FULL": r.get("TISStopTimeFull", "").strip() or "-",
                "TIME_DIFF_SEC": r.get("TimeDiffSec", "").strip() or "-",
                "TIME_DIFF_HMS": r.get("TimeDiffHMS", "").strip() or (format_diff_hms_from_sec(r.get("TimeDiffSec", "")) if r.get("TimeDiffSec", "") else "-"),
                "TIME_VALIDATION": r.get("TimeValidation", "").strip() or "-",
                "SOURCE_FOLDER_PATH": r.get("SourceFolder", "").strip(),
                "MACHINE": machine,
                "PROJECT": project,
                "CAN_MANUAL_VERIFY": final_status == "TIS_NOT_FOUND",
                "MANUAL_VERIFY": r.get("ManualVerify", "").strip(),
                "MANUAL_VERIFIED_BY": r.get("ManualVerifiedBy", "").strip(),
                "MANUAL_VERIFIED_TIME": r.get("ManualVerifiedTime", "").strip(),
                "MANUAL_REMARK": r.get("ManualRemark", "").strip()
            }
            if detail not in summary[summary_key]["RECOVERABLE_DETAILS"]:
                summary[summary_key]["RECOVERABLE_DETAILS"].append(detail)

        if is_pass_like_status(final_status):
            if mes_serial and mes_serial not in summary[summary_key]["PASS_SERIAL"]:
                summary[summary_key]["PASS_SERIAL"].append(mes_serial)
        else:
            failed_text = mes_serial if mes_serial else "NO_BARCODE"
            source_folder = r.get("SourceFolder", "").strip()
            output_folder = r.get("OutputFolder", "").strip()

            # For MES-TIS not-pass records, we intentionally do not copy images.
            # Show the source resource path so operators know where the original GOOD images came from.
            if final_status.startswith("TIS_NOT_PASS"):
                resource_path = output_folder or source_folder
                line = f"{failed_text} [TIS NOT PASS - NO COPY | SOURCE: {resource_path}]"
            else:
                line = f"{failed_text} [FAILED - {final_status}]"

            if line not in summary[summary_key]["FAILED_SERIAL"]:
                summary[summary_key]["FAILED_SERIAL"].append(line)

    result = []
    for summary_key, data in summary.items():
        complete_count = len(data["PASS_SERIAL"])
        status = "COMPLETE" if complete_count >= BOARD_TARGET else "INCOMPLETE"
        status_label = COMPLETE_STATUS_LABEL if status == "COMPLETE" else "INCOMPLETE"

        # Keep Project Summary clean. Do not list all failed serial details here;
        # those details are shown in the Live TIS Process table on the right side.
        # This prevents long failure lists from making the summary unreadable.
        if status == "COMPLETE":
            serial_summary = f"{complete_count} PASS BOARD"
        else:
            serial_summary = "N/A"

        source_list = sorted(data.get("SOURCE_SET", []), key=lambda s: datetime.strptime(s, "%B-%Y") if re.match(r"^[A-Za-z]+-20\d{2}$", s) else datetime.min, reverse=True)
        if len(source_list) == 0:
            source_text = "UNKNOWN"
        elif len(source_list) <= 2:
            source_text = ", ".join(source_list)
        else:
            source_text = ", ".join(source_list[:2]) + f" +{len(source_list)-2} more"

        project_folder, false_call_folder, true_fail_folder = get_output_category_paths(data["MACHINE"], data["PROJECT"])

        result.append({
            "MACHINE": data["MACHINE"],
            "PROJECT": data["PROJECT"],
            "PREFIX": data["PREFIX"],
            "CUSTOMER": data["CUSTOMER"],
            "DIVISION": data["DIVISION"],
            "SOURCE": source_text,
            "COMPLETE": f"{complete_count} / {BOARD_TARGET} BOARD",
            "RECOVERABLE": data.get("RECOVERABLE", 0),
            "RECOVERABLE_TEXT": (f"{data.get('RECOVERABLE', 0)} Board(s)" if data.get('RECOVERABLE', 0) else "-"),
            "RECOVERABLE_DETAILS": data.get("RECOVERABLE_DETAILS", []),
            "RECOVERABLE_TIS_NOT_FOUND": data.get("TIS_NOT_FOUND_COUNT", 0),
            "TOTAL_IMAGES": data["TOTAL_IMAGES"],
            "SERIAL": serial_summary,
            "STATUS": status,
            "STATUS_LABEL": status_label,
            "PROJECT_FOLDER": str(project_folder),
            "FALSE_CALL_FOLDER": str(false_call_folder),
            "TRUE_CALL_FOLDER": str(true_fail_folder)
        })
    result.sort(key=lambda x: (x.get("MACHINE", ""), x.get("PROJECT", "")))
    return result




def build_tis_process_rows(rows, limit=None, offset=0):
    """
    Detail table for every report folder / serial checked by MES-TIS.

    This is separate from the project summary table so operators can see exactly:
      - which source folder was checked
      - which MES serial was sent to TIS
      - PASS / FAIL / NO COPY / missing component image folder
      - whether that board contributes to COMPLETE status

    The data is read from RESULT_CSV, so if the scan is stopped and started again,
    completed rows remain visible and scanning can continue from saved progress.
    """
    result = []
    for r in rows:
        machine = r.get("Machine", "").strip() or "UNKNOWN"
        project = r.get("Project", "").strip() or "UNKNOWN"
        customer = r.get("CustomerName", "").strip() or "-"
        source_folder = r.get("SourceFolder", "").strip()
        folder_name = Path(source_folder).name if source_folder else "-"
        report_folder = compact_report_folder_name(folder_name)
        serial = r.get("MESSerial", "").strip() or r.get("Barcode", "").strip() or "-"
        process_step = r.get("ProcessStep", "").strip() or "-"
        folder_dt = r.get("FolderDateTime", "").strip() or extract_folder_datetime(folder_name)
        datetime_stop = r.get("DateTimeStop", "").strip() or folder_dt
        failure_label = r.get("FailureLabel", "").strip() or "-"
        test_status = r.get("TestStatus", "").strip().upper() or "-"
        final_status = r.get("FinalStatus", "").strip().upper() or "-"
        output_folder = r.get("OutputFolder", "").strip()
        try:
            copied_images = int(r.get("CopiedImages", 0) or 0)
        except Exception:
            copied_images = 0

        if final_status == "PASS" and test_status == "P":
            tis_result = "PASS"
            board_result = "COMPLETE"
            row_class = "tis-pass"
            action_text = "Copied to False Call"
        elif is_manual_jemms_pass_status(final_status):
            tis_result = "MANUAL PASS"
            board_result = "COMPLETE"
            row_class = "tis-pass"
            action_text = "Manual JEMMS PASS - copied to False Call"
        elif final_status == "MANUAL_JEMMS_FAIL":
            tis_result = "MANUAL FAIL"
            board_result = "INCOMPLETE"
            row_class = "tis-fail"
            action_text = "Manual JEMMS FAIL - no copy"
        elif final_status.startswith("TIS_NOT_PASS"):
            tis_result = "FAIL"
            board_result = "INCOMPLETE"
            row_class = "tis-fail"
            action_text = "TIS not pass - no copy. Review source folder."
        elif final_status == "NO_COMPONENT_IMAGE_FOLDER":
            tis_result = "PASS" if test_status == "P" else test_status
            board_result = "INCOMPLETE"
            row_class = "tis-warning"
            action_text = "TIS pass but component image folder not found."
        else:
            tis_result = test_status
            board_result = "INCOMPLETE"
            row_class = "tis-fail"
            action_text = final_status

        result.append({
            "ScanTime": r.get("ScanTime", ""),
            "Machine": machine,
            "Project": project,
            "Customer": customer,
            "FolderName": folder_name,
            "ReportFolder": report_folder,
            "SourceFolder": source_folder,
            "Serial": serial,
            "ProcessStep": process_step,
            "FolderDateTime": folder_dt,
            "DateTimeStop": datetime_stop,
            "TimeDiffSec": r.get("TimeDiffSec", ""),
            "TimeDiffHMS": r.get("TimeDiffHMS", "") or (format_diff_hms_from_sec(r.get("TimeDiffSec", "")) if r.get("TimeDiffSec", "") else ""),
            "TimeValidation": r.get("TimeValidation", ""),
            "FailureLabel": failure_label,
            "TISResult": tis_result,
            "FinalStatus": final_status,
            "BoardResult": board_result,
            "CopiedImages": copied_images,
            "OutputFolder": output_folder,
            "Action": action_text,
            "RowClass": row_class,
            "CanManualVerify": final_status == "TIS_NOT_FOUND",
            "ManualVerify": r.get("ManualVerify", ""),
            "ManualVerifiedBy": r.get("ManualVerifiedBy", ""),
            "ManualVerifiedTime": r.get("ManualVerifiedTime", ""),
            "ManualRemark": r.get("ManualRemark", "")
        })

    # Latest checked folder first
    result.sort(key=lambda x: (x.get("ScanTime", ""), x.get("Machine", ""), x.get("Project", "")), reverse=True)

    try:
        offset = max(0, int(offset or 0))
    except Exception:
        offset = 0
    if limit is not None:
        try:
            limit = max(1, min(int(limit), MAX_TIS_PAGE_SIZE))
        except Exception:
            limit = DEFAULT_TIS_PAGE_SIZE
        return result[offset:offset + limit]
    if offset:
        return result[offset:]
    return result


def build_tis_stats(rows):
    """Build Live TIS KPI counters from full CSV rows without sending all rows to browser."""
    process_rows = build_tis_process_rows(rows, limit=None)
    total = len(process_rows)
    pass_qty = sum(1 for r in process_rows if str(r.get("TISResult", "")).upper() in ["PASS", "MANUAL PASS"])
    fail_qty = sum(1 for r in process_rows if str(r.get("TISResult", "")).upper() in ["FAIL", "FAILED", "F"])
    no_copy = 0
    invalid = 0
    images = 0
    action_map = {}

    for r in process_rows:
        action = str(r.get("Action", "") or r.get("FinalStatus", "")).upper()
        final_status = str(r.get("FinalStatus", "") or "").upper()
        tis = str(r.get("TISResult", "") or "").upper()
        try:
            images += int(r.get("CopiedImages", 0) or 0)
        except Exception:
            pass

        if "NO_COMPONENT" in action or "NO COMPONENT" in action or "NO_COMPONENT" in final_status:
            no_copy += 1
        if "INVALID_BARCODE" in action or "INVALID BARCODE" in action or "INVALID_BARCODE" in final_status:
            invalid += 1

        if tis in ["PASS", "MANUAL PASS"] and "COPIED" in action:
            key = "PASS + COPIED"
        elif "INVALID_BARCODE" in action or "INVALID BARCODE" in action or "INVALID_BARCODE" in final_status:
            key = "INVALID BARCODE"
        elif "NO_COMPONENT" in action or "NO COMPONENT" in action or "NO_COMPONENT" in final_status:
            key = "NO COPY (NO COMPONENT IMAGE)"
        elif "TIS NOT PASS" in action or tis in ["FAIL", "FAILED", "F"]:
            key = "TIS FAIL QTY"
        elif "SKIP" in action or "CACHE" in action:
            key = "SKIPPED / CACHED"
        else:
            key = (r.get("Action") or r.get("FinalStatus") or "OTHER")[:45]
        action_map[key] = action_map.get(key, 0) + 1

    # Useful PASS rate: only real TIS PASS/FAIL attempts, excludes invalid barcode/no-copy pre-check issues.
    tis_attempts = pass_qty + fail_qty
    pass_rate = round((pass_qty / tis_attempts) * 100) if tis_attempts > 0 else 0

    return {
        "total": total,
        "pass": pass_qty,
        "fail": fail_qty,
        "no_copy": no_copy,
        "invalid": invalid,
        "images": images,
        "pass_rate": pass_rate,
        "actions": sorted([{"name": k, "qty": v} for k, v in action_map.items()], key=lambda x: x["qty"], reverse=True)
    }

# =========================================================
# MAIN SCAN LOGIC
# =========================================================
def scan_folders():
    rows = []
    barcode_counter = {}
    existing_detail_rows = read_detail_rows()
    force_full_rescan = is_force_full_rescan_active()

    if force_full_rescan:
        # User clicked Clear Cache. This scan must not use any previous row as cache.
        existing_cache = {}
        project_pass_counter = {}
    else:
        existing_cache = build_existing_cache(existing_detail_rows)
        project_pass_counter = build_existing_pass_counter(existing_detail_rows)

    cached_skip_count = 0
    scan_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    GOOD_SAMPLE_ROOT.mkdir(parents=True, exist_ok=True)

    existing_roots = [p for p in SCAN_ROOTS if p.exists()]
    if not existing_roots:
        save_detail_rows(rows)
        root_text = " | ".join(str(p) for p in SCAN_ROOTS) if SCAN_ROOTS else str(SOURCE_ROOT)
        update_progress(running=False, done=True, error=f"Scan root folder not found: {root_text}", message="Scan root folder not found")
        return rows

    # Search report folders with live folder-name progress.
    # This is important for large network paths because rglob/list-comprehension can look like it is hanging.
    report_folders = find_report_folders_with_progress(existing_roots)

    # Remove duplicate folders if any overlap happens.
    report_folders = list(dict.fromkeys(report_folders))
    report_folders.sort(key=lambda p: str(p).upper())

    before_date_count = len(report_folders)
    report_folders, active_date_from, active_date_to, active_date_label = filter_report_folders_by_modified_date(
        report_folders, SELECTED_DATE_FROM, SELECTED_DATE_TO
    )

    total = len(report_folders)
    if total == 0:
        example_path = r"\pennypro07\AOITileImages\MY16420115\2026\202601150902_Rep502_(90)R390-7692(91)AS003(21)3261D03842_99999"
        update_progress(
            total=0,
            current_month=active_date_label,
            stage="No Folder Found",
            message=(
                f"No report folders found after Date Modified filter: {active_date_label}. "
                f"Before date filter: {before_date_count}. "
                f"Expected folder format like: {example_path}"
            )
        )
    else:
        update_progress(
            total=total,
            current_month=active_date_label,
            message=f"Found {total} report folders for Date Modified {active_date_label} from {before_date_count} folders",
            stage="Folder Scan"
        )

    print("Selected Source Root:", SOURCE_ROOT)
    print("Selected Machine    :", SELECTED_MACHINE or "AUTO SEARCH")
    print("Selected Year       :", SELECTED_YEAR or "AUTO SEARCH")
    print("Selected Project    :", SELECTED_PROJECT or "ALL PROJECTS")
    print("Date Modified From  :", SELECTED_DATE_FROM or "AUTO")
    print("Date Modified To    :", SELECTED_DATE_TO or "AUTO")
    print("Force Full Rescan   :", "YES" if force_full_rescan else "NO")
    if force_full_rescan:
        update_progress(stage="Full Rescan", message="Clear Cache was used. Ignoring all cached rows for this scan.")
    print("Scan ROOTS:")
    for scan_root in existing_roots:
        print("  -", scan_root)
    print("Report folders found:", total)

    for idx, parent in enumerate(report_folders, start=1):
        machine_name = get_machine_name_from_path(parent)
        base_percent = int(((idx - 1) / total) * 100) if total else 100
        update_progress(
            current_index=idx,
            total=total,
            percent=base_percent,
            current_machine=machine_name,
            current_project="-",
            current_serial="-",
            current_folder=parent.name,
            current_folder_path=str(parent),
            folders_checked=idx,
            image_current=0,
            image_total=0,
            stage="Reading Folder",
            message=f"Checking folder {idx}/{total} ({base_percent}%)"
        )

        # CACHE RULE:
        # If this report folder was already scanned and its Windows Date Modified is unchanged,
        # reuse the previous CSV result. This avoids re-reading the same folder, re-checking MES,
        # and re-copying the same 230+ component images on every scan.
        source_key = normalize_source_key(parent)
        source_mtime = get_folder_signature(parent)
        cached_row = existing_cache.get(source_key)
        if (not force_full_rescan) and cached_row and str(cached_row.get("SourceMTime", "")) == source_mtime:
            cached_project = cached_row.get("Project", "-") or "-"
            cached_serial = cached_row.get("MESSerial", "") or cached_row.get("Barcode", "-") or "-"
            cached_final = (cached_row.get("FinalStatus", "") or "").strip().upper()

            # IMPORTANT:
            # Do not cache-skip old TIS failed / incomplete rows.
            # After changing from GetLastTestResult to GetTestHistoryResult,
            # previously failed rows must be rechecked because the old CSV may still
            # contain a FAIL caused by latest-test-only logic.
            # Only PASS rows are safe to reuse from cache.
            cached_time_ok = str(cached_row.get("TimeValidation", "")).strip().upper() == "MATCH"
            if cached_final == "PASS" and cached_time_ok and project_matches_filter(cached_project, SELECTED_PROJECT):
                cached_skip_count += 1
                percent = int((idx / total) * 100) if total else 100
                update_progress(
                    percent=percent,
                    current_project=cached_project,
                    current_serial=cached_serial,
                    current_folder=parent.name,
                    current_folder_path=str(parent),
                    stage="Cached PASS - Skip",
                    message=f"Cached PASS {cached_skip_count}: already scanned unchanged folder {idx}/{total}: {parent.name}"
                )
                continue
            elif project_matches_filter(cached_project, SELECTED_PROJECT):
                update_progress(
                    current_project=cached_project,
                    current_serial=cached_serial,
                    current_folder=parent.name,
                    current_folder_path=str(parent),
                    stage="Recheck Previous Fail",
                    message=f"Previous result was {cached_final or 'UNKNOWN'}; rechecking with GetTestHistoryResult: {parent.name}"
                )

        barcode = extract_barcode(parent.name)
        if not barcode:
            append_and_commit(rows, make_row(scan_time, parent, machine_name, "UNKNOWN", "", DEFAULT_CUSTOMER, DEFAULT_DIVISION,
                                 "", "", "UNKNOWN", "FAILED", 0, "", "BARCODE_NOT_FOUND"))
            state = get_progress_copy()
            update_progress(fail_count=int(state.get("fail_count", 0)) + 1)
            continue

        # Project must be known before Barcode0 recovery because XML path depends on:
        #   Month folder + Machine T/B + CustomerList folder + Project in XML content.
        source_project_folder, project = find_project_folder(parent)
        if not source_project_folder or not project:
            append_and_commit(rows, make_row(scan_time, parent, machine_name, "UNKNOWN", "", DEFAULT_CUSTOMER, DEFAULT_DIVISION,
                                 barcode, barcode, "UNKNOWN", "FAILED", 0, "", "NO_PROJECT_FOLDER"))
            state = get_progress_copy()
            update_progress(fail_count=int(state.get("fail_count", 0)) + 1)
            continue

        if not project_matches_filter(project, SELECTED_PROJECT):
            continue

        customer_name, division, prefix = get_customer_info(project)

        original_barcode = barcode
        if is_invalid_barcode(barcode):
            settings = {"enable": False, "find_serial_only": True, "time_tolerance_sec": 3}
            if get_barcode0_settings:
                try:
                    settings = get_barcode0_settings(CONFIG)
                except Exception as e:
                    print("BARCODE0 SETTINGS ERROR:", e, flush=True)

            recovery = {}
            if settings.get("enable") and recover_barcode0_serial:
                update_progress(
                    current_machine=machine_name,
                    current_project=project,
                    current_serial="Barcode0",
                    current_folder=parent.name,
                    current_folder_path=str(parent),
                    stage="Barcode0 XML Recovery",
                    message=(
                        f"Barcode0 detected. Searching XML backup: {parent.name} | {project} | "
                        f"Tolerance={settings.get('time_tolerance_sec', 3)} sec | "
                        f"FindSerialOnly={settings.get('find_serial_only', True)}"
                    )
                )
                try:
                    recovery = recover_barcode0_serial(
                        aoi_report_folder=parent,
                        machine=machine_name,
                        project=project,
                        xml_root=XML_SOURCE_BACKUP,
                        customer_name=customer_name,
                        time_tolerance_sec=int(settings.get("time_tolerance_sec", 3))
                    ) or {}
                except Exception as e:
                    recovery = {"found": False, "message": str(e)}
                    print("BARCODE0 RECOVERY ERROR:", parent, e, flush=True)

                try:
                    if write_barcode0_log:
                        write_barcode0_log(
                            GOOD_SAMPLE_ROOT,
                            parent,
                            machine_name,
                            project,
                            customer_name,
                            recovery,
                            mode="FIND_SERIAL_ONLY" if settings.get("find_serial_only") else "NORMAL_PROCESS",
                            settings=settings
                        )
                except Exception as e:
                    print("BARCODE0 LOG ERROR:", e, flush=True)

            if recovery.get("found"):
                barcode = str(recovery.get("serial", "")).strip()
                update_progress(
                    current_serial=barcode,
                    stage="Barcode0 Recovered",
                    message=(
                        f"Barcode0 recovered from XML. Serial={barcode} | "
                        f"XML Status={recovery.get('test_status','')} | Diff={recovery.get('time_diff_sec','')}s | "
                        f"Mode={'FIND_SERIAL_ONLY' if settings.get('find_serial_only') else 'NORMAL_PROCESS'}"
                    )
                )
                print(
                    f"BARCODE0 RECOVERED: folder={parent.name} serial={barcode} "
                    f"status={recovery.get('test_status','')} xml={recovery.get('xml_path','')} "
                    f"diff={recovery.get('time_diff_sec','')}s mode={'FIND_SERIAL_ONLY' if settings.get('find_serial_only') else 'NORMAL_PROCESS'}",
                    flush=True
                )

                allow_mes = False
                allow_mes_reason = "barcode0_allowed_for_mes() not available"
                if barcode0_allowed_for_mes:
                    try:
                        allow_mes, allow_mes_reason = barcode0_allowed_for_mes(recovery, settings)
                    except Exception as e:
                        allow_mes, allow_mes_reason = False, f"Barcode0 MES rule error: {e}"

                print(
                    f"BARCODE0 MES RULE: folder={parent.name} allow_mes={'YES' if allow_mes else 'NO'} "
                    f"reason={allow_mes_reason} status={recovery.get('test_status','')} "
                    f"confidence={recovery.get('confidence','')} diff={recovery.get('time_diff_sec','')}",
                    flush=True
                )

                # Phase-1 validation mode:
                # Only find serial number from XML. Do NOT call MES and do NOT copy images.
                if settings.get("find_serial_only"):
                    append_and_commit(rows, make_row(
                        scan_time,
                        parent,
                        machine_name,
                        project,
                        prefix,
                        customer_name,
                        division,
                        original_barcode,
                        barcode,
                        "BARCODE0_XML_RECOVERY",
                        recovery.get("test_status", "XML_MATCHED"),
                        0,
                        "",
                        "BARCODE0_SERIAL_FOUND_ONLY",
                        datetime_stop=recovery.get("xml_datetime", ""),
                        failure_label=(
                            f"XML={recovery.get('xml_path','')} | "
                            f"Diff={recovery.get('time_diff_sec','')}s | "
                            f"Confidence={recovery.get('confidence','')}"
                        ),
                        time_info={
                            "FolderCreationTime": format_dt_full(get_folder_creation_datetime(parent)),
                            "FolderModifiedTime": format_dt_full(get_folder_modified_datetime(parent)),
                            "TISStopTimeFull": recovery.get("xml_datetime", ""),
                            "TimeDiffSec": recovery.get("time_diff_sec", ""),
                            "TimeDiffHMS": format_diff_hms_from_sec(recovery.get("time_diff_sec", "")) if recovery.get("time_diff_sec", "") else "",
                            "TimeValidation": "XML_MATCH",
                            "TimeLimitSec": str(settings.get("time_tolerance_sec", 3)),
                        }
                    ))
                    continue

                # Phase-2 safety gate:
                # Only allow recovered Barcode0 serial to call MES when strict XML rule passes.
                # Default rule: XMLStatus Passed/Reviewed Passed + Confidence 100 + TimeDiffSec 0.
                if not allow_mes:
                    append_and_commit(rows, make_row(
                        scan_time,
                        parent,
                        machine_name,
                        project,
                        prefix,
                        customer_name,
                        division,
                        original_barcode,
                        barcode,
                        "BARCODE0_XML_RECOVERY",
                        recovery.get("test_status", "XML_MATCHED"),
                        0,
                        "",
                        "BARCODE0_BLOCKED_FROM_MES",
                        datetime_stop=recovery.get("xml_datetime", ""),
                        failure_label=(
                            f"MES blocked: {allow_mes_reason} | "
                            f"XML={recovery.get('xml_path','')} | "
                            f"Diff={recovery.get('time_diff_sec','')}s | "
                            f"Confidence={recovery.get('confidence','')}"
                        ),
                        time_info={
                            "FolderCreationTime": format_dt_full(get_folder_creation_datetime(parent)),
                            "FolderModifiedTime": format_dt_full(get_folder_modified_datetime(parent)),
                            "TISStopTimeFull": recovery.get("xml_datetime", ""),
                            "TimeDiffSec": recovery.get("time_diff_sec", ""),
                            "TimeDiffHMS": format_diff_hms_from_sec(recovery.get("time_diff_sec", "")) if recovery.get("time_diff_sec", "") else "",
                            "TimeValidation": "XML_MATCH_MES_BLOCKED",
                            "TimeLimitSec": str(settings.get("time_tolerance_sec", 3)),
                        }
                    ))
                    continue

                # Rule passed and FIND_SERIAL_ONLY=NO: continue existing flow to MES using recovered serial.
                update_progress(
                    current_serial=barcode,
                    stage="Barcode0 Allowed for MES",
                    message=f"Barcode0 serial allowed for MES. Serial={barcode} | Rule={allow_mes_reason}"
                )
            else:
                append_and_commit(rows, make_row(scan_time, parent, machine_name, project, prefix, customer_name, division,
                                     original_barcode, original_barcode, "UNKNOWN", "FAILED", 0, "", "INVALID_BARCODE"))
                state = get_progress_copy()
                update_progress(
                    fail_count=int(state.get("fail_count", 0)) + 1,
                    stage="Barcode0 Recovery Failed",
                    message=f"Barcode0 not recovered: {recovery.get('message','No matching XML')}"
                )
                continue

        barcode_counter[barcode] = barcode_counter.get(barcode, 0) + 1
        if barcode_counter[barcode] > MAX_BARCODE_LIMIT:
            append_and_commit(rows, make_row(scan_time, parent, machine_name, project, prefix, customer_name, division,
                                 barcode, barcode, "UNKNOWN", "FAILED", 0, "", "SKIP_MORE_THAN_10"))
            state = get_progress_copy()
            update_progress(fail_count=int(state.get("fail_count", 0)) + 1)
            continue

        project_key = f"{machine_name}|{project}"
        if project_pass_counter.get(project_key, 0) >= BOARD_TARGET:
            # Already collected 10 PASS boards for this machine/project in this scan.
            # Continue scanning other incomplete projects, but skip this completed project.
            continue

        process_step = get_process_step(project)
        mes_serial_number = format_serial_for_customer(barcode, customer_name)
        project_out_folder, false_call_folder, true_fail_folder = get_output_category_paths(machine_name, project)

        update_progress(
            current_machine=machine_name,
            current_project=project,
            current_serial=mes_serial_number,
            current_folder=parent.name,
            current_folder_path=str(parent),
            stage="MES TIS History Check",
            message=f"Checking MES TIS History {idx}/{total}: {parent.name} | {mes_serial_number}"
        )

        if process_step == "UNKNOWN":
            append_and_commit(rows, make_row(scan_time, parent, machine_name, project, prefix, customer_name, division,
                                 barcode, mes_serial_number, "UNKNOWN", "FAILED", 0, str(true_fail_folder), "UNKNOWN_PROCESS"))
            state = get_progress_copy()
            update_progress(fail_count=int(state.get("fail_count", 0)) + 1)
            continue

        result, final_process_step, retry_used = get_test_history_result_matching_project(
            mes_serial_number,
            process_step,
            customer_name,
            division,
            machine_name,
            project
        )

        # Save the actual process step used when fallback succeeds/returns a result.
        process_step = final_process_step

        if retry_used:
            update_progress(
                stage="MES TIS History Match Completed",
                message=f"MES-TIS history/project-side checked. Final Process Step: {process_step}"
            )

        if not result:
            append_and_commit(rows, make_row(scan_time, parent, machine_name, project, prefix, customer_name, division,
                                 barcode, mes_serial_number, process_step, "FAILED", 0, str(true_fail_folder), "TIS_NOT_FOUND"))
            state = get_progress_copy()
            update_progress(fail_count=int(state.get("fail_count", 0)) + 1)
            continue

        test_status = result.get("TestStatus", "").upper().strip()

        time_info = validate_tis_stop_matches_folder(parent, result)

        if test_status == "P":
            state = get_progress_copy()
            if time_info.get("TimeValidation") != "MATCH":
                # TIS has PASS, but it does not belong to this AOI folder event.
                # Do not copy images to the learning dataset.
                copied_images = 0
                output_folder = str(source_project_folder)
                final_status = "TIS_PASS_TIME_MISMATCH_NO_COPY"
                update_progress(
                    stage="TIS PASS Time Mismatch - No Copy",
                    message=(
                        f"TIS PASS rejected. Folder CreationTime={time_info.get('FolderCreationTime','-')}, "
                        f"TIS StopTime={time_info.get('TISStopTimeFull','-')}, "
                        f"Diff={time_info.get('TimeDiffSec','-')} sec, "
                        f"Limit={time_info.get('TimeLimitSec','-')} sec"
                    ),
                    image_current=0,
                    image_total=0
                )
                update_progress(fail_count=int(state.get("fail_count", 0)) + 1)
            else:
                copied_images = copy_component_images(source_project_folder, barcode, mes_serial_number, machine_name, project, FALSE_CALL_FOLDER_NAME)
                output_folder = str(false_call_folder)
                if copied_images is None:
                    copied_images = 0
                    final_status = "NO_COMPONENT_IMAGE_FOLDER"
                    update_progress(fail_count=int(state.get("fail_count", 0)) + 1)
                else:
                    final_status = "PASS"
                    project_pass_counter[project_key] = project_pass_counter.get(project_key, 0) + 1
                    update_progress(pass_count=int(state.get("pass_count", 0)) + 1)
        else:
            # IMPORTANT RULE:
            # All source component-image folders are treated as GOOD image resources.
            # If MES-TIS is not PASS, do NOT copy the source images into True Call or False Call.
            # Keep the source folder path in the CSV/dashboard so the user can review the original resource.
            copied_images = 0
            output_folder = str(source_project_folder)
            final_status = "TIS_NOT_PASS_SOURCE_ONLY_NO_COPY"
            update_progress(
                stage="TIS Not Pass - No Copy",
                message=f"MES-TIS status is {test_status}. No image copied. Source kept: {source_project_folder}",
                image_current=0,
                image_total=0
            )
            state = get_progress_copy()
            update_progress(fail_count=int(state.get("fail_count", 0)) + 1)

        append_and_commit(rows, make_row(scan_time, parent, machine_name, project, prefix, customer_name, division,
                             barcode, mes_serial_number, process_step, test_status, copied_images, output_folder, final_status,
                             get_result_stop_datetime(result), get_result_failure_label(result), time_info))

        percent = int((idx / total) * 100) if total else 100
        update_progress(
            percent=percent,
            current_folder=parent.name,
            current_folder_path=str(parent),
            message=f"Completed {idx}/{total} ({percent}%): {parent.name}"
        )

    final_message = (
        "Full rescan completed successfully. Cached folders skipped: 0"
        if force_full_rescan
        else f"Scan completed successfully. Cached folders skipped: {cached_skip_count}"
    )

    # During AUTO scan there may be multiple AutoSet targets. Keep this section
    # lightweight so target 1 can hand over to target 2 immediately.
    # Rows were already saved by append_and_commit() per board.
    if globals().get("AUTO_SCAN_ACTIVE", False):
        update_progress(
            running=True,
            done=False,
            percent=100,
            stage="Auto Target Completed",
            message=final_message,
            summary=[]
        )
        return rows

    save_detail_rows(rows)
    # Build dashboard summary from full CSV so other projects remain visible after manual project scan.
    summary = build_project_summary(read_detail_rows())
    if force_full_rescan:
        clear_force_full_rescan_flag()

    update_progress(
        running=False,
        done=True,
        percent=100,
        stage="Completed",
        message=final_message,
        completed_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        finished_ts=time.time(),
        summary=summary
    )
    save_scan_status("COMPLETED", final_message)
    return rows


def scan_worker():
    try:
        reset_progress()
        scan_folders()
    except Exception as e:
        print("Scan Error:", e)
        update_progress(
            running=False,
            done=True,
            error=str(e),
            stage="Error",
            message="Scan failed",
            completed_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            finished_ts=time.time()
        )
        save_scan_status("ERROR", f"Scan failed: {e}")




# =========================================================
# RECHECK FAILED CSV ROWS
# =========================================================
def is_recheckable_failed_row(row):
    """Return True for saved CSV rows that should be rechecked using GetTestHistory.

    This is intended to repair old CSV rows created before the GetTestHistory fix,
    such as TIS_NOT_FOUND / TIS_NOT_PASS / NO_COMPONENT_IMAGE_FOLDER.
    It skips barcode-format failures because those cannot be fixed by MES-TIS.
    """
    final_status = str(row.get("FinalStatus", "") or "").strip().upper()
    test_status = str(row.get("TestStatus", "") or "").strip().upper()

    if is_pass_like_status(final_status):
        return False

    hard_skip = [
        "INVALID_BARCODE",
        "BARCODE_NOT_FOUND",
        "SKIP_MORE_THAN_10",
        "NO_PROJECT_FOLDER",
        "UNKNOWN_PROCESS",
    ]
    if any(x in final_status for x in hard_skip):
        return False

    recheck_keywords = [
        "TIS_NOT_FOUND",
        "TIS_NOT_PASS",
        "NO_COMPONENT_IMAGE_FOLDER",
        "NO_COPY",
        "FAILED",
    ]
    if any(x in final_status for x in recheck_keywords):
        return True

    return test_status in ["F", "FAIL", "FAILED", ""]


def recheck_failed_csv_rows(project_filter="", machine_filter="", source_filter=""):
    """Recheck failed/incomplete rows already saved inside project_dashboard_result.csv.

    This does not walk the whole AOI network folder. It uses the saved SourceFolder,
    MESSerial, Project, Customer, and Division from CSV, then calls GetTestHistory again.
    If PASS is found, it copies the component images and updates that exact CSV row.
    """
    all_rows = read_detail_rows()
    project_filter = normalize_auto_value(project_filter)
    machine_filter = normalize_auto_value(machine_filter)
    source_filter = normalize_auto_value(source_filter)

    # Count existing PASS boards per machine/project so the repair process does not
    # over-collect beyond the target unless pass count was reduced by edited/failed rows.
    project_pass_counter = build_existing_pass_counter(all_rows)

    candidates = []
    for row in all_rows:
        if not is_recheckable_failed_row(row):
            continue

        project = (row.get("Project", "") or "").strip()
        machine = (row.get("Machine", "") or "").strip()
        source = (row.get("SourceLabel", "") or row.get("SOURCE", "") or row.get("Source", "") or row.get("SourceMonth", "") or get_source_label_from_folder(row.get("SourceFolder", "")) or "").strip()

        if project_filter and not project_matches_filter(project, project_filter):
            continue
        if machine_filter and machine.upper() != machine_filter.upper():
            continue
        if source_filter and source.upper() != source_filter.upper():
            continue

        source_folder = (row.get("SourceFolder", "") or "").strip()
        if not source_folder:
            continue

        candidates.append(row)

    total = len(candidates)
    update_progress(
        running=True,
        done=False,
        error="",
        message=f"Preparing failed-row recheck. Candidates: {total}",
        percent=0,
        current_index=0,
        total=total,
        current_machine=machine_filter or "AUTO",
        current_project=project_filter or "ALL PROJECTS",
        current_serial="-",
        current_folder="-",
        current_folder_path="-",
        folders_checked=0,
        stage="Resume All Projects",
        image_current=0,
        image_total=0,
        pass_count=0,
        fail_count=0,
        copied_images=0,
        started_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        completed_at="",
        start_ts=time.time(),
        finished_ts=0,
        summary=build_project_summary(all_rows),
        tis_rows=[]
    )

    if total == 0:
        update_progress(
            running=False,
            done=True,
            percent=100,
            stage="Recheck Completed",
            message="No failed CSV rows found for recheck.",
            completed_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            finished_ts=time.time(),
            summary=build_project_summary(read_detail_rows())
        )
        return {"checked": 0, "updated": 0, "passed": 0, "failed": 0}

    checked = 0
    updated = 0
    passed = 0
    failed = 0
    scan_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for idx, old_row in enumerate(candidates, start=1):
        checked += 1
        parent = Path(old_row.get("SourceFolder", ""))
        machine_name = (old_row.get("Machine", "") or get_machine_name_from_path(parent) or "UNKNOWN").strip()
        project = (old_row.get("Project", "") or "").strip()
        barcode = (old_row.get("Barcode", "") or "").strip()
        customer_name = (old_row.get("CustomerName", "") or "").strip()
        division = (old_row.get("Division", "") or customer_name or "").strip()
        prefix = (old_row.get("ProjectPrefix", "") or get_project_prefix(project)).strip()
        mes_serial_number = (old_row.get("MESSerial", "") or "").strip()
        process_step = (old_row.get("ProcessStep", "") or get_process_step(project)).strip()

        if not customer_name or not division:
            customer_name, division, prefix2 = get_customer_info(project)
            prefix = prefix or prefix2
        if not mes_serial_number:
            mes_serial_number = format_serial_for_customer(barcode or extract_barcode(parent.name), customer_name)
        if not barcode:
            barcode = extract_barcode(parent.name)

        percent = int(((idx - 1) / total) * 100) if total else 100
        update_progress(
            current_index=idx,
            total=total,
            percent=percent,
            current_machine=machine_name,
            current_project=project,
            current_serial=mes_serial_number,
            current_folder=parent.name,
            current_folder_path=str(parent),
            folders_checked=idx,
            stage="Rechecking Failed CSV Row",
            message=f"Rechecking {idx}/{total}: {parent.name} | {mes_serial_number}"
        )

        if not parent.exists():
            new_row = make_row(scan_time, parent, machine_name, project or "UNKNOWN", prefix, customer_name or DEFAULT_CUSTOMER, division or DEFAULT_DIVISION,
                               barcode, mes_serial_number, process_step or "UNKNOWN", "FAILED", 0,
                               old_row.get("OutputFolder", ""), "RECHECK_SOURCE_FOLDER_NOT_FOUND")
            commit_scan_row(new_row)
            failed += 1
            continue

        # Find the project subfolder again. If the CSV project is correct but the folder name changed,
        # the folder scan still gives the most reliable source for component images.
        source_project_folder, detected_project = find_project_folder(parent)
        if detected_project:
            project = detected_project
        if not source_project_folder or not project:
            new_row = make_row(scan_time, parent, machine_name, project or "UNKNOWN", prefix, customer_name or DEFAULT_CUSTOMER, division or DEFAULT_DIVISION,
                               barcode, mes_serial_number, process_step or "UNKNOWN", "FAILED", 0,
                               old_row.get("OutputFolder", ""), "NO_PROJECT_FOLDER")
            commit_scan_row(new_row)
            failed += 1
            continue

        project_key = f"{machine_name}|{project}"
        if project_pass_counter.get(project_key, 0) >= BOARD_TARGET:
            update_progress(
                stage="Recheck Skip Completed Project",
                message=f"Skipped because project already has {BOARD_TARGET}/{BOARD_TARGET} PASS: {project}"
            )
            continue

        customer_name, division, prefix = get_customer_info(project)
        process_step = get_process_step(project)
        mes_serial_number = format_serial_for_customer(barcode, customer_name)
        _, false_call_folder, true_call_folder = get_output_category_paths(machine_name, project)

        if process_step == "UNKNOWN":
            new_row = make_row(scan_time, parent, machine_name, project, prefix, customer_name, division,
                               barcode, mes_serial_number, "UNKNOWN", "FAILED", 0, str(true_call_folder), "UNKNOWN_PROCESS")
            commit_scan_row(new_row)
            failed += 1
            continue

        result, final_process_step, retry_used = get_test_history_result_matching_project(
            mes_serial_number,
            process_step,
            customer_name,
            division,
            machine_name,
            project
        )
        process_step = final_process_step

        if not result:
            new_row = make_row(scan_time, parent, machine_name, project, prefix, customer_name, division,
                               barcode, mes_serial_number, process_step, "FAILED", 0, str(true_call_folder), "TIS_NOT_FOUND")
            commit_scan_row(new_row)
            failed += 1
            continue

        test_status = (result.get("TestStatus", "") or "").upper().strip()
        time_info = validate_tis_stop_matches_folder(parent, result)

        if test_status == "P":
            if time_info.get("TimeValidation") != "MATCH":
                copied_images = 0
                output_folder = str(source_project_folder)
                final_status = "TIS_PASS_TIME_MISMATCH_NO_COPY"
                failed += 1
            else:
                copied_images = copy_component_images(source_project_folder, barcode, mes_serial_number, machine_name, project, FALSE_CALL_FOLDER_NAME)
                output_folder = str(false_call_folder)
                if copied_images is None:
                    copied_images = 0
                    final_status = "NO_COMPONENT_IMAGE_FOLDER"
                    failed += 1
                else:
                    final_status = "PASS"
                    passed += 1
                    project_pass_counter[project_key] = project_pass_counter.get(project_key, 0) + 1
        else:
            copied_images = 0
            output_folder = str(source_project_folder)
            final_status = "TIS_NOT_PASS_SOURCE_ONLY_NO_COPY"
            failed += 1

        new_row = make_row(scan_time, parent, machine_name, project, prefix, customer_name, division,
                           barcode, mes_serial_number, process_step, test_status, copied_images, output_folder, final_status,
                           get_result_stop_datetime(result), get_result_failure_label(result))
        commit_scan_row(new_row)
        updated += 1

        percent = int((idx / total) * 100) if total else 100
        update_progress(
            percent=percent,
            current_folder=parent.name,
            current_folder_path=str(parent),
            message=f"Recheck completed {idx}/{total}: {parent.name} | {final_status}"
        )

    summary = build_project_summary(read_detail_rows())
    final_message = f"Failed-row recheck completed. Checked: {checked}, Updated: {updated}, PASS: {passed}, Still failed: {failed}"
    update_progress(
        running=False,
        done=True,
        percent=100,
        stage="Recheck Completed",
        message=final_message,
        completed_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        finished_ts=time.time(),
        summary=summary
    )
    save_scan_status("COMPLETED", final_message)
    return {"checked": checked, "updated": updated, "passed": passed, "failed": failed}


def recheck_failed_worker(project_filter="", machine_filter="", source_filter=""):
    try:
        recheck_failed_csv_rows(project_filter=project_filter, machine_filter=machine_filter, source_filter=source_filter)
    except Exception as e:
        print("Resume All Projects Error:", e)
        update_progress(
            running=False,
            done=True,
            error=str(e),
            stage="Recheck Error",
            message="Resume failed rows failed",
            completed_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            finished_ts=time.time()
        )
        save_scan_status("ERROR", f"Resume failed rows failed: {e}")


# =========================================================
# FLASK ROUTES
# =========================================================


# =========================================================
# ANALYTICS DASHBOARD / CSV DATA SOURCE
# =========================================================
def get_dashboard_result_csv_path():
    """Return the first existing destination CSV for compatibility only.

    The main dashboard and Analytics CSV endpoint use read_detail_rows(), which
    merges every CSV configured under [CreateFolder].
    """
    for candidate in get_all_result_csv_paths():
        if candidate.exists():
            return candidate
    candidates = get_all_result_csv_paths(include_existing_discovered=False)
    return candidates[0] if candidates else RESULT_CSV


@app.route("/analytics")
def analytics_page():
    """Management analytics dashboard page."""
    try:
        return render_template("Labelling_Image_Collection_Analytics.html")
    except Exception as e:
        return (
            "Analytics template not found. Please put "
            "Labelling_Image_Collection_Analytics.html inside the templates folder. "
            f"Error: {e}",
            404,
        )


@app.route("/Labelling_Image_Collection_Analytics.html")
def analytics_page_filename():
    return analytics_page()


@app.route("/project_dashboard_result.csv")
@app.route("/api/project_dashboard_result")
def serve_project_dashboard_result_csv():
    """Serve one merged CSV assembled from all [CreateFolder] destinations."""
    global LAST_GOOD_CSV_BYTES, LAST_GOOD_CSV_MTIME
    rows = read_detail_rows()
    if not rows:
        if LAST_GOOD_CSV_BYTES:
            return Response(LAST_GOOD_CSV_BYTES, mimetype="text/csv", headers={
                "Content-Disposition": "inline; filename=project_dashboard_result.csv",
                "Cache-Control": "no-store"
            })
        abort(404, description="No project_dashboard_result.csv data found in configured CreateFolder destinations")

    headers = [
        "ScanTime", "SourceFolder", "SourceMTime", "SourceLabel", "Machine", "Project", "ProjectPrefix", "CustomerName", "Division",
        "Barcode", "MESSerial", "ProcessStep", "FolderDateTime", "DateTimeStop", "FailureLabel",
        "FolderCreationTime", "FolderModifiedTime", "TISStopTimeFull", "TimeDiffSec", "TimeDiffHMS", "TimeValidation", "TimeLimitSec",
        "ManualVerify", "ManualVerifiedBy", "ManualVerifiedTime", "ManualRemark",
        "TestStatus", "CopiedImages", "OutputFolder", "FinalStatus",
        "ProjectPassBoards", "ProjectBoardTarget", "ProjectStatus"
    ]
    import io
    text_buffer = io.StringIO(newline="")
    writer = csv.DictWriter(text_buffer, fieldnames=headers, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(enrich_rows_with_project_status(rows))
    data = text_buffer.getvalue().encode("utf-8-sig")
    LAST_GOOD_CSV_BYTES = data
    LAST_GOOD_CSV_MTIME = time.time()
    return Response(data, mimetype="text/csv", headers={
        "Content-Disposition": "inline; filename=project_dashboard_result.csv",
        "Cache-Control": "no-store"
    })


# NOTE: The duplicate /api/project_dashboard_result route that previously
# redefined serve_project_dashboard_result_csv() was removed. The merged CSV
# route above already serves both /project_dashboard_result.csv and
# /api/project_dashboard_result. Flask endpoint names must be unique.

@app.route("/")
@app.route("/ImagesLabelling")
@app.route("/ImagesLabelling/")
def images_labelling_home():
    """Friendly homepage URL for the original GOOD SAMPLE PROJECT DASHBOARD.

    Supports:
      http://localhost:8070/
      http://localhost:8070/ImagesLabelling
      http://mypenm0tetky05:8070/ImagesLabelling

    Important:
      /ImagesLabelling must open the same legacy dashboard as / .
      The analytics dashboard remains available separately at /analytics.
    """
    return render_template_string(HTML,
        summary_refresh_ms=SUMMARY_REFRESH_MS,
        progress_refresh_ms=PROGRESS_REFRESH_MS,
        board_target=BOARD_TARGET
    )



@app.route("/api/auto_scan", methods=["GET"])
def api_auto_scan_get():
    # Backup trigger: dashboard polls this API every 10 seconds.
    # This makes scheduled auto scan reliable even if the background scheduler
    # thread did not start or its console output is not visible.
    due_check = check_and_trigger_scheduled_auto_scan(trigger_source="API_POLL", verbose=False)
    return jsonify({"status": "OK", "auto_scan": get_auto_scan_runtime_info(), "due_check": due_check})


@app.route("/api/auto_scan", methods=["POST"])
def api_auto_scan_post():
    try:
        data = request.get_json(silent=True) or request.form.to_dict() or {}
        cfg = read_auto_scan_config()
        if "enabled" in data:
            v = data.get("enabled")
            cfg["enabled"] = bool(v) if isinstance(v, bool) else str(v).strip().lower() in ["1", "true", "yes", "on", "enabled"]
        if "run_time" in data:
            cfg["run_time"] = str(data.get("run_time") or "00:10")
        if "scan_day_offset" in data:
            cfg["scan_day_offset"] = int(data.get("scan_day_offset"))
        if "project" in data:
            cfg["project"] = str(data.get("project") or "AUTO")
        if "targets" in data and isinstance(data.get("targets"), list):
            cfg["targets"] = data.get("targets")
        cfg = save_auto_scan_config(cfg)
        return jsonify({"status": "OK", "message": "Auto scan setting saved", "auto_scan": get_auto_scan_runtime_info()})
    except Exception as e:
        return jsonify({"status": "ERROR", "message": str(e)}), 500


@app.route("/api/auto_scan/run_now", methods=["POST", "GET"])
def api_auto_scan_run_now():
    ok, msg = trigger_auto_scan_now("MANUAL_TEST")
    return jsonify({"status": "OK" if ok else "ERROR", "message": msg, "auto_scan": get_auto_scan_runtime_info()}), (200 if ok else 409)


@app.route("/api/start_scan")
def api_start_scan():
    global SCAN_THREAD, SOURCE_ROOT, SELECTED_MACHINE, SELECTED_YEAR, SCAN_ROOTS, SELECTED_PROJECT, SELECTED_MONTH, SELECTED_DATE_FROM, SELECTED_DATE_TO
    state = get_progress_copy()
    if state.get("running"):
        return jsonify({"status": "RUNNING", "message": "Scan already running"})

    from flask import request
    source_root = (request.args.get("source_root") or str(CONFIG_SOURCE_ROOT)).strip()
    machine = normalize_auto_value(request.args.get("machine"))
    year = normalize_auto_value(request.args.get("year"))
    project = normalize_auto_value(request.args.get("project"))
    month = normalize_month_value(request.args.get("month"))
    date_from = normalize_date_value(request.args.get("date_from"))
    date_to = normalize_date_value(request.args.get("date_to"))

    SOURCE_ROOT = Path(source_root)
    SELECTED_MACHINE = machine
    SELECTED_YEAR = year
    SELECTED_PROJECT = project
    SELECTED_MONTH = month
    SELECTED_DATE_FROM = date_from
    SELECTED_DATE_TO = date_to
    SCAN_ROOTS = resolve_scan_roots(SOURCE_ROOT, SELECTED_MACHINE, SELECTED_YEAR)

    save_scan_status("SCANNING", "Scan started", {"started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "completed_at": "", "percent": 0})
    SCAN_THREAD = threading.Thread(target=scan_worker, daemon=True)
    SCAN_THREAD.start()
    return jsonify({
        "status": "OK",
        "message": "Scan started",
        "source_root": str(SOURCE_ROOT),
        "scan_roots": [str(p) for p in SCAN_ROOTS],
        "selected_machine": SELECTED_MACHINE or "AUTO",
        "selected_year": SELECTED_YEAR or "AUTO",
        "selected_project": SELECTED_PROJECT or "ALL",
        "selected_month": SELECTED_MONTH or "AUTO",
        "selected_date_from": SELECTED_DATE_FROM or "AUTO",
        "selected_date_to": SELECTED_DATE_TO or "AUTO"
    })


@app.route("/api/defaults")
def api_defaults():
    # UI start / browser refresh should always return AUTO for selection boxes.
    # This prevents the last manual project filter from staying in the input fields.
    return jsonify({
        "status": "OK",
        "source_root": str(CONFIG_SOURCE_ROOT),
        "good_sample_root": str(GOOD_SAMPLE_ROOT),
        "machine": "AUTO",
        "year": "AUTO",
        "month": "AUTO",
        "date_from": "2026-07-30",
        "date_to": "2026-07-30",
        "project": "AUTO",
        "auto_scan": get_auto_scan_runtime_info()
    })


@app.route("/api/progress")
def api_progress():
    # Safety: if a resume/scan worker thread has already finished but the
    # browser missed the final update, force the progress state to completed.
    global SCAN_THREAD
    state = get_progress_copy()
    try:
        if state.get("running") and SCAN_THREAD is not None and not SCAN_THREAD.is_alive():
            msg = state.get("message") or "Process completed."
            update_progress(
                running=False,
                done=True,
                percent=100,
                stage=state.get("stage") or "Completed",
                message=msg,
                completed_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                finished_ts=time.time(),
                eta_text="0 sec"
            )
            save_scan_status("COMPLETED", msg)
            state = get_progress_copy()
    except Exception as e:
        print("Progress safety check warning:", e)
    return jsonify(state)



@app.route("/api/manual_jemms_verify", methods=["POST"])
def api_manual_jemms_verify():
    """Manual offline JEMMS verification for TIS_NOT_FOUND rows.

    PASS copies images from the original source folder into False Call and only then
    marks the board as MANUAL_JEMMS_PASS. This function preserves all other CSV rows.
    """
    try:
        source_folder = (request.values.get("source_folder", "") or "").strip()
        decision = (request.values.get("decision", "") or "").strip().upper()
        verified_by = (request.values.get("verified_by", "") or "").strip()
        remark = (request.values.get("remark", "") or "").strip()

        if decision not in ["PASS", "FAIL"]:
            return jsonify({"status": "ERROR", "message": "Please select PASS or FAIL."}), 400
        if not source_folder:
            return jsonify({"status": "ERROR", "message": "Source folder is blank."}), 400
        if not verified_by:
            return jsonify({"status": "ERROR", "message": "Verified By is required for audit trail."}), 400

        all_rows = read_detail_rows()
        before_count = len(all_rows)
        source_key = normalize_source_key(source_folder)
        matched_index = None
        for i, row in enumerate(all_rows):
            if normalize_source_key(row.get("SourceFolder", "")) == source_key:
                matched_index = i
                break

        if matched_index is None:
            return jsonify({"status": "ERROR", "message": "CSV row not found for selected source folder."}), 404

        row = dict(all_rows[matched_index])
        final_status = str(row.get("FinalStatus", "") or "").strip().upper()
        if final_status not in ["TIS_NOT_FOUND", "MANUAL_JEMMS_FAIL"]:
            return jsonify({"status": "ERROR", "message": f"Manual JEMMS verify is only allowed for TIS_NOT_FOUND rows. Current status: {final_status}"}), 409

        parent = Path(row.get("SourceFolder", ""))
        if not parent.exists() or not parent.is_dir():
            return jsonify({"status": "ERROR", "message": f"Source folder not found: {parent}"}), 404

        machine = row.get("Machine", "") or get_machine_name_from_path(parent)
        project = row.get("Project", "") or "UNKNOWN"
        barcode = row.get("Barcode", "") or extract_barcode(parent.name)
        mes_serial = row.get("MESSerial", "") or barcode
        process_step = row.get("ProcessStep", "") or get_process_step(project)
        customer = row.get("CustomerName", "") or DEFAULT_CUSTOMER
        division = row.get("Division", "") or customer
        prefix = row.get("ProjectPrefix", "") or get_project_prefix(project)
        _, false_call_folder, true_call_folder = get_output_category_paths(machine, project)
        verified_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        manual_info = {
            "ManualVerify": decision,
            "ManualVerifiedBy": verified_by,
            "ManualVerifiedTime": verified_time,
            "ManualRemark": remark,
        }

        update_progress(
            stage="Manual JEMMS Verification",
            current_machine=machine,
            current_project=project,
            current_serial=mes_serial,
            current_folder=parent.name,
            current_folder_path=str(parent),
            image_current=0,
            image_total=0,
            message=f"Manual JEMMS {decision} started for {mes_serial}"
        )

        backup_path = backup_result_csv("manual_jemms")

        if decision == "PASS":
            source_project_folder, detected_project = find_project_folder(parent)
            if source_project_folder is None:
                copied_images = 0
                output_folder = str(parent)
                final_status_new = "MANUAL_JEMMS_PASS_NO_PROJECT_FOLDER"
                api_status = "ERROR"
                api_message = "Manual PASS saved, but project/component source folder was not found. Images not copied."
                http_code = 409
            else:
                copied_images = copy_component_images(source_project_folder, barcode, mes_serial, machine, project, FALSE_CALL_FOLDER_NAME)
                if copied_images is None:
                    copied_images = 0
                    final_status_new = "MANUAL_JEMMS_PASS_NO_COMPONENT_IMAGE_FOLDER"
                    output_folder = str(parent)
                    api_status = "ERROR"
                    api_message = "Manual PASS saved, but component image folder was not found. Images not copied."
                    http_code = 409
                else:
                    final_status_new = "MANUAL_JEMMS_PASS"
                    output_folder = str(false_call_folder)
                    api_status = "OK"
                    api_message = f"Manual JEMMS PASS saved. Images copied: {copied_images}"
                    http_code = 200

            new_row = make_row(
                verified_time, parent, machine, project, prefix, customer, division,
                barcode, mes_serial, process_step, "MANUAL_PASS", copied_images, output_folder,
                final_status_new, row.get("DateTimeStop", ""), row.get("FailureLabel", "-"),
                time_info={
                    "FolderCreationTime": row.get("FolderCreationTime", ""),
                    "TISStopTimeFull": row.get("TISStopTimeFull", ""),
                    "TimeDiffSec": row.get("TimeDiffSec", ""),
                    "TimeValidation": "MANUAL_JEMMS",
                    "TimeLimitSec": row.get("TimeLimitSec", str(get_tis_time_diff_limit_sec())),
                },
                manual_info=manual_info,
            )
        else:
            copied_images = 0
            new_row = make_row(
                verified_time, parent, machine, project, prefix, customer, division,
                barcode, mes_serial, process_step, "MANUAL_FAIL", 0, str(parent),
                "MANUAL_JEMMS_FAIL", row.get("DateTimeStop", ""), row.get("FailureLabel", "-"),
                time_info={
                    "FolderCreationTime": row.get("FolderCreationTime", ""),
                    "TISStopTimeFull": row.get("TISStopTimeFull", ""),
                    "TimeDiffSec": row.get("TimeDiffSec", ""),
                    "TimeValidation": "MANUAL_JEMMS_FAIL",
                    "TimeLimitSec": row.get("TimeLimitSec", str(get_tis_time_diff_limit_sec())),
                },
                manual_info=manual_info,
            )
            api_status = "OK"
            api_message = "Manual JEMMS FAIL saved. No images copied."
            http_code = 200

        all_rows[matched_index] = new_row
        write_detail_rows_exact(all_rows)
        after_count = len(read_detail_rows())
        summary = build_project_summary(read_detail_rows())
        update_progress(
            summary=summary,
            image_current=int(copied_images or 0),
            image_total=int(copied_images or 0),
            percent=100,
            stage="Manual JEMMS Completed",
            message=api_message
        )
        return jsonify({
            "status": api_status,
            "message": api_message,
            "row": new_row,
            "copied_images": copied_images,
            "rows_before": before_count,
            "rows_after": after_count,
            "backup": backup_path,
        }), http_code

    except Exception as e:
        print("Manual JEMMS verify error:", e)
        return jsonify({"status": "ERROR", "message": str(e)}), 500


@app.route("/api/open_folder")
def api_open_folder():
    folder_path = request.args.get("path", "").strip()
    if not folder_path:
        return jsonify({"status": "ERROR", "message": "Folder path is blank"}), 400

    folder = Path(folder_path)
    if not folder.exists() or not folder.is_dir():
        return jsonify({"status": "ERROR", "message": f"Folder not found: {folder_path}"}), 404

    try:
        os.startfile(str(folder))
        return jsonify({"status": "OK", "path": str(folder)})
    except Exception as e:
        return jsonify({"status": "ERROR", "message": str(e)}), 500


def clear_scan_cache_only():
    """Clear SourceMTime in every destination CSV without deleting dashboard data."""
    set_force_full_rescan_flag()
    total_cleared = 0

    for csv_path in get_all_result_csv_paths():
        csv_path = Path(csv_path)
        rows = read_csv_rows_from_path(csv_path)
        if not rows:
            continue

        headers = []
        for row in rows:
            for key in row.keys():
                if key and key not in headers:
                    headers.append(key)
        if "SourceMTime" not in headers:
            headers.append("SourceMTime")

        changed = 0
        for row in rows:
            if row.get("SourceMTime"):
                row["SourceMTime"] = ""
                changed += 1

        if changed:
            write_csv_rows_atomic(csv_path, headers, rows)
            total_cleared += changed
            print(f"CACHE CLEARED: {csv_path} | Rows: {changed}", flush=True)

    return total_cleared


@app.route("/api/clear_cache")
def api_clear_cache():
    if SCAN_THREAD and SCAN_THREAD.is_alive():
        return jsonify({"status": "ERROR", "message": "Scan is still running. Please wait until scan completes before clearing cache."}), 409

    cleared = clear_scan_cache_only()
    msg = f"Scan cache cleared. Next scan will perform a full re-read. Records reset: {cleared}"
    update_progress(
        running=False,
        done=True,
        error="",
        stage="Cache Cleared",
        message=msg,
        percent=0,
        eta_text="0 sec",
        elapsed_text="0 sec"
    )
    save_scan_status("IDLE", msg, {"percent": 0})
    return jsonify({"status": "OK", "cleared": cleared})



@app.route("/api/recheck_failed", methods=["GET", "POST"])
@app.route("/api/resume_all_projects", methods=["GET", "POST"])
@app.route("/api/resume_project", methods=["GET", "POST"])
def api_recheck_failed():
    """
    Start Resume All Projects / Resume Project.

    This route intentionally supports multiple endpoint names so older HTML
    versions will still work:
      - /api/recheck_failed
      - /api/resume_all_projects
      - /api/resume_project
    """
    global SCAN_THREAD
    try:
        state = get_progress_copy()
        if state.get("running") or (SCAN_THREAD and SCAN_THREAD.is_alive()):
            return jsonify({"status": "RUNNING", "message": "Scan/resume already running"}), 409

        args = request.args if request.method == "GET" else request.values
        project = normalize_auto_value(args.get("project"))
        machine = normalize_auto_value(args.get("machine"))
        source = normalize_auto_value(args.get("source"))

        save_scan_status("SCANNING", "Resume All Projects started", {"started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "completed_at": "", "percent": 0})
        SCAN_THREAD = threading.Thread(
            target=recheck_failed_worker,
            kwargs={"project_filter": project, "machine_filter": machine, "source_filter": source},
            daemon=True
        )
        SCAN_THREAD.start()
        return jsonify({
            "status": "OK",
            "message": "Resume failed rows started",
            "project": project or "ALL",
            "machine": machine or "ALL",
            "source": source or "ALL"
        })
    except Exception as e:
        print("Resume API start error:", e)
        return jsonify({"status": "ERROR", "message": f"Resume failed to start: {e}"}), 500


# Keep old blocking route for compatibility
@app.route("/api/scan")
def api_scan():
    rows = scan_folders()
    # Return full dashboard summary, not only the current manual project scan.
    summary = build_project_summary(read_detail_rows())
    return jsonify({
        "status": "OK",
        "source_root": str(SOURCE_ROOT),
        "scan_roots": [str(p) for p in SCAN_ROOTS],
        "selected_machine": SELECTED_MACHINE or "AUTO",
        "selected_year": SELECTED_YEAR or "AUTO",
        "selected_project": SELECTED_PROJECT or "ALL",
        "selected_month": SELECTED_MONTH or "AUTO",
        "good_sample_root": str(GOOD_SAMPLE_ROOT),
        "total_rows": len(rows),
        "summary": summary,
        "tis_rows": build_tis_process_rows(read_detail_rows(), limit=DEFAULT_TIS_PAGE_SIZE)
    })


@app.route("/api/scan_info")
def api_scan_info():
    return jsonify({"status": "OK", "scan_info": get_dashboard_scan_info()})


@app.route("/api/summary")
def api_summary():
    # Summary API intentionally does NOT return Live TIS rows.
    # Always return JSON. If CSV is being updated during auto scan, use last-good cache.
    try:
        rows = read_detail_rows()
        summary = build_project_summary(rows)
        return jsonify({
            "status": "OK",
            "source_root": str(SOURCE_ROOT),
            "scan_roots": [str(p) for p in SCAN_ROOTS],
            "selected_machine": SELECTED_MACHINE or "AUTO",
            "selected_year": SELECTED_YEAR or "AUTO",
            "selected_project": SELECTED_PROJECT or "ALL",
            "selected_month": SELECTED_MONTH or "AUTO",
            "good_sample_root": str(GOOD_SAMPLE_ROOT),
            "last_scan": get_progress_copy(),
            "scan_info": get_dashboard_scan_info(),
            "auto_scan": get_auto_scan_runtime_info(),
            "summary": summary,
            "tis_stats": build_tis_stats(rows),
            "using_cache": False
        })
    except Exception as e:
        print("/api/summary error:", e, flush=True)
        rows = list(LAST_GOOD_DETAIL_ROWS)
        try:
            summary = build_project_summary(rows) if rows else []
            tis_stats = build_tis_stats(rows) if rows else {"total": 0, "pass": 0, "fail": 0, "no_copy": 0, "invalid": 0, "images": 0, "pass_rate": 0, "actions": []}
        except Exception as e2:
            print("/api/summary cache fallback error:", e2, flush=True)
            summary = []
            tis_stats = {"total": 0, "pass": 0, "fail": 0, "no_copy": 0, "invalid": 0, "images": 0, "pass_rate": 0, "actions": []}
        return jsonify({
            "status": "WARNING",
            "message": f"Summary used last good data because CSV is busy or invalid: {e}",
            "source_root": str(SOURCE_ROOT),
            "scan_roots": [str(p) for p in SCAN_ROOTS],
            "selected_machine": SELECTED_MACHINE or "AUTO",
            "selected_year": SELECTED_YEAR or "AUTO",
            "selected_project": SELECTED_PROJECT or "ALL",
            "selected_month": SELECTED_MONTH or "AUTO",
            "good_sample_root": str(GOOD_SAMPLE_ROOT),
            "last_scan": get_progress_copy(),
            "scan_info": get_dashboard_scan_info(),
            "auto_scan": get_auto_scan_runtime_info(),
            "summary": summary,
            "tis_stats": tis_stats,
            "using_cache": True
        })


def classify_tis_action_for_filter(row):
    """Classify one Live TIS row exactly like the dashboard Action / Remark KPI."""
    action = str(row.get("Action", "") or row.get("FinalStatus", "")).upper()
    final_status = str(row.get("FinalStatus", "") or "").upper()
    tis = str(row.get("TISResult", "") or "").upper()

    if tis in ["PASS", "MANUAL PASS"] and "COPIED" in action:
        return "PASS + COPIED"
    if "INVALID_BARCODE" in action or "INVALID BARCODE" in action or "INVALID_BARCODE" in final_status:
        return "INVALID BARCODE"
    if "NO_COMPONENT" in action or "NO COMPONENT" in action or "NO_COMPONENT" in final_status:
        return "NO COPY (NO COMPONENT IMAGE)"
    if "TIS NOT PASS" in action or tis in ["FAIL", "FAILED", "F"]:
        return "TIS FAIL QTY"
    if "SKIP" in action or "CACHE" in action:
        return "SKIPPED / CACHED"
    return (row.get("Action") or row.get("FinalStatus") or "OTHER")[:45]


@app.route("/api/tis_rows")
def api_tis_rows():
    # Paginated Live TIS API. CSV keeps full history, browser receives only one page.
    # IMPORTANT: Always return JSON. If any row has bad/old CSV data, the browser must not receive Flask HTML error page.
    try:
        rows = read_detail_rows()
        try:
            page = max(1, int(request.args.get("page", "1") or 1))
        except Exception:
            page = 1
        try:
            page_size = max(1, min(int(request.args.get("page_size", str(DEFAULT_TIS_PAGE_SIZE)) or DEFAULT_TIS_PAGE_SIZE), MAX_TIS_PAGE_SIZE))
        except Exception:
            page_size = DEFAULT_TIS_PAGE_SIZE

        all_tis = build_tis_process_rows(rows, limit=None)

        # Server-side Action / Remark filter.
        # This is important because the browser only loads the latest 100/200 rows.
        action_filter = str(request.args.get("action", "") or "").strip().upper()
        if action_filter:
            all_tis = [r for r in all_tis if classify_tis_action_for_filter(r).upper() == action_filter]

        total = len(all_tis)
        start = (page - 1) * page_size
        end = start + page_size
        page_rows = all_tis[start:end]

        return jsonify({
            "status": "OK",
            "page": page,
            "page_size": page_size,
            "total": total,
            "has_more": end < total,
            "rows": page_rows,
            "stats": build_tis_stats(rows)
        })
    except Exception as e:
        print("/api/tis_rows error:", e, flush=True)
        # Return HTTP 200 with JSON so browser does not receive Flask HTML error page.
        # Try to keep last-good data visible during auto scan.
        try:
            cached_rows = list(LAST_GOOD_DETAIL_ROWS)
            page = max(1, int(request.args.get("page", "1") or 1))
            page_size = max(1, min(int(request.args.get("page_size", str(DEFAULT_TIS_PAGE_SIZE)) or DEFAULT_TIS_PAGE_SIZE), MAX_TIS_PAGE_SIZE))
            all_tis = build_tis_process_rows(cached_rows, limit=None) if cached_rows else []
            action_filter = str(request.args.get("action", "") or "").strip().upper()
            if action_filter:
                all_tis = [r for r in all_tis if classify_tis_action_for_filter(r).upper() == action_filter]
            total = len(all_tis)
            start = (page - 1) * page_size
            end = start + page_size
            return jsonify({
                "status": "WARNING",
                "message": f"Live TIS used last good data because CSV is busy or invalid: {e}",
                "page": page,
                "page_size": page_size,
                "total": total,
                "has_more": end < total,
                "rows": all_tis[start:end],
                "stats": build_tis_stats(cached_rows) if cached_rows else {"total": 0, "pass": 0, "fail": 0, "no_copy": 0, "invalid": 0, "images": 0, "pass_rate": 0, "actions": []},
                "using_cache": True
            })
        except Exception as e2:
            print("/api/tis_rows cache fallback error:", e2, flush=True)
            return jsonify({
                "status": "WARNING",
                "message": str(e),
                "page": 1,
                "page_size": DEFAULT_TIS_PAGE_SIZE,
                "total": 0,
                "has_more": False,
                "rows": [],
                "stats": {"total": 0, "pass": 0, "fail": 0, "no_copy": 0, "invalid": 0, "images": 0, "pass_rate": 0, "actions": []},
                "using_cache": True
            })


# =========================================================
# HTML DASHBOARD
# =========================================================
HTML = r'''
<!DOCTYPE html>
<html>
<head>
    <title>GOOD SAMPLE PROJECT DASHBOARD</title>
    <meta charset="utf-8">
    <style>
        body { margin:0; padding:20px; font-family:Arial,sans-serif; background:#f4f6f9; }
        h1 { margin:0; color:#111827; font-size:28px; }
        .subtitle { margin-top:5px; margin-bottom:18px; color:#6b7280; font-size:14px; }
        .control-panel { background:white; border-radius:14px; padding:14px; margin-bottom:14px; box-shadow:0 2px 8px rgba(0,0,0,0.08); }
        .control-grid { display:grid; grid-template-columns:2.2fr 1fr 0.7fr 0.9fr 1.5fr; gap:12px; align-items:end; }
        .ctrl-select { width:100%; box-sizing:border-box; padding:10px 12px; border:1px solid #cbd5e1; border-radius:8px; font-size:14px; font-weight:bold; background:white; }
        .ctrl-label { font-size:12px; color:#64748b; font-weight:bold; margin-bottom:6px; }
        .ctrl-input { width:100%; box-sizing:border-box; padding:10px 12px; border:1px solid #cbd5e1; border-radius:8px; font-size:14px; font-weight:bold; }
        .hint { margin-top:8px; color:#64748b; font-size:12px; }
        .topbar { display:flex; gap:10px; margin-bottom:18px; align-items:center; }
        button { padding:11px 18px; border:none; border-radius:8px; background:#2563eb; color:white; font-weight:bold; cursor:pointer; font-size:14px; }
        button:hover { background:#1d4ed8; }
        button:disabled { background:#9ca3af; cursor:not-allowed; }
.danger-btn { background:#dc2626; }
.danger-btn:hover { background:#b91c1c; }
.analytics-btn {
    background:linear-gradient(135deg,#0ea5e9,#2563eb);
    color:white;
    box-shadow:0 6px 16px rgba(37,99,235,.28);
    display:inline-flex;
    align-items:center;
    gap:7px;
}
.analytics-btn:hover {
    background:linear-gradient(135deg,#0284c7,#1d4ed8);
    transform:translateY(-1px);
    box-shadow:0 9px 22px rgba(37,99,235,.34);
}
        .last-update { color:#6b7280; margin-left:auto; padding:11px; font-size:13px; font-weight:bold; }
        .notice { display:none; margin-bottom:18px; padding:14px 18px; border-radius:10px; font-weight:bold; box-shadow:0 2px 8px rgba(0,0,0,0.08); }
        .notice.scanning { display:block; background:#dbeafe; color:#1e40af; border-left:7px solid #2563eb; }
        .notice.success { display:block; background:#dcfce7; color:#166534; border-left:7px solid #16a34a; }
        .notice.error { display:block; background:#fee2e2; color:#991b1b; border-left:7px solid #dc2626; }
        .progress-wrap { margin-top:12px; background:#bfdbfe; border-radius:999px; height:22px; overflow:hidden; }
        .progress-bar { height:22px; width:0%; background:#2563eb; color:white; font-size:13px; line-height:22px; text-align:center; transition:width .3s; }
        .progress-grid { display:grid; grid-template-columns:repeat(4,1fr); gap:8px; margin-top:12px; font-size:13px; color:#111827; }
        .progress-card { background:rgba(255,255,255,0.7); border-radius:8px; padding:8px; }
        .progress-label { color:#64748b; font-size:12px; font-weight:bold; }
        .progress-value { margin-top:4px; font-weight:bold; word-break:break-word; }
        .kpi-row { display:grid; grid-template-columns:repeat(5,1fr); gap:14px; margin-bottom:18px; }
        .kpi { background:white; border-radius:14px; padding:18px; box-shadow:0 2px 8px rgba(0,0,0,0.08); border-left:7px solid #2563eb; }
        .kpi.complete { border-left-color:#16a34a; }
        .kpi.incomplete { border-left-color:#dc2626; }
        .kpi.images { border-left-color:#7c3aed; }
        .kpi .label { color:#6b7280; font-size:13px; font-weight:bold; }
        .kpi .value { margin-top:8px; font-size:32px; font-weight:bold; color:#111827; }
        .scan-info-card { border-left-color:#0ea5e9; min-width:330px; }
        .scan-info-card.completed { border-left-color:#16a34a; }
        .scan-info-card.scanning { border-left-color:#2563eb; }
        .scan-info-card.error { border-left-color:#dc2626; }
        .scan-info-main { margin-top:6px; font-size:20px; font-weight:900; color:#111827; }
        .scan-info-sub { margin-top:4px; font-size:12px; color:#475569; line-height:1.45; font-weight:bold; }
        .scan-info-mini { margin-top:4px; font-size:11px; color:#64748b; line-height:1.35; }
        .table-box { background:white; border-radius:14px; padding:12px; box-shadow:0 2px 8px rgba(0,0,0,0.08); overflow:auto; max-height:760px; }
        table { border-collapse:collapse; width:100%; font-size:15px; }
        th { background:#111827; color:white; padding:13px; text-align:left; position:sticky; top:0; z-index:2; }
        td { padding:13px; border-bottom:1px solid #e5e7eb; vertical-align:top; }
        tr:hover { background:#f9fafb; }
        .serial { white-space:pre-line; line-height:1.7; font-family:Consolas,monospace; }
        .pass-line { color:#166534; font-weight:bold; }
        .fail-line { color:#991b1b; font-weight:bold; }
        .badge { padding:7px 12px; border-radius:999px; font-weight:bold; font-size:13px; display:inline-block; line-height:1.3; }
        .status-action-box { display:flex; flex-direction:column; gap:7px; align-items:flex-start; }
        .rerun-btn { border:none; border-radius:999px; padding:7px 12px; font-size:12px; font-weight:bold; cursor:pointer; background:#f97316; color:white; }
        .rerun-btn:hover { background:#ea580c; }
        .COMPLETE { background:#dcfce7; color:#166534; }
        .INCOMPLETE { background:#fee2e2; color:#991b1b; }
        .recoverable-text { font-weight:bold; color:#b45309; }
        .recoverable-btn { border:none; background:transparent; padding:0; margin:0; cursor:pointer; color:#b45309; font-weight:900; text-decoration:underline dotted; text-underline-offset:3px; font-size:inherit; }
        .recoverable-btn:hover { color:#92400e; }
        .recoverable-mini-badge { margin-top:2px; color:#b91c1c; font-size:10px; font-weight:900; line-height:1.1; }
        .recoverable-modal-backdrop { display:none; position:fixed; inset:0; background:rgba(15,23,42,.55); z-index:999998; align-items:center; justify-content:center; padding:24px; }
        .recoverable-modal-backdrop.show { display:flex; }
        .recoverable-modal { width:min(1280px, 96vw); max-height:86vh; background:white; color:#111827; border-radius:16px; box-shadow:0 24px 60px rgba(0,0,0,.38); overflow:hidden; display:flex; flex-direction:column; }
        .recoverable-modal-header { background:#111827; color:white; padding:14px 18px; display:flex; align-items:flex-start; justify-content:space-between; gap:12px; }
        .recoverable-modal-title { font-size:16px; font-weight:900; color:#fbbf24; }
        .recoverable-modal-subtitle { margin-top:3px; font-size:12px; color:#cbd5e1; line-height:1.35; }
        .recoverable-close-btn { border:none; background:#334155; color:white; border-radius:10px; padding:8px 11px; cursor:pointer; font-weight:900; }
        .recoverable-close-btn:hover { background:#475569; }
        .recoverable-modal-toolbar { padding:10px 14px; border-bottom:1px solid #e5e7eb; display:flex; align-items:center; gap:10px; flex-wrap:wrap; background:#f8fafc; }
        .recoverable-modal-toolbar input { min-width:260px; flex:1; max-width:520px; padding:10px 12px; border:1px solid #cbd5e1; border-radius:10px; font-weight:bold; }
        .recoverable-modal-count { font-size:12px; font-weight:900; color:#475569; }
        .recoverable-modal-body { overflow:auto; max-height:60vh; padding:0; overscroll-behavior:contain; }
        .recoverable-detail-table { width:100%; border-collapse:collapse; font-size:12px; }
        .recoverable-detail-table th { position:sticky; top:0; z-index:3; background:#0f172a; color:white; padding:10px; text-align:left; }
        .recoverable-detail-table td { padding:10px; border-bottom:1px solid #e5e7eb; vertical-align:top; }
        .recoverable-detail-table tr:hover { background:#f9fafb; }
        .recoverable-serial { font-family:Consolas, monospace; font-weight:900; color:#1e40af; word-break:break-word; }
        .recoverable-status { font-weight:900; }
        .recoverable-final { font-weight:900; color:#b45309; word-break:break-word; }
        .recoverable-folder { font-family:Consolas, monospace; color:#334155; word-break:break-word; }
        .manual-verify-box { display:flex; flex-direction:column; gap:6px; min-width:180px; }
        .manual-radio-row { display:flex; gap:10px; align-items:center; flex-wrap:wrap; font-size:11px; font-weight:900; color:#334155; }
        .manual-radio-row label { display:flex; gap:4px; align-items:center; cursor:pointer; }
        .manual-verify-btn { border:none; border-radius:999px; padding:4px 10px; font-size:11px; font-weight:900; cursor:pointer; background:#1d4ed8; color:white; width:auto; min-width:74px; align-self:flex-start; }
        .manual-copy-progress { display:none; margin-top:6px; padding:6px; border-radius:8px; background:#eff6ff; border:1px solid #bfdbfe; font-size:10px; color:#1e3a8a; }
        .manual-copy-bar-bg { height:7px; background:#dbeafe; border-radius:999px; overflow:hidden; margin:5px 0; }
        .manual-copy-bar-fill { height:100%; width:0%; background:#2563eb; border-radius:999px; transition:width .25s ease; }
        .manual-verify-btn:hover { background:#1e40af; }
        .manual-note { font-size:10px; color:#64748b; line-height:1.25; }
        .manual-header-wrap { display:flex; flex-direction:column; gap:3px; min-width:210px; }
        .manual-header-top { display:flex; align-items:center; justify-content:space-between; gap:8px; font-weight:900; }
        .manual-header-sub { font-size:10px; color:#cbd5e1; line-height:1.25; }
        .manual-header-enable-btn { border:none; border-radius:999px; padding:4px 11px; font-size:10px; font-weight:900; cursor:pointer; background:#2563eb; color:white; white-space:nowrap; box-shadow:0 2px 6px rgba(37,99,235,.35); }
        .manual-header-enable-btn:hover { background:#1d4ed8; }
        .manual-header-enable-btn.enabled { background:#16a34a; box-shadow:0 2px 6px rgba(22,163,74,.35); }
        .manual-header-enable-btn.disabled { background:#64748b; box-shadow:none; }
        .manual-disabled-box { padding:5px 0; color:#94a3b8; font-size:11px; line-height:1.35; }
        .manual-disabled-box b { color:#94a3b8; }
        .manual-verify-box.disabled { opacity:.55; filter:grayscale(.25); pointer-events:none; }
        .recoverable-datetime { font-family:Consolas, monospace; font-size:11px; line-height:1.55; color:#0f172a; white-space:nowrap; }
        .recoverable-datetime b.fdt { color:#2563eb; }
        .recoverable-datetime b.dts { color:#16a34a; }
        .complete-text { font-weight:bold; color:#111827; }
        .image-count { font-weight:bold; color:#7c3aed; }
.eta-cell { font-weight:bold; color:#0369a1; }
        .customer-text { font-weight:bold; color:#1e40af; }
        .folder-actions { display:flex; flex-wrap:wrap; gap:6px; align-items:center; }
        .open-folder-btn { border:none; border-radius:999px; padding:7px 10px; font-size:12px; font-weight:bold; cursor:pointer; background:#dcfce7; color:#166534; }
        .open-folder-btn.false { background:#fee2e2; color:#991b1b; }
        .open-folder-btn.true { background:#dbeafe; color:#1e40af; }
        .open-folder-btn:hover { filter:brightness(0.96); }
        .project-link { color:#1d4ed8; text-decoration:underline; cursor:pointer; font-weight:bold; }
        .section-title { margin:18px 0 8px 0; font-size:18px; font-weight:bold; color:#111827; }
        .section-subtitle { margin:0 0 10px 0; font-size:12px; color:#64748b; }
        .split-layout { display:grid; grid-template-columns: 47% 53%; gap:14px; align-items:start; margin-top:8px; }
        .panel-card { background:white; border-radius:14px; box-shadow:0 2px 8px rgba(0,0,0,0.08); overflow:hidden; }
        .panel-header { padding:12px 14px; background:#f8fafc; border-bottom:1px solid #e5e7eb; }
        .panel-title { font-size:16px; font-weight:bold; color:#111827; }
        .panel-subtitle { margin-top:4px; font-size:12px; color:#64748b; line-height:1.35; }
        .panel-body { padding:10px; }
        .summary-table-box { overflow:auto; max-height:720px; }
        .tis-table-box { overflow:auto; max-height:720px; }
        .summary-table-box table, .tis-table-box table { font-size:12px; }
        .summary-table-box th, .summary-table-box td, .tis-table-box th, .tis-table-box td { padding:8px; }
        .summary-table-box .serial { max-width:320px; }
        .tis-table-box .small-path { max-width:360px; }
.compact-folder { cursor:pointer; color:#111827; font-weight:bold; white-space:normal; word-break:break-word; line-height:1.25; }
.compact-folder:hover { color:#2563eb; text-decoration:underline; }
.dt-cell { white-space:nowrap; line-height:1.45; font-size:12px; color:#111827; }
        .tis-table-box { background:white; border-radius:14px; padding:12px; box-shadow:0 2px 8px rgba(0,0,0,0.08); overflow:auto; max-height:520px; margin-top:18px; }

        .filter-panel { background:#f8fafc; border:1px solid #e5e7eb; border-radius:12px; padding:10px; margin-bottom:10px; }
        .filter-title { font-size:13px; font-weight:bold; color:#111827; margin-bottom:8px; }
        .filter-grid { display:grid; grid-template-columns: 130px 140px 160px 1fr 120px; gap:10px; align-items:end; }
        .filter-label { font-size:11px; color:#64748b; font-weight:bold; margin-bottom:5px; }
        .filter-input, .filter-select { width:100%; box-sizing:border-box; padding:8px 10px; border:1px solid #cbd5e1; border-radius:8px; font-size:12px; font-weight:bold; background:white; }
        .filter-btn { padding:9px 12px; border:none; border-radius:8px; background:#64748b; color:white; font-size:12px; font-weight:bold; cursor:pointer; }
        .filter-btn:hover { background:#475569; }
        .filter-count { margin-top:8px; font-size:12px; color:#334155; font-weight:bold; }
        @media (max-width: 900px) { .filter-grid { grid-template-columns: 1fr; } }
        @media (max-width: 1300px) { .split-layout { grid-template-columns:1fr; } .summary-table-box, .tis-table-box { max-height:520px; } }
        .tis-pass { color:#166534; font-weight:bold; }
        .tis-fail { color:#991b1b; font-weight:bold; }
        .tis-warning { color:#92400e; font-weight:bold; }
        .small-path { font-family:Consolas, monospace; font-size:12px; color:#334155; word-break:break-all; }
        .folder-name { font-family:Consolas, monospace; font-size:12px; color:#111827; font-weight:bold; word-break:break-all; }
        .status-chip { padding:5px 9px; border-radius:999px; font-size:12px; font-weight:bold; display:inline-block; }
        .status-complete { background:#dcfce7; color:#166534; }
        .status-incomplete { background:#fee2e2; color:#991b1b; }

        .tis-stat-layout { display:grid; grid-template-columns: 220px 1fr; gap:12px; align-items:center; background:#f8fafc; border:1px solid #e5e7eb; border-radius:12px; padding:10px; margin-bottom:10px; }
        .tis-donut-wrap { display:flex; align-items:center; justify-content:center; }
        .tis-donut { width:150px; height:150px; border-radius:50%; background:conic-gradient(#22c55e 0deg, #e5e7eb 0deg 360deg); position:relative; box-shadow: inset 0 0 0 1px rgba(0,0,0,0.05); }
        .tis-donut::after { content:""; position:absolute; inset:34px; background:#f8fafc; border-radius:50%; box-shadow:0 0 0 1px #e5e7eb; }
        .tis-donut-center { position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; z-index:1; font-weight:bold; color:#111827; }
        .tis-donut-center .big { font-size:24px; line-height:1; }
        .tis-donut-center .small { margin-top:5px; font-size:11px; color:#64748b; text-align:center; }
        .tis-stat-grid { display:grid; grid-template-columns:repeat(6, minmax(110px, 1fr)); gap:8px; }
        .tis-stat-card { background:white; border-radius:10px; padding:9px 10px; border-left:5px solid #94a3b8; box-shadow:0 1px 4px rgba(0,0,0,0.05); }
        .tis-stat-card.pass { border-left-color:#16a34a; }
        .tis-stat-card.fail { border-left-color:#dc2626; }
        .tis-stat-card.warn { border-left-color:#f59e0b; }
        .tis-stat-card.copy { border-left-color:#7c3aed; }
        .tis-stat-card.invalid { border-left-color:#9333ea; }
        .tis-stat-card .label { color:#64748b; font-size:11px; font-weight:bold; }
        .tis-stat-card .num { margin-top:4px; font-size:20px; font-weight:bold; color:#111827; }
        .action-analysis-box { margin-top:10px; background:white; border:1px solid #e5e7eb; border-radius:12px; padding:10px; }
        .action-analysis-title { font-size:12px; font-weight:bold; color:#111827; margin-bottom:8px; display:flex; justify-content:space-between; align-items:center; gap:8px; }
        .action-analysis-title span { color:#64748b; font-size:11px; }
        .action-analysis-table { width:100%; border-collapse:collapse; font-size:12px; }
        .action-analysis-table th { position:static; background:#334155; color:white; padding:7px; font-size:11px; }
        .action-analysis-table td { padding:7px; border-bottom:1px solid #e5e7eb; vertical-align:middle; }
        .action-analysis-table tr:hover { background:#f8fafc; cursor:pointer; }
        .action-bar-bg { height:9px; border-radius:999px; background:#e5e7eb; overflow:hidden; min-width:90px; }
        .action-bar-fill { height:100%; border-radius:999px; background:#64748b; }
        .action-badge { display:inline-block; padding:4px 8px; border-radius:999px; font-weight:bold; font-size:11px; }
        .action-pass { background:#dcfce7; color:#166534; }
        .action-fail { background:#fee2e2; color:#991b1b; }
        .action-warn { background:#fef3c7; color:#92400e; }
        .action-invalid { background:#f3e8ff; color:#6b21a8; }
        .action-other { background:#e2e8f0; color:#334155; }
        .auto-scan-panel { background:white; border:1px solid #dbeafe; border-radius:16px; padding:14px 16px; margin:12px 0; box-shadow:0 2px 10px rgba(15,23,42,0.07); }
        .auto-scan-panel.off { background:#f8fafc; }
        .auto-scan-header { display:grid; grid-template-columns: 1fr auto; gap:14px; align-items:start; }
        .auto-title-wrap { display:flex; gap:10px; align-items:flex-start; }
        .auto-title-icon { width:34px; height:34px; border-radius:999px; background:#dcfce7; color:#166534; display:flex; align-items:center; justify-content:center; font-weight:900; font-size:17px; flex:0 0 auto; }
        .auto-scan-panel.off .auto-title-icon { background:#e2e8f0; color:#64748b; }
        .auto-scan-title { font-size:16px; font-weight:900; color:#0f172a; letter-spacing:.2px; }
        .auto-scan-sub { font-size:12px; color:#64748b; margin-top:3px; line-height:1.35; max-width:720px; }
        .auto-top-cards { display:grid; grid-template-columns:120px 170px 190px 135px; gap:8px; align-items:stretch; }
        .auto-top-card { background:white; border:1px solid #e2e8f0; border-radius:12px; padding:9px 11px; min-height:54px; box-shadow:0 1px 4px rgba(15,23,42,.04); }
        .auto-scan-panel.off .auto-top-card { background:#f1f5f9; color:#64748b; }
        .auto-top-label { font-size:10px; font-weight:900; color:#64748b; letter-spacing:.4px; text-transform:uppercase; }
        .auto-top-value { margin-top:5px; font-size:16px; font-weight:900; color:#0f172a; line-height:1.1; }
        .auto-top-small { margin-top:3px; font-size:11px; color:#64748b; font-weight:bold; line-height:1.2; }
        .auto-status-value.on { color:#16a34a; }
        .auto-status-value.off { color:#dc2626; }
        .auto-remaining-value { color:#16a34a; letter-spacing:1px; }
        .auto-scan-grid { display:grid; grid-template-columns: 150px 150px 130px 1fr 150px 235px; gap:10px; align-items:end; margin-top:14px; }
        .auto-scan-label { font-size:11px; color:#475569; font-weight:900; margin-bottom:6px; letter-spacing:.25px; }
        .auto-scan-input, .auto-scan-select { width:100%; box-sizing:border-box; padding:10px 11px; border:1px solid #cbd5e1; border-radius:9px; font-size:12px; font-weight:800; background:white; color:#0f172a; }
        .auto-scan-panel.off .auto-scan-input, .auto-scan-panel.off .auto-scan-select, .auto-scan-panel.off .auto-mode-box { background:#f1f5f9 !important; color:#94a3b8; border-color:#e2e8f0; cursor:not-allowed; }
        .auto-toggle-btn { border:none; border-radius:999px; padding:10px 16px; font-weight:900; cursor:pointer; color:white; background:#64748b; min-width:105px; }
        .auto-toggle-btn.on { background:#16a34a; }
        .auto-toggle-btn.off { background:#dc2626; }
        .auto-scan-actions { display:flex; gap:8px; flex-wrap:wrap; align-items:center; justify-content:flex-end; }
        .auto-mini-btn { padding:10px 12px; border:none; border-radius:9px; background:#2563eb; color:white; font-size:12px; font-weight:900; cursor:pointer; white-space:nowrap; }
        .auto-mini-btn.secondary { background:#64748b; }
        .auto-scan-panel.off .auto-mini-btn.secondary { background:#94a3b8; cursor:not-allowed; opacity:.75; }
        .auto-server-box { margin-top:14px; border:1px solid #e2e8f0; border-radius:13px; overflow:hidden; background:#ffffff; position:relative; transition:box-shadow .3s ease, border-color .3s ease, background .3s ease; }
        .auto-server-box.live-running {
            border:2px solid transparent;
            background:
                linear-gradient(#ffffff, #ffffff) padding-box,
                linear-gradient(90deg, #2563eb, #38bdf8, #1d4ed8, #60a5fa, #2563eb) border-box;
            background-size:100% 100%, 320% 320%;
            animation:autoLiveBorderMove 1.7s linear infinite;
            box-shadow:0 0 0 1px rgba(37,99,235,.18), 0 0 22px rgba(37,99,235,.35);
        }
        .auto-server-box.live-completed {
            border:2px solid #16a34a;
            box-shadow:0 0 0 1px rgba(22,163,74,.18), 0 0 16px rgba(22,163,74,.22);
        }
        .auto-server-box.live-error {
            border:2px solid #dc2626;
            box-shadow:0 0 0 1px rgba(220,38,38,.18), 0 0 16px rgba(220,38,38,.22);
        }
        @keyframes autoLiveBorderMove {
            0% { background-position:0 0, 0% 50%; }
            100% { background-position:0 0, 320% 50%; }
        }
        .auto-live-badge {
            display:none;
            align-items:center;
            gap:6px;
            padding:4px 9px;
            border-radius:999px;
            font-size:11px;
            font-weight:900;
            letter-spacing:.3px;
            background:#2563eb;
            color:white;
            box-shadow:0 0 12px rgba(37,99,235,.35);
        }
        .auto-server-box.live-running .auto-live-badge { display:inline-flex; animation:autoLivePulse 1s ease-in-out infinite alternate; }
        .auto-server-box.live-completed .auto-live-badge { display:inline-flex; background:#16a34a; }
        .auto-server-box.live-error .auto-live-badge { display:inline-flex; background:#dc2626; }
        @keyframes autoLivePulse { from { opacity:.72; transform:scale(.98); } to { opacity:1; transform:scale(1.03); } }
        .auto-server-head { display:flex; align-items:center; justify-content:space-between; gap:10px; padding:10px 12px; background:#f8fafc; border-bottom:1px solid #e2e8f0; }
        .auto-server-title { font-size:13px; color:#0f172a; font-weight:900; letter-spacing:.2px; }
        .auto-server-sub { font-size:11px; color:#64748b; font-weight:bold; }
        .auto-server-table { width:100%; border-collapse:collapse; font-size:12px; }
        .auto-server-table th { position:static; background:#f8fafc; color:#334155; padding:9px 10px; font-size:11px; border-bottom:1px solid #e2e8f0; }
        .auto-server-table td { padding:9px 10px; border-bottom:1px solid #e2e8f0; vertical-align:middle; }
        .auto-server-table tr:last-child td { border-bottom:none; }
        .auto-server-path { font-family:Consolas, monospace; color:#0f172a; font-weight:800; word-break:break-all; }
        .auto-server-machine { color:#1e3a8a; font-weight:900; }
        .auto-progress-track { height:14px; min-width:120px; background:#e5e7eb; border-radius:999px; overflow:hidden; position:relative; }
        .auto-progress-fill { height:100%; width:0%; border-radius:999px; background:#2563eb; transition:width .3s; position:relative; overflow:hidden; }
        .auto-progress-fill.running::after {
            content:"";
            position:absolute;
            inset:0;
            background:linear-gradient(90deg, transparent, rgba(255,255,255,.75), transparent);
            animation:autoProgressShine 1.1s linear infinite;
            transform:translateX(-100%);
        }
        @keyframes autoProgressShine { to { transform:translateX(100%); } }
        .auto-progress-fill.done { background:#16a34a; }
        .auto-progress-text { font-size:11px; font-weight:900; color:#334155; margin-top:3px; text-align:right; }
        .auto-status-chip { display:inline-flex; align-items:center; gap:6px; padding:5px 8px; border-radius:999px; font-size:11px; font-weight:900; }
        .auto-status-ready { background:#e0f2fe; color:#075985; }
        .auto-status-disabled { background:#e2e8f0; color:#64748b; }
        .auto-status-running { background:#dbeafe; color:#1d4ed8; }
        .auto-status-completed { background:#dcfce7; color:#166534; }
        .auto-status-pending { background:#fef3c7; color:#92400e; }
        .auto-status-error { background:#fee2e2; color:#991b1b; }
        .auto-spin { width:10px; height:10px; border:2px solid currentColor; border-top-color:transparent; border-radius:50%; display:inline-block; animation:autoSpin .9s linear infinite; }
        @keyframes autoSpin { to { transform:rotate(360deg); } }
        @media (max-width: 1400px) { .auto-scan-header { grid-template-columns:1fr; } .auto-top-cards { grid-template-columns:repeat(2, minmax(120px, 1fr)); } .auto-scan-grid { grid-template-columns:repeat(2,1fr); } }
        @media (max-width: 1000px) { .auto-scan-grid { grid-template-columns:1fr; } .auto-top-cards { grid-template-columns:1fr; } }
        @media (max-width: 900px) { .tis-stat-layout { grid-template-columns:1fr; } .tis-stat-grid { grid-template-columns:repeat(2,1fr); } }

        .dashboard-load-panel { margin:10px 8px 12px; padding:12px 14px; background:#ffffff; border:1px solid #dbe4f0; border-radius:12px; box-shadow:0 3px 12px rgba(15,23,42,.07); }
        .dashboard-load-top { display:flex; justify-content:space-between; align-items:center; gap:12px; margin-bottom:7px; }
        .dashboard-load-title { font-size:12px; font-weight:900; color:#0f172a; }
        .dashboard-load-percent { font-size:13px; font-weight:900; color:#1d4ed8; min-width:42px; text-align:right; }
        .dashboard-load-track { height:12px; background:#e5e7eb; border-radius:999px; overflow:hidden; }
        .dashboard-load-fill { width:0%; height:100%; background:linear-gradient(90deg,#2563eb,#06b6d4); border-radius:999px; transition:width .25s ease; position:relative; overflow:hidden; }
        .dashboard-load-fill.running::after { content:""; position:absolute; inset:0; background:linear-gradient(90deg,transparent,rgba(255,255,255,.75),transparent); animation:autoProgressShine 1.1s linear infinite; transform:translateX(-100%); }
        .dashboard-load-fill.ready { background:linear-gradient(90deg,#16a34a,#22c55e); }
        .dashboard-load-status { margin-top:7px; display:flex; justify-content:space-between; gap:12px; font-size:11px; color:#475569; font-weight:700; }
    </style>
</head>
<body>

<h1>GOOD SAMPLE PROJECT DASHBOARD</h1>
<div class="subtitle">
    Target: 10 PASS boards per project | Output: GOOD_SAMPLE\Project\False Call / True Call
</div>

<div class="dashboard-load-panel" id="dashboardLoadPanel">
    <div class="dashboard-load-top">
        <div class="dashboard-load-title" id="dashboardLoadTitle">Loading dashboard data...</div>
        <div class="dashboard-load-percent" id="dashboardLoadPercent">0%</div>
    </div>
    <div class="dashboard-load-track"><div class="dashboard-load-fill running" id="dashboardLoadFill"></div></div>
    <div class="dashboard-load-status">
        <span id="dashboardLoadStatus">Preparing dashboard...</span>
        <span id="dashboardLoadDetail">Please wait</span>
    </div>
</div>

<div class="control-panel">
    <div class="control-grid">
        <div>
            <div class="ctrl-label">SOURCE FOLDER</div>
            <input class="ctrl-input" id="sourceRoot" placeholder="C:\DashBoards_Python\Good_Sample_AI\AOITITLEIMAGES">
        </div>
        <div>
            <div class="ctrl-label">MACHINE NAME</div>
            <input class="ctrl-input" id="machineName" placeholder="AUTO">
        </div>
        <div>
            <div class="ctrl-label">YEAR</div>
            <input class="ctrl-input" id="yearValue" placeholder="AUTO">
        </div>
        <div>
            <div class="ctrl-label">DATE MODIFIED FROM</div>
            <input class="ctrl-input" type="date" id="dateFromValue">
        </div>
        <div>
            <div class="ctrl-label">DATE MODIFIED TO</div>
            <input class="ctrl-input" type="date" id="dateToValue">
        </div>
        <div>
            <div class="ctrl-label">PROJECT NAME OPTIONAL</div>
            <input class="ctrl-input" id="projectName" placeholder="AUTO">
        </div>
    </div>
    <div class="hint">Leave Date From and Date To blank for AUTO (latest Date Modified first). Enter a custom inclusive date range to scan only folders whose Windows Date Modified is inside that range. Enter base project like LM-810-028295-172-D to include both -T and -B.</div>
</div>

<div class="auto-scan-panel off" id="autoScanPanel">
    <div class="auto-scan-header">
        <div class="auto-title-wrap">
            <div class="auto-title-icon">⚙</div>
            <div>
                <div class="auto-scan-title">AUTO DAILY SCAN TIMER</div>
                <div class="auto-scan-sub" id="autoScanSubText">Default OFF. When ON, server auto scans configured AOI sources daily. Manual Run Scan / Resume still works when auto scan is OFF.</div>
            </div>
        </div>
        <div class="auto-top-cards">
            <div class="auto-top-card">
                <div class="auto-top-label">AUTO SET</div>
                <div class="auto-top-value auto-status-value off" id="autoStatusCard">OFF</div>
                <div class="auto-top-small" id="autoStatusSmall">Controls disabled</div>
            </div>
            <div class="auto-top-card" id="autoRemainingCard">
                <div class="auto-top-label">TIME REMAINING</div>
                <div class="auto-top-value auto-remaining-value" id="autoRemainingValue">--:--:--</div>
                <div class="auto-top-small">Until next auto scan</div>
            </div>
            <div class="auto-top-card">
                <div class="auto-top-label">NEXT RUN / TEST RUN</div>
                <div class="auto-top-value" id="autoNextRunCard">-</div>
                <div class="auto-top-small" id="autoScanDateCard">Mode: - | Scan Date: -</div>
            </div>
            <div class="auto-top-card">
                <div class="auto-top-label">AUTO TARGETS</div>
                <div class="auto-top-value" id="autoTargetCountCard">0</div>
                <div class="auto-top-small">Configured server(s)</div>
            </div>
        </div>
    </div>
    <div class="auto-scan-grid">
        <div>
            <div class="auto-scan-label">RUN TIME</div>
            <input class="auto-scan-input auto-edit-field" id="autoRunTime" type="time" value="00:10">
        </div>
        <div>
            <div class="auto-scan-label">SCAN DATE</div>
            <select class="auto-scan-select auto-edit-field" id="autoScanOffset">
                <option value="-1">Yesterday</option>
                <option value="0">Today (Testing)</option>
            </select>
        </div>
        <div>
            <div class="auto-scan-label">PROJECT</div>
            <input class="auto-scan-input auto-edit-field" id="autoProject" value="AUTO">
        </div>
        <div>
            <div class="auto-scan-label">AUTO TARGETS (SERVERS)</div>
            <input class="auto-scan-input" id="autoTargets" readonly value="Loading Config.ini [AutoSet]...">
        </div>
        <div>
            <div class="auto-scan-label">MODE</div>
            <div class="auto-scan-input auto-mode-box" id="autoModeBox" style="background:#eef2ff;">Year/Month Auto</div>
        </div>
        <div class="auto-scan-actions">
            <button id="autoToggleBtn" class="auto-toggle-btn off" onclick="toggleAutoScan()">AUTO: OFF</button>
            <button id="autoSaveBtn" class="auto-mini-btn secondary" onclick="saveAutoScanSettings()">Save Auto Setting</button>
            <button id="autoTestBtn" class="auto-mini-btn" onclick="runAutoScanNow()">Run Auto Scan Now</button>
        </div>
    </div>
    <div class="auto-server-box">
        <div class="auto-server-head">
            <div>
                <div style="display:flex; align-items:center; gap:9px; flex-wrap:wrap;">
                    <span class="auto-live-badge" id="autoLiveBadge">● LIVE</span>
                    <div class="auto-server-title">AUTOSET SERVER STATUS</div>
                </div>
                <div class="auto-server-sub" id="autoServerSubtitle">Read from Config.ini [AutoSet]</div>
            </div>
            <div class="auto-server-sub" id="autoLastAutoText">Last Auto: -</div>
        </div>
        <table class="auto-server-table">
            <thead>
                <tr>
                    <th style="width:45px;">#</th>
                    <th>SOURCE PATH</th>
                    <th style="width:150px;">MACHINE / STATION</th>
                    <th style="width:190px;">PROGRESS</th>
                    <th style="width:145px;">STATUS</th>
                    <th style="width:165px;">LAST UPDATED</th>
                </tr>
            </thead>
            <tbody id="autoServerTbody">
                <tr><td colspan="6" style="text-align:center; color:#64748b; padding:18px;">Loading AutoSet server status...</td></tr>
            </tbody>
        </table>
    </div>
</div>

<div class="topbar">
    <button id="scanBtn" onclick="runScan()">Run Scan</button>
    <button id="refreshBtn" onclick="refreshToAuto()">Refresh</button>
    <button id="recheckFailedBtn" onclick="recheckFailedRows()">Resume All Projects</button>
    <button id="analyticsBtn" class="analytics-btn" onclick="openAnalyticsDashboard()" title="Open Management Analytics Dashboard">📊 Analytics</button>
    <button id="clearCacheBtn" class="danger-btn" onclick="clearCache()">Clear Cache</button>
    <div class="last-update" id="lastUpdate">Last Update: -</div>
</div>

<div id="notice" class="notice"></div>

<div class="kpi-row">
    <div class="kpi"><div class="label">TOTAL PROJECT</div><div class="value" id="totalProject">0</div></div>
    <div class="kpi complete"><div class="label">COMPLETE PROJECT</div><div class="value" id="completeProject">0</div></div>
    <div class="kpi incomplete"><div class="label">INCOMPLETE PROJECT</div><div class="value" id="incompleteProject">0</div></div>
    <div class="kpi images"><div class="label">TOTAL IMAGES</div><div class="value" id="totalImages">0</div></div>
    <div class="kpi"><div class="label">SCAN TIME</div><div class="value" id="scanTime">0 min</div></div>
    <div class="kpi"><div class="label">ETA</div><div class="value" id="etaTime">-</div></div>
    <div class="kpi scan-info-card" id="scanInfoCard">
        <div class="label">SCAN INFORMATION</div>
        <div class="scan-info-main" id="scanInfoStatus">Last Scan: -</div>
        <div class="scan-info-sub" id="scanInfoTime">-</div>
        <div class="scan-info-mini" id="scanInfoDetail">-</div>
    </div>
</div>

<div class="split-layout">
    <div class="panel-card">
        <div class="panel-header">
            <div class="panel-title">PROJECT SUMMARY</div>
            <div class="panel-subtitle">One row per project. Complete status updates board-by-board from saved CSV progress.</div>
        </div>
        <div class="panel-body">
            <div class="filter-panel">
                <div class="filter-title">FILTER PROJECT SUMMARY</div>
                <div class="filter-grid">
                    <div>
                        <div class="filter-label">STATUS</div>
                        <select class="filter-select" id="filterStatus" onchange="applySummaryFilters()">
                            <option value="ALL">All</option>
                            <option value="COMPLETE">Complete</option>
                            <option value="INCOMPLETE">Incomplete</option>
                        </select>
                    </div>
                    <div>
                        <div class="filter-label">MACHINE</div>
                        <select class="filter-select" id="filterMachine" onchange="applySummaryFilters()">
                            <option value="ALL">All</option>
                        </select>
                    </div>
                    <div>
                        <div class="filter-label">SOURCE</div>
                        <select class="filter-select" id="filterSource" onchange="applySummaryFilters()">
                            <option value="ALL">All</option>
                        </select>
                    </div>
                    <div>
                        <div class="filter-label">PROJECT NAME</div>
                        <input class="filter-input" id="filterProject" placeholder="Search project name..." oninput="applySummaryFilters()">
                    </div>
                    <div>
                        <button class="filter-btn" onclick="resetSummaryFilters()">Reset Filter</button>
                    </div>
                </div>
                <div class="filter-count" id="filterCount">Showing 0 project(s)</div>
            </div>
            <div class="summary-table-box">
                <table>
                    <thead>
                        <tr>
                            <th style="width:45px;">NO</th>
                            <th style="width:95px;">MACHINE</th>
                            <th style="width:220px;">PROJECT</th>
                            <th style="width:110px;">CUSTOMER</th>
                            <th style="width:105px;">SOURCE</th>
                            <th style="width:90px;">COMPLETE</th>
                            <th style="width:105px;">RECOVERABLE</th>
                            <th style="width:105px;">IMAGES</th>
                            <th style="width:80px;">ETA</th>
                            <th>SERIAL</th>
                            <th style="width:190px;">STATUS</th>
                        </tr>
                    </thead>
                    <tbody id="tbody"></tbody>
                </table>
            </div>
        </div>
    </div>

    <div class="panel-card">
        <div class="panel-header">
            <div class="panel-title">LIVE TIS PROCESS CHECK</div>
            <div class="panel-subtitle">Every report folder / serial checked by MES-TIS. New rows appear here while scanning, so you can see the process live.</div>
        </div>
        <div class="panel-body">
            <div class="tis-stat-layout">
                <div class="tis-donut-wrap">
                    <div class="tis-donut" id="tisDonut">
                        <div class="tis-donut-center">
                            <div class="big" id="tisDonutPct">0%</div>
                            <div class="small">TIS PASS RATE</div>
                        </div>
                    </div>
                </div>
                <div>
                    <div class="tis-stat-grid">
                        <div class="tis-stat-card"><div class="label">TOTAL CHECKED</div><div class="num" id="tisTotalQty">0</div></div>
                        <div class="tis-stat-card pass"><div class="label">TIS PASS</div><div class="num" id="tisPassQty">0</div></div>
                        <div class="tis-stat-card fail"><div class="label">TIS FAIL QTY</div><div class="num" id="tisFailQty">0</div></div>
                        <div class="tis-stat-card warn"><div class="label">NO COPY (NO COMPONENT IMAGE)</div><div class="num" id="tisNoCopyQty">0</div></div>
                        <div class="tis-stat-card invalid"><div class="label">INVALID BARCODE QTY</div><div class="num" id="tisInvalidQty">0</div></div>
                        <div class="tis-stat-card copy"><div class="label">IMAGES COPIED</div><div class="num" id="tisImageQty">0</div></div>
                    </div>
                    <div class="action-analysis-box">
                        <div class="action-analysis-title">ACTION / REMARK ANALYSIS <span>Click row to filter Live TIS Process</span></div>
                        <table class="action-analysis-table">
                            <thead>
                                <tr>
                                    <th style="width:42%;">ACTION / REMARK</th>
                                    <th style="width:70px;">QTY</th>
                                    <th style="width:70px;">%</th>
                                    <th>BAR</th>
                                </tr>
                            </thead>
                            <tbody id="actionRemarkTbody">
                                <tr><td colspan="4" style="text-align:center; color:#64748b;">No action / remark yet</td></tr>
                            </tbody>
                        </table>
                    </div>
                </div>
            </div>
            <div style="display:flex; gap:8px; align-items:center; justify-content:space-between; margin:10px 0;">
                <div id="tisPageInfo" style="font-size:12px; color:#334155; font-weight:bold;">Live TIS rows not loaded yet.</div>
                <div style="display:flex; gap:8px;">
                    <button type="button" onclick="reloadLatestTisRows()" style="padding:8px 12px; font-size:12px;">Show Latest 100</button>
                    <button type="button" id="showMoreTisBtn" onclick="showMoreTisRows()" style="padding:8px 12px; font-size:12px; display:none;">Show More</button>
                </div>
            </div>
            <div class="tis-table-box" id="tisTableBox">
                <table>
                    <thead>
                        <tr>
                            <th style="width:40px;">NO</th>
                            <th style="width:95px;">MACHINE</th>
                            <th style="width:190px;">PROJECT</th>
                            <th style="width:105px;">CUSTOMER</th>
                            <th style="width:135px;">REPORT FOLDER</th>
                            <th style="width:210px;">SERIAL SENT TO TIS</th>
                            <th style="width:90px;">PROCESS</th>
                            <th style="width:130px;">DATE/TIME</th>
                            <th style="width:95px;">FAILURE LABEL</th>
                            <th style="width:70px;">TIS</th>
                            <th style="width:105px;">BOARD</th>
                            <th style="width:80px;">IMAGES</th>
                            <th>ACTION / REMARK</th>
                        </tr>
                    </thead>
                    <tbody id="tisTbody"></tbody>
                </table>
            </div>
        </div>
    </div>
</div></div>

<!-- Recoverable Details Modal -->
<div id="recoverableModalBackdrop" class="recoverable-modal-backdrop" onclick="closeRecoverableModal(event)">
    <div class="recoverable-modal" onclick="event.stopPropagation()">
        <div class="recoverable-modal-header">
            <div>
                <div class="recoverable-modal-title">Recoverable Board Detail</div>
                <div class="recoverable-modal-subtitle" id="recoverableModalSubtitle">-</div>
            </div>
            <button type="button" class="recoverable-close-btn" onclick="closeRecoverableModal()">Close ✕</button>
        </div>
        <div class="recoverable-modal-toolbar">
            <input id="recoverableSearchInput" type="text" placeholder="Search serial / FinalStatus / folder..." oninput="renderRecoverableModalTable()">
            <div class="recoverable-modal-count" id="recoverableModalCount">0 board(s)</div>
        </div>
        <div class="recoverable-modal-body" id="recoverableModalBody">
            <table class="recoverable-detail-table">
                <thead>
                    <tr>
                        <th style="width:50px;">NO</th>
                        <th>SERIAL</th>
                        <th style="width:90px;">TEST STATUS</th>
                        <th>FINAL STATUS</th>
                        <th style="width:115px;">PROCESS</th>
                        <th>FOLDER</th>
                        <th style="width:150px;">DATE/TIME<br><span style="font-size:10px; color:#cbd5e1;">(FDT / DTS)</span></th>
                        <th style="width:230px;">
                            <div class="manual-header-wrap">
                                <div class="manual-header-top">
                                    <span>MANUAL JEMMS</span>
                                    <button id="recoverableManualEnableBtn" type="button" class="manual-header-enable-btn disabled" onclick="enableRecoverableManualJemms(event)">Enable</button>
                                </div>
                                <div id="recoverableManualHeaderSub" class="manual-header-sub">Only for TIS_NOT_FOUND</div>
                            </div>
                        </th>
                    </tr>
                </thead>
                <tbody id="recoverableModalTbody">
                    <tr><td colspan="8" style="text-align:center; color:#64748b; padding:28px;">No recoverable board detail.</td></tr>
                </tbody>
            </table>
        </div>
    </div>
</div>

<script>
let progressTimer = null;
let allSummaryRows = [];
let allTisRows = [];
const SUMMARY_REFRESH_MS = 30000;
const PROGRESS_REFRESH_MS = 10000;
const SUMMARY_PAGE_SIZE = 100;
let summaryPage = 1;
let summaryRequestBusy = false;
let tisRequestBusy = false;
let autoRequestBusy = false;
let progressRequestBusy = false;
let summaryRefreshTimer = null;
let tisRefreshTimer = null;
let autoRefreshTimer = null;

function pageIsActive() { return !document.hidden; }

function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>'"]/g, c => ({
        '&':'&amp;', '<':'&lt;', '>':'&gt;', "'":'&#39;', '"':'&quot;'
    }[c]));
}

function showNotice(type, html) {
    const notice = document.getElementById("notice");
    notice.className = "notice " + type;
    notice.innerHTML = html;
}

function hideNotice() {
    const notice = document.getElementById("notice");
    notice.className = "notice";
    notice.innerHTML = "";
}

let autoScanEnabled = false;
let autoNextRunDate = null;
let autoCountdownTimer = null;

function startAutoCountdownTimer() {
    if (autoCountdownTimer) return;
    autoCountdownTimer = setInterval(updateAutoCountdownTick, 1000);
}

function parseAutoDateTime(value) {
    if (!value) return null;
    const text = String(value).trim();

    // Flask sends: YYYY-MM-DD HH:MM:SS. Convert to browser-friendly local time.
    let dt = new Date(text.replace(" ", "T"));
    if (!isNaN(dt.getTime())) return dt;

    // Fallback parser for YYYY-MM-DD HH:MM or YYYY-MM-DD HH:MM:SS
    const m = text.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/);
    if (m) {
        return new Date(
            Number(m[1]),
            Number(m[2]) - 1,
            Number(m[3]),
            Number(m[4]),
            Number(m[5]),
            Number(m[6] || 0)
        );
    }
    return null;
}

function updateAutoCountdownTick() {
    const remEl = document.getElementById("autoRemainingValue");
    if (!remEl) return;

    if (!autoScanEnabled || !autoNextRunDate || isNaN(autoNextRunDate.getTime())) {
        remEl.textContent = "--:--:--";
        return;
    }

    let sec = Math.max(0, Math.floor((autoNextRunDate.getTime() - Date.now()) / 1000));
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    remEl.textContent = `${String(h).padStart(2,"0")}:${String(m).padStart(2,"0")}:${String(s).padStart(2,"0")}`;
}

function formatAutoDateTime(value) {
    if (!value) return "-";
    const text = String(value);
    const m = text.match(/^(\d{4})-(\d{2})-(\d{2})\s+(\d{2}):(\d{2})/);
    if (!m) return text;
    return `${m[3]}/${m[2]}/${m[1]} ${m[4]}:${m[5]}`;
}

function getAutoRemaining(nextRun) {
    if (!nextRun) return {text:"--:--:--", seconds:0};
    const dt = new Date(String(nextRun).replace(" ", "T"));
    if (isNaN(dt.getTime())) return {text:"--:--:--", seconds:0};
    const sec = Math.max(0, Math.floor((dt.getTime() - Date.now()) / 1000));
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    return {text:`${String(h).padStart(2,"0")}:${String(m).padStart(2,"0")}:${String(s).padStart(2,"0")}`, seconds:sec};
}

function autoStatusChip(status) {
    const st = String(status || "READY").toUpperCase();
    if (st === "COMPLETED") return `<span class="auto-status-chip auto-status-completed">✓ Completed</span>`;
    if (st === "RUNNING" || st === "SCANNING") return `<span class="auto-status-chip auto-status-running"><span class="auto-spin"></span> Scanning...</span>`;
    if (st === "PENDING") return `<span class="auto-status-chip auto-status-pending">⏳ Pending</span>`;
    if (st === "ERROR" || st === "FAILED") return `<span class="auto-status-chip auto-status-error">⚠ Error</span>`;
    if (st === "DISABLED") return `<span class="auto-status-chip auto-status-disabled">○ Disabled</span>`;
    return `<span class="auto-status-chip auto-status-ready">● Ready</span>`;
}

function updateAutoServerRows(autoInfo) {
    const tbody = document.getElementById("autoServerTbody");
    if (!tbody) return;

    const targets = Array.isArray(autoInfo.targets) ? autoInfo.targets : [];
    const currentMachine = String(autoInfo.current_machine || "").toUpperCase();
    const currentTargetIndex = Number(autoInfo.auto_target_index || 0);
    const completedTargets = Number(autoInfo.auto_completed_targets || 0);
    const lastStatus = String(autoInfo.last_auto_status || "IDLE").toUpperCase();
    const scanRunning = !!autoInfo.scan_running && (lastStatus === "SCANNING" || lastStatus === "TRIGGERED");
    const pctRaw = Number(autoInfo.progress_percent || 0);
    const progressPct = Math.max(0, Math.min(100, isNaN(pctRaw) ? 0 : pctRaw));
    const lastUpdated = autoInfo.last_auto_completed_at || autoInfo.last_auto_started_at || "-";

    if (!targets.length) {
        tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:#991b1b; padding:18px;">No AutoSet target found in Config.ini.</td></tr>`;
        return;
    }

    tbody.innerHTML = targets.map((t, idx) => {
        const source = t.source_root || t.source || "-";
        const machine = t.machine || "-";
        const isCurrent = scanRunning && machine.toUpperCase() === currentMachine;
        let status = autoScanEnabled ? "READY" : "DISABLED";
        let pct = 0;

        if (scanRunning && completedTargets && (idx + 1) <= completedTargets && !isCurrent) {
            status = "COMPLETED";
            pct = 100;
        } else if (isCurrent) {
            status = "SCANNING";
            pct = progressPct;
        } else if (lastStatus === "COMPLETED") {
            status = "COMPLETED";
            pct = 100;
        } else if (scanRunning && currentTargetIndex && (idx + 1) > currentTargetIndex) {
            status = "PENDING";
            pct = 0;
        } else if (scanRunning && currentTargetIndex && (idx + 1) < currentTargetIndex) {
            status = "COMPLETED";
            pct = 100;
        } else if (lastStatus === "ERROR") {
            status = "ERROR";
            pct = 0;
        }

        const doneClass = pct >= 100 ? "done" : "";
        const runningClass = status === "SCANNING" ? "running" : "";
        const rowStyle = status === "SCANNING" ? ' style="background:#eff6ff;"' : "";

        return `
            <tr${rowStyle}>
                <td>${idx + 1}</td>
                <td><div class="auto-server-path">${escapeHtml(source)}</div></td>
                <td><div class="auto-server-machine">${escapeHtml(machine)}</div></td>
                <td>
                    <div class="auto-progress-track"><div class="auto-progress-fill ${doneClass} ${runningClass}" style="width:${pct}%;"></div></div>
                    <div class="auto-progress-text">${Math.round(pct)}%</div>
                </td>
                <td>${autoStatusChip(status)}</td>
                <td>${escapeHtml(formatAutoDateTime(isCurrent ? new Date().toISOString().slice(0,16).replace("T"," ") : lastUpdated))}</td>
            </tr>`;
    }).join("");
}

function setAutoControlsEnabled(enabled) {
    document.querySelectorAll(".auto-edit-field").forEach(el => {
        el.disabled = !enabled;
    });
    const saveBtn = document.getElementById("autoSaveBtn");
    if (saveBtn) saveBtn.disabled = !enabled;
}

function updateAutoScanInfo(autoInfo) {
    autoInfo = autoInfo || {};
    autoScanEnabled = !!autoInfo.enabled;
    const panel = document.getElementById("autoScanPanel");
    const btn = document.getElementById("autoToggleBtn");
    const runTime = document.getElementById("autoRunTime");
    const offset = document.getElementById("autoScanOffset");
    const project = document.getElementById("autoProject");
    const targetsInput = document.getElementById("autoTargets");

    if (runTime && autoInfo.run_time) runTime.value = autoInfo.run_time;
    if (offset && autoInfo.scan_day_offset !== undefined) offset.value = String(autoInfo.scan_day_offset);
    if (project && autoInfo.project) project.value = autoInfo.project;

    const targets = Array.isArray(autoInfo.targets) ? autoInfo.targets : [];
    if (targetsInput) {
        targetsInput.value = targets.length ? targets.map(t => `${t.source_root || "-"} | ${t.machine || "-"}`).join(" ; ") : "No AutoSet target found";
    }

    if (panel) {
        panel.classList.toggle("on", autoScanEnabled);
        panel.classList.toggle("off", !autoScanEnabled);
    }

    if (btn) {
        btn.classList.toggle("on", autoScanEnabled);
        btn.classList.toggle("off", !autoScanEnabled);
        btn.innerText = autoScanEnabled ? "AUTO ENABLE" : "AUTO: OFF";
    }

    const statusCard = document.getElementById("autoStatusCard");
    const statusSmall = document.getElementById("autoStatusSmall");
    if (statusCard) {
        statusCard.classList.toggle("on", autoScanEnabled);
        statusCard.classList.toggle("off", !autoScanEnabled);
        statusCard.textContent = autoScanEnabled ? "ON" : "OFF";
    }
    if (statusSmall) statusSmall.textContent = autoScanEnabled ? "Editable and scheduled" : "Controls disabled";

    // Time Remaining card must count down every second on the browser.
    // Server only provides the next_run target time; JavaScript updates the display locally.
    autoNextRunDate = parseAutoDateTime(autoInfo.next_run);
    updateAutoCountdownTick();
    startAutoCountdownTimer();

    const nextRunEl = document.getElementById("autoNextRunCard");
    if (nextRunEl) nextRunEl.textContent = formatAutoDateTime(autoInfo.next_run);

    const scanDateEl = document.getElementById("autoScanDateCard");
    if (scanDateEl) {
        const mode = autoInfo.scan_mode || "-";
        const scanDate = autoInfo.next_scan_date || "-";
        scanDateEl.textContent = `Mode: ${mode} | Scan Date: ${scanDate}`;
    }

    const targetCountEl = document.getElementById("autoTargetCountCard");
    if (targetCountEl) targetCountEl.textContent = String(targets.length || 0);

    const lastAutoEl = document.getElementById("autoLastAutoText");
    if (lastAutoEl) {
        const lastStatus = autoInfo.last_auto_status || "IDLE";
        const lastTime = autoInfo.last_auto_completed_at || autoInfo.last_auto_started_at || "-";
        lastAutoEl.textContent = `Last Auto: ${lastStatus} | ${formatAutoDateTime(lastTime)}`;
    }

    const subText = document.getElementById("autoScanSubText");
    if (subText) {
        subText.textContent = autoScanEnabled
            ? "Auto scan is ENABLED. Server will scan all configured AOI sources daily at the scheduled time."
            : "Default OFF. When ON, server auto scans configured AOI sources daily. Manual Run Scan / Resume still works when auto scan is OFF.";
    }

    const serverBox = document.querySelector(".auto-server-box");
    const liveBadge = document.getElementById("autoLiveBadge");
    const lastStatusUpper = String(autoInfo.last_auto_status || "IDLE").toUpperCase();
    const isLiveRunning = (!!autoInfo.scan_running && (lastStatusUpper === "SCANNING" || lastStatusUpper === "TRIGGERED")) || lastStatusUpper === "TRIGGERED";
    if (serverBox) {
        serverBox.classList.toggle("live-running", isLiveRunning);
        serverBox.classList.toggle("live-completed", !isLiveRunning && lastStatusUpper === "COMPLETED");
        serverBox.classList.toggle("live-error", !isLiveRunning && lastStatusUpper === "ERROR");
    }
    if (liveBadge) {
        if (isLiveRunning) {
            liveBadge.textContent = "● LIVE";
        } else if (lastStatusUpper === "COMPLETED") {
            liveBadge.textContent = "✓ DONE";
        } else if (lastStatusUpper === "ERROR") {
            liveBadge.textContent = "⚠ ERROR";
        } else {
            liveBadge.textContent = "● LIVE";
        }
    }

    setAutoControlsEnabled(autoScanEnabled);
    updateAutoServerRows(autoInfo);
}

async function loadAutoScanInfo() {
    if (autoRequestBusy || !pageIsActive()) return;
    autoRequestBusy = true;
    try {
        const res = await fetch("/api/auto_scan?ts=" + Date.now(), {cache:"no-store"});
        const data = await res.json();
        if (res.ok && data.status === "OK") updateAutoScanInfo(data.auto_scan || {});
    } catch (err) {
        console.error("loadAutoScanInfo error", err);
    } finally {
        autoRequestBusy = false;
    }
}

async function saveAutoScanSettings(forceEnabled = null) {
    const enabled = forceEnabled === null ? autoScanEnabled : !!forceEnabled;
    const payload = {
        enabled: enabled,
        run_time: document.getElementById("autoRunTime")?.value || "00:10",
        scan_day_offset: Number(document.getElementById("autoScanOffset")?.value || -1),
        project: document.getElementById("autoProject")?.value || "AUTO"
    };
    const res = await fetch("/api/auto_scan", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok || data.status !== "OK") {
        showNotice("error", "Failed to save auto scan setting. " + escapeHtml(data.message || ""));
        return;
    }
    updateAutoScanInfo(data.auto_scan || {});
    showNotice("success", enabled ? "Auto Scan saved and ENABLED." : "Auto Scan saved and DISABLED. Manual scan still works normally.");
    setTimeout(hideNotice, 5000);
}

async function toggleAutoScan() {
    await saveAutoScanSettings(!autoScanEnabled);
}

async function runAutoScanNow() {
    if (!confirm("Start auto scan now using configured targets?\n\nThis is only for test/manual trigger. It will use the selected Scan Date mode: Yesterday or Today (Testing).")) return;
    try {
        await saveAutoScanSettings(autoScanEnabled);
        const res = await fetch("/api/auto_scan/run_now", {method:"POST"});
        const data = await res.json();
        if (!res.ok || data.status !== "OK") {
            showNotice("error", escapeHtml(data.message || "Unable to start auto scan."));
            return;
        }
        showNotice("scanning", "Auto scan started now. Dashboard will update while running.");
        startProgressPolling();
        loadAutoScanInfo();
    } catch (err) {
        showNotice("error", "Failed to start auto scan now. " + escapeHtml(err.message || err));
    }
}


function updateScanInfo(info) {
    info = info || {};
    const card = document.getElementById("scanInfoCard");
    const statusEl = document.getElementById("scanInfoStatus");
    const timeEl = document.getElementById("scanInfoTime");
    const detailEl = document.getElementById("scanInfoDetail");
    if (!card || !statusEl || !timeEl || !detailEl) return;

    const status = String(info.status || "IDLE").toUpperCase();
    card.classList.remove("completed", "scanning", "error");

    if (status === "COMPLETED") {
        card.classList.add("completed");
        statusEl.innerText = "Last Scan: ✔ COMPLETED";
        timeEl.innerText = info.completed_at ? ("Completed at: " + info.completed_at) : (info.updated_at ? ("Completed at: " + info.updated_at) : "Completed");
    } else if (status === "SCANNING") {
        card.classList.add("scanning");
        statusEl.innerText = "Last Scan: 🔄 SCANNING " + Math.round(Number(info.percent || 0)) + "%";
        timeEl.innerText = "ETA: " + (info.eta || "-") + " | Current: " + (info.current_project || "-");
    } else if (status === "ERROR" || status === "INTERRUPTED") {
        card.classList.add("error");
        statusEl.innerText = "Last Scan: ⚠ " + status;
        timeEl.innerText = info.updated_at ? ("Stopped at: " + info.updated_at) : "Stopped";
    } else {
        statusEl.innerText = "Last Scan: -";
        timeEl.innerText = info.updated_at ? ("Last update: " + info.updated_at) : "No scan recorded yet";
    }

    const projectsText = (info.complete_projects !== undefined && info.total_projects !== undefined)
        ? `Projects: ${info.complete_projects} / ${info.total_projects} complete`
        : "Projects: -";
    const boardsText = (info.boards_checked !== undefined) ? `Boards Checked: ${info.boards_checked}` : "Boards Checked: -";
    const imagesText = (info.images_copied !== undefined) ? `Images Copied: ${info.images_copied}` : "Images Copied: -";
    const durationText = info.duration ? `Duration: ${info.duration}` : "Duration: -";
    detailEl.innerText = `${durationText} | ${projectsText} | ${boardsText} | ${imagesText}`;
}


function progressHtml(p) {
    const percent = Math.max(0, Math.min(100, Number(p.percent || 0)));
    return `
        <div>Scanning progress: ${percent}%</div>
        <div class="progress-wrap"><div class="progress-bar" style="width:${percent}%">${percent}%</div></div>
        <div class="progress-grid">
            <div class="progress-card"><div class="progress-label">SERIAL</div><div class="progress-value">${p.current_index || 0} / ${p.total || 0}</div></div>
            <div class="progress-card"><div class="progress-label">IMAGES</div><div class="progress-value">${p.image_current || 0} / ${p.image_total || 0}</div></div>
            <div class="progress-card"><div class="progress-label">PASS / FAIL</div><div class="progress-value">${p.pass_count || 0} / ${p.fail_count || 0}</div></div>
            <div class="progress-card"><div class="progress-label">ELAPSED TIME</div><div class="progress-value">${escapeHtml(p.elapsed_text || "0 sec")}</div></div>
            <div class="progress-card"><div class="progress-label">ETA</div><div class="progress-value">${escapeHtml(p.eta_text || "-")}</div></div>
            <div class="progress-card"><div class="progress-label">STAGE</div><div class="progress-value">${escapeHtml(p.stage || "-")}</div></div>
            <div class="progress-card"><div class="progress-label">MACHINE</div><div class="progress-value">${escapeHtml(p.current_machine || "-")}</div></div>
            <div class="progress-card"><div class="progress-label">DATE MODIFIED</div><div class="progress-value">${escapeHtml(p.current_month || "AUTO")}</div></div>
            <div class="progress-card" style="grid-column:span 2;"><div class="progress-label">PROJECT</div><div class="progress-value">${escapeHtml(p.current_project || "-")}</div></div>
            <div class="progress-card" style="grid-column:span 2;"><div class="progress-label">SERIAL NUMBER</div><div class="progress-value">${escapeHtml(p.current_serial || "-")}</div></div>
            <div class="progress-card"><div class="progress-label">FOLDERS CHECKED</div><div class="progress-value">${p.folders_checked || 0}</div></div>
            <div class="progress-card"><div class="progress-label">CHECK TIME</div><div class="progress-value">${escapeHtml(p.current_check_time || "-")}</div></div>
            <div class="progress-card" style="grid-column:span 2;"><div class="progress-label">CURRENT REPORT FOLDER</div><div class="progress-value">${escapeHtml(p.current_report_folder || p.current_folder || "-")}</div></div>
            <div class="progress-card" style="grid-column:span 4;"><div class="progress-label">CURRENT PROCESSING STATUS</div><div class="progress-value">${escapeHtml(p.current_status_detail || p.message || "-")}</div></div>
            <div class="progress-card" style="grid-column:span 4;"><div class="progress-label">CURRENT FOLDER PATH</div><div class="progress-value">${escapeHtml(p.current_folder_path || "-")}</div></div>
        </div>
        <div style="margin-top:10px; font-size:13px;">${escapeHtml(p.message || "")}</div>
    `;
}

async function pollProgress() {
    if (progressRequestBusy) return;
    progressRequestBusy = true;
    try {
        const res = await fetch("/api/progress?ts=" + Date.now(), {cache:"no-store"});
        const p = await res.json();

        if (p.running) {
            setDashboardLoadProgress(p.percent || 0, "Scan in progress...", p.stage || "Scanning", p.message || "Please wait");
        } else if (p.done) {
            setDashboardLoadProgress(100, "Scan completed", p.stage || "Completed", p.message || "Dashboard updated", true);
        }

        updateScanInfo({
            status: p.running ? "SCANNING" : (p.error ? "ERROR" : (p.done ? "COMPLETED" : "IDLE")),
            percent: p.percent || 0,
            eta: p.eta_text || "-",
            current_project: p.current_project || "-",
            completed_at: p.completed_at || "",
            updated_at: p.current_check_time || "",
            duration: p.elapsed_text || "0 sec"
        });

        if (p.error) {
            showNotice("error", "Scan failed: " + escapeHtml(p.error));
            clearInterval(progressTimer);
            progressTimer = null;
            document.getElementById("scanBtn").disabled = false;
            document.getElementById("refreshBtn").disabled = false;
            const rbDone = document.getElementById("recheckFailedBtn");
            if (rbDone) rbDone.disabled = false;
            const cbDone = document.getElementById("clearCacheBtn");
            if (cbDone) cbDone.disabled = false;
            document.getElementById("scanBtn").innerText = "Run Scan";
            return;
        }

        if (p.running) {
            showNotice("scanning", progressHtml(p));
            if (p.summary) {
                const liveRows = (p.summary || []).map(r => ({...r, ETA: p.eta_text || "-"}));
                renderTable(liveRows);
            }
            // Live TIS table is loaded separately by /api/tis_rows.
            // Do not render it from progress state to avoid browser freeze.
            document.getElementById("lastUpdate").innerText = "Status: Scan running " + (p.percent || 0) + "% | ETA: " + (p.eta_text || "-");
            document.getElementById("etaTime").innerText = p.eta_text || "-";
            document.getElementById("scanTime").innerText = p.elapsed_text || "0 sec";
            return;
        }

        if (p.done) {
            showNotice("success", progressHtml(p) + `<div style="margin-top:10px;">Scan completed successfully.</div>`);
            clearInterval(progressTimer);
            progressTimer = null;
            document.getElementById("scanBtn").disabled = false;
            document.getElementById("refreshBtn").disabled = false;
            const rbDone = document.getElementById("recheckFailedBtn");
            if (rbDone) rbDone.disabled = false;
            const cbDone = document.getElementById("clearCacheBtn");
            if (cbDone) cbDone.disabled = false;
            document.getElementById("scanBtn").innerText = "Run Scan";
            document.getElementById("lastUpdate").innerText = "Scan Completed: " + new Date().toLocaleString() + " | Time: " + (p.elapsed_text || "0 sec");
            document.getElementById("scanTime").innerText = p.elapsed_text || "0 sec";
            document.getElementById("etaTime").innerText = "0 sec";
            await loadSummary();
            setTimeout(hideNotice, 12000);
        }
    } catch (err) {
        showNotice("error", "Failed to read scan progress. Please check Python server.");
    }
    finally { progressRequestBusy = false; }

}

async function rerunProject(machine, project) {
    if (!project) {
        alert("Project name not found. Cannot resume.");
        return;
    }

    if (!confirm(`Resume failed rows for this project only:\n${project}\n\nMachine: ${machine || "AUTO"}`)) {
        return;
    }

    // Resume Project uses saved CSV SourceFolder rows. It does not perform full folder scan.
    await recheckFailedRows(project, machine);
}


function openAnalyticsDashboard(){
    // Open the management analytics page served by Flask.
    // Uses the current host/port automatically, e.g. http://127.0.0.1:8070/analytics
    window.open('/analytics', '_blank');
}

async function runScan(skipConfirm = false) {
    const projectValue = document.getElementById("projectName").value.trim();
    let confirmMsg = "Run scan now?";
    if (!projectValue || projectValue.toUpperCase() === "AUTO") {
        confirmMsg = "Project name is blank/AUTO. System will scan ALL projects one by one and may take longer. Continue?";
    }
    if (!skipConfirm && !confirm(confirmMsg)) return;

    const scanBtn = document.getElementById("scanBtn");
    const refreshBtn = document.getElementById("refreshBtn");
    scanBtn.disabled = true;
    refreshBtn.disabled = true;
    scanBtn.innerText = "Scanning...";

    showNotice("scanning", progressHtml({percent:0, stage:"Starting", message:"Starting scan..."}));

    try {
        const params = new URLSearchParams({
            ts: Date.now(),
            source_root: document.getElementById("sourceRoot").value.trim(),
            machine: document.getElementById("machineName").value.trim(),
            year: document.getElementById("yearValue").value.trim(),
            date_from: document.getElementById("dateFromValue").value.trim(),
            date_to: document.getElementById("dateToValue").value.trim(),
            project: document.getElementById("projectName").value.trim()
        });
        const res = await fetch("/api/start_scan?" + params.toString());
        const data = await res.json();
        if (data.status !== "OK" && data.status !== "RUNNING") {
            throw new Error(data.message || "Unable to start scan");
        }
        if (progressTimer) clearInterval(progressTimer);
        progressTimer = setInterval(pollProgress, PROGRESS_REFRESH_MS);
        await pollProgress();
    } catch (err) {
        showNotice("error", "Scan failed to start. " + escapeHtml(err.message || err));
        scanBtn.disabled = false;
        refreshBtn.disabled = false;
        scanBtn.innerText = "Run Scan";
    }
}

async function loadDefaults() {
    try {
        const res = await fetch("/api/defaults?ts=" + Date.now());
        const data = await res.json();
        document.getElementById("sourceRoot").value = data.source_root || "";
        document.getElementById("machineName").value = data.machine || "AUTO";
        document.getElementById("yearValue").value = data.year || "AUTO";
        document.getElementById("dateFromValue").value = data.date_from || "";
        document.getElementById("dateToValue").value = data.date_to || "";
        document.getElementById("projectName").value = data.project || "AUTO";
        if (data.auto_scan) updateAutoScanInfo(data.auto_scan);
    } catch (err) {
        document.getElementById("machineName").value = "AUTO";
        document.getElementById("yearValue").value = "AUTO";
        document.getElementById("dateFromValue").value = "";
        document.getElementById("dateToValue").value = "";
        document.getElementById("projectName").value = "AUTO";
    }
}

async function refreshToAuto() {
    // Refresh button resets only selection boxes back to AUTO.
    // Source Folder remains unchanged.
    document.getElementById("machineName").value = "AUTO";
    document.getElementById("yearValue").value = "AUTO";
    document.getElementById("dateFromValue").value = "";
    document.getElementById("dateToValue").value = "";
    document.getElementById("projectName").value = "AUTO";
    await loadSummary();
}



// Compatibility alias so buttons can call the same progress polling function safely.
// Important: resume/recheck must keep polling until Python sets running=false/done=true.
// Earlier version only called pollProgress() once, so the UI stayed at "Scanning".
function startProgressPolling() {
    try {
        if (typeof pollProgress === "function") {
            if (typeof progressTimer !== "undefined" && progressTimer) {
                clearInterval(progressTimer);
                progressTimer = null;
            }
            progressTimer = setInterval(pollProgress, PROGRESS_REFRESH_MS);
            pollProgress();
        } else if (typeof loadProgress === "function") {
            loadProgress();
        } else if (typeof refreshProgress === "function") {
            refreshProgress();
        }
    } catch (err) {
        console.error("startProgressPolling error:", err);
    }
}

async function recheckFailedRows(projectName = "", machineName = "") {
    const machineInput = machineName || document.getElementById("machineName").value.trim();
    const projectInput = projectName || document.getElementById("projectName").value.trim();
    const sourceFilter = document.getElementById("filterSource") ? document.getElementById("filterSource").value : "ALL";

    let msg = "Resume failed/incomplete CSV rows using saved SourceFolder and GetTestHistory?\n\n";
    msg += "This will not scan all AOI folders. It only repairs rows like TIS_NOT_FOUND / TIS_NOT_PASS / NO_COMPONENT_IMAGE_FOLDER.\n\n";
    msg += "Machine: " + (machineInput || "ALL") + "\n";
    msg += "Project: " + (projectInput || "ALL") + "\n";
    msg += "Source: " + (sourceFilter || "ALL");

    if (!confirm(msg)) return;

    const params = new URLSearchParams();
    if (machineInput && machineInput.toUpperCase() !== "AUTO") params.set("machine", machineInput);
    if (projectInput && projectInput.toUpperCase() !== "AUTO") params.set("project", projectInput);
    if (sourceFilter && sourceFilter !== "ALL") params.set("source", sourceFilter);

    try {
        const res = await fetch("/api/recheck_failed?" + params.toString());
        let data = {};
        try {
            data = await res.json();
        } catch (jsonErr) {
            showNotice("error", `Resume failed. Python returned HTTP ${res.status}. Check the Python console traceback.`);
            return;
        }

        if (res.ok && data.status === "OK") {
            showNotice("scanning", "Resume started. Dashboard will update while failed CSV rows are repaired.");
            document.getElementById("scanBtn").disabled = true;
            document.getElementById("refreshBtn").disabled = true;
            document.getElementById("clearCacheBtn").disabled = true;
            const rb = document.getElementById("recheckFailedBtn");
            if (rb) rb.disabled = true;
            // Start progress refresh using the function available in this dashboard version.
            // Older generated versions used startProgressPolling(), but this file uses pollProgress().
            if (typeof startProgressPolling === "function") {
                startProgressPolling();
            } else if (typeof pollProgress === "function") {
                pollProgress();
            } else if (typeof loadProgress === "function") {
                loadProgress();
            } else if (typeof refreshProgress === "function") {
                refreshProgress();
            }
        } else {
            showNotice("error", escapeHtml(data.message || `Unable to start resume. HTTP ${res.status}`));
        }
    } catch (err) {
        showNotice("error", "Failed to start resume. Please check Python server or network connection.");
    }
}

async function clearCache() {
    const scanBtn = document.getElementById("scanBtn");
    const refreshBtn = document.getElementById("refreshBtn");
    const clearBtn = document.getElementById("clearCacheBtn");

    if (!confirm("Clear scan cache?\n\nThis will NOT delete GOOD_SAMPLE images or dashboard records.\nNext scan will re-read all selected folders and re-check MES-TIS.\n\nContinue?")) {
        return;
    }

    try {
        scanBtn.disabled = true;
        refreshBtn.disabled = true;
        clearBtn.disabled = true;
        showNotice("scanning", "Clearing scan cache...");

        const res = await fetch("/api/clear_cache?ts=" + Date.now());
        const data = await res.json();

        if (!res.ok || data.status !== "OK") {
            throw new Error(data.message || "Unable to clear cache");
        }

        showNotice("success", "Cache cleared successfully. Next scan will perform a full re-read. Records reset: " + (data.cleared || 0));
        document.getElementById("scanTime").innerText = "0 sec";
        document.getElementById("etaTime").innerText = "0 sec";
        document.getElementById("lastUpdate").innerText = "Cache Cleared: " + new Date().toLocaleString();
        await loadSummary();
        setTimeout(hideNotice, 8000);
    } catch (err) {
        showNotice("error", "Failed to clear cache. " + escapeHtml(err.message || err));
    } finally {
        scanBtn.disabled = false;
        refreshBtn.disabled = false;
        clearBtn.disabled = false;
    }
}


let dashboardInitialSummaryDone = false;
let dashboardInitialTisDone = false;
let dashboardLoadStartedAt = Date.now();

function setDashboardLoadProgress(percent, title, status, detail, ready=false) {
    const pct = Math.max(0, Math.min(100, Number(percent || 0)));
    const fill = document.getElementById("dashboardLoadFill");
    const pctEl = document.getElementById("dashboardLoadPercent");
    const titleEl = document.getElementById("dashboardLoadTitle");
    const statusEl = document.getElementById("dashboardLoadStatus");
    const detailEl = document.getElementById("dashboardLoadDetail");
    if (fill) { fill.style.width = pct + "%"; fill.classList.toggle("running", !ready); fill.classList.toggle("ready", ready); }
    if (pctEl) pctEl.innerText = Math.round(pct) + "%";
    if (titleEl && title) titleEl.innerText = title;
    if (statusEl && status) statusEl.innerText = status;
    if (detailEl && detail) detailEl.innerText = detail;
}

function updateInitialDashboardReady() {
    if (dashboardInitialSummaryDone && dashboardInitialTisDone) {
        const seconds = ((Date.now() - dashboardLoadStartedAt) / 1000).toFixed(1);
        setDashboardLoadProgress(100, "Dashboard ready", "All dashboard data loaded", seconds + " sec", true);
    }
}

async function loadSummary() {
    if (summaryRequestBusy || !pageIsActive()) return;
    summaryRequestBusy = true;
    try {
        if (!dashboardInitialSummaryDone) setDashboardLoadProgress(15, "Loading dashboard data...", "Reading project CSV files", "Summary and project status");
        const res = await fetch("/api/summary?ts=" + Date.now(), {cache:"no-store"});
        const data = await res.json();
        if (!res.ok || data.status !== "OK") throw new Error(data.message || "Summary API error");
        const lastScan = data.last_scan || {};
        const summaryRows = (data.summary || []).map(r => ({...r, ETA: lastScan.running ? (lastScan.eta_text || "-") : (lastScan.elapsed_text || "-")}));
        renderTable(summaryRows);
        renderTisStatsFromServer(data.tis_stats || null);
        if (lastScan && lastScan.elapsed_text) {
            document.getElementById("scanTime").innerText = lastScan.elapsed_text;
        }
        document.getElementById("etaTime").innerText = lastScan.running ? (lastScan.eta_text || "-") : "0 sec";
        updateScanInfo(data.scan_info || null);
        updateAutoScanInfo(data.auto_scan || null);
        document.getElementById("lastUpdate").innerText = "Last Update: " + new Date().toLocaleString();
        if (!dashboardInitialSummaryDone) { dashboardInitialSummaryDone = true; setDashboardLoadProgress(65, "Loading dashboard data...", "Project summary loaded", summaryRows.length + " projects"); updateInitialDashboardReady(); }
    } catch (err) {
        showNotice("error", "Failed to load summary. Please check Python server. " + escapeHtml(err.message || err));
    }
    finally { summaryRequestBusy = false; }

}

let tisPage = 1;
let tisPageSize = 100;
let tisHasMore = false;

async function loadTisRows(reset = true) {
    if (tisRequestBusy || !pageIsActive()) return;
    tisRequestBusy = true;
    try {
        if (!dashboardInitialTisDone) setDashboardLoadProgress(70, "Loading dashboard data...", "Loading Live TIS process rows", "Final stage");
        if (reset) {
            tisPage = 1;
            allTisRows = [];
        }
        const qs = new URLSearchParams();
        qs.set("page", tisPage);
        qs.set("page_size", tisPageSize);
        qs.set("ts", Date.now());
        if (window.actionRemarkFilter) qs.set("action", window.actionRemarkFilter);
        const res = await fetch(`/api/tis_rows?${qs.toString()}`, { cache: "no-store" });
        const raw = await res.text();
        let data = null;
        try {
            data = JSON.parse(raw);
        } catch (jsonErr) {
            throw new Error(`Live TIS API returned non-JSON response. HTTP ${res.status}. ${raw.slice(0, 160)}`);
        }
        if (!res.ok || data.status !== "OK") throw new Error(data.message || "Live TIS API error");

        const rows = data.rows || [];
        if (reset) {
            allTisRows = rows;
        } else {
            allTisRows = allTisRows.concat(rows);
        }
        tisHasMore = !!data.has_more;
        renderTisStatsFromServer(data.stats || null);
        renderTisTableFiltered(getFilteredTisRows());

        const info = document.getElementById("tisPageInfo");
        if (info) {
            const filterText = window.actionRemarkFilter ? ` | Filtered: ${window.actionRemarkFilter}` : "";
            info.innerText = `Showing ${allTisRows.length} of ${data.total || allTisRows.length} latest Live TIS rows${filterText}. CSV still keeps full history.`;
        }
        const moreBtn = document.getElementById("showMoreTisBtn");
        if (moreBtn) moreBtn.style.display = tisHasMore ? "inline-block" : "none";
        if (!dashboardInitialTisDone) {
            dashboardInitialTisDone = true;
            setDashboardLoadProgress(95, "Loading dashboard data...", "Live TIS rows loaded", allTisRows.length + " records");
            updateInitialDashboardReady();
        }
    } catch (err) {
        showNotice("error", "Failed to load Live TIS rows. " + escapeHtml(err.message || err));
    }
    finally { tisRequestBusy = false; }

}

async function showMoreTisRows() {
    if (!tisHasMore) return;
    tisPage += 1;
    await loadTisRows(false);
}

async function reloadLatestTisRows() {
    await loadTisRows(true);
}

let recoverableModalRows = [];
let recoverableModalTitle = "";
let recoverableManualEnabled = false;
let recoverableManualVerifiedBy = "";

function resetRecoverableManualJemms() {
    recoverableManualEnabled = false;
    recoverableManualVerifiedBy = "";
    updateRecoverableManualHeader();
}

function updateRecoverableManualHeader() {
    const btn = document.getElementById("recoverableManualEnableBtn");
    const sub = document.getElementById("recoverableManualHeaderSub");
    if (!btn || !sub) return;
    if (recoverableManualEnabled && recoverableManualVerifiedBy) {
        btn.innerText = "Change";
        btn.classList.add("enabled");
        btn.classList.remove("disabled");
        sub.innerHTML = `🟢 Enabled | Verified By: <b>${escapeHtml(recoverableManualVerifiedBy)}</b>`;
    } else {
        btn.innerText = "Enable";
        btn.classList.remove("enabled");
        btn.classList.add("disabled");
        sub.innerHTML = "Only for TIS_NOT_FOUND";
    }
}

function enableRecoverableManualJemms(event) {
    if (event) event.stopPropagation();
    const current = recoverableManualVerifiedBy || "";
    const verifiedBy = prompt("Verified By / Emp No / Name:", current) || "";
    if (!verifiedBy.trim()) {
        alert("Verified By is required to enable Manual JEMMS.");
        return;
    }
    recoverableManualVerifiedBy = verifiedBy.trim();
    recoverableManualEnabled = true;
    updateRecoverableManualHeader();
    renderRecoverableModalTable();
}


function renderRecoverableCell(r) {
    const text = escapeHtml(r.RECOVERABLE_TEXT || "-");
    const details = Array.isArray(r.RECOVERABLE_DETAILS) ? r.RECOVERABLE_DETAILS : [];
    const tisNotFound = Number(r.RECOVERABLE_TIS_NOT_FOUND || 0);
    if (!details.length || text === "-") {
        return text;
    }

    const payload = encodeURIComponent(JSON.stringify({
        machine: r.MACHINE || "-",
        project: r.PROJECT || "-",
        countText: r.RECOVERABLE_TEXT || "-",
        details: details
    }));

    const badge = tisNotFound > 0 ? `<div class="recoverable-mini-badge">TIS_NOT_FOUND: ${tisNotFound}</div>` : "";
    return `<button type="button" class="recoverable-btn" onclick="openRecoverableModal('${payload}')">${text} 🔍</button>${badge}`;
}

function openRecoverableModal(payloadText) {
    try {
        const payload = JSON.parse(decodeURIComponent(payloadText || "{}"));
        recoverableModalRows = Array.isArray(payload.details) ? payload.details : [];
        recoverableModalTitle = `${payload.machine || "-"} | ${payload.project || "-"}`;

        const subtitle = document.getElementById("recoverableModalSubtitle");
        if (subtitle) {
            subtitle.innerText = `${recoverableModalTitle} | ${payload.countText || recoverableModalRows.length + " Board(s)"}`;
        }

        const search = document.getElementById("recoverableSearchInput");
        if (search) search.value = "";

        resetRecoverableManualJemms();
        renderRecoverableModalTable();
        const modal = document.getElementById("recoverableModalBackdrop");
        if (modal) modal.classList.add("show");
    } catch (err) {
        alert("Unable to open recoverable detail. " + (err.message || err));
    }
}

function closeRecoverableModal(event) {
    if (event && event.target && event.target.id !== "recoverableModalBackdrop") return;
    const modal = document.getElementById("recoverableModalBackdrop");
    if (modal) modal.classList.remove("show");
    resetRecoverableManualJemms();
}

function formatCompactDateTime(rawValue) {
    const raw = String(rawValue || "").trim();
    const m = raw.match(/^(20\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})?/);
    if (!m) return raw || "-";
    const date = `${m[3]}/${m[2]}/${m[1]}`;
    const time = `${m[4]}:${m[5]}${m[6] ? ":" + m[6] : ""}`;
    return `${date} ${time}`;
}

function renderRecoverableManualCell(d, idx) {
    const finalStatus = String(d.FINAL_STATUS || "").toUpperCase();
    const manualVerify = d.MANUAL_VERIFY || "";
    if (manualVerify) {
        return `<div class="manual-note"><b>Manual:</b> ${escapeHtml(manualVerify)}<br><b>By:</b> ${escapeHtml(d.MANUAL_VERIFIED_BY || "-")}<br>${escapeHtml(d.MANUAL_VERIFIED_TIME || "")}</div>`;
    }
    if (finalStatus !== "TIS_NOT_FOUND") {
        return `<span style="color:#94a3b8; font-weight:900;">-</span>`;
    }

    if (!recoverableManualEnabled || !recoverableManualVerifiedBy) {
        return `
        <div class="manual-disabled-box">
            <b>TIS_NOT_FOUND</b><br>
            Manual verification disabled.<br>
            Click <b>Enable</b> in the MANUAL JEMMS header.
        </div>`;
    }

    const group = `recoverableManual_${idx}_${Math.random().toString(36).slice(2,7)}`;
    const btnId = `recoverableManualBtn_${idx}_${Math.random().toString(36).slice(2,7)}`;
    setTimeout(() => {
        const btn = document.getElementById(btnId);
        if (btn) btn.dataset.sourceFolder = d.SOURCE_FOLDER_PATH || "";
        if (btn) btn.dataset.rowIndex = String(idx);
    }, 0);
    return `
        <div class="manual-verify-box">
            <div><b style="color:#b45309;">TIS_NOT_FOUND</b></div>
            <div class="manual-enabled-note">Verified By: ${escapeHtml(recoverableManualVerifiedBy)}</div>
            <div class="manual-note">Check this serial in JEMMS. PASS will copy images from original source folder.</div>
            <div class="manual-radio-row">
                <label><input type="radio" name="${group}" value="PASS"> PASS</label>
                <label><input type="radio" name="${group}" value="FAIL"> FAIL</label>
            </div>
            <button id="${btnId}" type="button" class="manual-verify-btn" onclick="submitRecoverableManualJemms(this, '${group}')">Save</button>
            <div class="manual-copy-progress" id="${btnId}_progress">
                <div><b class="manual-copy-title">Ready</b></div>
                <div class="manual-copy-bar-bg"><div class="manual-copy-bar-fill"></div></div>
                <div class="manual-copy-text">Waiting manual decision...</div>
            </div>
        </div>`;
}

async function submitRecoverableManualJemms(btn, radioName) {
    if (!recoverableManualEnabled || !recoverableManualVerifiedBy) {
        alert("Please click Enable in the MANUAL JEMMS header and enter Verified By first.");
        return;
    }
    const sourceFolder = (btn && btn.dataset) ? (btn.dataset.sourceFolder || "") : "";
    const rowIndex = btn && btn.dataset ? Number(btn.dataset.rowIndex || -1) : -1;
    const ok = await submitManualJemmsVerify(sourceFolder, radioName, btn, recoverableManualVerifiedBy, "Verified in JEMMS");
    if (ok) {
        // Keep modal open. Update local row immediately so operator can continue next board.
        const picked = document.querySelector(`input[name="${radioName}"]:checked`);
        const decision = picked ? picked.value : "";
        if (rowIndex >= 0 && recoverableModalRows[rowIndex]) {
            recoverableModalRows[rowIndex].MANUAL_VERIFY = decision;
            recoverableModalRows[rowIndex].MANUAL_VERIFIED_BY = recoverableManualVerifiedBy;
            recoverableModalRows[rowIndex].MANUAL_VERIFIED_TIME = new Date().toLocaleString();
            recoverableModalRows[rowIndex].FINAL_STATUS = decision === "PASS" ? "MANUAL_JEMMS_PASS" : "MANUAL_JEMMS_FAIL";
        }
        await loadSummary();
        await loadTisRows(true);
        renderRecoverableModalTable();
        setTimeout(() => {
            const next = document.querySelector('.manual-radio-row input[type="radio"]:not(:disabled)');
            if (next) next.scrollIntoView({behavior:"smooth", block:"center"});
        }, 300);
    }
}

function renderRecoverableModalTable() {
    const tbody = document.getElementById("recoverableModalTbody");
    const countBox = document.getElementById("recoverableModalCount");
    const searchBox = document.getElementById("recoverableSearchInput");
    if (!tbody) return;

    const q = String((searchBox && searchBox.value) || "").trim().toUpperCase();
    const rows = recoverableModalRows.filter(d => {
        if (!q) return true;
        return [d.SERIAL, d.TEST_STATUS, d.FINAL_STATUS, d.PROCESS_STEP, d.SOURCE_FOLDER, d.SOURCE_FOLDER_PATH, d.FOLDER_DATETIME, d.DATETIME_STOP, d.MANUAL_VERIFY, d.MANUAL_VERIFIED_BY]
            .map(x => String(x || "").toUpperCase())
            .some(x => x.includes(q));
    });

    if (countBox) {
        countBox.innerText = q ? `${rows.length} / ${recoverableModalRows.length} board(s)` : `${recoverableModalRows.length} board(s)`;
    }

    if (!rows.length) {
        tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; color:#64748b; padding:28px;">No matching recoverable board detail.</td></tr>`;
        return;
    }

    tbody.innerHTML = rows.map((d, idx) => {
        const fdt = d.FOLDER_DATETIME || "-";
        const dts = d.DATETIME_STOP || "-";
        const diffHms = d.TIME_DIFF_HMS || "-";
        const diffSec = d.TIME_DIFF_SEC || "-";
        const timeVal = d.TIME_VALIDATION || "-";
        return `
        <tr>
            <td><b>${idx + 1}</b></td>
            <td class="recoverable-serial">${escapeHtml(d.SERIAL || "N/A")}</td>
            <td class="recoverable-status">${escapeHtml(d.TEST_STATUS || "-")}</td>
            <td class="recoverable-final">${escapeHtml(d.FINAL_STATUS || "-")}</td>
            <td>${escapeHtml(d.PROCESS_STEP || "-")}</td>
            <td class="recoverable-folder" title="${escapeHtml(d.SOURCE_FOLDER_PATH || '')}">${escapeHtml(d.SOURCE_FOLDER || "-")}</td>
            <td class="recoverable-datetime">
                <div><b class="fdt">FDT :</b> ${escapeHtml(fdt)}<br><span style="color:#64748b;">${escapeHtml(formatCompactDateTime(fdt))}</span></div>
                <div style="margin-top:4px;"><b class="dts">DTS :</b> ${escapeHtml(dts)}<br><span style="color:#64748b;">${escapeHtml(formatCompactDateTime(dts))}</span></div>
                <div style="margin-top:4px;"><b style="color:#f97316;">DIFF :</b> ${escapeHtml(diffHms)} <span style="color:#64748b;">(${escapeHtml(diffSec)} sec)</span></div>
                <div style="margin-top:2px; color:${timeVal === 'MATCH' ? '#16a34a' : '#dc2626'}; font-weight:800;">${escapeHtml(timeVal)}</div>
            </td>
            <td>${renderRecoverableManualCell(d, idx)}</td>
        </tr>`;
    }).join("");
}

document.addEventListener("keydown", function(e) {
    if (e.key === "Escape") {
        const modal = document.getElementById("recoverableModalBackdrop");
        if (modal && modal.classList.contains("show")) modal.classList.remove("show");
    }
});

function renderSerial(serialText) {
    if (!serialText) return "";
    const text = String(serialText).trim();
    if (text === "N/A") {
        return `<div class="neutral-line">N/A</div>`;
    }
    const lines = text.split("\n");
    return lines.map(line => {
        const safeLine = escapeHtml(line);
        if (line.includes("PASS")) return `<div class="pass-line">${safeLine}</div>`;
        if (line.includes("FAILED") || line.includes("FAIL")) return `<div class="fail-line">${safeLine}</div>`;
        return `<div class="neutral-line">${safeLine}</div>`;
    }).join("");
}

async function openFolder(path) {
    if (!path) {
        alert("Folder path not available.");
        return;
    }

    try {
        const res = await fetch("/api/open_folder?path=" + encodeURIComponent(path));
        const data = await res.json();
        if (!res.ok || data.status !== "OK") {
            alert(data.message || "Unable to open folder.");
        }
    } catch (err) {
        alert("Unable to open folder. Please check Python server.");
    }
}

function renderStatusActions(r) {
    const status = String(r.STATUS || "INCOMPLETE").toUpperCase();
    const statusClass = escapeHtml(status);
    const label = escapeHtml(r.STATUS_LABEL || r.STATUS || "-");
    const badge = `<span class="badge ${statusClass}">${label}</span>`;

    // Resume Project button appears only for incomplete project rows.
    // It rechecks only failed/incomplete CSV rows for this project using saved SourceFolder.
    if (status !== "COMPLETE") {
        return `
            <div class="status-action-box">
                ${badge}
                <button class="rerun-btn" onclick="rerunProject('${escapeJs(r.MACHINE || '')}', '${escapeJs(r.PROJECT || '')}')">Resume Project</button>
            </div>
        `;
    }

    return badge;
}

function escapeJs(text) {
    return String(text || "")
        .replace(/\\/g, "\\\\")
        .replace(/'/g, "\\'")
        .replace(/"/g, "&quot;")
        .replace(/\n/g, " ")
        .replace(/\r/g, " ");
}


function getFilteredTisRows() {
    const status = (document.getElementById("filterStatus")?.value || "ALL").toUpperCase();
    const machine = document.getElementById("filterMachine")?.value || "ALL";
    const projectText = (document.getElementById("filterProject")?.value || "").trim().toUpperCase();

    return (allTisRows || []).filter(r => {
        const rowMachine = String(r.Machine || r.MACHINE || "-");
        const rowProject = String(r.Project || r.PROJECT || "").toUpperCase();
        const boardResult = String(r.BoardResult || r.STATUS || "").toUpperCase();

        // When user clicks Action / Remark KPI, show that category from server-side filtered rows.
        // Do not apply Project Summary filters here because they can hide PASS + COPIED rows.
        if (window.actionRemarkFilter) {
            const rowAction = classifyActionForStats(r.Action, r.TISResult, r.FinalStatus);
            return rowAction === window.actionRemarkFilter;
        }

        if (machine !== "ALL" && rowMachine !== machine) return false;
        if (projectText && !rowProject.includes(projectText)) return false;

        if (status === "COMPLETE" && boardResult !== "COMPLETE") return false;
        if (status === "INCOMPLETE" && boardResult === "COMPLETE") return false;

        return true;
    });
}

function renderTisTable(rows) {
    allTisRows = rows || [];
    renderTisTableFiltered(getFilteredTisRows());
}


function classifyActionForStats(actionText, tisResult, finalStatus) {
    const a = String(actionText || finalStatus || "").toUpperCase();
    const t = String(tisResult || "").toUpperCase();

    if ((t === "PASS" || t === "MANUAL PASS") && a.includes("COPIED")) return "PASS + COPIED";
    if (t === "PASS" && (a.includes("NO_COMPONENT") || a.includes("NO COMPONENT"))) return "NO COPY (NO COMPONENT IMAGE)";
    if (a.includes("NO_COMPONENT") || a.includes("NO COMPONENT")) return "NO COPY (NO COMPONENT IMAGE)";
    if (a.includes("TIS NOT PASS") || t === "FAIL" || t === "FAILED" || t === "F") return "TIS FAIL QTY";
    if (a.includes("INVALID_BARCODE")) return "INVALID BARCODE";
    if (a.includes("SKIP") || a.includes("CACHE")) return "SKIPPED / CACHED";
    return (actionText || finalStatus || "OTHER").toString().trim().slice(0, 45) || "OTHER";
}

function getActionClass(actionName) {
    const upper = String(actionName || "").toUpperCase();
    if (upper.includes("PASS") || upper.includes("COPIED")) return "action-pass";
    if (upper.includes("INVALID")) return "action-invalid";
    if (upper.includes("FAIL") || upper.includes("TIS NOT PASS")) return "action-fail";
    if (upper.includes("NO COPY") || upper.includes("COMPONENT") || upper.includes("SKIP")) return "action-warn";
    return "action-other";
}

async function setActionRemarkFilter(actionName) {
    window.actionRemarkFilter = actionName || "";
    tisPage = 1;
    allTisRows = [];
    await loadTisRows(true);
}

async function clearActionRemarkFilter() {
    window.actionRemarkFilter = "";
    tisPage = 1;
    allTisRows = [];
    await loadTisRows(true);
}

function renderTisStatsFromServer(stats) {
    if (!stats) return;
    const total = Number(stats.total || 0);
    const pass = Number(stats.pass || 0);
    const fail = Number(stats.fail || 0);
    const noCopy = Number(stats.no_copy || 0);
    const invalid = Number(stats.invalid || 0);
    const images = Number(stats.images || 0);
    const pct = Number(stats.pass_rate || 0);

    const setText = (id, value) => { const el = document.getElementById(id); if (el) el.innerText = value; };
    setText("tisTotalQty", total);
    setText("tisPassQty", pass);
    setText("tisFailQty", fail);
    setText("tisNoCopyQty", noCopy);
    setText("tisInvalidQty", invalid);
    setText("tisImageQty", images.toLocaleString());
    setText("tisDonutPct", pct + "%");

    const donut = document.getElementById("tisDonut");
    if (donut) {
        const calcTotal = Math.max(1, pass + fail + noCopy + invalid);
        const passDeg = (pass / calcTotal) * 360;
        const failDeg = (fail / calcTotal) * 360;
        const noCopyDeg = (noCopy / calcTotal) * 360;
        const invalidDeg = (invalid / calcTotal) * 360;
        donut.style.background = `conic-gradient(#22c55e 0deg ${passDeg}deg, #ef4444 ${passDeg}deg ${passDeg + failDeg}deg, #f59e0b ${passDeg + failDeg}deg ${passDeg + failDeg + noCopyDeg}deg, #9333ea ${passDeg + failDeg + noCopyDeg}deg ${passDeg + failDeg + noCopyDeg + invalidDeg}deg, #e5e7eb ${passDeg + failDeg + noCopyDeg + invalidDeg}deg 360deg)`;
    }

    const tbody = document.getElementById("actionRemarkTbody");
    if (tbody) {
        const entries = stats.actions || [];
        if (!entries.length) {
            tbody.innerHTML = `<tr><td colspan="4" style="text-align:center; color:#64748b;">No action / remark yet</td></tr>`;
        } else {
            tbody.innerHTML = entries.slice(0, 12).map(item => {
                const k = item.name || "OTHER";
                const v = Number(item.qty || 0);
                const percent = total > 0 ? ((v / total) * 100).toFixed(1) : "0.0";
                const bar = total > 0 ? Math.round((v / total) * 100) : 0;
                const cls = getActionClass(k);
                return `<tr onclick="setActionRemarkFilter(${JSON.stringify(k).replace(/"/g, '&quot;')})" title="Click to filter loaded Live TIS rows by ${escapeHtml(k)}">
                    <td><span class="action-badge ${cls}">${escapeHtml(k)}</span></td>
                    <td><b>${v}</b></td>
                    <td>${percent}%</td>
                    <td><div class="action-bar-bg"><div class="action-bar-fill" style="width:${bar}%;"></div></div></td>
                </tr>`;
            }).join("");
        }
    }
}

function renderTisStats(rows) {
    rows = rows || [];
    const total = rows.length;
    const pass = rows.filter(r => ["PASS", "MANUAL PASS"].includes(String(r.TISResult || "").toUpperCase())).length;
    const fail = rows.filter(r => ["FAIL", "FAILED", "F"].includes(String(r.TISResult || "").toUpperCase())).length;
    const noCopy = rows.filter(r => {
        const a = String(r.Action || r.FinalStatus || "").toUpperCase();
        return a.includes("NO_COMPONENT") || a.includes("NO COMPONENT");
    }).length;
    const invalid = rows.filter(r => {
        const a = String(r.Action || r.FinalStatus || "").toUpperCase();
        return a.includes("INVALID_BARCODE") || a.includes("INVALID BARCODE");
    }).length;
    const images = rows.reduce((sum, r) => sum + Number(r.CopiedImages || 0), 0);
    const pct = total > 0 ? Math.round((pass / total) * 100) : 0;

    const setText = (id, value) => { const el = document.getElementById(id); if (el) el.innerText = value; };
    setText("tisTotalQty", total);
    setText("tisPassQty", pass);
    setText("tisFailQty", fail);
    setText("tisNoCopyQty", noCopy);
    setText("tisInvalidQty", invalid);
    setText("tisImageQty", images.toLocaleString());
    setText("tisDonutPct", pct + "%");

    const donut = document.getElementById("tisDonut");
    if (donut) {
        const passDeg = total > 0 ? (pass / total) * 360 : 0;
        const failDeg = total > 0 ? (fail / total) * 360 : 0;
        const noCopyDeg = total > 0 ? (noCopy / total) * 360 : 0;
        const invalidDeg = total > 0 ? (invalid / total) * 360 : 0;
        donut.style.background = `conic-gradient(#22c55e 0deg ${passDeg}deg, #ef4444 ${passDeg}deg ${passDeg + failDeg}deg, #f59e0b ${passDeg + failDeg}deg ${passDeg + failDeg + noCopyDeg}deg, #9333ea ${passDeg + failDeg + noCopyDeg}deg ${passDeg + failDeg + noCopyDeg + invalidDeg}deg, #e5e7eb ${passDeg + failDeg + noCopyDeg + invalidDeg}deg 360deg)`;
    }

    const actionMap = {};
    rows.forEach(r => {
        const key = classifyActionForStats(r.Action, r.TISResult, r.FinalStatus);
        actionMap[key] = (actionMap[key] || 0) + 1;
    });

    const tbody = document.getElementById("actionRemarkTbody");
    if (tbody) {
        const entries = Object.entries(actionMap).sort((a, b) => b[1] - a[1]);
        if (entries.length === 0) {
            tbody.innerHTML = `<tr><td colspan="4" style="text-align:center; color:#64748b;">No action / remark yet</td></tr>`;
        } else {
            tbody.innerHTML = entries.map(([k, v]) => {
                const percent = total > 0 ? ((v / total) * 100).toFixed(1) : "0.0";
                const bar = total > 0 ? Math.round((v / total) * 100) : 0;
                const cls = getActionClass(k);
                const isActive = window.actionRemarkFilter === k;
                return `<tr onclick="setActionRemarkFilter(${JSON.stringify(k).replace(/"/g, '&quot;')})" title="Click to filter Live TIS Process by ${escapeHtml(k)}" style="${isActive ? 'outline:2px solid #2563eb; background:#eff6ff;' : ''}">
                    <td><span class="action-badge ${cls}">${escapeHtml(k)}</span></td>
                    <td><b>${v}</b></td>
                    <td>${percent}%</td>
                    <td><div class="action-bar-bg"><div class="action-bar-fill" style="width:${bar}%;"></div></div></td>
                </tr>`;
            }).join("");
            if (window.actionRemarkFilter) {
                tbody.innerHTML += `<tr onclick="clearActionRemarkFilter()"><td colspan="4" style="text-align:center; color:#2563eb; font-weight:bold; cursor:pointer;">Clear Action / Remark Filter: ${escapeHtml(window.actionRemarkFilter)}</td></tr>`;
            }
        }
    }
}


function renderManualVerifyCell(r, index) {
    if (!r.CanManualVerify) {
        const manualInfo = r.ManualVerify ? `<div class="manual-note">Manual: ${escapeHtml(r.ManualVerify)} by ${escapeHtml(r.ManualVerifiedBy || "-")}<br>${escapeHtml(r.ManualVerifiedTime || "")}</div>` : "";
        return `${escapeHtml(r.Action || r.FinalStatus || "-")}${manualInfo}`;
    }
    const group = `manualVerify_${index}_${Math.random().toString(36).slice(2,7)}`;
    const btnId = `manualBtn_${index}_${Math.random().toString(36).slice(2,7)}`;
    setTimeout(() => {
        const btn = document.getElementById(btnId);
        if (btn) btn.dataset.sourceFolder = r.SourceFolder || "";
    }, 0);
    return `
        <div class="manual-verify-box">
            <div><b style="color:#b45309;">TIS_NOT_FOUND</b></div>
            <div class="manual-note">Check serial manually in JEMMS. If PASS, system will copy images from source folder.</div>
            <div class="manual-radio-row">
                <label><input type="radio" name="${group}" value="PASS"> PASS</label>
                <label><input type="radio" name="${group}" value="FAIL"> FAIL</label>
            </div>
            <button id="${btnId}" type="button" class="manual-verify-btn" onclick="submitManualJemmsVerifyFromButton(this, '${group}')">Save</button>
            <div class="manual-copy-progress" id="${btnId}_progress">
                <div><b class="manual-copy-title">Ready</b></div>
                <div class="manual-copy-bar-bg"><div class="manual-copy-bar-fill"></div></div>
                <div class="manual-copy-text">Waiting manual decision...</div>
            </div>
        </div>`;
}

function submitManualJemmsVerifyFromButton(btn, radioName) {
    const sourceFolder = (btn && btn.dataset) ? (btn.dataset.sourceFolder || "") : "";
    return submitManualJemmsVerify(sourceFolder, radioName, btn);
}

async function submitRecoverableManualJemms(btn, radioName) {
    if (!recoverableManualEnabled || !recoverableManualVerifiedBy) {
        alert("Please click Enable in the MANUAL JEMMS header and enter Verified By first.");
        return false;
    }

    const sourceFolder = (btn && btn.dataset) ? (btn.dataset.sourceFolder || "") : "";
    const rowIndex = btn && btn.dataset ? Number(btn.dataset.rowIndex || -1) : -1;

    // IMPORTANT: use the verifier entered during Enable. Do not prompt again during Save.
    const ok = await submitManualJemmsVerify(
        sourceFolder,
        radioName,
        btn,
        recoverableManualVerifiedBy,
        "Verified in JEMMS"
    );

    if (ok) {
        // Keep Recoverable Board Detail open so user can continue verifying next board.
        const picked = document.querySelector(`input[name="${radioName}"]:checked`);
        const decision = picked ? picked.value : "";

        if (rowIndex >= 0 && recoverableModalRows[rowIndex]) {
            recoverableModalRows[rowIndex].MANUAL_VERIFY = decision;
            recoverableModalRows[rowIndex].MANUAL_VERIFIED_BY = recoverableManualVerifiedBy;
            recoverableModalRows[rowIndex].MANUAL_VERIFIED_TIME = new Date().toLocaleString();
            recoverableModalRows[rowIndex].FINAL_STATUS = decision === "PASS" ? "MANUAL_JEMMS_PASS" : "MANUAL_JEMMS_FAIL";
        }

        await loadSummary();
        await loadTisRows(true);
        renderRecoverableModalTable();

        setTimeout(() => {
            const next = document.querySelector('.manual-radio-row input[type="radio"]:not(:disabled)');
            if (next) next.scrollIntoView({behavior:"smooth", block:"center"});
        }, 300);
    }
    return ok;
}

function getManualProgressBox(btn) {
    if (!btn) return null;
    return document.getElementById(btn.id + "_progress");
}

function updateManualProgressBox(btn, title, pct, text) {
    const box = getManualProgressBox(btn);
    if (!box) return;
    box.style.display = "block";
    const titleEl = box.querySelector(".manual-copy-title");
    const barEl = box.querySelector(".manual-copy-bar-fill");
    const textEl = box.querySelector(".manual-copy-text");
    const safePct = Math.max(0, Math.min(100, Number(pct || 0)));
    if (titleEl) titleEl.innerText = title || "Copying...";
    if (barEl) barEl.style.width = safePct + "%";
    if (textEl) textEl.innerText = text || "";
}

function startManualCopyProgress(btn, decision) {
    let stopped = false;
    updateManualProgressBox(btn, decision === "PASS" ? "Preparing copy..." : "Saving manual check...", 0, "Please wait...");
    const timer = setInterval(async () => {
        if (stopped) return;
        try {
            const res = await fetch("/api/progress", {cache:"no-store"});
            const p = await res.json();
            const current = Number(p.image_current || 0);
            const total = Number(p.image_total || 0);
            const pct = total > 0 ? Math.round((current / total) * 100) : 0;
            const msg = p.message || "Copying images...";
            if (decision === "PASS" && total > 0) {
                updateManualProgressBox(btn, `Copying images... ${pct}%`, pct, `${current} / ${total} images | ${msg}`);
            } else {
                updateManualProgressBox(btn, "Processing...", pct, msg);
            }
        } catch (e) {}
    }, 600);
    return function stopProgress(finalTitle, finalPct, finalText) {
        stopped = true;
        clearInterval(timer);
        updateManualProgressBox(btn, finalTitle, finalPct, finalText);
    };
}

async function submitManualJemmsVerify(sourceFolder, radioName, btn, presetVerifiedBy = "", presetRemark = "") {
    const picked = document.querySelector(`input[name="${radioName}"]:checked`);
    if (!picked) {
        alert("Please select PASS or FAIL first.");
        return false;
    }
    const decision = picked.value;
    let verifiedBy = String(presetVerifiedBy || "").trim();

    // If Recoverable Board Detail manual mode is enabled, reuse the header verifier.
    // This prevents asking Verified By again after the Enable button was already used.
    if (!verifiedBy && typeof recoverableManualVerifiedBy !== "undefined" && recoverableManualVerifiedBy) {
        verifiedBy = String(recoverableManualVerifiedBy || "").trim();
    }

    if (!verifiedBy) {
        verifiedBy = (prompt("Verified By / Emp No / Name:", "") || "").trim();
    }
    if (!verifiedBy) {
        alert("Verified By is required.");
        return false;
    }
    const remark = String(presetRemark || "Verified in JEMMS").trim();
    if (!confirm(`Confirm manual JEMMS ${decision}?

Source folder:
${sourceFolder}

${decision === "PASS" ? "Images will be copied to False Call and board will count as complete after copy reaches 100%." : "No image will be copied."}`)) {
        return false;
    }

    const stopProgress = startManualCopyProgress(btn, decision);
    if (btn) {
        btn.disabled = true;
        btn.innerText = decision === "PASS" ? "Copying..." : "Saving...";
    }

    try {
        const body = new URLSearchParams();
        body.set("source_folder", sourceFolder || "");
        body.set("decision", decision);
        body.set("verified_by", verifiedBy.trim());
        body.set("remark", remark.trim());
        const res = await fetch("/api/manual_jemms_verify", {
            method: "POST",
            headers: {"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
            body: body.toString(),
            cache: "no-store"
        });
        const raw = await res.text();
        let data = null;
        try {
            data = JSON.parse(raw);
        } catch (jsonErr) {
            throw new Error(`Manual verify API returned non-JSON response. HTTP ${res.status}. ${raw.slice(0, 160)}`);
        }
        if (!res.ok || data.status !== "OK") {
            stopProgress("Failed", 100, data.message || "Manual JEMMS verification failed.");
            alert(data.message || "Manual JEMMS verification failed.");
            if (btn) {
                btn.disabled = false;
                btn.innerText = "Save";
            }
            await loadSummary();
            await loadTisRows(true);
            return false;
        } else {
            const copied = Number(data.copied_images || 0);
            stopProgress("Completed 100%", 100, decision === "PASS" ? `Copy completed: ${copied} images copied.` : "Manual FAIL saved. No copy.");
            showNotice("success", data.message || "Manual JEMMS verification saved.");
            if (btn) {
                btn.innerText = "Saved";
            }
        }
        await loadSummary();
        await loadTisRows(true);
        return true;
    } catch (err) {
        stopProgress("Error", 100, err.message || String(err));
        alert("Manual JEMMS verify error: " + (err.message || err));
        if (btn) {
            btn.disabled = false;
            btn.innerText = "Save";
        }
        return false;
    }
}

function renderTisTableFiltered(rows) {
    // KPI stats come from server full CSV stats. Do not recalculate from current page only.
    const tbody = document.getElementById("tisTbody");
    if (!tbody) return;
    tbody.innerHTML = "";

    if (!rows || rows.length === 0) {
        tbody.innerHTML = `<tr><td colspan="13" style="text-align:center; color:#6b7280; padding:24px;">No TIS process record matches current filter.</td></tr>`;
        return;
    }

    tbody.innerHTML = rows.map((r, index) => {
        const rowClass = escapeHtml(r.RowClass || "");
        const boardResult = String(r.BoardResult || "INCOMPLETE").toUpperCase();
        const boardChipClass = boardResult === "COMPLETE" ? "status-complete" : "status-incomplete";
        const sourcePath = r.SourceFolder || "";
        const reportFolder = r.ReportFolder || r.FolderName || "-";
        const folderDt = r.FolderDateTime || "-";
        const dts = r.DateTimeStop || "-";
        const diffHms = r.TimeDiffHMS || "-";
        const diffSec = r.TimeDiffSec || "-";
        const timeVal = r.TimeValidation || "-";
        const failureLabel = r.FailureLabel || "-";
        return `
            <tr title="${escapeHtml(sourcePath)}">
                <td>${index + 1}</td>
                <td><b>${escapeHtml(r.Machine || "-")}</b></td>
                <td><span class="project-link" onclick="openFolder('${escapeJs(r.OutputFolder || r.SourceFolder || "")}')">${escapeHtml(r.Project || "-")}</span></td>
                <td class="customer-text">${escapeHtml(r.Customer || "-")}</td>
                <td>
                    <div class="folder-name compact-folder" onclick="openFolder('${escapeJs(r.SourceFolder || "")}')">${escapeHtml(reportFolder)}</div>
                </td>
                <td class="serial">${escapeHtml(r.Serial || "-")}</td>
                <td>${escapeHtml(r.ProcessStep || "-")}</td>
                <td class="dt-cell"><b>FDT :</b> ${escapeHtml(folderDt)}<br><b>DTS :</b> ${escapeHtml(dts)}<br><b style="color:#f97316;">DIFF :</b> ${escapeHtml(diffHms)} <span style="color:#64748b;">(${escapeHtml(diffSec)} sec)</span><br><span style="font-weight:800; color:${timeVal === 'MATCH' ? '#16a34a' : '#dc2626'};">${escapeHtml(timeVal)}</span></td>
                <td>${escapeHtml(failureLabel)}</td>
                <td class="${rowClass}">${escapeHtml(r.TISResult || "-")}</td>
                <td><span class="status-chip ${boardChipClass}">${escapeHtml(boardResult)}</span></td>
                <td class="image-count">${Number(r.CopiedImages || 0)} Images</td>
                <td class="${rowClass}">${renderManualVerifyCell(r, index)}</td>
            </tr>
        `;
    }).join("");

    const box = document.getElementById("tisTableBox");
    if (box) { box.scrollTop = box.scrollHeight; }
}

function populateMachineFilter(rows) {
    const sel = document.getElementById("filterMachine");
    if (!sel) return;

    const current = sel.value || "ALL";
    const machines = Array.from(new Set((rows || []).map(r => String(r.MACHINE || "-")).filter(v => v && v !== "-"))).sort();

    sel.innerHTML = `<option value="ALL">All</option>` + machines.map(m => `<option value="${escapeHtml(m)}">${escapeHtml(m)}</option>`).join("");

    if (machines.includes(current)) {
        sel.value = current;
    } else {
        sel.value = "ALL";
    }
}


function parseSourceDateForSort(sourceText) {
    const m = String(sourceText || "").match(/^([A-Za-z]+)-(20\d{2})$/);
    if (!m) return 0;
    const months = {JANUARY:1,FEBRUARY:2,MARCH:3,APRIL:4,MAY:5,JUNE:6,JULY:7,AUGUST:8,SEPTEMBER:9,OCTOBER:10,NOVEMBER:11,DECEMBER:12};
    return (Number(m[2]) * 100) + (months[m[1].toUpperCase()] || 0);
}

function populateSourceFilter(rows) {
    const sel = document.getElementById("filterSource");
    if (!sel) return;

    const current = sel.value || "ALL";
    const sourceSet = new Set();

    (rows || []).forEach(r => {
        const src = String(r.SOURCE || "-").trim();
        if (!src || src === "-" || src.toUpperCase() === "UNKNOWN") return;
        src.split(",").forEach(part => {
            const clean = part.replace(/\+\d+\s*more/i, "").trim();
            if (clean) sourceSet.add(clean);
        });
    });

    const sources = Array.from(sourceSet).sort((a, b) => parseSourceDateForSort(b) - parseSourceDateForSort(a) || a.localeCompare(b));
    sel.innerHTML = `<option value="ALL">All</option>` + sources.map(s => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join("");

    sel.value = sources.includes(current) ? current : "ALL";
}

function getFilteredSummaryRows() {
    const status = (document.getElementById("filterStatus")?.value || "ALL").toUpperCase();
    const machine = document.getElementById("filterMachine")?.value || "ALL";
    const source = document.getElementById("filterSource")?.value || "ALL";
    const projectText = (document.getElementById("filterProject")?.value || "").trim().toUpperCase();

    return (allSummaryRows || []).filter(r => {
        const rowStatus = String(r.STATUS || "").toUpperCase();
        const rowMachine = String(r.MACHINE || "-");
        const rowSource = String(r.SOURCE || "-");
        const rowProject = String(r.PROJECT || "").toUpperCase();

        if (status !== "ALL" && rowStatus !== status) return false;
        if (machine !== "ALL" && rowMachine !== machine) return false;
        if (source !== "ALL" && !rowSource.split(",").map(x => x.trim()).includes(source)) return false;
        if (projectText && !rowProject.includes(projectText)) return false;
        return true;
    });
}

function applySummaryFilters() {
    summaryPage = 1;
    renderTableFiltered(getFilteredSummaryRows());
    renderTisTableFiltered(getFilteredTisRows());
}

function resetSummaryFilters() {
    const status = document.getElementById("filterStatus");
    const machine = document.getElementById("filterMachine");
    const source = document.getElementById("filterSource");
    const project = document.getElementById("filterProject");
    if (status) status.value = "ALL";
    if (machine) machine.value = "ALL";
    if (source) source.value = "ALL";
    if (project) project.value = "";
    applySummaryFilters();
}

function renderTable(rows) {
    allSummaryRows = rows || [];
    populateMachineFilter(allSummaryRows);
    populateSourceFilter(allSummaryRows);
    applySummaryFilters();
}

function changeSummaryPage(delta) {
    const filtered = getFilteredSummaryRows();
    const maxPage = Math.max(1, Math.ceil(filtered.length / SUMMARY_PAGE_SIZE));
    summaryPage = Math.max(1, Math.min(maxPage, summaryPage + delta));
    renderTableFiltered(filtered);
}

function renderTableFiltered(rows) {
    const tbody = document.getElementById("tbody");
    const allRows = allSummaryRows || [];
    rows = rows || [];
    const total = allRows.length;
    const complete = allRows.filter(r => r.STATUS === "COMPLETE").length;
    const totalImages = allRows.reduce((sum, r) => sum + Number(r.TOTAL_IMAGES || 0), 0);
    document.getElementById("totalProject").innerText = total;
    document.getElementById("completeProject").innerText = complete;
    document.getElementById("incompleteProject").innerText = total - complete;
    document.getElementById("totalImages").innerText = totalImages;

    const maxPage = Math.max(1, Math.ceil(rows.length / SUMMARY_PAGE_SIZE));
    summaryPage = Math.max(1, Math.min(maxPage, summaryPage));
    const startIndex = (summaryPage - 1) * SUMMARY_PAGE_SIZE;
    const pageRows = rows.slice(startIndex, startIndex + SUMMARY_PAGE_SIZE);
    const filterCount = document.getElementById("filterCount");
    if (filterCount) {
        const fc = rows.filter(r => r.STATUS === "COMPLETE").length;
        filterCount.innerHTML = `Page ${summaryPage}/${maxPage} • Showing ${pageRows.length} of ${rows.length} filtered project(s) • Complete: ${fc} • Incomplete: ${rows.length-fc} ` +
        `<button type="button" onclick="changeSummaryPage(-1)" ${summaryPage<=1?'disabled':''}>◀ Previous</button> `+
        `<button type="button" onclick="changeSummaryPage(1)" ${summaryPage>=maxPage?'disabled':''}>Next ▶</button>`;
    }
    if (!pageRows.length) {
        tbody.innerHTML = `<tr><td colspan="11" style="text-align:center; color:#6b7280; padding:30px;">No project matches current filter.</td></tr>`;
        return;
    }
    tbody.innerHTML = pageRows.map((r, i) => `
        <tr>
            <td>${startIndex+i+1}</td><td><b>${escapeHtml(r.MACHINE||"-")}</b></td>
            <td><span class="project-link" onclick="openFolder('${escapeJs(r.PROJECT_FOLDER||"")}')">${escapeHtml(r.PROJECT)}</span></td>
            <td class="customer-text">${escapeHtml(r.CUSTOMER||"-")}</td>
            <td class="source-text"><b>${escapeHtml(r.SOURCE||"-")}</b></td>
            <td class="complete-text">${escapeHtml(r.COMPLETE)}</td>
            <td class="recoverable-text">${renderRecoverableCell(r)}</td>
            <td class="image-count"><span class="project-link" onclick="openFolder('${escapeJs(r.PROJECT_FOLDER||"")}')">${Number(r.TOTAL_IMAGES||0)} Images</span></td>
            <td class="eta-cell">${escapeHtml(r.ETA||"-")}</td>
            <td class="serial">${renderSerial(r.SERIAL)}</td><td>${renderStatusActions(r)}</td>
        </tr>`).join("");
}

function scheduleAutoRefresh(){clearTimeout(autoRefreshTimer);autoRefreshTimer=setTimeout(async()=>{if(pageIsActive())await loadAutoScanInfo();scheduleAutoRefresh();},10000);}
function scheduleSummaryRefresh(){clearTimeout(summaryRefreshTimer);summaryRefreshTimer=setTimeout(async()=>{if(pageIsActive())await loadSummary();scheduleSummaryRefresh();},SUMMARY_REFRESH_MS);}
function scheduleTisRefresh(){clearTimeout(tisRefreshTimer);tisRefreshTimer=setTimeout(async()=>{if(pageIsActive()&&!progressTimer)await loadTisRows(true);scheduleTisRefresh();},SUMMARY_REFRESH_MS);}
function startDashboardRefreshLoops(){scheduleAutoRefresh();scheduleSummaryRefresh();scheduleTisRefresh();}
window.addEventListener("beforeunload",()=>{clearTimeout(autoRefreshTimer);clearTimeout(summaryRefreshTimer);clearTimeout(tisRefreshTimer);if(autoCountdownTimer)clearInterval(autoCountdownTimer);if(progressTimer)clearInterval(progressTimer);});
document.addEventListener("visibilitychange",()=>{if(!document.hidden){loadAutoScanInfo();loadSummary();if(!progressTimer)loadTisRows(true);}});

setDashboardLoadProgress(5, "Loading dashboard data...", "Starting dashboard", "Connecting to server");
loadDefaults();
loadAutoScanInfo();
startAutoCountdownTimer();
loadSummary();
loadTisRows(true);
startDashboardRefreshLoops();
</script>
</body>
</html>
'''


if __name__ == "__main__":
    print_result_csv_diagnostics()
    GOOD_SAMPLE_ROOT.mkdir(parents=True, exist_ok=True)
    print("GOOD SAMPLE PROJECT DASHBOARD STARTED", flush=True)
    print("Config file       :", CONFIG_FILE)
    print("Source root       :", SOURCE_ROOT)
    print("Selected machine  :", SELECTED_MACHINE or "AUTO SEARCH")
    print("Selected year     :", SELECTED_YEAR or "AUTO SEARCH")
    print("Date modified from:", SELECTED_DATE_FROM or "AUTO")
    print("Date modified to  :", SELECTED_DATE_TO or "AUTO")
    print("Scan root(s)      :")
    for p in SCAN_ROOTS:
        print("  -", p)
    print("Good sample root  :", GOOD_SAMPLE_ROOT)
    print("Result CSV        :", RESULT_CSV)
    print(r"Output folders    : GOOD_SAMPLE\Machine\Project\False Call / True Call only. Images copied only from folders containing 'component image'.")
    print("Open legacy dash  : http://localhost:8070/ImagesLabelling")
    print("Open analytics    : http://localhost:8070/analytics")
    # Start auto-scan scheduler. It only runs scans when Auto Scan is ON.
    AUTO_SCAN_THREAD = threading.Thread(target=auto_scan_scheduler_loop, daemon=True)
    AUTO_SCAN_THREAD.start()
    time.sleep(0.2)
    print("Auto scheduler alive:", AUTO_SCAN_THREAD.is_alive(), flush=True)
    print("Auto scan config  :", AUTO_SCAN_CONFIG_FILE)
    print("Auto scan default : OFF (manual scan remains unchanged until enabled on dashboard)")
    app.run(host="0.0.0.0", port=8070, debug=False, threaded=True, use_reloader=False)
