"""
AOI Bad / No-Predict Image Filtering with YOLO Classification.

Workflow:
1. Locate the target machine folder (or watch for newly arrived folders).
2. Skip the folder if it already contains yoloAI.json (= already processed).
3. Read AIResult.json from the machine folder.
4. Extract the product/model name (e.g. from panel_info.model_name).
5. Find components whose AOI inspection result is "BAD" or "NO PREDICT".
6. Find corresponding JPG images by reference designator (ref_des) or image attributes.
7. Load the corresponding trained YOLO classification model weights (<model_name>.pt).
8. Classify each target image:
   - If YOLO predicts "falsecall" / "pass" with high confidence -> Move image to AI_Output.
   - If YOLO predicts "truecall" / "bad" / "fail" or uncertain -> Keep image for operator buy-off.
   - If confidence is below threshold -> Classify as "unknown", keep image.
9. Parse CPI *.rep file and errorCode.txt to extract and standardize error components.
10. Override 3D defects (BILLBOARD, COPLANARITY, etc.) to truecall regardless of YOLO prediction.
11. Map board serial prefix to customer name/division via confcustomer.ini.
12. Optionally copy falsecall images to Good Template Learning for active learning.
13. Optionally copy unknown images to Unknown_Collection for future training.
14. Write enriched yoloAI.json inside the machine folder.

Folder naming convention:
- Incoming machine folders arrive named NA_<serial>[@$@]<YYYY-MM-DD-HH-MM-SS>,
  e.g. NA_MY16420094[@$@]2026-09-14-18-02-54. Continuous watch mode only picks
  up folders matching this exact template (see is_target_machine_folder()).
- Once a folder has fully finished processing (real run only, not dry-run),
  the "NA_" prefix is stripped, e.g. MY16420094[@$@]2026-09-14-18-02-54
  (see rename_processed_folder()). This also means the folder no longer
  matches the watch template, so it's never picked up again.

Notes:
- In DRY-RUN mode (no --delete) yoloAI.json is NOT written and the folder is
  NOT renamed, so a later real run will still find and process it.
- Folders that fail (bad JSON, missing model, ...) get no yoloAI.json, so they are
  retried the next time the script starts. In --watch mode they are not retried
  within the same session, to avoid spamming errors every poll.
- To force a folder to be processed again, delete its yoloAI.json (and, if it
  was renamed, restore the "NA_" prefix so watch mode picks it up again).
"""

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
import argparse
import configparser
import json
import os
import re
import shutil
import sys
import time

try:
    from ultralytics import YOLO
except ImportError:
    YOLO = None


# ============================================================
# CONFIGURATION — loaded from Pconfig.ini beside the script/exe
# ============================================================

