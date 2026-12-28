import os
import json
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(BASE_DIR, "validator_settings.json")
DB_PATH = os.path.join(BASE_DIR, "dryrun_tracker.db")
CACHE_WEIGHTS_DIR = os.path.join(BASE_DIR, "cache", "weights")
DRY_RUN_OUTPUTS_DIR = os.path.join(BASE_DIR, "dry_run_outputs")
UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")

for _d in (CACHE_WEIGHTS_DIR, DRY_RUN_OUTPUTS_DIR, UPLOADS_DIR):
    os.makedirs(_d, exist_ok=True)

HOST = "0.0.0.0"
PORT = int(os.getenv("PORT", 5056))

# Default configuration values (overridable by validator_settings.json or env vars)
DEFAULT_SETTINGS = {
    "aoi_history_excel": os.getenv(
        "AOI_HISTORY_EXCEL",
        r"c:\Users\4209121\OneDrive - Jabil\Documents\yolo\Documents yoolo\AOI history.xlsx",
    ),
    "primary_archive_root": os.getenv(
        "PRIMARY_ARCHIVE_ROOT",
        r"\\mypenm0vdspc01\vdspc_image\2026",
    ),
    "secondary_archive_roots": [
        r"\\pennypro03\vdspc_image\2026",
    ],
    "aop_machine_summary_dir": os.getenv(
        "AOP_MACHINE_SUMMARY_DIR",
        r"\\mypenm0vdspc01\vdspc_image\AOP Machine Summary",
    ),
    "weights_dir": os.getenv(
        "WEIGHTS_DIR",
        r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\weights",
    ),
    "training_metrics_dir": os.getenv(
        "TRAINING_METRICS_DIR",
        r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Metrics",
    ),
    "ini_summary_dir": os.getenv(
        "INI_SUMMARY_DIR",
        r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Summary",
    ),
    "error_code_file": os.getenv(
        "ERROR_CODE_FILE",
        r"c:\Users\4209121\OneDrive - Jabil\Documents\yolo\yolo\errorCode.txt",
    ),
    "confidence_threshold": 0.98,
    "default_max_boards_per_model": 5,
    "cache_weights_locally": True,
    "scan_max_workers": 16,
    "date_padding_days": 1,
}

# Exact 3D defect failure override list from V3_try.py
DEFECT_3D_OVERRIDE_LIST = {
    "BILLBOARD",
    "COPLANARITY",
    "LIFTED LEAD",
    "MISSING",
    "NON WETTING",
    "RAISED",
    "TOMBSTONED",
}

# Server -> archive root mapping (2026 folder shares)
SERVER_ARCHIVE_MAP = {
    "MYPENM0VDSPC01": r"\\mypenm0vdspc01\vdspc_image\2026",
    "PENNYPRO03": r"\\pennypro03\vdspc_image\2026",
}

# Machine metadata mapping aligned with Yolo web dashboard/config.py
MACHINE_SERVER_MAP = {
    "MY16420010": {"station": "AOP", "workcell": "AOP", "bay": "5A", "server": "MYPENM0VDSPC01", "plant": "Plant 1"},
    "MY16420044": {"station": "AOP", "workcell": "AOP", "bay": "5B", "server": "MYPENM0VDSPC01", "plant": "Plant 1"},
    "MY16420094": {"station": "AOP", "workcell": "AOP", "bay": "6", "server": "MYPENM0VDSPC01", "plant": "Plant 1"},
    "MY16420102": {"station": "AOP", "workcell": "Arista", "bay": "211Bot", "server": "MYPENM13VDSPC01", "plant": "JPE"},
    "MY16420098": {"station": "AOP", "workcell": "Arista", "bay": "211Top", "server": "MYPENM13VDSPC01", "plant": "JPE"},
    "MY16420034": {"station": "AOP", "workcell": "Arista", "bay": "212Bot", "server": "MYPENM13VDSPC01", "plant": "JPE"},
    "MY16420099": {"station": "AOP", "workcell": "Arista", "bay": "212Top", "server": "MYPENM13VDSPC01", "plant": "JPE"},
    "MY16420114": {"station": "AOP", "workcell": "Arista", "bay": "213Bot", "server": "MYPENM13VDSPC01", "plant": "JPE"},
    "MY16420185": {"station": "AOP", "workcell": "Arista", "bay": "213Top", "server": "MYPENM13VDSPC01", "plant": "JPE"},
    "MY16420013": {"station": "AOP", "workcell": "Arista", "bay": "215Bot", "server": "MYPENM13VDSPC01", "plant": "JPE"},
    "MY16420081": {"station": "AOP", "workcell": "Arista", "bay": "215Top", "server": "MYPENM13VDSPC01", "plant": "JPE"},
    "MY16420076": {"station": "AOP", "workcell": "iMED", "bay": "4Top", "server": "PENNYPRO03", "plant": "Plant 1"},
    "MY16420040": {"station": "AOP", "workcell": "iMED", "bay": "4Bot", "server": "PENNYPRO03", "plant": "Plant 1"},
    "MY16420075": {"station": "AOP", "workcell": "iMED", "bay": "11Bot", "server": "PENNYPRO03", "plant": "Plant 1"},
    "MY13500527A": {"station": "AOP", "workcell": "KEYSIGHT", "bay": "15", "server": "PENNYPRO03", "plant": "Plant 1"},
    "MY13500522": {"station": "AOP", "workcell": "KEYSIGHT", "bay": "16A", "server": "PENNYPRO03", "plant": "Plant 1"},
    "MY13500524A": {"station": "AOP", "workcell": "KEYSIGHT", "bay": "16B", "server": "PENNYPRO03", "plant": "Plant 1"},
    "MY13500066": {"station": "AOP", "workcell": "KEYSIGHT", "bay": "18", "server": "PENNYPRO03", "plant": "Plant 1"},
    "MY13500190": {"station": "AOP", "workcell": "Medtronic", "bay": "8Bot", "server": "PENNYPRO03", "plant": "Plant 1"},
    "MY0929P202": {"station": "AOP", "workcell": "Medtronic", "bay": "8Top", "server": "PENNYPRO03", "plant": "Plant 1"},
    "MY16420115": {"station": "AOP", "workcell": "ResMed", "bay": "7Bot", "server": "PENNYPRO03", "plant": "Plant 1"},
    "MY16420126": {"station": "AOP", "workcell": "ResMed", "bay": "7Top", "server": "PENNYPRO03", "plant": "Plant 1"},
    "MY13500075": {"station": "AOP", "workcell": "AOP", "bay": "14Bot", "server": "MYPENM0VDSPC01", "plant": "Plant 1"},
    "MY13500074": {"station": "AOP", "workcell": "AOP", "bay": "14Top", "server": "MYPENM0VDSPC01", "plant": "Plant 1"},
    "MY13500073": {"station": "AOP", "workcell": "AOP", "bay": "-", "server": "MYPENM0VDSPC01", "plant": "Plant 1"},
}