def _get_base_dir() -> str:
    """Return the directory that contains the running script or frozen exe."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.abspath(".")

_PCONFIG_PATH = Path(_get_base_dir()) / "Pconfig.ini"

def _load_pconfig() -> configparser.ConfigParser:
    """Read Pconfig.ini if it exists; otherwise return an empty parser."""
    cfg = configparser.ConfigParser()
    if _PCONFIG_PATH.exists():
        cfg.read(str(_PCONFIG_PATH))
    else:
        print(f"[WARNING] Pconfig.ini not found at {_PCONFIG_PATH} — using built-in defaults.")
    return cfg

_pcfg = _load_pconfig()

# ── Paths ──
IMAGE_ROOT = Path(_pcfg.get("Paths", "image_root",
    fallback=r"C:\Users\4209121\OneDrive - Jabil\Documents\Dummy data"))

WEIGHTS_DIR = Path(_pcfg.get("Paths", "weights_dir",
    fallback=r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\weights"))

_confcust_raw = _pcfg.get("Paths", "confcustomer_path", fallback="").strip()
CONFCUSTOMER_PATH = Path(_confcust_raw) if _confcust_raw else Path(_get_base_dir()) / "confcustomer.ini"

_errcode_raw = _pcfg.get("Paths", "error_code_file", fallback="").strip()
ERROR_CODE_FILE = Path(_errcode_raw) if _errcode_raw else Path(_get_base_dir()) / "errorCode.txt"

GOOD_TEMPLATE_ROOT = Path(_pcfg.get("Paths", "good_template_root",
    fallback=r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning"))

UNKNOWN_COLLECTION_DIR = Path(_pcfg.get("Paths", "unknown_collection_dir",
    fallback=r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Temporary Test result\Unknown_Collection"))

# External root for AI Output — classified images are placed under
# <ai_output_root>/<machine_folder_name>/ instead of inside the machine folder.
_ai_output_raw = _pcfg.get("Paths", "ai_output_root", fallback="").strip()
AI_OUTPUT_ROOT = Path(_ai_output_raw) if _ai_output_raw else None

# ── YOLO inference settings ──
IMAGE_SIZE = _pcfg.getint("YOLO", "image_size", fallback=224)
CONFIDENCE_THRESHOLD = _pcfg.getfloat("YOLO", "confidence_threshold", fallback=0.50)

# ── Processing settings ──
DELETE_ENABLED = _pcfg.getboolean("Processing", "delete_enabled", fallback=False)
LOG_FILENAME = _pcfg.get("Processing", "log_filename", fallback="yoloAI.json")
AI_OUTPUT_FOLDER = _pcfg.get("Processing", "ai_output_folder", fallback="AI_Output")

# Path where machine folders are copied for dry-run edits (optional)
_dry_run_raw = _pcfg.get("Processing", "dry_run_copy_path", fallback="").strip()
DRY_RUN_COPY_PATH: Optional[Path] = Path(_dry_run_raw) if _dry_run_raw else None

# Active learning — can be overridden by --learn CLI flag
ENABLE_LEARNING = _pcfg.getboolean("Processing", "enable_learning", fallback=False)

# process_machine_folder() statuses that count as "finished" (log gets written)
FINISHED_STATUSES = ("COMPLETED", "OK_NO_TARGETS")

# ── Machine folder naming convention ──
# Incoming (still being written to / not yet finalized) folders arrive as:
#     NA_<serial>[@$@]<YYYY-MM-DD-HH-MM-SS>
#     e.g. NA_MY16420094[@$@]2026-09-14-18-02-54
# Continuous watch mode only picks up folders matching this template. Once a
# folder has finished processing, the "NA_" prefix is stripped, e.g.:
#     MY16420094[@$@]2026-09-14-18-02-54
FOLDER_NAME_PREFIX = _pcfg.get("Processing", "folder_name_prefix", fallback="NA_")
FOLDER_SEP = "[@$@]"
FOLDER_NAME_PATTERN = re.compile(
    r"^" + re.escape(FOLDER_NAME_PREFIX) + r"[A-Za-z0-9]+" + re.escape(FOLDER_SEP) +
    r"\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}$"
)

# ── Watch mode parameters ──
WATCH_POLL_INTERVAL = _pcfg.getfloat("WatchMode", "poll_interval", fallback=4.0)
WATCH_SETTLE_SECONDS = _pcfg.getfloat("WatchMode", "settle_seconds", fallback=2.0)

# ── 3D Defect Override List ──
# Components flagged with these defect names in the CPI .rep file are forced
# to truecall regardless of what YOLO predicts, because they represent critical
# 3D inspection failures that the operator must buy-off.
_defect_raw = _pcfg.get("Defect3D", "defect_list",
    fallback="BILLBOARD, BILLBOARDING, COPLANARITY, LIFTED LEAD, MISSING, NON WETTING, RAISED, TOMBSTONED, MISSING LEAD")
DEFECT_3D_LIST = [d.strip() for d in _defect_raw.split(",") if d.strip()]


# ============================================================
# CUSTOMER CONFIG (confcustomer.ini)
# ============================================================

def load_customer_config(
    config_path: Path = CONFCUSTOMER_PATH,
) -> configparser.ConfigParser:
    """
    Load confcustomer.ini which maps board serial number prefixes
    to customer name and division.

    File format (INI, [CLIENT] section):
        CI=Cisco|Comm./Networking
        LM=LAMRESEARCH|LAMRESEARCH
    """
    cfg = configparser.ConfigParser()
    cfg.optionxform = str  # preserve case for keys
    if config_path.is_file():
        cfg.read(str(config_path), encoding="utf-8")
        print(f"  [OK] confcustomer.ini loaded ({len(cfg.options('CLIENT') if cfg.has_section('CLIENT') else [])} entries)")
    else:
        print(f"  [WARN] confcustomer.ini not found at: {config_path}")
        if "CLIENT" not in cfg:
            cfg["CLIENT"] = {}
    return cfg


def get_customer_info(
    board_code: str,
    customer_cfg: configparser.ConfigParser,
) -> Tuple[str, str]:
    """
    Extract the alphabetic prefix from a board code (e.g. 'CI' from 'CI-810-028295')
    and look it up in the [CLIENT] section of confcustomer.ini.

    Returns (customer_name, division_name) or ("UnknownCustomer", "UnknownDivision").
    """
    match = re.match(r"^([A-Z]+)", board_code, re.IGNORECASE)
    if not match:
        return "UnknownCustomer", "UnknownDivision"

    prefix = match.group(1).upper()

    if not customer_cfg.has_section("CLIENT"):
        return "UnknownCustomer", "UnknownDivision"

    if prefix not in customer_cfg["CLIENT"]:
        # Try shorter prefixes (3 char, then 2 char)
        found = False
        for length in range(len(prefix), 1, -1):
            short = prefix[:length]
            if short in customer_cfg["CLIENT"]:
                prefix = short
                found = True
                break
        if not found:
            return "UnknownCustomer", "UnknownDivision"

    raw_value = customer_cfg["CLIENT"][prefix]
    if "|" in raw_value:
        customer, division = raw_value.split("|", 1)
        return customer.strip(), division.strip()

    return raw_value.strip(), raw_value.strip()


# ============================================================
# ERROR CODE MAP (errorCode.txt)
# ============================================================

def load_error_code_map(file_path: Path = ERROR_CODE_FILE) -> Dict[str, str]:
    """
    Parse errorCode.txt to build a mapping from raw AOI defect names
    to standardized defect names.

    File format (semicolon-delimited):
        #errorCode default new
        0; pass;
        0001; Missing; Missing
        0080; Bridging; Short/Bridging

    Returns dict: {raw_name_lower: standardized_name}
    Only entries with a 3rd column (standardized name) are included.
    """
    mapping: Dict[str, str] = {}
    if not file_path.is_file():
        print(f"  [WARN] Error code file not found: {file_path}")
        return mapping

    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = [p.strip() for p in line.split(";") if p.strip()]
                if len(parts) >= 3:
                    mapping[parts[1].lower()] = parts[2]
        print(f"  [OK] Loaded {len(mapping)} standardized error mappings from {file_path.name}")
    except Exception as e:
        print(f"  [WARN] Error loading {file_path}: {e}")

    return mapping


def get_standardized_comment(
    raw_comment: str,
    error_code_map: Dict[str, str],
) -> str:
    """
    Look up a raw defect comment in the error code map and return the
    standardized name. Falls back to partial match, then returns the
    raw comment unchanged if no match.
    """
    if not raw_comment:
        return raw_comment

    # Exact match
    standardized = error_code_map.get(raw_comment.lower())
    if standardized:
        return standardized

    # Partial match
    for key, value in error_code_map.items():
        if key in raw_comment.lower():
            return value

    return raw_comment


# ============================================================
# CPI .REP FILE PARSING
# ============================================================

def read_rep_file(
    machine_folder: Path,
    error_code_map: Dict[str, str],
) -> Dict[str, str]:
    """
    Read and parse CPI *.rep files to extract defect information per component.

    The .rep file is a whitespace-delimited report from CPI AOI machines.
    We look for lines where the error code (column index 8) is non-zero,
    then extract the refdes and defect description.

    Returns dict: {refdes_lower: standardized_defect_comment}
    """
    rep_dict: Dict[str, str] = {}

    # Find cpi*.rep files in the folder
    rep_files = [
        f for f in os.listdir(machine_folder)
        if f.lower().startswith("cpi") and f.lower().endswith(".rep")
    ]
    if not rep_files:
        # Not an error — many folders won't have a .rep file
        return rep_dict

    rep_path = machine_folder / rep_files[0]
    print(f"  [REP] Reading: {rep_path.name}")

    try:
        with open(rep_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()

        # Find where actual data starts (after header line with "RefDes")
        data_start_idx = 0
        for idx, line in enumerate(lines):
            if "RefDes" in line and "Feeder" in line:
                data_start_idx = idx + 1
                break

        # Parse each data line
        for line_num, line in enumerate(lines[data_start_idx:], start=data_start_idx + 1):
            line = line.strip()
            if not line:
                continue

            parts = line.split()
            if len(parts) < 8:
                continue

            # Extract refdes (first column, may have board prefix like "4:u6")
            refdes_raw = parts[0]
            if ":" in refdes_raw:
                refdes = refdes_raw.split(":")[-1].lower()
            else:
                refdes = refdes_raw.lower()

            if len(parts) > 8:
                err_code = parts[8]
                if err_code != "0":
                    raw_comment = (
                        " ".join(parts[9:]).strip()
                        if len(parts) > 9
                        else "Unknown Defect"
                    )
                    standardized = get_standardized_comment(raw_comment, error_code_map)
                    rep_dict[refdes] = standardized

                    # Debug logging for first few entries
                    if len(rep_dict) <= 5:
                        print(
                            f"    Line {line_num}: {refdes} → "
                            f"ErrCode: {err_code}, Raw: '{raw_comment}', "
                            f"Standardized: '{standardized}'"
                        )

        print(f"  [REP] Parsed {len(rep_dict)} defect entries from {rep_path.name}")

    except Exception as e:
        print(f"  [WARN] Error reading .rep file: {e}")

    return rep_dict


# ============================================================
# REFDES EXTRACTION FROM FILENAMES
# ============================================================

def extract_refdes_from_filename(filename: str) -> Optional[str]:
    """
    Extract the reference designator (e.g. 'r431', 'c12', 'u6') from
    a component image filename.
    """
    match = re.search(r"([a-z]\d+)", filename, re.IGNORECASE)
    return match.group(1).lower() if match else None


# ============================================================
# JSON & COMPONENT PARSING
# ============================================================

def load_ai_result(machine_folder: Path) -> Dict[str, Any]:
    """Read and parse AIRESULT.json from the specified machine folder."""
    json_path = machine_folder / "AIRESULT.json"
    if not json_path.exists():
        raise FileNotFoundError(f"AIRESULT.json not found in:\n  {machine_folder}")

    with open(json_path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_model_name(data: Dict[str, Any]) -> str:
    """Extract product model name from AIRESULT.json data."""
    model_name = data.get("panel_info", {}).get("model_name")
    if model_name:
        return str(model_name).strip()
    raise ValueError("Could not find 'model_name' inside 'panel_info'.")


def find_components(obj: Any) -> List[Dict[str, Any]]:
    """
    Recursively find all component records in the AIResult.json tree.

    NOTE: in this schema a component entry looks like:
        {"metadata": {..., "ref_des": "r431", ...}, "ai_result": [{"result": "bad", ...}]}
    i.e. 'ref_des' and 'result' are NOT keys on the same dict (ref_des sits under
    'metadata', result sits inside each item of the 'ai_result' list). Walking for a
    single dict containing both keys directly (the old approach) never matches
    anything, which is why every run reported zero targets. Instead we walk for any
    dict that looks like a component wrapper: it has a 'metadata' dict (with a
    'ref_des' inside) and an 'ai_result' list.
    """
    components = []
    if isinstance(obj, dict):
        metadata = obj.get("metadata")
        ai_result = obj.get("ai_result")
        if isinstance(metadata, dict) and "ref_des" in metadata and isinstance(ai_result, list):
            components.append(obj)
        for v in obj.values():
            components.extend(find_components(v))
    elif isinstance(obj, list):
        for item in obj:
            components.extend(find_components(item))
    return components


def get_target_components(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Return one flattened record per (component, ai_result-entry) pair for ALL
    components. Each returned dict carries 'ref_des', 'result', 'metadata',
    and 'ai_result' (the specific matching ai_result entry) so downstream code
    doesn't need to re-dig through the nested structure.
    """
    all_components = find_components(data)
    targets = []
    for comp in all_components:
        metadata = comp.get("metadata", {})
        ref_des = metadata.get("ref_des", "")
        for ai in comp.get("ai_result", []):
            result = str(ai.get("result", "")).strip().lower()
            targets.append({
                "ref_des": ref_des,
                "result": result,
                "part_number": metadata.get("part_number"),
                "metadata": metadata,
                "ai_result": ai,
                })
    return targets


def find_component_image(machine_folder: Path, component: Dict[str, Any]) -> Optional[Path]:
    """Locate the image file corresponding to the given component."""
    ref_des = str(component.get("ref_des", "")).strip()
    if not ref_des:
        return None

    # Check explicit image filename fields, including the real location
    # metadata.image.2D / metadata.image.3D used by this schema.
    metadata = component.get("metadata", {})
    image_block = metadata.get("image", {}) if isinstance(metadata, dict) else {}
    candidate_names = []
    if isinstance(image_block, dict):
        candidate_names.append(image_block.get("2D"))
        candidate_names.append(image_block.get("3D"))

    # Fall back to older flat field names, in case other JSON exports use them.
    image_fields = ["image", "image_name", "image_path", "jpg", "jpg_image", "component_image"]
    for field in image_fields:
        val = component.get(field)
        if val:
            candidate_names.append(val)

    for val in candidate_names:
        if not val:
            continue
        candidate = machine_folder / Path(str(val)).name
        if candidate.is_file():
            return candidate

    # Search for matching .jpg filenames by reference designator.
    # Split the stem on both '_' and '-' so filenames like E_3331_1-r48
    # are correctly matched when searching for 'r48'.
    ref_lower = ref_des.lower()
    matches = [
        p for p in machine_folder.glob("*.jpg")
        if ref_lower in re.split(r"[_\-]", p.stem.lower())
    ]

    if not matches:
        return None

    if len(matches) == 1:
        return matches[0]

    # Prioritize suffix matches (e.g. board_r431.jpg or board-r431.jpg)
    for p in matches:
        stem_lower = p.stem.lower()
        if stem_lower.endswith(f"_{ref_lower}") or stem_lower.endswith(f"-{ref_lower}"):
            return p

    return matches[0]


def find_all_refdes_images(machine_folder: Path, ref_des: str) -> List[Path]:
    """
    Find ALL JPG images in machine_folder whose filename contains the given
    reference designator as an exact token (case-insensitive).

    The stem is split on both '_' and '-' so naming conventions like:
      - r48.jpg          (single board, bare refdes)
      - board_r48.jpg    (underscore-separated)
      - E_3331_1-r48.jpg (hyphen-separated, with panel board prefix in filename)
    are all matched when searching for 'r48'.

    Returns a list of all matching image paths, used to group primary
    (capital-letter start) and follower (lowercase start) images together.
    """
    ref_lower = ref_des.lower()
    return [
        p for p in machine_folder.glob("*.jpg")
        if ref_lower in re.split(r"[_\-]", p.stem.lower())
    ]


# ============================================================
# YOLO MODEL & INFERENCE
# ============================================================

def find_model(model_name: str, weights_dir: Path = WEIGHTS_DIR) -> Optional[Path]:
    """Locate the .pt model weights file by model name."""
    direct_path = weights_dir / f"{model_name}.pt"
    if direct_path.is_file():
        return direct_path

    # Case-insensitive fallback search
    if weights_dir.exists():
        model_name_lower = model_name.lower()
        for p in weights_dir.glob("*.pt"):
            if p.stem.lower() == model_name_lower:
                return p

    return None


def load_model(model_path: Path) -> Any:
    """Load Ultralytics YOLO model from file."""
    if YOLO is None:
        raise ImportError(
            "Ultralytics YOLO is not installed. Please run `pip install ultralytics`."
        )
    return YOLO(str(model_path))


def classify_image(
    model: Any,
    image_path: Path,
    imgsz: int = IMAGE_SIZE
) -> Tuple[Optional[str], float]:
    """Run YOLO classification on an image and return (predicted_class, confidence)."""
    results = model.predict(source=str(image_path), imgsz=imgsz, verbose=False)
    if not results or results[0].probs is None:
        return None, 0.0

    probs = results[0].probs
    class_id = int(probs.top1)
    confidence = float(probs.top1conf)
    class_name = results[0].names.get(class_id, str(class_id)).lower()

    return class_name, confidence


# ============================================================
# IMAGE HANDLING (MOVE TO AI_OUTPUT INSTEAD OF DELETE)
# ============================================================

def move_image_to_output(
    image_path: Path,
    machine_folder: Path,
    class_name: str,
    defect_comment: str = "",
    delete_enabled: bool = DELETE_ENABLED,
) -> bool:
    """
    Move an image to the AI_Output directory, renaming it with the
    classification suffix.

    If AI_OUTPUT_ROOT is configured, images go to:
        <ai_output_root>/<machine_folder_name>/<image_falsecall.jpg>
    Otherwise falls back to:
        <machine_folder>/AI_Output/<image_falsecall.jpg>
    """
    if AI_OUTPUT_ROOT is not None:
        output_dir = AI_OUTPUT_ROOT / machine_folder.name
    else:
        output_dir = machine_folder / AI_OUTPUT_FOLDER
    output_dir.mkdir(parents=True, exist_ok=True)

    # Build output filename with classification suffix
    stem = image_path.stem
    suffix_parts = [class_name]
    if defect_comment:
        suffix_parts.append(defect_comment.replace(" ", ""))
    new_name = f"{stem}_{'_'.join(suffix_parts)}{image_path.suffix}"
    dest = output_dir / new_name

    if not delete_enabled:
        print(f"    [DRY-RUN] Would move: {image_path.name} → {output_dir}/{new_name}")
        return False

    try:
        shutil.move(str(image_path), str(dest))
        print(f"    [MOVED] {image_path.name} → {output_dir}/{new_name}")
        return True
    except Exception as e:
        print(f"    [ERROR] Could not move {image_path.name}: {e}")
        return False


# ============================================================
# ACTIVE LEARNING - GOOD IMAGE & UNKNOWN COLLECTION
# ============================================================

def save_falsecall_to_learning(
    image_path: Path,
    model_name: str,
    serial: str,
    root: Path = GOOD_TEMPLATE_ROOT,
) -> None:
    """
    Copy a falsecall (PASS) image to the Good Template Learning folder
    for active learning / future retraining.

    Structure: <root>/<model_name>/False Call/<serial>_<image_name>.jpg
    """
    try:
        dest_dir = root / model_name / "False Call"
        dest_dir.mkdir(parents=True, exist_ok=True)

        safe_serial = re.sub(r'[\\/:*?"<>|]', "_", serial.strip()) or "UNKNOWN"
        out_name = f"{safe_serial}_{image_path.name}"
        dest = dest_dir / out_name

        if not dest.exists():
            shutil.copy2(str(image_path), str(dest))
            print(f"    [LEARN] Copied to Good Template: {out_name}")
    except Exception as e:
        print(f"    [WARN] Active learning copy failed: {e}")