_settings_lock = threading.Lock()


def load_settings():
    """Load persisted settings merged with defaults."""
    settings = dict(DEFAULT_SETTINGS)
    settings["secondary_archive_roots"] = list(DEFAULT_SETTINGS["secondary_archive_roots"])
    with _settings_lock:
        if os.path.isfile(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                if isinstance(saved, dict):
                    for k, v in saved.items():
                        if k in settings:
                            settings[k] = v
            except Exception:
                pass
    # Normalize numeric types
    try:
        settings["confidence_threshold"] = max(0.0, min(1.0, float(settings["confidence_threshold"])))
    except Exception:
        settings["confidence_threshold"] = DEFAULT_SETTINGS["confidence_threshold"]
    try:
        settings["default_max_boards_per_model"] = max(1, int(settings["default_max_boards_per_model"]))
    except Exception:
        settings["default_max_boards_per_model"] = DEFAULT_SETTINGS["default_max_boards_per_model"]
    try:
        settings["scan_max_workers"] = max(1, min(64, int(settings["scan_max_workers"])))
    except Exception:
        settings["scan_max_workers"] = DEFAULT_SETTINGS["scan_max_workers"]
    try:
        settings["date_padding_days"] = max(0, min(7, int(settings["date_padding_days"])))
    except Exception:
        settings["date_padding_days"] = DEFAULT_SETTINGS["date_padding_days"]
    settings["cache_weights_locally"] = bool(settings.get("cache_weights_locally", True))
    if isinstance(settings.get("secondary_archive_roots"), str):
        settings["secondary_archive_roots"] = [
            x.strip() for x in settings["secondary_archive_roots"].splitlines() if x.strip()
        ]
    return settings


def save_settings(updates):
    """Persist partial or full settings updates to validator_settings.json."""
    current = load_settings()
    for k, v in (updates or {}).items():
        if k not in DEFAULT_SETTINGS:
            continue
        if k == "secondary_archive_roots":
            if isinstance(v, str):
                current[k] = [x.strip() for x in v.replace(";", "\n").splitlines() if x.strip()]
            elif isinstance(v, list):
                current[k] = [str(x).strip() for x in v if str(x).strip()]
        elif k in ("confidence_threshold",):
            current[k] = max(0.0, min(1.0, float(v)))
        elif k in ("default_max_boards_per_model", "scan_max_workers", "date_padding_days"):
            current[k] = int(v)
        elif k == "cache_weights_locally":
            current[k] = bool(v)
        else:
            current[k] = str(v).strip()

    with _settings_lock:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(current, f, indent=2)
    return load_settings()


def get_all_archive_roots(settings=None):
    """Return deduplicated list of configured archive roots."""
    s = settings or load_settings()
    roots = []
    for r in [s.get("primary_archive_root", "")] + list(s.get("secondary_archive_roots", [])):
        r_clean = str(r or "").strip().rstrip("\\/")
        if r_clean and r_clean.lower() not in {x.lower() for x in roots}:
            roots.append(r_clean)
    return roots


def get_machine_meta(machine):
    """Resolve workcell, bay, server, station, plant for a machine name."""
    clean = str(machine or "").strip()
    if clean.upper().startswith("NA_"):
        clean = clean[3:].strip()
    for k, v in MACHINE_SERVER_MAP.items():
        if k.upper() == clean.upper():
            return dict(v)
    return {"station": "AOP", "workcell": "-", "bay": "-", "server": "-", "plant": "-"}


def get_preferred_archive_roots_for_machine(machine, settings=None):
    """Return archive roots ordered with the machine's mapped server root first."""
    all_roots = get_all_archive_roots(settings)
    meta = get_machine_meta(machine)
    server = str(meta.get("server", "")).upper()
    preferred = SERVER_ARCHIVE_MAP.get(server, "").rstrip("\\/")
    if preferred:
        ordered = [r for r in all_roots if r.lower() == preferred.lower()]
        if not ordered:
            ordered = [preferred]
        for r in all_roots:
            if r.lower() not in {x.lower() for x in ordered}:
                ordered.append(r)
        return ordered
    return all_roots