def save_unknown_image(
    image_path: Path,
    model_name: str,
    storage_dir: Path = UNKNOWN_COLLECTION_DIR,
) -> None:
    """
    Copy an unknown-classified image to the Unknown_Collection folder
    for future training data curation.

    Structure: <storage_dir>/<model_name>/<image_name>.jpg
    """
    try:
        dest_dir = storage_dir / model_name
        dest_dir.mkdir(parents=True, exist_ok=True)

        dest = dest_dir / image_path.name
        if not dest.exists():
            shutil.copy2(str(image_path), str(dest))
            print(f"    [UNKNOWN] Saved to collection: {model_name}/{image_path.name}")
    except Exception as e:
        print(f"    [WARN] Unknown image save failed: {e}")


# ============================================================
# PER-FOLDER LOG (yoloAI.json) - ENRICHED FORMAT
# ============================================================

def get_log_path(machine_folder: Path) -> Path:
    """Path of the yoloAI.json log inside a machine folder."""
    return machine_folder / LOG_FILENAME


def is_already_processed(machine_folder: Path) -> bool:
    """A machine folder is 'processed' as soon as it contains yoloAI.json."""
    return get_log_path(machine_folder).is_file()


def write_processed_log(
    machine_folder: Path,
    stats: Dict[str, Any],
) -> bool:
    """
    Write enriched yoloAI.json into the machine folder.

    Content is a JSON object with classification details, customer info,
    defect details, and 3D overrides for full traceability.

    Written to a temp file first, then renamed, so a half-written file can never
    be mistaken for a finished log.
    """
    log_path = get_log_path(machine_folder)
    tmp_path = log_path.with_name(log_path.name + ".tmp")

    payload: Dict[str, Any] = {
        "model_name": stats.get("model_name", "UNKNOWN"),
        "customer": stats.get("customer", "Unknown"),
        "division": stats.get("division", "Unknown"),
        "timestamp": datetime.now().isoformat(),
        "total_components": stats.get("total", 0),
        "falsecall": stats.get("falsecall_count", 0),
        "truecall": stats.get("truecall_count", 0),
        "unknown": stats.get("unknown_count", 0),
        "moved_refdes": stats.get("moved_refdes", []),
        "kept_refdes": stats.get("kept_refdes", []),
        "defect_details": stats.get("defect_details", {}),
        "3d_overrides": stats.get("3d_overrides", []),
    }

    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp_path, log_path)
        print(f"  [LOG] Wrote enriched {LOG_FILENAME}")
        return True
    except Exception as e:
        print(f"  [WARNING] Could not write {LOG_FILENAME}: {e}")
        try:
            tmp_path.unlink()
        except OSError:
            pass
        return False

def finalize_log(
    machine_folder: Path,
    stats: Dict[str, Any],
    delete_enabled: bool,
) -> None:
    """Write yoloAI.json for a finished folder (real runs only, never in dry-run)."""
    if delete_enabled:
        write_processed_log(machine_folder, stats)
    else:
        preview_moved = stats.get("dry_run_refdes", [])
        print(
            f"  [DRY-RUN] {LOG_FILENAME} not written "
            f"(a real run would move: {json.dumps(preview_moved)})"
        )

def rename_processed_folder(machine_folder: Path, delete_enabled: bool) -> Path:
    """
    Once processing has fully finished, strip the "NA_" prefix from the
    machine folder name, e.g.:
        NA_MY16420094[@$@]2026-09-14-18-02-54  ->  MY16420094[@$@]2026-09-14-18-02-54

    Real runs only — dry-run mode never touches the filesystem, so the folder
    is left as-is (and will still match the NA_ template on the next poll).
    Returns the resulting path (unchanged if no rename was needed/possible).
    """
    if not delete_enabled:
        return machine_folder

    name = machine_folder.name
    if not name.startswith(FOLDER_NAME_PREFIX):
        return machine_folder

    new_name = name[len(FOLDER_NAME_PREFIX):]
    new_path = machine_folder.parent / new_name

    if new_path.exists():
        print(f"  [WARN] Cannot rename folder — target already exists: {new_name}")
        return machine_folder

    try:
        machine_folder.rename(new_path)
        print(f"  [RENAME] {name} -> {new_name}")
        return new_path
    except OSError as e:
        print(f"  [WARN] Could not rename folder {name!r}: {e}")
        return machine_folder

# ============================================================
# POST-CLASSIFICATION CLEANUP HELPERS
# ============================================================

def _prune_components_recursive(
    obj: Any,
    passed_lower: Set[str],
) -> Tuple[Any, int]:
    """
    Recursively walk the JSON tree and drop individual component wrapper dicts
    whose metadata.ref_des is in passed_lower.

    A component wrapper is identified by having both a 'metadata' dict (containing
    'ref_des') and an 'ai_result' list — exactly as produced by find_components().

    Returns (pruned_obj, removed_count).
    """
    removed = 0
    if isinstance(obj, list):
        result = []
        for item in obj:
            # Detect a component wrapper
            if isinstance(item, dict):
                meta = item.get("metadata")
                ai_r = item.get("ai_result")
                if (
                    isinstance(meta, dict)
                    and "ref_des" in meta
                    and isinstance(ai_r, list)
                ):
                    if str(meta["ref_des"]).strip().lower() in passed_lower:
                        removed += 1
                        continue  # ← prune: do NOT append
            pruned_item, sub = _prune_components_recursive(item, passed_lower)
            result.append(pruned_item)
            removed += sub
        return result, removed
    elif isinstance(obj, dict):
        result_dict: Dict[str, Any] = {}
        for k, v in obj.items():
            pruned_v, sub = _prune_components_recursive(v, passed_lower)
            result_dict[k] = pruned_v
            removed += sub
        return result_dict, removed
    return obj, 0


def prune_airesult_json(folder: Path, passed_lower: Set[str]) -> None:
    """
    Feature 1: Remove individual component records from AIRESULT.json for all
    components that were classified as PASS (falsecall).
    Only the component wrapper dict is removed; the surrounding panel/board
    structure is preserved even if it becomes empty.
    """
    json_path = folder / "AIRESULT.json"
    if not json_path.is_file():
        print("  [CLEANUP-1] AIRESULT.json not found — skipping.")
        return
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        pruned_data, removed = _prune_components_recursive(data, passed_lower)
        tmp_path = json_path.with_suffix(".json.tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(pruned_data, f, indent=2)
        os.replace(tmp_path, json_path)
        print(f"  [CLEANUP-1] AIRESULT.json pruned: {removed} component record(s) removed.")
    except Exception as e:
        print(f"  [CLEANUP-1] ERROR pruning AIRESULT.json: {e}")


def zero_errcode_in_rep(folder: Path, passed_lower: Set[str]) -> None:
    """
    Feature 2: In the cpi*.rep file, set ErrCode (column 8) to '0' and clear the
    defect description (columns 9+) for every line whose refdes matches a passed component.
    Leading whitespace and other columns are preserved.
    """
    rep_files = [
        f for f in os.listdir(folder)
        if f.lower().startswith("cpi") and f.lower().endswith(".rep")
    ]
    if not rep_files:
        print("  [CLEANUP-2] No cpi*.rep file found — skipping.")
        return

    rep_path = folder / rep_files[0]
    try:
        with open(rep_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()

        # Locate header line so we only edit data lines
        data_start_idx = 0
        for idx, line in enumerate(lines):
            if "RefDes" in line and "Feeder" in line:
                data_start_idx = idx + 1
                break

        modified_count = 0
        new_lines = list(lines)
        for i in range(data_start_idx, len(lines)):
            stripped = lines[i].strip()
            if not stripped:
                continue
            parts = stripped.split()
            if len(parts) <= 8:
                continue

            # Resolve refdes (handles board-prefix form like "4:u6")
            raw_rd = parts[0]
            refdes = raw_rd.split(":")[-1].lower() if ":" in raw_rd else raw_rd.lower()

            if refdes in passed_lower and parts[8] != "0":
                parts[8] = "0"
                # Drop columns 9+ (defect description)
                new_parts = parts[:9]
                leading_ws = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
                new_lines[i] = leading_ws + " ".join(new_parts) + "\n"
                modified_count += 1

        tmp_path = rep_path.with_suffix(".rep.tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
        os.replace(tmp_path, rep_path)
        print(f"  [CLEANUP-2] {rep_path.name}: ErrCode zeroed for {modified_count} line(s).")
    except Exception as e:
        print(f"  [CLEANUP-2] ERROR modifying .rep file: {e}")


def remove_from_3d_info(folder: Path, passed_lower: Set[str]) -> None:
    """
    Feature 3: Remove any line from 3D_info.txt that contains a refdes of a
    component classified as PASS (case-insensitive match).
    Silently skips if 3D_info.txt does not exist.
    """
    info_path = folder / "3D_info.txt"
    if not info_path.is_file():
        print("  [CLEANUP-3] 3D_info.txt not found — skipping.")
        return
    try:
        with open(info_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
        kept, removed = [], 0
        for line in lines:
            line_lower = line.lower()
            if any(rd in line_lower for rd in passed_lower):
                removed += 1
            else:
                kept.append(line)
        with open(info_path, "w", encoding="utf-8") as f:
            f.writelines(kept)
        print(f"  [CLEANUP-3] 3D_info.txt: {removed} line(s) removed.")
    except Exception as e:
        print(f"  [CLEANUP-3] ERROR modifying 3D_info.txt: {e}")


def remove_from_3d_rep(folder: Path, passed_lower: Set[str]) -> None:
    """
    Feature 4: Remove any log line from 3D_rep.txt that contains a refdes of a
    component classified as PASS (case-insensitive match).
    Silently skips if 3D_rep.txt does not exist.
    """
    rep_path = folder / "3D_rep.txt"
    if not rep_path.is_file():
        print("  [CLEANUP-4] 3D_rep.txt not found — skipping.")
        return
    try:
        with open(rep_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
        kept, removed = [], 0
        for line in lines:
            line_lower = line.lower()
            if any(rd in line_lower for rd in passed_lower):
                removed += 1
            else:
                kept.append(line)
        with open(rep_path, "w", encoding="utf-8") as f:
            f.writelines(kept)
        print(f"  [CLEANUP-4] 3D_rep.txt: {removed} line(s) removed.")
    except Exception as e:
        print(f"  [CLEANUP-4] ERROR modifying 3D_rep.txt: {e}")


def modify_repair_ticket(folder, passed_lower):
    """
    Feature 5: Edit repairTicket_pre.txt for all components classified as PASS.

    Line format (space-separated tokens):
      <refdes> ... <errcode> [#]pass ... <2D.jpg> <3D.jpg> - <status>

    For every line containing a passed refdes AND a [#]... token:
      1. Token immediately BEFORE the [#]... token  ->  '0'  (error code)
      2. Last 4 tokens  ->  'noImage noImage - -'   (image section cleared)

    Before:  j4 ... 200 [#]pass 0 date user E_3428_j4.jpg D_j4.jpg - noImage
    After:   j4 ... 0 [#]pass 0 date user noImage noImage - -
    """
    import os
    ticket_path = folder / "repairTicket_pre.txt"
    if not ticket_path.is_file():
        print("  [CLEANUP-5] repairTicket_pre.txt not found -- skipping.")
        return
    try:
        with open(ticket_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()

        modified_count = 0
        new_lines = []
        for line in lines:
            line_lower = line.lower()
            if "[#]" in line and any(rd in line_lower for rd in passed_lower):
                eol = "\r\n" if line.endswith("\r\n") else "\n"
                tokens = line.rstrip("\r\n").split()

                # Find the token that starts with [#] (e.g. "[#]pass")
                hash_idx = next(
                    (i for i, t in enumerate(tokens) if t.startswith("[#]")),
                    None,
                )

                if hash_idx is not None:
                    # 1. Token immediately before [#] token -> '0' (error code)
                    if hash_idx > 0:
                        tokens[hash_idx - 1] = "0"

                    # 2. Force the [#] token itself to '[#]pass'
                    tokens[hash_idx] = "[#]pass"

                    # 3. Last 4 tokens -> image section cleared
                    if len(tokens) >= 4:
                        tokens[-4] = "noImage"
                        tokens[-3] = "noImage"
                        tokens[-2] = "-"
                        tokens[-1] = "-"

                line = " ".join(tokens) + eol
                modified_count += 1
            new_lines.append(line)

        tmp_path = ticket_path.with_suffix(".txt.tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
        os.replace(tmp_path, ticket_path)
        print(f"  [CLEANUP-5] repairTicket_pre.txt: {modified_count} line(s) modified.")
    except Exception as e:
        print(f"  [CLEANUP-5] ERROR modifying repairTicket_pre.txt: {e}")

def post_classify_cleanup(
    machine_folder: Path,
    passed_refdes: Set[str],
    delete_enabled: bool,
    dry_run_copy_path: Optional[Path] = DRY_RUN_COPY_PATH,
) -> None:
    """
    Orchestrate post-classification cleanup operations for all components
    that were classified as PASS (falsecall).

    Operations:
      1. Prune AIRESULT.json component records
      2. Zero ErrCode in cpi*.rep
      3. Remove matched lines from 3D_info.txt
      4. Remove matched lines from 3D_rep.txt
      5. Rewrite matched lines in repairTicket_pre.txt

    delete_enabled=True  → edits applied directly inside machine_folder.
    delete_enabled=False → machine_folder is copied to dry_run_copy_path first;
                           all edits are made on the copy only.
    """
    if not passed_refdes:
        print("  [CLEANUP] No passed components — skipping post-classification cleanup.")
        return

    passed_lower = {r.strip().lower() for r in passed_refdes}
    print(f"\n  [CLEANUP] Post-classification cleanup for {len(passed_lower)} passed component(s): "
          f"{', '.join(sorted(passed_lower))}")

    if delete_enabled:
        work_folder = machine_folder
        print(f"  [CLEANUP] Editing files in place: {work_folder}")
    else:
        # Dry-run: stage a full copy and edit that instead
        if dry_run_copy_path is None:
            print(
                "  [DRY-RUN] 'dry_run_copy_path' not configured in Pconfig.ini "
                "— cannot perform cleanup preview. Set [Processing] dry_run_copy_path."
            )
            return
        work_folder = dry_run_copy_path / machine_folder.name
        print(f"  [DRY-RUN] Copying machine folder to staging area: {work_folder}")
        try:
            if work_folder.exists():
                shutil.rmtree(str(work_folder))
            shutil.copytree(str(machine_folder), str(work_folder))
            print("  [DRY-RUN] Copy complete — all edits apply to the copy only.")
        except Exception as e:
            print(f"  [DRY-RUN] ERROR copying folder for dry-run preview: {e} — aborting cleanup.")
            return

    prune_airesult_json(work_folder, passed_lower)
    zero_errcode_in_rep(work_folder, passed_lower)
    remove_from_3d_info(work_folder, passed_lower)
    remove_from_3d_rep(work_folder, passed_lower)
    modify_repair_ticket(work_folder, passed_lower)


# ============================================================
# MACHINE FOLDER DISCOVERY & PROCESSING
# ============================================================

def find_machine_folder(
    search_term: str,
    root: Path = IMAGE_ROOT,
    date: Optional[str] = None
) -> Path:
    """
    Locate a machine folder by full path, folder name, or machine serial number.
    Optionally restrict search to a specific date (YYYY-MM-DD).
    """
    direct = Path(search_term)
    if direct.is_dir():
        return direct

    if not root.exists():
        raise FileNotFoundError(f"Image root directory not accessible:\n  {root}")

    # If root itself matches or is the target folder
    if (root / "AIRESULT.json").exists():
        return root

    # Direct child match under root
    direct_child = root / search_term
    if direct_child.is_dir():
        return direct_child

    # Build search directories to inspect (both direct subfolders and date-organized folders)
    candidate_folders = []

    # 1. Direct subdirectories in root
    for p in root.iterdir():
        if p.is_dir() and not (p.name.isdigit() and len(p.name) == 4):
            candidate_folders.append(p)

    # 2. Date-organized subfolders
    if date:
        parts = date.replace("-", "/").split("/")
        if len(parts) != 3:
            raise ValueError(f"Invalid date format: {date!r} (expected YYYY-MM-DD)")
        year, month, day = parts
        date_dir = root / year / month.zfill(2) / day.zfill(2)
        if date_dir.exists():
            for p in date_dir.iterdir():
                if p.is_dir():
                    candidate_folders.append(p)
    else:
        for year_dir in sorted(root.glob("[0-9][0-9][0-9][0-9]"), reverse=True):
            for month_dir in sorted(year_dir.glob("[0-9][0-9]"), reverse=True):
                for day_dir in sorted(month_dir.glob("[0-9][0-9]"), reverse=True):
                    for p in day_dir.iterdir():
                        if p.is_dir():
                            candidate_folders.append(p)

    search_lower = search_term.strip().lower()
    matches = []

    for folder in candidate_folders:
        name_lower = folder.name.lower()
        if name_lower == search_lower:
            return folder
        if search_lower in name_lower:
            matches.append(folder)

    if not matches:
        raise FileNotFoundError(f"No machine folder matching '{search_term}' under: {root}")

    if len(matches) > 1:
        matches.sort(key=lambda p: p.name)
        print(f"\n[WARNING] Multiple matches found for '{search_term}'. Using most recent: {matches[-1].name}")
        return matches[-1]

    return matches[0]


def process_machine_folder(
    machine_folder: Path,
    weights_dir: Path = WEIGHTS_DIR,
    conf_threshold: float = CONFIDENCE_THRESHOLD,
    delete_enabled: bool = DELETE_ENABLED,
    customer_cfg: Optional[configparser.ConfigParser] = None,
    error_code_map: Optional[Dict[str, str]] = None,
    enable_learning: bool = False,
) -> Dict[str, Any]:
    """
    Process a single machine folder: filter BAD / NO-PREDICT images using YOLO.

    Integrates V3_try features:
    1. Customer mapping via confcustomer.ini
    2. CPI .rep parsing + errorCode.txt standardization
    3. 3D defect override to truecall
    4. Falsecall/truecall/unknown classification semantics
    5. Active learning (copy falsecall to Good Template, unknown to collection)

    Falsecall images are MOVED to AI_Output/ (not deleted).
    """
    print(f"\n{'=' * 70}")
    print(f"Processing Folder: {machine_folder.name}")
    print(f"{'=' * 70}")

    stats: Dict[str, Any] = {
        "model_name": "UNKNOWN",
        "customer": "Unknown",
        "division": "Unknown",
        "total": 0,
        "falsecall_count": 0,
        "truecall_count": 0,
        "unknown_count": 0,
        "not_found": 0,
        "failed": 0,
        "moved_refdes": [],     # ref_des of images moved to AI_Output
        "kept_refdes": [],      # ref_des of images kept (truecall/unknown)
        "dry_run_refdes": [],   # ref_des that WOULD be moved (dry-run preview only)
        "defect_details": {},   # {refdes: standardized_defect_name}
        "3d_overrides": [],     # refdes that were overridden by 3D defect match
        "status": "COMPLETED",
    }

    # Tracks refdes classified as PASS — used by post_classify_cleanup()
    passed_refdes: Set[str] = set()

    # ── Lazy-load configs if not provided ──
    if customer_cfg is None:
        customer_cfg = load_customer_config()
    if error_code_map is None:
        error_code_map = load_error_code_map()

    # 1. Read AIRESULT.json
    try:
        data = load_ai_result(machine_folder)
    except Exception as e:
        print(f"  [SKIP] Failed to load JSON: {e}")
        stats["status"] = f"SKIP: {e}"
        return stats

    # 2. Extract model name
    try:
        model_name = get_model_name(data)
        stats["model_name"] = model_name
    except Exception as e:
        print(f"  [SKIP] {e}")
        stats["status"] = f"SKIP: {e}"
        return stats

    print(f"  Product Model : {model_name}")

    # 3. Customer mapping from confcustomer.ini
    customer, division = get_customer_info(model_name, customer_cfg)
    stats["customer"] = customer
    stats["division"] = division
    print(f"  Customer      : {customer} ({division})")

    # 4. Parse CPI .rep file for defect info
    rep_dict = read_rep_file(machine_folder, error_code_map)
    if rep_dict:
        print(f"  REP Defects   : {len(rep_dict)} component(s) with defects")

    # 5. Identify target components
    targets = get_target_components(data)
    stats["total"] = len(targets)
    print(f"  Target Items  : {len(targets)} component(s)")

    if not targets:
        print("  [OK] No BAD or NO-PREDICT components found.")
        stats["status"] = "OK_NO_TARGETS"
        finalize_log(machine_folder, stats, delete_enabled)
        machine_folder = rename_processed_folder(machine_folder, delete_enabled)
        stats["final_folder"] = str(machine_folder)
        return stats

    # 6. Load YOLO model
    model_path = find_model(model_name, weights_dir=weights_dir)
    if model_path is None:
        print(f"  [ERROR] YOLO model '{model_name}.pt' not found in: {weights_dir}")
        stats["status"] = f"ERROR: Missing model {model_name}.pt"
        return stats

    print(f"  Model Weights : {model_path.name}")
    model = load_model(model_path)

    # 7. Extract serial number from folder name (for active learning)
    folder_serial = machine_folder.name
    if folder_serial.startswith(FOLDER_NAME_PREFIX):
        folder_serial = folder_serial[len(FOLDER_NAME_PREFIX):]
    if "[@$@]" in folder_serial:
        folder_serial = folder_serial.split("[@$@]")[0]

    # 8. Process each component — classify capital-letter images only,
    #    lowercase-start images with the same refdes follow the primary result.
    handled_refdes: Set[str] = set()  # track handled refdes to avoid re-processing
    print(f"\n{'-' * 70}")
    for idx, comp in enumerate(targets, start=1):
        ref_des = str(comp.get("ref_des", "UNKNOWN")).strip()
        # Strip board/panel prefix — e.g. "1:r48" (panel) → "r48" (component).
        # Single-board folders have no prefix, so this is a no-op for them.
        ref_des_clean = ref_des.split(":")[-1].strip() if ":" in ref_des else ref_des
        ref_des_lower = ref_des_clean.lower()
        aoi_result = str(comp.get("result", "UNKNOWN")).strip().upper()

        print(f"\n  [{idx}/{len(targets)}] {ref_des} (AOI: {aoi_result})")

        # Skip if this refdes was already handled by a previous target entry
        if ref_des_lower in handled_refdes:
            print(f"    [SKIP] refdes {ref_des_clean} already handled")
            continue
        handled_refdes.add(ref_des_lower)

        # Find ALL images matching this refdes in the folder
        all_images = find_all_refdes_images(machine_folder, ref_des_clean)
        if not all_images:
            print(f"    [NOT FOUND] No JPG found for {ref_des_clean}")

            stats["not_found"] += 1
            continue

        # Separate: primary (capital-letter start) vs followers (lowercase start)
        primary_img = None
        follower_images: List[Path] = []
        for p in all_images:
            if p.name and p.name[0].isupper():
                if primary_img is None:
                    primary_img = p
                else:
                    # Extra capital-letter images treated as followers
                    follower_images.append(p)
            else:
                follower_images.append(p)

        if primary_img is None:
            print(f"    [WARN] No capital-letter image found for {ref_des}, skipping")
            stats["not_found"] += 1
            continue

        print(f"    Primary Image: {primary_img.name}")
        if follower_images:
            print(f"    Follower(s)  : {', '.join(f.name for f in follower_images)}")

        # ── Look up defect from CPI .rep file ──
        refdes_from_filename = extract_refdes_from_filename(primary_img.name)
        rep_refdes = refdes_from_filename or ref_des_lower
        standardized_defect = rep_dict.get(rep_refdes, "")

        if standardized_defect:
            print(f"    REP Defect: {standardized_defect} (refdes: {rep_refdes})")
            stats["defect_details"][ref_des] = standardized_defect

        # ── YOLO Classification (primary image only) ──
        try:
            pred_class, conf = classify_image(model, primary_img)
        except Exception as e:
            print(f"    [YOLO ERROR] {e}")
            stats["failed"] += 1
            continue

        if pred_class is None:
            print("    [NO PREDICTION] Inference failed")
            stats["failed"] += 1
            continue

        print(f"    YOLO : {pred_class} ({conf:.4f})")

        # ── Confidence threshold check → unknown ──
        if conf < conf_threshold:
            print(f"    [UNKNOWN] Confidence below threshold ({conf:.4f} < {conf_threshold})")
            pred_class = "unknown"

        # ── 3D Defect Override ──
        # If the CPI .rep file flagged this component with a critical 3D defect,
        # override whatever YOLO predicted to truecall. This ensures the operator
        # must buy-off the image regardless of AI confidence.
        is_3d_override = False
        if standardized_defect and standardized_defect.upper() in DEFECT_3D_LIST:
            if pred_class not in ("truecall", "bad", "fail", "ng", "defect"):
                print(
                    f"    ⚠️  [3D OVERRIDE] Critical 3D defect '{standardized_defect}' "
                    f"→ forcing truecall (was: {pred_class})"
                )
                pred_class = "truecall"
                is_3d_override = True
                stats["3d_overrides"].append(ref_des)

        # ── Classification Decision ──
        # FALSECALL / PASS → Move primary + all followers to AI_Output
        if pred_class in ("falsecall", "pass", "good", "ok"):
            print("    [PASS] Classified as False Call → Moving to AI_Output")
            moved = move_image_to_output(
                primary_img, machine_folder,
                class_name="falsecall",
                delete_enabled=delete_enabled,
            )
            stats["falsecall_count"] += 1
            passed_refdes.add(ref_des)  # track for post-classification cleanup
            if moved:
                stats["moved_refdes"].append(ref_des)
            elif not delete_enabled:
                stats["dry_run_refdes"].append(ref_des)
            else:
                stats["failed"] += 1

            # Move all follower images to AI_Output too
            for follower in follower_images:
                print(f"    [FOLLOWER → AI_Output] {follower.name}")
                move_image_to_output(
                    follower, machine_folder,
                    class_name="falsecall",
                    delete_enabled=delete_enabled,
                )

                # Move companion .pgm file if it exists (same name, .pgm extension)
                follower_pgm = follower.with_suffix(".pgm")
                if follower_pgm.is_file():
                    print(f"    [FOLLOWER → AI_Output] {follower_pgm.name}")
                    move_image_to_output(
                        follower_pgm, machine_folder,
                        class_name="falsecall",
                        delete_enabled=delete_enabled,
                    )

            # Active learning: copy falsecall images to Good Template Learning
            if enable_learning and primary_img.is_file():
                save_falsecall_to_learning(primary_img, model_name, folder_serial)

        # TRUECALL / DEFECT → Keep ALL images (primary + followers) untouched
        elif pred_class in ("truecall", "bad", "fail", "ng", "defect"):
            defect_label = standardized_defect if standardized_defect else "Confirmed defect"
            override_tag = " [3D Override]" if is_3d_override else ""
            print(f"    [KEEP] True Call → {defect_label}{override_tag}")
            stats["truecall_count"] += 1
            stats["kept_refdes"].append(ref_des)
            if follower_images:
                print(f"    [FOLLOWERS KEPT] {len(follower_images)} image(s) also remain untouched")

        # UNKNOWN → Keep ALL images + save primary to collection for future training
        elif pred_class == "unknown":
            defect_label = standardized_defect if standardized_defect else "Unknown class"
            print(f"    [KEEP] Unknown classification → {defect_label}")
            stats["unknown_count"] += 1
            stats["kept_refdes"].append(ref_des)
            if follower_images:
                print(f"    [FOLLOWERS KEPT] {len(follower_images)} image(s) also remain untouched")

            # Active learning: save unknown images for future curation
            if enable_learning and primary_img.is_file():
                save_unknown_image(primary_img, model_name)

        # Anything else → Keep (safety default)
        else:
            print(f"    [KEEP] Unrecognized class: {pred_class}")
            stats["kept_refdes"].append(ref_des)
            stats["unknown_count"] += 1
            if follower_images:
                print(f"    [FOLLOWERS KEPT] {len(follower_images)} image(s) also remain untouched")

    # Summary
    print(f"\n{'-' * 70}")
    print(f"Summary for {machine_folder.name}:")
    print(f"  Customer : {stats['customer']} ({stats['division']})")
    print(
        f"  Total: {stats['total']} | FalseCall: {stats['falsecall_count']} | "
        f"TrueCall: {stats['truecall_count']} | Unknown: {stats['unknown_count']} | "
        f"Not Found: {stats['not_found']} | Failed: {stats['failed']}"
    )
    if stats["3d_overrides"]:
        print(f"  3D Overrides: {', '.join(stats['3d_overrides'])}")
    if stats["defect_details"]:
        for rd, defect in stats["defect_details"].items():
            print(f"    {rd}: {defect}")

    # 9. Post-classification cleanup (prune JSON, zero ErrCode, filter 3D files)
    post_classify_cleanup(machine_folder, passed_refdes, delete_enabled)

    # 10. Mark folder as processed
    finalize_log(machine_folder, stats, delete_enabled)

    # 11. Rename NA_<serial>[@$@]<timestamp> -> <serial>[@$@]<timestamp>
    machine_folder = rename_processed_folder(machine_folder, delete_enabled)
    stats["final_folder"] = str(machine_folder)

    if not delete_enabled:
        print("  [DRY-RUN MODE] No files were moved on disk.")
    print(f"{'=' * 70}")

    return stats


# ============================================================
# CONTINUOUS WATCH MODE
# ============================================================

def get_date_folder(root: Path, when: Optional[datetime] = None) -> Path:
    """Build date folder path under root, e.g. root / YYYY / MM / DD."""
    when = when or datetime.now()
    return root / f"{when.year:04d}" / f"{when.month:02d}" / f"{when.day:02d}"


def is_machine_folder_ready(machine_folder: Path, settle_seconds: float = WATCH_SETTLE_SECONDS) -> bool:
    """Check if AIRESULT.json exists and has stayed unmodified for settle_seconds."""
    json_path = machine_folder / "AIRESULT.json"
    if not json_path.is_file():
        return False

    try:
        age = time.time() - json_path.stat().st_mtime
        return age >= settle_seconds
    except OSError:
        return False


def is_target_machine_folder(folder: Path) -> bool:
    """
    True if the folder name matches the expected "incoming" template, e.g.:
        NA_MY16420094[@$@]2026-09-14-18-02-54

    Folders that have already been renamed (prefix stripped) or that don't
    match the template at all are ignored by continuous watch mode.
    """
    return bool(FOLDER_NAME_PATTERN.match(folder.name))


def collect_candidate_folders(root: Path) -> List[Path]:
    """Machine folders to look at this poll: root itself, its subfolders, and today's date folder.

    Only folders whose name matches the NA_<serial>[@$@]<timestamp> template
    are considered — see is_target_machine_folder().
    """
    candidates: List[Path] = []

    if not root.exists():
        return candidates

    # Root itself may be a machine folder (rare — usually a real machine
    # folder lives one level down, so no template-name check here).
    if (root / "AIRESULT.json").exists():
        candidates.append(root)

    # Direct subdirectories under root, filtered by the naming template
    for p in sorted(root.iterdir(), key=lambda p: p.name):
        if p.is_dir() and is_target_machine_folder(p):
            candidates.append(p)

    # Today's date subfolder (root / YYYY / MM / DD)
    date_folder = get_date_folder(root)
    if date_folder.exists():
        for p in sorted(date_folder.iterdir(), key=lambda p: p.name):
            if p.is_dir() and is_target_machine_folder(p) and p not in candidates:
                candidates.append(p)

    return candidates


def watch_for_machine_folders(
    root: Path = IMAGE_ROOT,
    poll_interval: float = WATCH_POLL_INTERVAL,
    settle_seconds: float = WATCH_SETTLE_SECONDS,
    weights_dir: Path = WEIGHTS_DIR,
    conf_threshold: float = CONFIDENCE_THRESHOLD,
    delete_enabled: bool = DELETE_ENABLED,
    enable_learning: bool = ENABLE_LEARNING,
) -> None:
    """Continuously poll root date folders and filter machine folders without yoloAI.json."""
    # Folders already attempted in this session. yoloAI.json is the permanent record;
    # this set only stops dry-run / failed folders from being retried every poll.
    attempted: Set[str] = set()

    # Pre-load configs once for the entire watch session
    customer_cfg = load_customer_config()
    error_code_map = load_error_code_map()

    print("=" * 70)
    print("AOI CONTINUOUS WATCH MODE")
    print("=" * 70)
    print(f"Watching Root   : {root}")
    print(f"Weights Dir     : {weights_dir}")
    print(f"Poll Interval   : {poll_interval}s")
    print(f"Settle Time     : {settle_seconds}s")
    print(f"Confidence Thresh: {conf_threshold}")
    print(f"Delete Enabled  : {delete_enabled}")
    print(f"Active Learning : {enable_learning}")
    print(f"Processed Marker: {LOG_FILENAME} (inside each machine folder)")
    print("\nPress Ctrl+C to stop.\n")

    while True:
        try:
            candidates = collect_candidate_folders(root)

            if not candidates:
                print(f"[WAIT] Waiting for machine folders in: {root}", end="\r")

            for folder in candidates:
                key = str(folder)
                if key in attempted or is_already_processed(folder):
                    continue
                if not is_machine_folder_ready(folder, settle_seconds):
                    continue

                print(f"\n[NEW] Detected machine folder: {folder.name}")
                attempted.add(key)
                try:
                    process_machine_folder(
                        folder,
                        weights_dir=weights_dir,
                        conf_threshold=conf_threshold,
                        delete_enabled=delete_enabled,
                        customer_cfg=customer_cfg,
                        error_code_map=error_code_map,
                        enable_learning=enable_learning,
                    )
                except Exception as e:
                    print(f"[ERROR] Error processing {folder.name}: {e}")
        except OSError as e:
            print(f"\n[WATCH ERROR] Error accessing image root: {e}")

        time.sleep(poll_interval)

# ============================================================
# CLI ENTRY POINT
# ============================================================

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Filter AOI BAD/NO-PREDICT false calls using YOLO classification."
    )
    parser.add_argument(
        "machine",
        nargs="?",
        default=None,
        help="Machine serial number, folder name, or full path to the folder. Not used with --watch."
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Continuously watch image root for machine folders that have no yoloAI.json yet."
    )
    parser.add_argument(
        "--date",
        default=None,
        help="One-shot mode: restrict search to YYYY-MM-DD on the image root."
    )
    parser.add_argument(
        "--root",
        default=None,
        help=f"Override root directory (default: {IMAGE_ROOT})."
    )
    parser.add_argument(
        "--weights",
        default=None,
        help=f"Override weights directory (default: {WEIGHTS_DIR})."
    )
    parser.add_argument(
        "--conf",
        type=float,
        default=CONFIDENCE_THRESHOLD,
        help=f"Confidence threshold for prediction (default: {CONFIDENCE_THRESHOLD})."
    )
    parser.add_argument(
        "--delete",
        action="store_true",
        help="Enable actual image moving to AI_Output and write yoloAI.json. If omitted, runs in DRY-RUN mode."
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=WATCH_POLL_INTERVAL,
        help=f"Seconds between checks in --watch mode (default: {WATCH_POLL_INTERVAL})."
    )
    parser.add_argument(
        "--settle",
        type=float,
        default=WATCH_SETTLE_SECONDS,
        help=f"File settle time in seconds for --watch mode (default: {WATCH_SETTLE_SECONDS})."
    )
    parser.add_argument(
        "--customer-config",
        default=None,
        help=f"Override path to confcustomer.ini (default: {CONFCUSTOMER_PATH})."
    )
    parser.add_argument(
        "--error-codes",
        default=None,
        help=f"Override path to errorCode.txt (default: {ERROR_CODE_FILE})."
    )
    parser.add_argument(
        "--learn",
        action="store_true",
        default=ENABLE_LEARNING,
        help=f"Enable active learning: copy falsecall images to Good Template Learning, unknown to collection (default from Pconfig.ini: {ENABLE_LEARNING})."
    )

    args = parser.parse_args()

    search_root = Path(args.root) if args.root else IMAGE_ROOT
    weights_path = Path(args.weights) if args.weights else WEIGHTS_DIR
    delete_flag = args.delete or DELETE_ENABLED

    # Pre-load configs
    cust_path = Path(args.customer_config) if args.customer_config else CONFCUSTOMER_PATH
    err_path = Path(args.error_codes) if args.error_codes else ERROR_CODE_FILE
    customer_cfg = load_customer_config(cust_path)
    error_code_map = load_error_code_map(err_path)

    # Default to watch mode when no arguments are given
    use_watch = args.watch or (not args.machine)

    if use_watch:
        if args.machine:
            print("[NOTE] 'machine' argument ignored in watch mode.")
        if not args.watch and not args.machine:
            print("[INFO] No arguments provided \u2014 starting in watch mode automatically.")
        try:
            watch_for_machine_folders(
                root=search_root,
                poll_interval=args.interval,
                settle_seconds=args.settle,
                weights_dir=weights_path,
                conf_threshold=args.conf,
                delete_enabled=delete_flag,
                enable_learning=args.learn,
            )
        except KeyboardInterrupt:
            print("\nStopped watch mode.")
            sys.exit(0)
    else:

        try:
            target_folder = find_machine_folder(
                args.machine,
                root=search_root,
                date=args.date
            )
        except (FileNotFoundError, ValueError) as e:
            print(f"\n[ERROR] {e}")
            sys.exit(1)

        if is_already_processed(target_folder):
            print(
                f"\n[SKIP] {target_folder.name} already processed "
                f"({LOG_FILENAME} found). Delete that file to process it again."
            )
            sys.exit(0)

        process_machine_folder(
            target_folder,
            weights_dir=weights_path,
            conf_threshold=args.conf,
            delete_enabled=delete_flag,
            customer_cfg=customer_cfg,
            error_code_map=error_code_map,
            enable_learning=args.learn,
        )

if __name__ == "__main__":
    main()