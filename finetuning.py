import os
import sys

# --- DLL FIXES FOR PYINSTALLER / WINDOWS (must run before PyQt5/ultralytics) ---
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

if sys.platform.startswith("win"):
    if getattr(sys, "frozen", False):
        _base_dir = os.path.dirname(sys.executable)
        _internal_dir = os.path.join(_base_dir, "_internal")
        _dll_dirs = [
            _internal_dir,
            os.path.join(_internal_dir, "torch", "lib"),
            os.path.join(_internal_dir, "PyQt5", "Qt5", "bin"),
            os.path.join(_internal_dir, "cv2"),
        ]
    else:
        _site_packages = os.path.join(
            os.path.dirname(sys.executable), "..", "lib", "site-packages"
        )
        _dll_dirs = [
            os.path.abspath(os.path.join(_site_packages, "torch", "lib")),
            os.path.abspath(os.path.join(_site_packages, "cv2")),
        ]
    for _d in _dll_dirs:
        if os.path.exists(_d):
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(_d)
                except Exception:
                    pass
            os.environ["PATH"] = _d + os.pathsep + os.environ.get("PATH", "")

# Import torch before PyQt5 to prevent WinError 1114 DLL conflicts
# pyrefly: ignore [missing-import]
import torch

import concurrent.futures
import configparser
import csv
import datetime
import gc
import random
import re
import shutil
import stat
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Optional
from xml.dom import minidom

# pyrefly: ignore [missing-import]
from PyQt5.QtCore import Qt, QItemSelectionModel, QObject, QRectF, QSize, QThread, QTimer, pyqtSignal
# pyrefly: ignore [missing-import]
from PyQt5.QtGui import QColor, QFont, QIcon, QImage, QKeySequence, QPainter, QPen, QPixmap
# pyrefly: ignore [missing-import]
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QShortcut,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
# pyrefly: ignore [missing-import]
from ultralytics import YOLO

# ── Network & Default Path Constants ───────────────────────────────────────
WEIGHTS_DIR = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\weights"
OUTPUT_STORAGE_DEFAULT = (
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Temporary Test result"
)
UNKNOWN_COLLECTION_SERVER_DIR = (
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Temporary Test result\Unknown_Collection"
)
SUMMARY_OUTPUT_DEFAULT = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Summary"
TRAINING_METRICS_DEFAULT = (
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Metrics"
)
TRAINING_ARCHIVE_DEFAULT = (
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training data"
)
DEFAULT_MAX_IMAGES_PER_CRD = 15
PROJECT_LEARNING_PATHS = [
    r"\\mypenm0vdspc01\vdspc_image\Project Learning",
    r"\\mypenm0vdspc01\vdspc_image\Project learning2",
    r"\\mypenm0vdspc01\vdspc_image\Project learning3",
    r"\\mypenm0vdspc01\vdspc_image\pennypro03_Project Learning1",
]
ACTIVE_LEARNING = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Active Learning"
GOOD_TEMPLATE = (
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning\GOOD_SAMPLE"
)

FC_FOLDER = "False Call"
TC_FOLDER = "True Call"
IMG_EXT = (".jpg", ".jpeg", ".png", ".bmp")

_DEFECT_CANONICAL_MAP = {
    "wrongpart": "Wrong Part",
    "ocvfail": "OCV Fail",
    "ocvfailed": "OCV Fail",
    "ocifailed": "OCI Failed",
    "ocifail": "OCI Failed",
    "liftedlead": "Lifted Lead",
    "badjoint": "Bad Joint",
    "upsidedown": "Upside Down",
    "flipped": "Upside Down",
    "extrapart": "Extra Part",
    "wrongpolarity": "Polarity",
    "polarity": "Polarity",
    "rowoffset": "Offset",
    "offset": "Offset",
    "leftoff": "Offset",
    "rightoff": "Offset",
    "horoff": "Offset",
    "misonserted": "Misaligned",
    "misaligned": "Misaligned",
    "xspaste": "XS Paste",
    "badfid": "Bad Fid",
    "missinglead": "Missing Lead",
    "wrongcol": "Wrong Color",
    "nonwetting": "Non Wetting",
    "tombstoned": "Tombstoned",
    "billboard": "Billboard",
    "billboarding": "Billboard",
    "coplanarity": "Coplanarity",
    "bridging": "Bridging",
    "short": "Bridging",
    "missing": "Missing",
    "skew": "Skew",
    "skewed": "Skew",
    "damaged": "Damaged",
    "tweeze": "Bent Lead",
    "bentlead": "Bent Lead",
    "barcode": "Barcode",
    "tilt": "Tilt",
    "paste": "Paste",
    "raised": "Raised",
}

_VERDICT_META = {
    "pending": ("PENDING", "#64748b", "#e2e8f0"),
    "falsecall": ("FALSE CALL", "#16a34a", "#dcfce7"),
    "truecall": ("TRUE CALL", "#dc2626", "#fee2e2"),
    "skip": ("SKIP", "#d97706", "#fef3c7"),
}


def _get_app_dir() -> str:
    """Return the application directory (next to exe when frozen, else script folder)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _resolve_config_file() -> str:
    app_cfg = os.path.join(_get_app_dir(), "config.ini")
    if os.path.isfile(app_cfg):
        return app_cfg
    cwd_cfg = os.path.join(os.getcwd(), "config.ini")
    return cwd_cfg if os.path.isfile(cwd_cfg) else app_cfg


def load_runtime_config() -> dict:
    """Load paths, hyperparameters, and theme from config.ini with safe fallbacks."""
    app_dir = _get_app_dir()
    cfg_file = _resolve_config_file()
    cp = configparser.ConfigParser()
    if os.path.isfile(cfg_file):
        try:
            cp.read(cfg_file, encoding="utf-8")
        except Exception:
            cp.read(cfg_file)

    def _path(key: str, default: str) -> str:
        val = cp.get("Paths", key, fallback=None)
        if val is None:
            val = cp.get("Paths", key.upper(), fallback=None)
        if val is None:
            val = cp.get("Paths", key.lower(), fallback="")
        val = (val or "").strip()
        return val if val else default

    weights_dir = _path("weights_dir", WEIGHTS_DIR)
    output_storage = _path("output_storage", OUTPUT_STORAGE_DEFAULT)
    summary_dir = _path("summary_output_dir", SUMMARY_OUTPUT_DEFAULT)
    good_sample_dir = _path("good_sample_dir", GOOD_TEMPLATE)
    training_metrics_dir = _path("training_metrics_dir", TRAINING_METRICS_DEFAULT)
    training_archive_dir = _path("training_archive_dir", TRAINING_ARCHIVE_DEFAULT)
    unknown_server_dir = (
        os.path.join(output_storage, "Unknown_Collection")
        if output_storage
        else UNKNOWN_COLLECTION_SERVER_DIR
    )

    return {
        "app_dir": app_dir,
        "config_file": cfg_file,
        "weights_dir": weights_dir,
        "local_weights_dir": os.path.join(app_dir, "weights"),
        "cache_weights_dir": os.path.join(app_dir, "cache", "weights"),
        "output_storage": output_storage,
        "unknown_server_dir": unknown_server_dir,
        "summary_dir": summary_dir,
        "cache_summary_dir": os.path.join(app_dir, "cache", "summary"),
        "active_learning_dir": ACTIVE_LEARNING,
        "good_sample_dir": good_sample_dir,
        "project_learning_paths": list(PROJECT_LEARNING_PATHS),
        "training_metrics_dir": training_metrics_dir,
        "training_archive_dir": training_archive_dir,
        "max_images_per_crd": cp.getint(
            "ModelTraining", "max_images_per_crd", fallback=DEFAULT_MAX_IMAGES_PER_CRD
        ),
        "local_training_data_dir": os.path.join(app_dir, "training_data"),
        "runs_dir": os.path.join(app_dir, "finetune_runs"),
        "temp_dataset_root": os.path.join(app_dir, "finetune_temp_data"),
        "epochs": cp.getint("FineTuning", "epochs", fallback=20),
        "lr": cp.getfloat("FineTuning", "learning_rate", fallback=0.0002),
        "freeze": cp.getint("FineTuning", "freeze_layers", fallback=5),
        "patience": cp.getint("FineTuning", "patience", fallback=8),
        "confidence_threshold": cp.getfloat(
            "Settings", "confidence_threshold", fallback=0.98
        ),
        "theme": cp.get("Settings", "theme", fallback="Light Mode").strip(),
    }


# ── Filesystem, Multi-Bay & Metrics Helpers ────────────────────────────────
def safe_rmtree(path: str, retries: int = 5, delay: float = 0.4) -> None:
    """Safely remove a directory tree on Windows, handling read-only/sync locks."""
    if not path or not os.path.exists(path):
        return

    def _handle_readonly(func, p, _exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except Exception:
            pass

    gc.collect()
    for _ in range(retries):
        try:
            shutil.rmtree(path, onerror=_handle_readonly)
            return
        except (PermissionError, OSError):
            gc.collect()
            time.sleep(delay)
        except Exception:
            break

    try:
        if os.path.exists(path):
            shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


def _normalize(name: str) -> str:
    return name.lower().replace("-", "").replace(" ", "").replace("_", "")


def find_model_folder(base_dir: str, model_name: str) -> str:
    """Find a subfolder inside base_dir matching model_name (exact then fuzzy)."""
    if not base_dir or not os.path.isdir(base_dir):
        return ""
    exact = os.path.join(base_dir, model_name)
    if os.path.isdir(exact):
        return exact
    target = _normalize(model_name)
    try:
        with os.scandir(base_dir) as it:
            for entry in it:
                if _normalize(entry.name) == target and entry.is_dir():
                    return entry.path
    except OSError:
        pass
    return ""


def _resolve_good_template_base(good_sample_dir: str = "") -> str:
    raw = (good_sample_dir or GOOD_TEMPLATE).strip()
    norm = os.path.normpath(raw)
    if os.path.basename(norm).upper() == "GOOD_SAMPLE":
        parent = os.path.dirname(norm)
        if os.path.basename(parent).upper().startswith("BAY"):
            parent = os.path.dirname(parent)
        return parent
    return norm


def get_all_good_sample_roots(good_sample_dir: str = "") -> list:
    """Discover GOOD_SAMPLE and BAY*\\GOOD_SAMPLE\\MY* roots."""
    base_root = _resolve_good_template_base(good_sample_dir)
    if not os.path.isdir(base_root):
        return (
            [good_sample_dir]
            if good_sample_dir and os.path.isdir(good_sample_dir)
            else []
        )

    candidates = []
    labelling_ini = os.path.join(
        _get_app_dir(), "YOLO_Image_Labelling_Automation_v2", "Config.ini"
    )
    if os.path.isfile(labelling_ini):
        try:
            cp = configparser.ConfigParser(delimiters=("=",), strict=False)
            cp.optionxform = str
            cp.read(labelling_ini, encoding="utf-8")
            if cp.has_section("CreateFolder"):
                for mach, sub in cp.items("CreateFolder"):
                    mach_c = (mach or "").strip()
                    sub_c = (
                        (sub or "")
                        .strip()
                        .strip('"')
                        .strip("'")
                        .replace("/", "\\")
                        .strip("\\")
                    )
                    if mach_c and sub_c:
                        candidates.append(os.path.join(base_root, sub_c, mach_c))
                        candidates.append(os.path.join(base_root, sub_c))
        except Exception:
            pass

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
        np_path = os.path.normpath(p)
        k = np_path.upper()
        if k not in seen and "\\BACKUP\\" not in k and os.path.isdir(np_path):
            seen.add(k)
            unique_roots.append(np_path)
    return unique_roots


def count_images(folder: str) -> int:
    """Return number of image files directly inside folder."""
    if not folder or not os.path.isdir(folder):
        return 0
    try:
        return sum(
            1
            for entry in os.scandir(folder)
            if entry.is_file() and entry.name.lower().endswith(IMG_EXT)
        )
    except OSError:
        return 0


def count_images_recursive(folder: str) -> int:
    """Count all images in folder and subfolders."""
    if not folder or not os.path.exists(folder):
        return 0
    count = 0
    for _, _, files in os.walk(folder):
        count += sum(1 for f in files if f.lower().endswith(IMG_EXT))
    return count


def find_good_template_folder(model_name: str, good_sample_dir: str = "") -> str:
    """Find the model folder across GOOD_SAMPLE and BAY*\\GOOD_SAMPLE\\MY* directories."""
    search_roots = get_all_good_sample_roots(good_sample_dir)
    best_path = ""
    best_count = -1
    for r_dir in search_roots:
        matched = find_model_folder(r_dir, model_name)
        if matched and not os.path.basename(matched).upper().startswith("MY"):
            c = count_images_recursive(matched)
            if c > best_count:
                best_count = c
                best_path = matched
    return best_path


def _find_class_subdir(model_dir: str, is_false_call: bool) -> str:
    candidates = (
        ["False Call", "falsecall", "FalseCall", "FC"]
        if is_false_call
        else ["True Call", "truecall", "TrueCall", "TC"]
    )
    for c in candidates:
        p = os.path.join(model_dir, c)
        if os.path.isdir(p):
            return p
    return ""


def convert_results_csv_to_xml(
    csv_path: str, xml_path: str, model_name: str = ""
) -> bool:
    """Parse YOLO training results.csv and write a formatted XML summary."""
    if not os.path.exists(csv_path):
        return False
    try:
        root = ET.Element("training_report")
        meta = ET.SubElement(root, "metadata")
        ET.SubElement(meta, "model_name").text = str(model_name)
        ET.SubElement(meta, "generated_at").text = datetime.datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        ET.SubElement(meta, "source_file").text = os.path.basename(csv_path)

        rows = []
        with open(csv_path, mode="r", encoding="utf-8", errors="ignore") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if not header:
                return False
            clean_headers = [h.strip() for h in header]
            for r in reader:
                if not r or not any(x.strip() for x in r):
                    continue
                rows.append(
                    {
                        clean_headers[i]: r[i].strip()
                        for i in range(min(len(clean_headers), len(r)))
                    }
                )
        if not rows:
            return False

        summary = ET.SubElement(root, "summary")
        ET.SubElement(summary, "total_epochs").text = str(len(rows))
        best_acc = -1.0
        best_epoch = None
        for r in rows:
            for k in ("metrics/accuracy_top1", "accuracy_top1", "metrics/accuracy"):
                if k in r:
                    try:
                        val = float(r[k])
                        if val > best_acc:
                            best_acc = val
                            best_epoch = r.get("epoch", "")
                    except ValueError:
                        pass
        if best_epoch is not None:
            ET.SubElement(summary, "best_epoch").text = str(best_epoch)
            ET.SubElement(summary, "best_accuracy_top1").text = f"{best_acc:.5f}"

        epochs_elem = ET.SubElement(root, "epochs")
        for r in rows:
            ep_elem = ET.SubElement(
                epochs_elem, "epoch", attrib={"number": r.get("epoch", "")}
            )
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
                ET.SubElement(ep_elem, tag_name).text = str(val)

        raw_xml = ET.tostring(root, encoding="utf-8")
        pretty_xml = minidom.parseString(raw_xml).toprettyxml(
            indent="  ", encoding="utf-8"
        )
        os.makedirs(os.path.dirname(os.path.abspath(xml_path)), exist_ok=True)
        with open(xml_path, "wb") as f:
            f.write(pretty_xml)
        return True
    except Exception:
        return False


def _atomic_replace_weight(src_pt: Path, dest_dir: str, model_name: str) -> Path:
    """Safely copy src_pt into dest_dir/<model_name>.pt, replacing any existing file."""
    os.makedirs(dest_dir, exist_ok=True)
    final_path = Path(dest_dir) / f"{model_name}.pt"
    tmp_path = Path(dest_dir) / f".{model_name}.pt.tmp_{os.getpid()}"
    try:
        shutil.copy2(src_pt, tmp_path)
        os.replace(tmp_path, final_path)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass
        shutil.copy2(src_pt, final_path)
    return final_path


def _backup_existing_weight(
    src_pt: str, backup_dir: str, model_name: str, stamp: Optional[str] = None
) -> Optional[Path]:
    """Copy an existing .pt weight to backup_dir/<model_name>_backup_<stamp>.pt."""
    if not src_pt or not os.path.isfile(src_pt) or not backup_dir:
        return None
    ts = stamp or datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs(backup_dir, exist_ok=True)
    dst = Path(backup_dir) / f"{model_name}_backup_{ts}.pt"
    shutil.copy2(src_pt, dst)
    return dst


def _collision_safe_copy(src: str, dst_dir: str) -> str:
    """Copy src into dst_dir, preserving filename unless a different-sized collision exists."""
    os.makedirs(dst_dir, exist_ok=True)
    base_name = os.path.basename(src)
    stem, ext = os.path.splitext(base_name)
    dst = os.path.join(dst_dir, base_name)
    if os.path.exists(dst):
        try:
            if os.path.getsize(src) == os.path.getsize(dst):
                return dst
        except OSError:
            pass
        idx = 1
        while os.path.exists(os.path.join(dst_dir, f"{stem}_{idx}{ext}")):
            idx += 1
        dst = os.path.join(dst_dir, f"{stem}_{idx}{ext}")
    shutil.copy2(src, dst)
    return dst


def _select_priority_balanced_items(tiers: list, target_count: int) -> tuple:
    """Keep items up to target_count in strict tier priority order."""
    remaining = max(0, int(target_count))
    selected = []
    kept_counts = []
    for tier in tiers:
        if remaining <= 0:
            kept_counts.append(0)
        elif len(tier) <= remaining:
            selected.extend(tier)
            kept_counts.append(len(tier))
            remaining -= len(tier)
        else:
            selected.extend(random.sample(tier, remaining))
            kept_counts.append(remaining)
            remaining = 0
    return selected, kept_counts


def _classify_archive_relpath(rel_path: str) -> Optional[str]:
    """Return 'falsecall' or 'truecall' for image entries inside a training archive."""
    if not rel_path:
        return None
    norm = rel_path.replace("\\", "/")
    parts = [p for p in norm.split("/") if p]
    if len(parts) < 2:
        return None
    filename = parts[-1]
    if not filename.lower().endswith(IMG_EXT):
        return None
    dir_parts = parts[:-1]
    for dp in dir_parts:
        low = dp.lower()
        if low == "metrics" or low == "__macosx" or dp.startswith("."):
            return None
    for dp in reversed(dir_parts):
        dn = _normalize(dp)
        if dn in ("falsecall", "fc"):
            return "falsecall"
        if dn in ("truecall", "tc"):
            return "truecall"
    return None


def find_training_archive(model_name: str, archive_dir: str = "") -> Optional[dict]:
    """Locate the newest previous training archive (.zip or unzipped folder) for model_name."""
    base_dir = (archive_dir or TRAINING_ARCHIVE_DEFAULT).strip()
    if not base_dir or not os.path.isdir(base_dir):
        return None

    target_low = (model_name or "").strip().lower()
    target_norm = _normalize(model_name or "")
    if not target_norm:
        return None

    candidates = []  # (rank, -mtime, -name, kind, path)
    try:
        with os.scandir(base_dir) as it:
            for entry in it:
                try:
                    if entry.is_file() and entry.name.lower().endswith(".zip"):
                        stem = os.path.splitext(entry.name)[0]
                        model_part = re.split(
                            r"_dataset_", stem, maxsplit=1, flags=re.IGNORECASE
                        )[0].strip()
                        if model_part.lower() == target_low:
                            rank = 0
                        elif _normalize(model_part) == target_norm:
                            rank = 1
                        else:
                            continue
                        try:
                            mtime = entry.stat().st_mtime
                        except OSError:
                            mtime = 0.0
                        candidates.append((rank, -mtime, entry.name.lower(), "zip", entry.path))
                    elif entry.is_dir():
                        if entry.name.strip().lower() == target_low:
                            rank = 0
                        elif _normalize(entry.name) == target_norm:
                            rank = 1
                        else:
                            continue
                        # Check for .zip files inside the model subfolder (direct or nested)
                        sub_zips = []
                        for root, _, files in os.walk(entry.path):
                            for fn in files:
                                if fn.lower().endswith(".zip"):
                                    zp = os.path.join(root, fn)
                                    try:
                                        zm = os.path.getmtime(zp)
                                    except OSError:
                                        zm = 0.0
                                    sub_zips.append((zm, fn.lower(), zp))
                        if sub_zips:
                            sub_zips.sort(key=lambda x: (x[0], x[1]), reverse=True)
                            z_mtime, z_name, z_path = sub_zips[0]
                            candidates.append((rank, -z_mtime, z_name, "zip", z_path))
                        else:
                            has_cls_imgs = False
                            for root, _, files in os.walk(entry.path):
                                for fn in files:
                                    rel = os.path.relpath(
                                        os.path.join(root, fn), entry.path
                                    )
                                    if _classify_archive_relpath(rel) is not None:
                                        has_cls_imgs = True
                                        break
                                if has_cls_imgs:
                                    break
                            if has_cls_imgs:
                                try:
                                    dm = entry.stat().st_mtime
                                except OSError:
                                    dm = 0.0
                                candidates.append(
                                    (rank, -dm, entry.name.lower(), "dir", entry.path)
                                )
                except OSError:
                    continue
    except OSError:
        return None

    if not candidates:
        return None
    # Prefer exact match (rank 0) over fuzzy (rank 1), then newest mtime, then filename desc
    candidates.sort(key=lambda x: (x[0], x[1], x[2]))
    best = candidates[0]
    # Note: for equal rank & mtime, reverse tie-break on filename by sorting explicitly
    best_rank = best[0]
    same_rank = [c for c in candidates if c[0] == best_rank]
    best = max(same_rank, key=lambda x: (-x[1], x[2]))
    return {"kind": best[3], "path": best[4]}


def count_training_archive_images(archive_info: Optional[dict]) -> tuple:
    """Count (falsecall, truecall) images inside a training archive without extracting."""
    if not archive_info:
        return 0, 0
    kind = archive_info.get("kind")
    path = archive_info.get("path", "")
    if not path or not os.path.exists(path):
        return 0, 0

    fc = tc = 0
    if kind == "zip":
        try:
            with zipfile.ZipFile(path, "r") as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    cls = _classify_archive_relpath(info.filename)
                    if cls == "falsecall":
                        fc += 1
                    elif cls == "truecall":
                        tc += 1
        except (zipfile.BadZipFile, OSError):
            return 0, 0
    elif kind == "dir":
        try:
            for root, _, files in os.walk(path):
                for fn in files:
                    rel = os.path.relpath(os.path.join(root, fn), path)
                    cls = _classify_archive_relpath(rel)
                    if cls == "falsecall":
                        fc += 1
                    elif cls == "truecall":
                        tc += 1
        except OSError:
            return 0, 0
    return fc, tc


def _extract_crd_for_cap(filename: str) -> str:
    """Extract normalized lowercase CRD from AOI image filename (mirrors training.py)."""
    stem = Path(filename).stem.strip()
    if not stem:
        return "unknown"

    stem = re.sub(
        r"^(?:goodtpl_(?:false\s*call|true\s*call|fc|tc)_|(?:false\s*call|true\s*call)_|goodtpl_)",
        "",
        stem,
        flags=re.IGNORECASE,
    )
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

    if "#" in stem:
        after_hash = stem.rsplit("#", 1)[1]
        if re.match(r"^[DE]_", after_hash, re.IGNORECASE):
            return _pick_trailing_crd(after_hash[2:])
        return _pick_trailing_crd(after_hash)

    m_d = re.search(r"(?:^|_)D_(.+)$", stem, re.IGNORECASE)
    if m_d:
        return _pick_trailing_crd(m_d.group(1))

    m_e = re.search(r"(?:^|_)E_(\d+_.+)$", stem, re.IGNORECASE)
    if m_e:
        return _pick_trailing_crd(m_e.group(1))

    return _pick_trailing_crd(stem)


def _cap_fallback_tasks_by_crd(gt_tasks: list, pl_tasks: list, max_per_crd: int) -> tuple:
    """Cap combined Good Template + Project Learning tasks per CRD (GT prioritized over PL)."""
    if max_per_crd <= 0:
        return gt_tasks, pl_tasks, 0, 0

    gt_by_crd = defaultdict(list)
    pl_by_crd = defaultdict(list)
    for task in gt_tasks:
        gt_by_crd[_extract_crd_for_cap(os.path.basename(task[1]))].append(task)
    for task in pl_tasks:
        pl_by_crd[_extract_crd_for_cap(os.path.basename(task[1]))].append(task)

    all_crds = sorted(set(gt_by_crd.keys()) | set(pl_by_crd.keys()))
    capped_gt = []
    capped_pl = []
    skipped = 0

    for crd in all_crds:
        gt_list = gt_by_crd[crd]
        pl_list = pl_by_crd[crd]
        total = len(gt_list) + len(pl_list)
        if total <= max_per_crd:
            capped_gt.extend(gt_list)
            capped_pl.extend(pl_list)
            continue

        gt_keep = min(len(gt_list), max_per_crd)
        pl_keep = min(len(pl_list), max_per_crd - gt_keep)
        if gt_keep < len(gt_list):
            capped_gt.extend(random.sample(gt_list, gt_keep))
        else:
            capped_gt.extend(gt_list)
        if pl_keep > 0:
            if pl_keep < len(pl_list):
                capped_pl.extend(random.sample(pl_list, pl_keep))
            else:
                capped_pl.extend(pl_list)
        skipped += total - (gt_keep + pl_keep)

    return capped_gt, capped_pl, skipped, len(all_crds)


# ── Defect Normalization & Summary INI Lookup ──────────────────────────────
def normalize_defect_label(raw_defect: str) -> str:
    """Normalize raw AOI defect codes/strings into clean, consistent display labels."""
    s = (raw_defect or "").strip()
    if not s or s.lower() in ("-", "unknown", "none", "na", "n/a"):
        return "Unclassified"

    # Strip parenthetical detail like Barcode(Barcode:Read_Failed) -> Barcode
    if "(" in s and s.endswith(")"):
        head = s.split("(", 1)[0].strip()
        if head:
            s = head

    compact = re.sub(r"[^a-z0-9]", "", s.lower())
    if compact in _DEFECT_CANONICAL_MAP:
        return _DEFECT_CANONICAL_MAP[compact]

    # Split CamelCase and underscores cleanly
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", s.replace("_", " "))
    spaced = re.sub(r"\s+", " ", spaced).strip()
    return spaced.title() if spaced.islower() else spaced


def parse_image_filename_metadata(filename: str) -> dict:
    """Extract stem key, CRD (RefDes), and optional embedded defect from filename."""
    stem = os.path.splitext(filename)[0]
    stem_low = stem.lower()
    cleaned = re.sub(r"_(?:ssm)$", "", stem, flags=re.IGNORECASE)

    # Check if filename already carries _unknown_<defect> or _truecall_<defect>
    m_suffix = re.match(
        r"^(?P<base>.+?)_(?:ssm_)?(?P<call>unknown|true\s*call|false\s*call)(?:_(?P<defect>.+))?$",
        stem,
        re.IGNORECASE,
    )
    defect = None
    base_stem = cleaned
    if m_suffix:
        base_stem = re.sub(
            r"_(?:ssm)$", "", m_suffix.group("base"), flags=re.IGNORECASE
        )
        raw_def = m_suffix.group("defect") or ""
        if raw_def:
            defect = normalize_defect_label(raw_def)

    # Extract CRD from E_<id>_<crd> or <sn>_E_<id>_<crd>
    crd = "-"
    m_e = re.search(r"E_\d+_([^_]+(?:-[^_]+)?)$", base_stem, re.IGNORECASE)
    if m_e:
        crd = m_e.group(1).upper()
    else:
        parts = base_stem.split("_")
        if len(parts) >= 3 and parts[0].upper() == "E":
            crd = "_".join(parts[2:]).upper()
        elif len(parts) >= 2:
            crd = parts[-1].upper()

    return {
        "stem_low": stem_low,
        "base_stem_low": base_stem.lower(),
        "crd": crd or "-",
        "defect": defect,
    }


def _strip_ssm_suffix(stem: str) -> str:
    return re.sub(r"_(?:ssm)$", "", stem, flags=re.IGNORECASE)


def lookup_defects_from_summary_inis(model_name: str, summary_dirs: list) -> dict:
    """
    Scan summary*.ini files concurrently for entries matching `model_name`
    and return a lookup map keyed by lowercase image stem -> defect metadata.
    """
    ini_files = []
    seen_files = set()
    for s_dir in summary_dirs:
        if not s_dir or not os.path.isdir(s_dir):
            continue
        try:
            with os.scandir(s_dir) as it:
                for entry in it:
                    nl = entry.name.lower()
                    if (
                        entry.is_file()
                        and nl.startswith("summary")
                        and nl.endswith(".ini")
                    ):
                        norm_p = os.path.normcase(entry.path)
                        if norm_p not in seen_files:
                            seen_files.add(norm_p)
                            ini_files.append((entry.path, entry.stat().st_mtime))
        except OSError:
            continue

    if not ini_files:
        return {}

    # Scan oldest -> newest so newer entries overwrite older ones
    ini_files.sort(key=lambda x: x[1])
    model_norm = _normalize(model_name)
    model_low = model_name.lower()

    def _scan_one_ini(fpath: str) -> dict:
        local_map = {}
        try:
            with open(fpath, "r", encoding="utf-8", errors="ignore") as fp:
                for line in fp:
                    if model_low not in line.lower():
                        continue
                    line = line.replace("\x00", "").strip()
                    if not line or line.startswith("[") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    val_parts = [p.strip() for p in v.split(",")]
                    if len(val_parts) < 10:
                        continue
                    row_model = val_parts[3].replace(".pt", "").replace(".PT", "").strip()
                    if _normalize(row_model) != model_norm:
                        continue

                    defects_raw = val_parts[9]
                    if not defects_raw:
                        continue

                    start_dt = val_parts[0]
                    machine = k.split("[@$@]", 1)[0].split("|", 1)[0].strip() or "-"
                    serial_raw = k.split("|", 1)[1].strip() if "|" in k else "-"
                    serial_no = (
                        serial_raw.split()[-1] if serial_raw and serial_raw != "-" else "-"
                    )

                    for token in defects_raw.split("|"):
                        token = token.strip()
                        if not token:
                            continue
                        m = re.match(
                            r"^(?P<base>.+?)_(?P<call>true\s*call|false\s*call|unknown)(?:_(?P<defect>.*))?$",
                            token,
                            re.IGNORECASE,
                        )
                        if not m:
                            continue
                        base_with_ssm = m.group("base")
                        base_no_ssm = _strip_ssm_suffix(base_with_ssm)
                        call_raw = m.group("call").lower().replace(" ", "")
                        defect_lbl = normalize_defect_label(m.group("defect") or "")
                        parsed_base = parse_image_filename_metadata(base_no_ssm + ".jpg")

                        meta = {
                            "defect": defect_lbl,
                            "crd": parsed_base["crd"],
                            "serial": serial_no,
                            "machine": machine,
                            "date": start_dt[:19] if start_dt else "-",
                            "call": call_raw,
                        }
                        # Prefer unknown/truecall defect info over bare falsecall
                        for stem_key in (base_with_ssm.lower(), base_no_ssm.lower()):
                            prev = local_map.get(stem_key)
                            if prev is None or (
                                prev["defect"] == "Unclassified"
                                and defect_lbl != "Unclassified"
                            ):
                                local_map[stem_key] = meta
        except Exception:
            pass
        return local_map

    merged = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for res in ex.map(_scan_one_ini, [p for p, _ in ini_files]):
            merged.update(res)
    return merged


# ── Background Workers ─────────────────────────────────────────────────────
def _is_qthread_running(worker) -> bool:
    """Safely check if a QThread is running, ignoring deleted C++ wrapper objects."""
    if worker is None:
        return False
    try:
        return bool(worker.isRunning())
    except RuntimeError:
        return False


class UnknownModelsScanWorker(QThread):
    """Discover models containing unknown images across server & local Unknown_Collection."""

    scan_done = pyqtSignal(int, list)
    scan_error = pyqtSignal(int, str)

    def __init__(
        self,
        request_id: int,
        unknown_roots: list,
        weights_dir: str,
        local_weights_dir: str,
        parent=None,
    ):
        super().__init__(parent)
        self.request_id = request_id
        self.unknown_roots = [r for r in unknown_roots if r]
        self.weights_dir = weights_dir
        self.local_weights_dir = local_weights_dir

    def run(self):
        try:
            # 1. Index .pt weights (network first, local fallback)
            weights_index = {}
            for is_net, w_dir in (
                (False, self.local_weights_dir),
                (True, self.weights_dir),
            ):
                if not w_dir or not os.path.isdir(w_dir):
                    continue
                try:
                    with os.scandir(w_dir) as it:
                        for entry in it:
                            if entry.is_file() and entry.name.lower().endswith(".pt"):
                                stem_low = entry.name[:-3].lower().strip()
                                try:
                                    mtime = entry.stat().st_mtime
                                except OSError:
                                    mtime = 0.0
                                weights_index[stem_low] = {
                                    "path": entry.path,
                                    "mtime": mtime,
                                    "is_network": is_net,
                                    "stem": entry.name[:-3],
                                }
                except OSError:
                    pass

            # 2. Collect model folders from unknown_roots
            model_folders = {}  # lower_name -> {"name": display, "dirs": []}
            for root_dir in self.unknown_roots:
                if not os.path.isdir(root_dir):
                    continue
                try:
                    with os.scandir(root_dir) as it:
                        for entry in it:
                            if not entry.is_dir():
                                continue
                            k = entry.name.lower().strip()
                            if k not in model_folders:
                                model_folders[k] = {"name": entry.name, "dirs": []}
                            model_folders[k]["dirs"].append(entry.path)
                except OSError:
                    continue

            # 3. Count unique unknown images per model concurrently
            def _inspect_model(item):
                m_key, info = item
                seen_files = set()
                for d in info["dirs"]:
                    try:
                        for r, _, files in os.walk(d):
                            for fn in files:
                                if fn.lower().endswith(IMG_EXT):
                                    seen_files.add(fn.lower())
                    except OSError:
                        continue
                cnt = len(seen_files)
                if cnt <= 0:
                    return None
                w_info = weights_index.get(m_key)
                return {
                    "model_name": w_info["stem"] if w_info else info["name"],
                    "unknown_count": cnt,
                    "unknown_dirs": info["dirs"],
                    "has_weights": w_info is not None,
                    "weights_path": w_info["path"] if w_info else "",
                    "weights_mtime": w_info["mtime"] if w_info else 0.0,
                    "weights_is_network": w_info["is_network"] if w_info else False,
                }

            results = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
                for res in ex.map(_inspect_model, model_folders.items()):
                    if res is not None:
                        results.append(res)

            results.sort(key=lambda x: (-x["unknown_count"], x["model_name"].lower()))
            self.scan_done.emit(self.request_id, results)
        except Exception as exc:
            self.scan_error.emit(self.request_id, str(exc))


class ModelDetailsLoadWorker(QThread):
    """Load unknown images for one model, resolve defect tags from summary*.ini, and count pool."""

    loaded = pyqtSignal(int, dict)
    error = pyqtSignal(int, str)

    def __init__(
        self,
        request_id: int,
        model_info: dict,
        cfg: dict,
        data_root: str,
        training_archive_dir: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.request_id = request_id
        self.model_info = dict(model_info)
        self.cfg = dict(cfg)
        self.data_root = data_root
        self.training_archive_dir = (
            training_archive_dir
            or cfg.get("training_archive_dir", TRAINING_ARCHIVE_DEFAULT)
        )

    def run(self):
        try:
            model_name = self.model_info["model_name"]
            unknown_dirs = self.model_info.get("unknown_dirs", [])

            # 1. Gather unknown images (supporting flat & 1-level defect subfolders)
            by_filename = {}
            for u_dir in unknown_dirs:
                if not os.path.isdir(u_dir):
                    continue
                for root, _, files in os.walk(u_dir):
                    rel = os.path.relpath(root, u_dir)
                    subfolder_defect = (
                        "" if rel == "." else normalize_defect_label(rel.split(os.sep)[0])
                    )
                    for fn in files:
                        if not fn.lower().endswith(IMG_EXT):
                            continue
                        fpath = os.path.join(root, fn)
                        fn_low = fn.lower()
                        try:
                            mtime = os.path.getmtime(fpath)
                        except OSError:
                            mtime = 0.0
                        if fn_low not in by_filename:
                            by_filename[fn_low] = {
                                "filename": fn,
                                "primary_path": fpath,
                                "all_paths": [fpath],
                                "subfolder_defect": subfolder_defect,
                                "mtime": mtime,
                            }
                        else:
                            by_filename[fn_low]["all_paths"].append(fpath)
                            if mtime > by_filename[fn_low]["mtime"]:
                                by_filename[fn_low]["primary_path"] = fpath
                                by_filename[fn_low]["mtime"] = mtime

            # 2. Resolve defects via summary*.ini + filename metadata
            ini_lookup = lookup_defects_from_summary_inis(
                model_name,
                [self.cfg.get("summary_dir", ""), self.cfg.get("cache_summary_dir", "")],
            )

            items = []
            for entry in by_filename.values():
                fmeta = parse_image_filename_metadata(entry["filename"])
                ini_meta = (
                    ini_lookup.get(fmeta["stem_low"])
                    or ini_lookup.get(fmeta["base_stem_low"])
                    or ini_lookup.get(_strip_ssm_suffix(fmeta["stem_low"]))
                )

                defect = (
                    (ini_meta["defect"] if ini_meta and ini_meta["defect"] != "Unclassified" else None)
                    or fmeta["defect"]
                    or (entry["subfolder_defect"] if entry["subfolder_defect"] and entry["subfolder_defect"] != "Unclassified" else None)
                    or "Unclassified"
                )
                crd = (ini_meta["crd"] if ini_meta and ini_meta["crd"] != "-" else fmeta["crd"])
                items.append(
                    {
                        "filename": entry["filename"],
                        "primary_path": entry["primary_path"],
                        "all_paths": entry["all_paths"],
                        "defect": defect,
                        "crd": crd,
                        "serial": ini_meta["serial"] if ini_meta else "-",
                        "machine": ini_meta["machine"] if ini_meta else "-",
                        "date": ini_meta["date"] if ini_meta else "-",
                        "mtime": entry["mtime"],
                        "verdict": "pending",
                        "copied_verdict": None,
                    }
                )

            items.sort(key=lambda x: (-x["mtime"], x["filename"].lower()))

            # 3. Count existing retraining dataset pools for this model
            al_dir = find_model_folder(self.data_root, model_name)
            al_fc = count_images_recursive(_find_class_subdir(al_dir, True)) if al_dir else 0
            al_tc = count_images_recursive(_find_class_subdir(al_dir, False)) if al_dir else 0

            archive_info = find_training_archive(model_name, self.training_archive_dir)
            zip_fc = zip_tc = 0
            zip_name = ""
            zip_path = ""
            if archive_info:
                zip_fc, zip_tc = count_training_archive_images(archive_info)
                zip_path = archive_info.get("path", "")
                zip_name = os.path.basename(zip_path)

            if archive_info and (zip_fc + zip_tc) > 0:
                pool_payload = {
                    "source_mode": "zip",
                    "al_fc": al_fc,
                    "al_tc": al_tc,
                    "zip_fc": zip_fc,
                    "zip_tc": zip_tc,
                    "zip_name": zip_name,
                    "zip_path": zip_path,
                    "gt_fc": 0,
                    "gt_tc": 0,
                    "gt_dir": "",
                    "pl_fc": 0,
                    "pl_tc": 0,
                }
            else:
                gt_dir = find_good_template_folder(
                    model_name, self.cfg.get("good_sample_dir", GOOD_TEMPLATE)
                )
                gt_fc = count_images_recursive(_find_class_subdir(gt_dir, True)) if gt_dir else 0
                gt_tc = count_images_recursive(_find_class_subdir(gt_dir, False)) if gt_dir else 0

                pl_fc = 0
                pl_tc = 0
                for pl_root in self.cfg.get("project_learning_paths", PROJECT_LEARNING_PATHS):
                    pl_dir = find_model_folder(pl_root, model_name)
                    if pl_dir:
                        pl_fc += count_images_recursive(_find_class_subdir(pl_dir, True))
                        pl_tc += count_images_recursive(_find_class_subdir(pl_dir, False))

                pool_payload = {
                    "source_mode": "fallback",
                    "al_fc": al_fc,
                    "al_tc": al_tc,
                    "zip_fc": 0,
                    "zip_tc": 0,
                    "zip_name": "",
                    "zip_path": "",
                    "gt_fc": gt_fc,
                    "gt_tc": gt_tc,
                    "gt_dir": gt_dir,
                    "pl_fc": pl_fc,
                    "pl_tc": pl_tc,
                }

            self.loaded.emit(
                self.request_id,
                {
                    "model_name": model_name,
                    "items": items,
                    "pool": pool_payload,
                },
            )
        except Exception as exc:
            self.error.emit(self.request_id, str(exc))


class ThumbnailLoadWorker(QThread):
    """Asynchronously decode and scale thumbnail QImages off the GUI thread."""

    thumb_ready = pyqtSignal(int, str, QImage)

    def __init__(self, request_id: int, paths: list, thumb_size=(152, 102), parent=None):
        super().__init__(parent)
        self.request_id = request_id
        self.paths = list(paths)
        self.thumb_size = thumb_size
        self._stopped = False

    def stop(self):
        self._stopped = True

    def run(self):
        w, h = self.thumb_size

        def _load_one(path: str):
            if self._stopped:
                return None
            img = QImage(path)
            if img.isNull():
                return None
            scaled = img.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            return path, scaled

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            futures = [ex.submit(_load_one, p) for p in self.paths]
            for fut in concurrent.futures.as_completed(futures):
                if self._stopped:
                    break
                try:
                    res = fut.result()
                    if res is not None:
                        self.thumb_ready.emit(self.request_id, res[0], res[1])
                except Exception:
                    pass


def stage_inspected_images(
    model_name: str,
    inspected_items: list,
    data_root: str,
    local_mirror_root: str = "",
    mirror_local: bool = True,
    remove_from_unknown: bool = False,
    unknown_dirs: Optional[list] = None,
    log_fn=None,
    progress_fn=None,
    stop_check_fn=None,
) -> dict:
    """
    Copy inspected items (verdict == 'falsecall' or 'truecall') to retraining data folders:
      <data_root>\<model_name>\False Call\
      <data_root>\<model_name>\True Call\
    Optionally mirrors to local training_data and removes copied sources from Unknown_Collection.
    """
    model_dir = find_model_folder(data_root, model_name) or os.path.join(
        data_root, model_name
    )
    fc_dir = os.path.join(model_dir, FC_FOLDER)
    tc_dir = os.path.join(model_dir, TC_FOLDER)

    local_fc = local_tc = ""
    if mirror_local and local_mirror_root:
        local_model_dir = os.path.join(local_mirror_root, model_name)
        local_fc = os.path.join(local_model_dir, FC_FOLDER)
        local_tc = os.path.join(local_model_dir, TC_FOLDER)

    to_copy = [
        it
        for it in inspected_items
        if it.get("verdict") in ("falsecall", "truecall")
        and it.get("copied_verdict") != it.get("verdict")
    ]

    copied_fc = 0
    copied_tc = 0
    removed_cnt = 0
    copied_items = []
    copied_dest_map = {}
    total = len(to_copy)

    for idx, it in enumerate(to_copy, 1):
        if stop_check_fn and stop_check_fn():
            break
        src = it["primary_path"]
        if not os.path.isfile(src):
            if log_fn:
                log_fn(f"⚠️  Skipped missing source image: {src}")
            continue
        is_fc = it["verdict"] == "falsecall"
        dest_dir = fc_dir if is_fc else tc_dir
        try:
            dest_path = _collision_safe_copy(src, dest_dir)
            copied_dest_map[src] = dest_path
            if mirror_local and local_mirror_root:
                try:
                    _collision_safe_copy(src, local_fc if is_fc else local_tc)
                except Exception as m_err:
                    if log_fn:
                        log_fn(f"⚠️  Local mirror copy warning ({it['filename']}): {m_err}")

            if is_fc:
                copied_fc += 1
            else:
                copied_tc += 1
            copied_items.append(it)

            if remove_from_unknown:
                for p in it.get("all_paths", [src]):
                    if os.path.isfile(p):
                        try:
                            os.remove(p)
                            removed_cnt += 1
                        except Exception as rm_err:
                            if log_fn:
                                log_fn(f"⚠️  Could not remove {p}: {rm_err}")
        except Exception as exc:
            if log_fn:
                log_fn(f"❌ Failed copying {it['filename']}: {exc}")

        if progress_fn and total > 0:
            progress_fn(int(idx * 100 / total))

    # Clean empty Unknown_Collection model folders if all images were moved out
    if remove_from_unknown and unknown_dirs:
        for u_dir in unknown_dirs:
            if os.path.isdir(u_dir) and count_images_recursive(u_dir) == 0:
                try:
                    safe_rmtree(u_dir)
                except Exception:
                    pass

    return {
        "copied_fc": copied_fc,
        "copied_tc": copied_tc,
        "removed": removed_cnt,
        "copied_items": copied_items,
        "copied_dest_map": copied_dest_map,
        "fc_dir": fc_dir,
        "tc_dir": tc_dir,
    }


class CopyInspectedWorker(QThread):
    """Background worker for copying inspected images into retraining data folders."""

    log = pyqtSignal(str)
    progress = pyqtSignal(int)
    finished = pyqtSignal(bool, dict)

    def __init__(
        self,
        model_name: str,
        items: list,
        data_root: str,
        local_mirror_root: str,
        mirror_local: bool,
        remove_from_unknown: bool,
        unknown_dirs: list,
        parent=None,
    ):
        super().__init__(parent)
        self.model_name = model_name
        self.items = items
        self.data_root = data_root
        self.local_mirror_root = local_mirror_root
        self.mirror_local = mirror_local
        self.remove_from_unknown = remove_from_unknown
        self.unknown_dirs = unknown_dirs

    def run(self):
        try:
            self.log.emit(
                f"📥 Copying inspected images for '{self.model_name}' to {self.data_root}..."
            )
            res = stage_inspected_images(
                model_name=self.model_name,
                inspected_items=self.items,
                data_root=self.data_root,
                local_mirror_root=self.local_mirror_root,
                mirror_local=self.mirror_local,
                remove_from_unknown=self.remove_from_unknown,
                unknown_dirs=self.unknown_dirs,
                log_fn=self.log.emit,
                progress_fn=self.progress.emit,
            )
            self.log.emit(
                f"✅ Copied → False Call: {res['copied_fc']} | True Call: {res['copied_tc']}"
                + (f" (removed {res['removed']} from Unknown_Collection)" if res["removed"] else "")
            )
            self.finished.emit(True, res)
        except Exception as exc:
            self.log.emit(f"❌ Copy error: {exc}")
            self.finished.emit(False, {"error": str(exc)})


# ── Unknown Image Evaluation (Before vs. After Fine-Tuning) ────────────────
def _normalize_yolo_class(raw_name: str) -> str:
    return (raw_name or "").strip().lower().replace(" ", "").replace("_", "")


def evaluate_unknown_images(
    model_path: str,
    eval_items: list,
    conf_threshold: float = 0.98,
    stop_check_fn=None,
    progress_fn=None,
) -> dict:
    """Run YOLOv8 classification on unknown/inspected images at production conf_threshold."""
    if not model_path or not os.path.isfile(model_path):
        raise FileNotFoundError(f"Model (.pt) not found: {model_path}")

    model = None
    records = []
    by_key = {}
    try:
        model = YOLO(model_path)
        names_map = getattr(model, "names", None) or {}
        if isinstance(names_map, dict):
            norm_names = {_normalize_yolo_class(v) for v in names_map.values()}
        elif isinstance(names_map, (list, tuple)):
            norm_names = {_normalize_yolo_class(v) for v in names_map}
        else:
            norm_names = set()
        is_binary_prod_model = "falsecall" in norm_names and "truecall" in norm_names

        total = len(eval_items)
        unknown_cnt = 0
        resolved_cnt = 0
        fc_cnt = 0
        tc_cnt = 0
        conf_sum = 0.0
        evaluated_cnt = 0

        for idx, item in enumerate(eval_items, 1):
            if stop_check_fn and stop_check_fn():
                break
            img_path = item.get("path", "")
            key = item.get("eval_id") or img_path
            if not img_path or not os.path.isfile(img_path):
                rec = {
                    "key": key,
                    "path": img_path,
                    "filename": item.get("filename", os.path.basename(img_path)),
                    "pred": "missing",
                    "raw_cls": "missing",
                    "conf": 0.0,
                }
                records.append(rec)
                by_key[key] = rec
                if progress_fn and total > 0:
                    progress_fn(int(idx * 100 / total))
                continue

            results = model(img_path, imgsz=224, verbose=False)
            probs = results[0].probs
            top1_conf = float(probs.top1conf.item())
            class_idx = int(probs.top1)
            raw_cls_orig = str(results[0].names[class_idx])
            raw_cls = _normalize_yolo_class(raw_cls_orig)

            if not is_binary_prod_model:
                pred = "unknown"
                raw_cls_display = "base_model"
            elif raw_cls in ("falsecall", "truecall") and top1_conf >= conf_threshold:
                pred = raw_cls
                raw_cls_display = raw_cls
                resolved_cnt += 1
                if pred == "falsecall":
                    fc_cnt += 1
                else:
                    tc_cnt += 1
            else:
                pred = "unknown"
                raw_cls_display = raw_cls
                unknown_cnt += 1

            if not is_binary_prod_model:
                unknown_cnt += 1

            conf_sum += top1_conf
            evaluated_cnt += 1
            rec = {
                "key": key,
                "path": img_path,
                "filename": item.get("filename", os.path.basename(img_path)),
                "pred": pred,
                "raw_cls": raw_cls_display,
                "conf": top1_conf,
            }
            records.append(rec)
            by_key[key] = rec

            if progress_fn and total > 0:
                progress_fn(int(idx * 100 / total))

        return {
            "model_path": model_path,
            "conf_threshold": float(conf_threshold),
            "is_binary_prod_model": is_binary_prod_model,
            "total": evaluated_cnt,
            "unknown_count": unknown_cnt,
            "resolved_count": resolved_cnt,
            "falsecall_count": fc_cnt,
            "truecall_count": tc_cnt,
            "avg_conf": (conf_sum / evaluated_cnt) if evaluated_cnt > 0 else 0.0,
            "by_key": by_key,
            "records": records,
        }
    finally:
        try:
            if model is not None:
                del model
        except Exception:
            pass
        gc.collect()


def build_eval_comparison(
    before_res: Optional[dict],
    after_res: dict,
    eval_items: list,
    conf_threshold: float,
) -> dict:
    """Compare Before vs. After (or summarize a Single-Model) unknown image evaluation."""
    is_before_after = before_res is not None
    before_map = (before_res or {}).get("by_key", {})
    after_map = after_res.get("by_key", {})

    rows = []
    unseen_total = unseen_before_unk = unseen_after_unk = 0
    insp_total = insp_resolved = insp_correct = escape_risk_cnt = 0
    reg_total = reg_before_unk = reg_after_unk = reg_regressed = reg_correct = 0
    regressed_cnt = mismatch_cnt = 0
    before_unk_total = after_unk_total = 0
    before_conf_sum = after_conf_sum = 0.0
    valid_cnt = 0

    for item in eval_items:
        key = item.get("eval_id") or item.get("path", "")
        a_rec = after_map.get(key)
        if not a_rec or a_rec.get("pred") == "missing":
            continue
        b_rec = before_map.get(key) if is_before_after else None

        group = item.get("group", "unseen")
        expected = item.get("expected")
        after_pred = a_rec["pred"]
        after_conf = float(a_rec["conf"])
        after_raw = a_rec.get("raw_cls", after_pred)
        before_pred = b_rec["pred"] if b_rec and b_rec.get("pred") != "missing" else None
        before_conf = float(b_rec["conf"]) if b_rec and b_rec.get("pred") != "missing" else None
        before_raw = b_rec.get("raw_cls", before_pred) if b_rec else None

        valid_cnt += 1
        after_conf_sum += after_conf
        if after_pred == "unknown":
            after_unk_total += 1
        if before_pred is not None:
            before_conf_sum += before_conf or 0.0
            if before_pred == "unknown":
                before_unk_total += 1

        if group == "unseen":
            unseen_total += 1
            if after_pred == "unknown":
                unseen_after_unk += 1
            if before_pred == "unknown":
                unseen_before_unk += 1
        elif group == "regression":
            reg_total += 1
            if after_pred == "unknown":
                reg_after_unk += 1
            if before_pred == "unknown":
                reg_before_unk += 1
            if after_pred in ("falsecall", "truecall") and expected and after_pred == expected:
                reg_correct += 1
            if expected == "truecall" and after_pred == "falsecall":
                escape_risk_cnt += 1
            if (
                is_before_after
                and before_pred in ("falsecall", "truecall")
                and (after_pred == "unknown" or (expected and after_pred != expected))
            ):
                reg_regressed += 1
        else:
            insp_total += 1
            if after_pred in ("falsecall", "truecall"):
                insp_resolved += 1
                if expected and after_pred == expected:
                    insp_correct += 1
            if expected == "truecall" and after_pred == "falsecall":
                escape_risk_cnt += 1

        # Classify per-row outcome
        if expected == "truecall" and after_pred == "falsecall":
            outcome_key, outcome_lbl = "escape_risk", "Escape Risk"
        elif expected and after_pred in ("falsecall", "truecall") and after_pred != expected:
            outcome_key, outcome_lbl = "mismatch", "Wrong Class"
            mismatch_cnt += 1
        elif is_before_after and before_pred is not None:
            if before_pred == "unknown" and after_pred in ("falsecall", "truecall"):
                outcome_key, outcome_lbl = "resolved", "Resolved"
            elif before_pred in ("falsecall", "truecall") and after_pred == "unknown":
                outcome_key, outcome_lbl = "regressed", "Regressed"
                regressed_cnt += 1
            elif after_pred == "unknown":
                outcome_key, outcome_lbl = "still_unknown", "Still Unknown"
            else:
                outcome_key, outcome_lbl = "kept_resolved", "Kept Resolved"
        else:
            if after_pred in ("falsecall", "truecall"):
                outcome_key, outcome_lbl = "resolved", "Resolved"
            else:
                outcome_key, outcome_lbl = "still_unknown", "Unknown"

        if group == "inspected":
            src_label = "Inspected"
        elif group == "regression":
            src_label = "Regression"
        else:
            src_label = "Unseen"

        rows.append(
            {
                "path": a_rec.get("path") or item.get("path", ""),
                "filename": item.get("filename", os.path.basename(item.get("path", ""))),
                "group": group,
                "source_label": src_label,
                "defect": item.get("defect", "Unclassified"),
                "crd": item.get("crd", "-"),
                "expected": expected,
                "before_pred": before_pred,
                "before_raw": before_raw,
                "before_conf": before_conf,
                "after_pred": after_pred,
                "after_raw": after_raw,
                "after_conf": after_conf,
                "conf_delta": (after_conf - before_conf) if before_conf is not None else None,
                "outcome_key": outcome_key,
                "outcome_label": outcome_lbl,
            }
        )

    before_avg_conf = (before_conf_sum / valid_cnt) if (is_before_after and valid_cnt > 0) else None
    after_avg_conf = (after_conf_sum / valid_cnt) if valid_cnt > 0 else 0.0

    if is_before_after:
        unk_delta = after_unk_total - before_unk_total
        unk_red_pct = (
            ((before_unk_total - after_unk_total) / before_unk_total) * 100.0
            if before_unk_total > 0
            else 0.0
        )
        unseen_red_pct = (
            ((unseen_before_unk - unseen_after_unk) / unseen_before_unk) * 100.0
            if unseen_before_unk > 0
            else 0.0
        )
        if escape_risk_cnt > 0:
            status = "warning_escape"
            verdict_text = (
                f"⚠️ Escape Risk Detected: {escape_risk_cnt} True Call image(s) predicted False Call "
                f"(Overall Unknowns: {before_unk_total} → {after_unk_total})"
            )
        elif after_unk_total < before_unk_total:
            status = "improved"
            verdict_text = (
                f"✅ Fine-Tuning Reduced Unknowns: {before_unk_total} → {after_unk_total} "
                f"(-{unk_red_pct:.1f}%)"
                + (
                    f" | Unseen: {unseen_before_unk} → {unseen_after_unk} (-{unseen_red_pct:.1f}%)"
                    if unseen_total > 0
                    else ""
                )
            )
        elif after_unk_total == before_unk_total:
            status = "neutral"
            verdict_text = (
                f"➖ No Change in Unknown Count ({before_unk_total} → {after_unk_total}) "
                f"| Avg Conf: {before_avg_conf * 100:.1f}% → {after_avg_conf * 100:.1f}%"
            )
        else:
            status = "regressed"
            verdict_text = (
                f"❌ Unknowns Increased After Fine-Tuning: {before_unk_total} → {after_unk_total} "
                f"(+{after_unk_total - before_unk_total})"
            )
    else:
        unk_delta = 0
        unk_red_pct = 0.0
        unseen_red_pct = 0.0
        status = "warning_escape" if escape_risk_cnt > 0 else "single_test"
        resolved_now = valid_cnt - after_unk_total
        if escape_risk_cnt > 0:
            verdict_text = (
                f"Baseline Test: {escape_risk_cnt} Escape Risk(s) | "
                f"{after_unk_total}/{valid_cnt} still Unknown @ conf >= {conf_threshold:.2f}"
            )
        else:
            verdict_text = (
                f"Current Model Test: {resolved_now}/{valid_cnt} resolved | "
                f"{after_unk_total}/{valid_cnt} still Unknown @ conf >= {conf_threshold:.2f}"
            )

    return {
        "mode": "before_after" if is_before_after else "single_test",
        "conf_threshold": float(conf_threshold),
        "total": valid_cnt,
        "before_unknown": before_unk_total if is_before_after else None,
        "after_unknown": after_unk_total,
        "unknown_delta": unk_delta,
        "unknown_reduction_pct": unk_red_pct,
        "before_avg_conf": before_avg_conf,
        "after_avg_conf": after_avg_conf,
        "unseen_total": unseen_total,
        "unseen_before_unknown": unseen_before_unk if is_before_after else None,
        "unseen_after_unknown": unseen_after_unk,
        "unseen_reduction_pct": unseen_red_pct,
        "inspected_total": insp_total,
        "inspected_resolved": insp_resolved,
        "inspected_correct": insp_correct,
        "regression_total": reg_total,
        "regression_before_unknown": reg_before_unk if is_before_after else None,
        "regression_after_unknown": reg_after_unk,
        "regression_regressed": reg_regressed,
        "regression_correct": reg_correct,
        "regressed_count": regressed_cnt,
        "mismatch_count": mismatch_cnt,
        "escape_risk_count": escape_risk_cnt,
        "status": status,
        "verdict_text": verdict_text,
        "rows": rows,
    }


def evaluate_deployment_gate(report: Optional[dict]) -> tuple:
    """Determine whether a candidate fine-tuned model passes pre-deployment checks."""
    if not report or report.get("mode") != "before_after" or report.get("total", 0) == 0:
        return True, []

    reasons = []
    escape_risks = int(report.get("escape_risk_count") or 0)
    if escape_risks > 0:
        reasons.append(
            f"Escape risk detected: {escape_risks} True Call image(s) predicted as False Call."
        )

    before_unk = report.get("before_unknown")
    after_unk = int(report.get("after_unknown") or 0)
    if before_unk is not None:
        before_unk = int(before_unk)
        if after_unk > before_unk:
            reasons.append(
                f"Net unknowns increased: {before_unk} -> {after_unk} (+{after_unk - before_unk})."
            )
        elif after_unk == before_unk:
            b_conf = float(report.get("before_avg_conf") or 0.0)
            a_conf = float(report.get("after_avg_conf") or 0.0)
            if a_conf <= b_conf:
                reasons.append(
                    f"No improvement: unknowns unchanged ({before_unk} -> {after_unk}) "
                    f"and avg confidence did not improve ({b_conf * 100:.1f}% -> {a_conf * 100:.1f}%)."
                )

    reg_total = int(report.get("regression_total") or 0)
    reg_regressed = int(report.get("regression_regressed") or 0)
    if reg_total > 0 and (reg_regressed / reg_total) > 0.05:
        pct = (reg_regressed / reg_total) * 100.0
        reasons.append(
            f"Regression guard failed: {reg_regressed}/{reg_total} ({pct:.1f}%) "
            "previously passing sample(s) regressed (>5% limit)."
        )

    return len(reasons) == 0, reasons


def save_eval_report_csv(report: dict, csv_path: str) -> bool:
    """Export Unknown Evaluation comparison rows to CSV."""
    rows = report.get("rows", [])
    try:
        os.makedirs(os.path.dirname(os.path.abspath(csv_path)), exist_ok=True)
        with open(csv_path, "w", newline="", encoding="utf-8") as fp:
            writer = csv.writer(fp)
            writer.writerow(
                [
                    "filename",
                    "source",
                    "defect",
                    "crd",
                    "expected",
                    "before_pred",
                    "before_raw_cls",
                    "before_conf",
                    "after_pred",
                    "after_raw_cls",
                    "after_conf",
                    "conf_delta",
                    "outcome",
                ]
            )
            for r in rows:
                writer.writerow(
                    [
                        r.get("filename", ""),
                        r.get("source_label", ""),
                        r.get("defect", ""),
                        r.get("crd", ""),
                        r.get("expected") or "",
                        r.get("before_pred") or "",
                        r.get("before_raw") or "",
                        f"{r['before_conf']:.5f}" if r.get("before_conf") is not None else "",
                        r.get("after_pred", ""),
                        r.get("after_raw", ""),
                        f"{r['after_conf']:.5f}",
                        f"{r['conf_delta']:+.5f}" if r.get("conf_delta") is not None else "",
                        r.get("outcome_key", ""),
                    ]
                )
        return True
    except Exception:
        return False


class UnknownEvalWorker(QThread):
    """Background worker for testing the selected .pt model on unknown images."""

    log = pyqtSignal(str)
    progress = pyqtSignal(int)
    eval_done = pyqtSignal(int, dict)
    eval_error = pyqtSignal(int, str)

    def __init__(
        self,
        request_id: int,
        model_path: str,
        eval_items: list,
        conf_threshold: float = 0.98,
        parent=None,
    ):
        super().__init__(parent)
        self.request_id = request_id
        self.model_path = model_path
        self.eval_items = list(eval_items)
        self.conf_threshold = float(conf_threshold)
        self._stopped = False

    def stop(self):
        self._stopped = True

    def run(self):
        try:
            self.log.emit(
                f"Testing '{os.path.basename(self.model_path)}' on {len(self.eval_items)} "
                f"unknown image(s) @ conf >= {self.conf_threshold:.2f}..."
            )
            res = evaluate_unknown_images(
                model_path=self.model_path,
                eval_items=self.eval_items,
                conf_threshold=self.conf_threshold,
                stop_check_fn=lambda: self._stopped,
                progress_fn=self.progress.emit,
            )
            if self._stopped:
                self.eval_error.emit(self.request_id, "Evaluation cancelled.")
                return
            report = build_eval_comparison(
                before_res=None,
                after_res=res,
                eval_items=self.eval_items,
                conf_threshold=self.conf_threshold,
            )
            self.log.emit(f"   {report['verdict_text']}")
            self.eval_done.emit(self.request_id, report)
        except Exception as exc:
            self.log.emit(f"Unknown evaluation error: {exc}")
            self.eval_error.emit(self.request_id, str(exc))


# ── Fine-Tuning Signals, Callback & Worker ─────────────────────────────────
class FTSignals(QObject):
    log = pyqtSignal(str)
    progress = pyqtSignal(int)
    copy_synced = pyqtSignal(list)
    eval_ready = pyqtSignal(dict)
    finished = pyqtSignal(bool, str)


class FTEpochCallback:
    def __init__(self, signals: FTSignals, total_epochs: int, start_offset: int = 35, worker=None):
        self.signals = signals
        self.total_epochs = max(1, total_epochs)
        self.start_offset = start_offset
        self.worker = worker

    def on_train_epoch_end(self, trainer):
        if self.worker and getattr(self.worker, "_is_stopped", False):
            trainer.stop = True
            self.signals.log.emit("Stop signal received. Halting after current epoch...")
            return
        epoch = int(getattr(trainer, "epoch", 0)) + 1
        pct = self.start_offset + int(
            (epoch / self.total_epochs) * (92 - self.start_offset)
        )
        self.signals.progress.emit(min(92, pct))
        metrics = getattr(trainer, "metrics", None) or {}
        top1 = metrics.get("metrics/accuracy_top1", metrics.get("accuracy_top1"))
        v_loss = metrics.get("val/loss")
        msg = f"   Epoch {epoch}/{self.total_epochs}"
        if top1 is not None:
            msg += f" | Top-1 Acc: {float(top1) * 100:.2f}%"
        if v_loss is not None:
            msg += f" | Val Loss: {float(v_loss):.4f}"
        self.signals.log.emit(msg)


class FineTuneWorker(threading.Thread):
    def __init__(self, config: dict, signals: FTSignals):
        super().__init__(daemon=True)
        self.config = config
        self.signals = signals
        self._is_stopped = False

    def log(self, msg: str):
        self.signals.log.emit(msg)

    def stop(self):
        self._is_stopped = True

    def run(self):
        model_name = self.config["model_name"]
        dataset_path = os.path.join(self.config["temp_dataset_root"], model_name)
        reg_eval_dir = os.path.join(
            self.config["temp_dataset_root"], f"{model_name}_reg_eval"
        )
        model = None
        try:
            self.log(f"Initializing Fine-Tuning Pipeline for '{model_name}'...")
            self.signals.progress.emit(2)

            conf_threshold = float(self.config.get("confidence_threshold", 0.98))
            eval_items = [dict(x) for x in self.config.get("eval_items", [])]
            reg_items = self._collect_regression_eval_items(
                model_name, eval_items, reg_eval_dir=reg_eval_dir
            )
            if reg_items:
                eval_items.extend(reg_items)
                self.log(
                    f"Regression Guard: Added {len(reg_items)} historical sample(s) to evaluation set."
                )
            before_eval_res = None
            if eval_items and os.path.isfile(self.config.get("model_path", "")):
                self.log(
                    f"Baseline: Testing old model on {len(eval_items)} evaluation image(s) "
                    f"@ conf >= {conf_threshold:.2f}..."
                )
                try:
                    before_eval_res = evaluate_unknown_images(
                        model_path=self.config["model_path"],
                        eval_items=eval_items,
                        conf_threshold=conf_threshold,
                        stop_check_fn=lambda: self._is_stopped,
                    )
                    self.log(
                        f"   Baseline Unknowns: {before_eval_res['unknown_count']}/{before_eval_res['total']} "
                        f"| Avg Conf: {before_eval_res['avg_conf'] * 100:.1f}%"
                    )
                except Exception as eval_err:
                    self.log(f"Baseline evaluation skipped: {eval_err}")
                    before_eval_res = None

            if self._is_stopped:
                self.signals.finished.emit(False, "Cancelled by user.")
                return

            # Phase 1: Stage any uncopied inspected unknown images into data folders
            pending_items = [
                it
                for it in self.config.get("inspected_items", [])
                if it.get("verdict") in ("falsecall", "truecall")
                and it.get("copied_verdict") != it.get("verdict")
            ]
            if pending_items:
                self.log(
                    f"Phase 1/6: Copying {len(pending_items)} newly inspected image(s) to retraining data folders..."
                )
                stage_res = stage_inspected_images(
                    model_name=model_name,
                    inspected_items=pending_items,
                    data_root=self.config["data_root"],
                    local_mirror_root=self.config.get("local_training_data_dir", ""),
                    mirror_local=self.config.get("mirror_local", True),
                    remove_from_unknown=self.config.get("remove_from_unknown", False),
                    unknown_dirs=self.config.get("unknown_dirs", []),
                    log_fn=self.log,
                    stop_check_fn=lambda: self._is_stopped,
                )
                self.log(
                    f"Staged → False Call: {stage_res['copied_fc']} | True Call: {stage_res['copied_tc']}"
                )
                dest_map = stage_res.get("copied_dest_map", {})
                if dest_map:
                    for ev_it in eval_items:
                        if ev_it.get("path") in dest_map:
                            ev_it["path"] = dest_map[ev_it["path"]]
                if stage_res["copied_items"]:
                    self.signals.copy_synced.emit(stage_res["copied_items"])
            else:
                self.log("Phase 1/6: All inspected images are already in data folders.")

            if self._is_stopped:
                self.signals.finished.emit(False, "Cancelled by user.")
                return

            # Phase 2: Build & Balance retraining dataset
            safe_rmtree(dataset_path)
            os.makedirs(dataset_path, exist_ok=True)
            self.log("Phase 2/6: Building & balancing retraining dataset...")
            self.signals.progress.emit(15)

            ok = self._build_dataset(dataset_path)
            if not ok or self._is_stopped:
                self.signals.finished.emit(False, "Cancelled by user.")
                return

            # Phase 3: Split train/val (80/20)
            self.log("Phase 3/6: Splitting dataset (80% train / 20% val)...")
            self.signals.progress.emit(30)
            self._split_dataset(dataset_path)
            if self._is_stopped:
                self.signals.finished.emit(False, "Cancelled by user.")
                return

            # Phase 4: YOLO Fine-Tuning
            epochs_val = int(self.config["epochs"])
            lr_val = float(self.config["lr"])
            freeze_val = int(self.config["freeze"])
            patience_val = int(
                self.config.get("patience", max(5, min(10, epochs_val // 2)))
            )
            warmup_val = min(2.0, max(1.0, epochs_val * 0.1))

            self.log(
                f"Phase 4/6: Fine-tuning '{os.path.basename(self.config['model_path'])}' "
                f"(optimizer=AdamW, epochs={epochs_val}, lr0={lr_val}, freeze={freeze_val}, "
                f"patience={patience_val}, fliplr=0.0, erasing=0.0, auto_augment=None)..."
            )
            self.signals.progress.emit(35)

            model = YOLO(self.config["model_path"])
            cb = FTEpochCallback(self.signals, epochs_val, 35, self)
            model.add_callback("on_train_epoch_end", cb.on_train_epoch_end)

            runs_dir = self.config["runs_dir"]
            os.makedirs(runs_dir, exist_ok=True)
            stale_weights_dir = Path(runs_dir) / model_name / "weights"
            for stale_name in ("best.pt", "last.pt"):
                stale_pt = stale_weights_dir / stale_name
                if stale_pt.exists():
                    try:
                        stale_pt.unlink()
                    except OSError:
                        pass
            train_start_ts = time.time()
            model.train(
                data=str(Path(dataset_path).resolve()),
                epochs=epochs_val,
                optimizer="AdamW",
                lr0=lr_val,
                lrf=0.1,
                warmup_epochs=warmup_val,
                warmup_bias_lr=0.0,
                cos_lr=True,
                patience=patience_val,
                imgsz=224,
                freeze=freeze_val,
                fliplr=0.0,
                flipud=0.0,
                erasing=0.0,
                auto_augment=None,
                scale=0.1,
                hsv_h=0.005,
                hsv_s=0.15,
                hsv_v=0.15,
                project=runs_dir,
                name=model_name,
                verbose=False,
                workers=0,
                cache=False,
                exist_ok=True,
            )

            if self._is_stopped:
                self.signals.finished.emit(False, "Cancelled by user.")
                return

            self.signals.progress.emit(90)
            best_pt = self._find_best_pt(runs_dir, model_name, min_mtime=train_start_ts)
            if not best_pt or not best_pt.exists():
                raise FileNotFoundError(
                    "YOLO did not produce best.pt. Training may have failed or stopped too early."
                )

            # Phase 5: Pre-Deployment Evaluation & Regression Gate
            report = None
            should_deploy = True
            block_reasons = []
            valid_eval = [
                x for x in eval_items if x.get("path") and os.path.isfile(x["path"])
            ]
            if valid_eval and not self._is_stopped:
                self.log(
                    f"Phase 5/6: Evaluating candidate model on {len(valid_eval)} image(s) "
                    f"@ conf >= {conf_threshold:.2f} before deployment..."
                )
                try:
                    after_eval_res = evaluate_unknown_images(
                        model_path=str(best_pt),
                        eval_items=valid_eval,
                        conf_threshold=conf_threshold,
                        stop_check_fn=lambda: self._is_stopped,
                    )
                    report = build_eval_comparison(
                        before_res=before_eval_res,
                        after_res=after_eval_res,
                        eval_items=valid_eval,
                        conf_threshold=conf_threshold,
                    )
                    should_deploy, block_reasons = evaluate_deployment_gate(report)
                    report["deployed"] = should_deploy
                    report["block_reasons"] = block_reasons
                    report["candidate_pt"] = str(best_pt)
                    report["model_name"] = model_name
                    report["backup_pt"] = None

                    self.log(f"   {report['verdict_text']}")
                    if report.get("inspected_total", 0) > 0:
                        self.log(
                            f"   Inspected Agreement: {report['inspected_correct']}/{report['inspected_total']} "
                            f"| Escape Risks: {report['escape_risk_count']}"
                        )
                    if report.get("regression_total", 0) > 0:
                        self.log(
                            f"   Regression Guard: {report['regression_correct']}/{report['regression_total']} correct "
                            f"| Regressed: {report['regression_regressed']}"
                        )
                    local_csv = os.path.join(
                        runs_dir, "metrics", model_name, "unknown_eval_report.csv"
                    )
                    save_eval_report_csv(report, local_csv)
                    if should_deploy:
                        net_m_base = self.config.get("training_metrics_dir", "").strip()
                        if net_m_base:
                            net_csv = os.path.join(
                                net_m_base, model_name, "unknown_eval_report.csv"
                            )
                            if save_eval_report_csv(report, net_csv):
                                self.log(f"   Unknown eval report saved: {net_csv}")
                except Exception as eval_err:
                    self.log(f"   Pre-deployment evaluation note: {eval_err}")

            if self._is_stopped:
                self.signals.finished.emit(False, "Cancelled by user.")
                return

            self.signals.progress.emit(95)

            # Phase 6: Conditional Backup & Weight Replacement
            if should_deploy:
                self.log(
                    f"Phase 6/6: Pre-deployment gate PASSED. Backing up old weights and replacing {model_name}.pt..."
                )
                stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                local_backup_pt = None
                try:
                    local_backup_dir = os.path.join(runs_dir, "backups", model_name)
                    local_backup_pt = _backup_existing_weight(
                        self.config.get("model_path", ""),
                        local_backup_dir,
                        model_name,
                        stamp=stamp,
                    )
                    if local_backup_pt:
                        self.log(f"   Backup saved: {local_backup_pt}")
                except Exception as bk_err:
                    self.log(f"   Local backup note: {bk_err}")

                if report is not None:
                    report["backup_pt"] = str(local_backup_pt) if local_backup_pt else None

                replaced_locations = []
                net_weights_dir = self.config.get("network_weights_dir", "").strip()
                if net_weights_dir:
                    try:
                        net_existing = os.path.join(net_weights_dir, f"{model_name}.pt")
                        if os.path.isfile(net_existing):
                            try:
                                net_bk = _backup_existing_weight(
                                    net_existing,
                                    os.path.join(net_weights_dir, "backups"),
                                    model_name,
                                    stamp=stamp,
                                )
                                if net_bk:
                                    self.log(f"   Network backup saved: {net_bk}")
                            except Exception as nbk_err:
                                self.log(f"   Network backup skipped: {nbk_err}")
                        net_dest = _atomic_replace_weight(
                            best_pt, net_weights_dir, model_name
                        )
                        self.log(f"   Network weights replaced: {net_dest}")
                        replaced_locations.append(str(net_dest))
                    except Exception as net_err:
                        self.log(f"   Network weights replacement failed: {net_err}")

                local_weights_dir = self.config.get("local_weights_dir", "").strip()
                if local_weights_dir:
                    local_existing = os.path.join(local_weights_dir, f"{model_name}.pt")
                    if os.path.isfile(local_existing):
                        try:
                            loc_bk = _backup_existing_weight(
                                local_existing,
                                os.path.join(local_weights_dir, "backups"),
                                model_name,
                                stamp=stamp,
                            )
                            if loc_bk:
                                self.log(f"   Local weights backup saved: {loc_bk}")
                        except Exception as lbk_err:
                            self.log(f"   Local weights backup skipped: {lbk_err}")
                    local_dest = _atomic_replace_weight(
                        best_pt, local_weights_dir, model_name
                    )
                    self.log(f"   Local weights replaced: {local_dest}")
                    replaced_locations.append(str(local_dest))

                cache_weights_dir = self.config.get("cache_weights_dir", "").strip()
                if cache_weights_dir:
                    cached_target = Path(cache_weights_dir) / f"{model_name}.pt"
                    if cached_target.exists():
                        try:
                            c_dest = _atomic_replace_weight(
                                best_pt, cache_weights_dir, model_name
                            )
                            self.log(f"   Sync cache weights refreshed: {c_dest}")
                        except Exception as c_err:
                            self.log(f"   Cache weights refresh failed: {c_err}")

                self._export_metrics(best_pt.parent.parent, model_name, push_network=True)
                if report is not None:
                    self.signals.eval_ready.emit(report)

                self.signals.progress.emit(100)
                bk_str = str(local_backup_pt) if local_backup_pt else ""
                summary = f"{model_name}|DEPLOYED|{bk_str}|" + "|".join(replaced_locations)
                self.signals.finished.emit(True, summary)
            else:
                self.log("Phase 6/6: ⛔ Pre-Deployment Gate BLOCKED weight replacement:")
                for reason in block_reasons:
                    self.log(f"   - {reason}")
                self.log("   Existing production weights were preserved untouched.")
                self.log(f"   Candidate weights kept at: {best_pt}")

                self._export_metrics(best_pt.parent.parent, model_name, push_network=False)
                if report is not None:
                    self.signals.eval_ready.emit(report)

                self.signals.progress.emit(100)
                reasons_str = "; ".join(block_reasons)
                self.signals.finished.emit(
                    True, f"{model_name}|BLOCKED|{best_pt}|{reasons_str}"
                )
        except Exception as exc:
            self.log(f"Fine-Tuning Error: {exc}")
            self.signals.finished.emit(False, str(exc))
        finally:
            try:
                if model is not None:
                    del model
            except Exception:
                pass
            gc.collect()
            if os.path.exists(dataset_path):
                safe_rmtree(dataset_path)
                self.log("Temporary fine-tuning dataset cleaned up.")
            if os.path.exists(reg_eval_dir):
                safe_rmtree(reg_eval_dir)

    def _collect_regression_eval_items(
        self,
        model_name: str,
        existing_eval_items: list,
        max_fc: int = 30,
        max_tc: int = 10,
        reg_eval_dir: str = "",
    ) -> list:
        """Read-only sampler collecting historical False/True Call images for regression guarding."""
        existing_names = {
            (it.get("filename") or os.path.basename(it.get("path", ""))).lower()
            for it in existing_eval_items
        }
        rng = random.Random(42)

        def _build_reg_entry(path: str, expected: str) -> dict:
            fn = os.path.basename(path)
            meta = parse_image_filename_metadata(fn)
            return {
                "eval_id": f"reg::{os.path.normcase(os.path.normpath(path))}",
                "path": path,
                "filename": fn,
                "defect": meta.get("defect") or "Historical",
                "crd": meta.get("crd", "-"),
                "group": "regression",
                "expected": expected,
            }

        # 1. Prefer previous training archive (.zip or unzipped folder) when present
        archive_info = find_training_archive(
            model_name, self.config.get("training_archive_dir", TRAINING_ARCHIVE_DEFAULT)
        )
        if archive_info:
            kind = archive_info.get("kind")
            arc_path = archive_info.get("path", "")
            if kind == "zip" and arc_path and os.path.isfile(arc_path):
                try:
                    arc_fc, arc_tc = [], []
                    with zipfile.ZipFile(arc_path, "r") as zf:
                        for info in zf.infolist():
                            if self._is_stopped:
                                break
                            if info.is_dir():
                                continue
                            cls = _classify_archive_relpath(info.filename)
                            if cls not in ("falsecall", "truecall"):
                                continue
                            base_fn = os.path.basename(info.filename.replace("\\", "/"))
                            if base_fn.lower() in existing_names:
                                continue
                            if cls == "falsecall":
                                arc_fc.append(info.filename)
                            else:
                                arc_tc.append(info.filename)

                        arc_fc_sorted = sorted(set(arc_fc))
                        arc_tc_sorted = sorted(set(arc_tc))
                        fc_picks = (
                            arc_fc_sorted
                            if len(arc_fc_sorted) <= max_fc
                            else rng.sample(arc_fc_sorted, max_fc)
                        )
                        tc_picks = (
                            arc_tc_sorted
                            if len(arc_tc_sorted) <= max_tc
                            else rng.sample(arc_tc_sorted, max_tc)
                        )

                        if (fc_picks or tc_picks) and not self._is_stopped:
                            if not reg_eval_dir:
                                reg_eval_dir = os.path.join(
                                    self.config["temp_dataset_root"],
                                    f"{model_name}_reg_eval",
                                )
                            safe_rmtree(reg_eval_dir)
                            os.makedirs(reg_eval_dir, exist_ok=True)
                            reg_items = []
                            idx = 0
                            for expected, picks in (
                                ("falsecall", fc_picks),
                                ("truecall", tc_picks),
                            ):
                                cls_out = os.path.join(reg_eval_dir, expected)
                                os.makedirs(cls_out, exist_ok=True)
                                for entry_name in picks:
                                    if self._is_stopped:
                                        break
                                    base_fn = os.path.basename(
                                        entry_name.replace("\\", "/")
                                    )
                                    out_path = os.path.join(
                                        cls_out, f"reg_{idx:03d}_{base_fn}"
                                    )
                                    idx += 1
                                    with zf.open(entry_name, "r") as src, open(
                                        out_path, "wb"
                                    ) as dst:
                                        shutil.copyfileobj(src, dst)
                                    meta = parse_image_filename_metadata(base_fn)
                                    reg_items.append(
                                        {
                                            "eval_id": f"reg::{os.path.normcase(os.path.normpath(out_path))}",
                                            "path": out_path,
                                            "filename": base_fn,
                                            "defect": meta.get("defect") or "Historical",
                                            "crd": meta.get("crd", "-"),
                                            "group": "regression",
                                            "expected": expected,
                                        }
                                    )
                            if reg_items:
                                return reg_items
                except (zipfile.BadZipFile, OSError):
                    pass
            elif kind == "dir" and arc_path and os.path.isdir(arc_path):
                arc_fc, arc_tc = [], []
                try:
                    for root, _, files in os.walk(arc_path):
                        if self._is_stopped:
                            break
                        for fn in files:
                            if fn.lower() in existing_names:
                                continue
                            full_p = os.path.join(root, fn)
                            rel = os.path.relpath(full_p, arc_path)
                            cls = _classify_archive_relpath(rel)
                            if cls == "falsecall":
                                arc_fc.append(full_p)
                            elif cls == "truecall":
                                arc_tc.append(full_p)
                except OSError:
                    pass
                arc_fc_sorted = sorted(set(arc_fc))
                arc_tc_sorted = sorted(set(arc_tc))
                fc_picks = (
                    arc_fc_sorted
                    if len(arc_fc_sorted) <= max_fc
                    else rng.sample(arc_fc_sorted, max_fc)
                )
                tc_picks = (
                    arc_tc_sorted
                    if len(arc_tc_sorted) <= max_tc
                    else rng.sample(arc_tc_sorted, max_tc)
                )
                reg_items = [
                    _build_reg_entry(p, "falsecall") for p in fc_picks
                ] + [_build_reg_entry(p, "truecall") for p in tc_picks]
                if reg_items:
                    return reg_items

        # 2. Fallback: sample from Project Learning + Good Templates
        def _collect_from_dir(cls_dir: str) -> list:
            if not cls_dir or not os.path.isdir(cls_dir):
                return []
            paths = []
            try:
                for root, _, files in os.walk(cls_dir):
                    if self._is_stopped:
                        break
                    for fn in files:
                        if fn.lower().endswith(IMG_EXT) and fn.lower() not in existing_names:
                            paths.append(os.path.join(root, fn))
            except OSError:
                pass
            return paths

        pl_fc, pl_tc = [], []
        for pl_root in self.config.get("project_learning_paths", PROJECT_LEARNING_PATHS):
            if self._is_stopped:
                break
            pl_dir = find_model_folder(pl_root, model_name)
            if pl_dir:
                pl_fc.extend(_collect_from_dir(_find_class_subdir(pl_dir, True)))
                pl_tc.extend(_collect_from_dir(_find_class_subdir(pl_dir, False)))

        gt_fc, gt_tc = [], []
        if len(pl_fc) < max_fc or len(pl_tc) < max_tc:
            gt_dir = find_good_template_folder(
                model_name, self.config.get("good_sample_dir", GOOD_TEMPLATE)
            )
            if gt_dir:
                if len(pl_fc) < max_fc:
                    gt_fc.extend(_collect_from_dir(_find_class_subdir(gt_dir, True)))
                if len(pl_tc) < max_tc:
                    gt_tc.extend(_collect_from_dir(_find_class_subdir(gt_dir, False)))

        def _pick(primary: list, fallback: list, limit: int) -> list:
            chosen = []
            seen_local = set()
            for pool in (sorted(set(primary)), sorted(set(fallback))):
                if len(chosen) >= limit:
                    break
                avail = [p for p in pool if p not in seen_local]
                need = limit - len(chosen)
                picks = avail if len(avail) <= need else rng.sample(avail, need)
                chosen.extend(picks)
                seen_local.update(picks)
            return chosen

        fc_picks = _pick(pl_fc, gt_fc, max_fc)
        tc_picks = _pick(pl_tc, gt_tc, max_tc)

        return [
            _build_reg_entry(p, "falsecall") for p in fc_picks
        ] + [_build_reg_entry(p, "truecall") for p in tc_picks]

    def _build_dataset(self, dataset_path: str) -> bool:
        model_name = self.config["model_name"]
        local_zip_path = None

        def _scan_file_tasks(src_dir: str, cls_name: str, prefix: str) -> list:
            if not src_dir or not os.path.isdir(src_dir) or self._is_stopped:
                return []
            dst = os.path.join(dataset_path, cls_name)
            items = []
            cnt = 0
            for root, _, files in os.walk(src_dir):
                if self._is_stopped:
                    return items
                for fn in files:
                    if fn.lower().endswith(IMG_EXT):
                        new_name = f"{prefix}_{cnt:05d}_{fn}"
                        items.append(
                            ("file", os.path.join(root, fn), os.path.join(dst, new_name))
                        )
                        cnt += 1
            return items

        try:
            # 1. Primary Data Folder: newly labeled unknown images from the user
            al_dir = find_model_folder(self.config["data_root"], model_name)
            al_fc_tasks = (
                _scan_file_tasks(_find_class_subdir(al_dir, True), "falsecall", "al_fc")
                if al_dir
                else []
            )
            al_tc_tasks = (
                _scan_file_tasks(_find_class_subdir(al_dir, False), "truecall", "al_tc")
                if al_dir
                else []
            )
            al_fc, al_tc = len(al_fc_tasks), len(al_tc_tasks)
            self.log(
                f"   Retraining Data Folder (New Unknowns) → False Call: {al_fc} | True Call: {al_tc}"
            )
            if self._is_stopped:
                return False

            # 2. Check for previous training archive (.zip or unzipped folder)
            archive_dir = self.config.get(
                "training_archive_dir", TRAINING_ARCHIVE_DEFAULT
            )
            archive_info = find_training_archive(model_name, archive_dir)
            use_zip_mode = False
            zip_fc_tasks, zip_tc_tasks = [], []
            gt_fc_tasks, gt_tc_tasks = [], []
            pl_fc_tasks, pl_tc_tasks = [], []

            if archive_info:
                arc_kind = archive_info.get("kind")
                arc_path = archive_info.get("path", "")
                arc_name = os.path.basename(arc_path)
                if arc_kind == "zip":
                    try:
                        os.makedirs(dataset_path, exist_ok=True)
                        local_zip_path = os.path.join(dataset_path, "_src_archive.zip")
                        shutil.copy2(arc_path, local_zip_path)
                        if self._is_stopped:
                            return False
                        fc_dst = os.path.join(dataset_path, "falsecall")
                        tc_dst = os.path.join(dataset_path, "truecall")
                        fc_cnt = tc_cnt = 0
                        with zipfile.ZipFile(local_zip_path, "r") as zf:
                            for info in zf.infolist():
                                if self._is_stopped:
                                    return False
                                if info.is_dir():
                                    continue
                                cls = _classify_archive_relpath(info.filename)
                                if cls == "falsecall":
                                    base_fn = os.path.basename(
                                        info.filename.replace("\\", "/")
                                    )
                                    zip_fc_tasks.append(
                                        (
                                            "zip",
                                            info.filename,
                                            os.path.join(fc_dst, f"zip_fc_{fc_cnt:05d}_{base_fn}"),
                                        )
                                    )
                                    fc_cnt += 1
                                elif cls == "truecall":
                                    base_fn = os.path.basename(
                                        info.filename.replace("\\", "/")
                                    )
                                    zip_tc_tasks.append(
                                        (
                                            "zip",
                                            info.filename,
                                            os.path.join(tc_dst, f"zip_tc_{tc_cnt:05d}_{base_fn}"),
                                        )
                                    )
                                    tc_cnt += 1
                        if (fc_cnt + tc_cnt) > 0:
                            use_zip_mode = True
                        else:
                            self.log(
                                f"   Previous Training Zip ({arc_name}) contained 0 class images; "
                                "falling back to Good Templates + Project Learning."
                            )
                            if local_zip_path and os.path.exists(local_zip_path):
                                try:
                                    os.remove(local_zip_path)
                                except OSError:
                                    pass
                            local_zip_path = None
                    except Exception as z_err:
                        self.log(
                            f"   Previous Training Zip ({arc_name}) unreadable ({z_err}); "
                            "falling back to Good Templates + Project Learning."
                        )
                        if local_zip_path and os.path.exists(local_zip_path):
                            try:
                                os.remove(local_zip_path)
                            except OSError:
                                pass
                        local_zip_path = None
                        zip_fc_tasks, zip_tc_tasks = [], []
                elif arc_kind == "dir":
                    fc_dst = os.path.join(dataset_path, "falsecall")
                    tc_dst = os.path.join(dataset_path, "truecall")
                    fc_cnt = tc_cnt = 0
                    for root, _, files in os.walk(arc_path):
                        if self._is_stopped:
                            return False
                        for fn in files:
                            full_p = os.path.join(root, fn)
                            rel = os.path.relpath(full_p, arc_path)
                            cls = _classify_archive_relpath(rel)
                            if cls == "falsecall":
                                zip_fc_tasks.append(
                                    (
                                        "file",
                                        full_p,
                                        os.path.join(fc_dst, f"zip_fc_{fc_cnt:05d}_{fn}"),
                                    )
                                )
                                fc_cnt += 1
                            elif cls == "truecall":
                                zip_tc_tasks.append(
                                    (
                                        "file",
                                        full_p,
                                        os.path.join(tc_dst, f"zip_tc_{tc_cnt:05d}_{fn}"),
                                    )
                                )
                                tc_cnt += 1
                    if (fc_cnt + tc_cnt) > 0:
                        use_zip_mode = True
                    else:
                        self.log(
                            f"   Previous Training Folder ({arc_name}) contained 0 class images; "
                            "falling back to Good Templates + Project Learning."
                        )

            if use_zip_mode:
                zip_fc, zip_tc = len(zip_fc_tasks), len(zip_tc_tasks)
                self.log(
                    f"   Previous Training Zip ({os.path.basename(archive_info['path'])}) "
                    f"→ False Call: {zip_fc} | True Call: {zip_tc}"
                )
                self.log(
                    "   (Skipping Good Templates & Project Learning — using previous training zip archive)"
                )
                total_fc = al_fc + zip_fc
                total_tc = al_tc + zip_tc
            else:
                if not archive_info:
                    self.log(
                        f"   Previous Training Zip → Not found for '{model_name}' "
                        "(falling back to Good Templates + Project Learning, like new training)"
                    )

                gt_dir = find_good_template_folder(
                    model_name, self.config.get("good_sample_dir", GOOD_TEMPLATE)
                )
                if gt_dir:
                    gt_fc_tasks = _scan_file_tasks(
                        _find_class_subdir(gt_dir, True), "falsecall", "gt_fc"
                    )
                    gt_tc_tasks = _scan_file_tasks(
                        _find_class_subdir(gt_dir, False), "truecall", "gt_tc"
                    )
                raw_gt_fc, raw_gt_tc = len(gt_fc_tasks), len(gt_tc_tasks)
                self.log(
                    f"   Good Templates (All Bays) → False Call: {raw_gt_fc} | True Call: {raw_gt_tc}"
                )

                for idx, pl_root in enumerate(
                    self.config.get("project_learning_paths", PROJECT_LEARNING_PATHS)
                ):
                    if self._is_stopped:
                        return False
                    pl_dir = find_model_folder(pl_root, model_name)
                    if pl_dir:
                        pl_fc_tasks.extend(
                            _scan_file_tasks(
                                _find_class_subdir(pl_dir, True),
                                "falsecall",
                                f"pl{idx}_fc",
                            )
                        )
                        pl_tc_tasks.extend(
                            _scan_file_tasks(
                                _find_class_subdir(pl_dir, False),
                                "truecall",
                                f"pl{idx}_tc",
                            )
                        )
                if self._is_stopped:
                    return False

                raw_pl_fc, raw_pl_tc = len(pl_fc_tasks), len(pl_tc_tasks)
                self.log(
                    f"   Project Learning → False Call: {raw_pl_fc} | True Call: {raw_pl_tc}"
                )

                max_per_crd = int(
                    self.config.get("max_images_per_crd", DEFAULT_MAX_IMAGES_PER_CRD)
                )
                if max_per_crd > 0:
                    gt_fc_tasks, pl_fc_tasks, skip_fc, crds_fc = _cap_fallback_tasks_by_crd(
                        gt_fc_tasks, pl_fc_tasks, max_per_crd
                    )
                    gt_tc_tasks, pl_tc_tasks, skip_tc, crds_tc = _cap_fallback_tasks_by_crd(
                        gt_tc_tasks, pl_tc_tasks, max_per_crd
                    )
                    if skip_fc > 0 or skip_tc > 0:
                        self.log(
                            f"   CRD Cap (max {max_per_crd}/CRD on fallback, GT prioritized) → "
                            f"FC: {len(gt_fc_tasks) + len(pl_fc_tasks)} kept ({skip_fc} skipped across {crds_fc} CRDs) | "
                            f"TC: {len(gt_tc_tasks) + len(pl_tc_tasks)} kept ({skip_tc} skipped across {crds_tc} CRDs)"
                        )

                gt_fc, gt_tc = len(gt_fc_tasks), len(gt_tc_tasks)
                pl_fc, pl_tc = len(pl_fc_tasks), len(pl_tc_tasks)
                total_fc = al_fc + gt_fc + pl_fc
                total_tc = al_tc + gt_tc + pl_tc

            self.log(
                f"   ─── Combined Dataset → False Call: {total_fc} | True Call: {total_tc}"
            )

            if total_fc == 0 and total_tc == 0:
                raise FileNotFoundError(
                    f"No training images found for '{model_name}'. Inspect and copy images first."
                )
            if total_fc == 0:
                raise ValueError(
                    "No False Call images found. Need at least 1 False Call image to fine-tune."
                )

            # 3. Augment True Call from external template pool if needed
            tc_bal_tasks = []
            if total_fc > total_tc:
                needed = total_fc - total_tc
                truecall_source, ext_imgs = self._find_truecall_template_images()
                if self._is_stopped:
                    return False
                if not truecall_source:
                    self.log(
                        "External truecall template pool not reachable; balancing by priority downsampling."
                    )
                elif not ext_imgs:
                    self.log(
                        "No images found in truecall template pool; balancing by priority downsampling."
                    )
                else:
                    add_count = min(needed, len(ext_imgs))
                    selected_ext = random.sample(ext_imgs, add_count)
                    tc_dst = os.path.join(dataset_path, "truecall")
                    for i, img in enumerate(selected_ext):
                        tc_bal_tasks.append(
                            (
                                "file",
                                img,
                                os.path.join(
                                    tc_dst, f"tc_bal_{i:05d}_{os.path.basename(img)}"
                                ),
                            )
                        )
                    if add_count == needed:
                        self.log(
                            f"⚖️  Balancing (1:1): Adding {add_count} True Call image(s) from template pool..."
                        )
                    else:
                        self.log(
                            f"⚖️  Balancing (1:1): Template pool has {len(ext_imgs)} image(s) "
                            f"(need {needed}); adding all {add_count} True Call image(s)..."
                        )

            available_tc = total_tc + len(tc_bal_tasks)
            if available_tc == 0:
                raise ValueError(
                    "No True Call images available (and external truecall template pool unreachable). "
                    "Please label at least 1 True Call image before fine-tuning."
                )

            # 4. Enforce strict 1:1 ratio in priority order
            target = min(total_fc, available_tc)
            if use_zip_mode:
                if total_fc > target:
                    selected_fc, fc_kept = _select_priority_balanced_items(
                        [al_fc_tasks, zip_fc_tasks], target
                    )
                    self.log(
                        f"⚖️  Enforcing 1:1 ratio: Trimmed False Call {total_fc} → {len(selected_fc)} "
                        f"(kept: Retraining {fc_kept[0]}/{al_fc}, Previous Zip {fc_kept[1]}/{len(zip_fc_tasks)})"
                    )
                else:
                    selected_fc = al_fc_tasks + zip_fc_tasks

                if available_tc > target:
                    selected_tc, tc_kept = _select_priority_balanced_items(
                        [al_tc_tasks, zip_tc_tasks], target
                    )
                    self.log(
                        f"⚖️  Enforcing 1:1 ratio: Trimmed True Call {total_tc} → {len(selected_tc)} "
                        f"(kept: Retraining {tc_kept[0]}/{al_tc}, Previous Zip {tc_kept[1]}/{len(zip_tc_tasks)})"
                    )
                else:
                    selected_tc = al_tc_tasks + zip_tc_tasks + tc_bal_tasks
            else:
                if total_fc > target:
                    selected_fc, fc_kept = _select_priority_balanced_items(
                        [al_fc_tasks, gt_fc_tasks, pl_fc_tasks], target
                    )
                    self.log(
                        f"⚖️  Enforcing 1:1 ratio: Trimmed False Call {total_fc} → {len(selected_fc)} "
                        f"(kept: Retraining {fc_kept[0]}/{al_fc}, Good Templates {fc_kept[1]}/{gt_fc}, "
                        f"Project Learning {fc_kept[2]}/{pl_fc})"
                    )
                else:
                    selected_fc = al_fc_tasks + gt_fc_tasks + pl_fc_tasks

                if available_tc > target:
                    selected_tc, tc_kept = _select_priority_balanced_items(
                        [al_tc_tasks, gt_tc_tasks, pl_tc_tasks], target
                    )
                    self.log(
                        f"⚖️  Enforcing 1:1 ratio: Trimmed True Call {total_tc} → {len(selected_tc)} "
                        f"(kept: Retraining {tc_kept[0]}/{al_tc}, Good Templates {tc_kept[1]}/{gt_tc}, "
                        f"Project Learning {tc_kept[2]}/{pl_tc})"
                    )
                else:
                    selected_tc = al_tc_tasks + gt_tc_tasks + pl_tc_tasks + tc_bal_tasks

            # 5. Materialize selected files (sequential for zip, concurrent for regular files)
            os.makedirs(os.path.join(dataset_path, "falsecall"), exist_ok=True)
            os.makedirs(os.path.join(dataset_path, "truecall"), exist_ok=True)
            all_tasks = selected_fc + selected_tc
            zip_tasks = [t for t in all_tasks if t[0] == "zip"]
            file_tasks = [t for t in all_tasks if t[0] == "file"]

            if zip_tasks and local_zip_path and os.path.isfile(local_zip_path):
                with zipfile.ZipFile(local_zip_path, "r") as zf:
                    for _, entry_name, dst in zip_tasks:
                        if self._is_stopped:
                            return False
                        try:
                            with zf.open(entry_name, "r") as src, open(dst, "wb") as out_f:
                                shutil.copyfileobj(src, out_f)
                        except Exception as exc:
                            self.log(
                                f"   Zip extract failed ({os.path.basename(entry_name)}): {exc}"
                            )

            if file_tasks:
                with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
                    futures = {
                        ex.submit(shutil.copy2, src, dst): src
                        for _, src, dst in file_tasks
                    }
                    for fut in concurrent.futures.as_completed(futures):
                        if self._is_stopped:
                            ex.shutdown(wait=False, cancel_futures=True)
                            return False
                        try:
                            fut.result()
                        except Exception as exc:
                            self.log(
                                f"   Copy failed ({os.path.basename(futures[fut])}): {exc}"
                            )
        finally:
            if local_zip_path and os.path.exists(local_zip_path):
                try:
                    os.remove(local_zip_path)
                except OSError:
                    pass

        fc_final, tc_final = self._reconcile_copied_balance(dataset_path)
        if fc_final == 0 or tc_final == 0:
            raise ValueError(
                f"Balanced dataset is empty after copy (False Call: {fc_final}, True Call: {tc_final})."
            )
        self.log(
            f"   ─── Final Balanced Dataset (1:1) → False Call: {fc_final} | True Call: {tc_final}"
        )
        return True

    def _find_truecall_template_images(self) -> tuple:
        """Locate the first reachable truecall template pool and list its images."""
        truecall_source = None
        for path in [
            r"\\mypenm0tetky05\Users\Administrator\Documents\Syakir project\Dataset\truecall template",
            r"\\mypenm0vdspc01\vdspc_image\truecall template",
            r"C:\Users\Administrator\Documents\Syakir project\Dataset\truecall template",
            os.path.join(_get_app_dir(), "truecall template"),
            os.path.join(_get_app_dir(), "Dataset", "truecall template"),
        ]:
            if os.path.exists(path):
                truecall_source = path
                break

        if not truecall_source:
            return None, []

        ext_imgs = []
        for root, _, f_list in os.walk(truecall_source):
            if self._is_stopped:
                break
            for fn in f_list:
                if fn.lower().endswith(IMG_EXT):
                    ext_imgs.append(os.path.join(root, fn))
        return truecall_source, ext_imgs

    def _reconcile_copied_balance(self, dataset_path: str) -> tuple:
        """Ensure exact 1:1 on disk if any copy failed, trimming lowest-priority prefixes first."""
        fc_dir = os.path.join(dataset_path, "falsecall")
        tc_dir = os.path.join(dataset_path, "truecall")
        fc_files = (
            [f for f in os.listdir(fc_dir) if f.lower().endswith(IMG_EXT)]
            if os.path.isdir(fc_dir)
            else []
        )
        tc_files = (
            [f for f in os.listdir(tc_dir) if f.lower().endswith(IMG_EXT)]
            if os.path.isdir(tc_dir)
            else []
        )

        diff = len(fc_files) - len(tc_files)
        if diff == 0:
            return len(fc_files), len(tc_files)

        if diff > 0:
            excess_dir, excess_files, cls_label = fc_dir, fc_files, "False Call"
        else:
            excess_dir, excess_files, cls_label = tc_dir, tc_files, "True Call"

        # Lowest priority -> highest priority removal order: tc_bal_ -> pl*_ -> gt_ -> zip_ -> al_
        tiers = [[], [], [], [], []]
        for fn in excess_files:
            low = fn.lower()
            if low.startswith("tc_bal_"):
                tiers[0].append(fn)
            elif re.match(r"^pl\d+_", low):
                tiers[1].append(fn)
            elif low.startswith("gt_"):
                tiers[2].append(fn)
            elif low.startswith("zip_"):
                tiers[3].append(fn)
            else:
                tiers[4].append(fn)

        remaining = abs(diff)
        removed = 0
        for tier in tiers:
            if remaining <= 0:
                break
            if not tier:
                continue
            drop_list = tier if len(tier) <= remaining else random.sample(tier, remaining)
            for fn in drop_list:
                try:
                    os.remove(os.path.join(excess_dir, fn))
                    removed += 1
                    remaining -= 1
                except OSError:
                    pass

        fc_final = count_images(fc_dir)
        tc_final = count_images(tc_dir)
        if removed > 0:
            self.log(
                f"⚖️  Post-copy 1:1 reconciliation: Removed {removed} {cls_label} image(s) "
                f"(False Call: {fc_final} | True Call: {tc_final})"
            )
        return fc_final, tc_final

    def _split_dataset(self, dataset_path: str):
        classes = [
            d
            for d in os.listdir(dataset_path)
            if os.path.isdir(os.path.join(dataset_path, d)) and d not in ("train", "val")
        ]
        for cls in classes:
            src = os.path.join(dataset_path, cls)
            imgs = [f for f in os.listdir(src) if f.lower().endswith(IMG_EXT)]
            if not imgs:
                safe_rmtree(src)
                continue
            random.shuffle(imgs)

            train_dir = os.path.join(dataset_path, "train", cls)
            val_dir = os.path.join(dataset_path, "val", cls)
            os.makedirs(train_dir, exist_ok=True)
            os.makedirs(val_dir, exist_ok=True)

            if len(imgs) == 1:
                shutil.copy2(os.path.join(src, imgs[0]), os.path.join(train_dir, imgs[0]))
                shutil.move(os.path.join(src, imgs[0]), os.path.join(val_dir, imgs[0]))
            else:
                split = max(1, min(len(imgs) - 1, int(len(imgs) * 0.8)))
                for i, fn in enumerate(imgs):
                    dst = train_dir if i < split else val_dir
                    shutil.move(os.path.join(src, fn), os.path.join(dst, fn))
            safe_rmtree(src)

    @staticmethod
    def _find_best_pt(
        runs_dir: str, model_name: str, min_mtime: float = 0.0
    ) -> Optional[Path]:
        runs_root = Path(runs_dir)
        if not runs_root.exists():
            return None
        cutoff = (min_mtime - 2.0) if min_mtime > 0 else 0.0
        name_re = re.compile(rf"^{re.escape(model_name)}\d*$")

        for pattern in ("weights/best.pt", "weights/last.pt"):
            exact_pt = runs_root / model_name / pattern
            if exact_pt.is_file():
                try:
                    if exact_pt.stat().st_mtime >= cutoff:
                        return exact_pt
                except OSError:
                    pass
            candidates = []
            for pt in runs_root.rglob(pattern):
                run_name = pt.parent.parent.name
                if run_name == model_name or name_re.fullmatch(run_name):
                    try:
                        if pt.stat().st_mtime >= cutoff:
                            candidates.append(pt)
                    except OSError:
                        pass
            if candidates:
                return max(candidates, key=lambda p: p.stat().st_mtime)
        return None

    def _export_metrics(self, run_dir: Path, model_name: str, push_network: bool = True):
        if not run_dir or not run_dir.exists():
            return
        csv_path = run_dir / "results.csv"
        xml_path = run_dir / "results.xml"
        if csv_path.exists():
            convert_results_csv_to_xml(str(csv_path), str(xml_path), model_name)

        metric_files = [
            "confusion_matrix.png",
            "confusion_matrix_normalized.png",
            "results.png",
            "results.csv",
            "results.xml",
            "args.yaml",
        ]
        found = [run_dir / f for f in metric_files if (run_dir / f).exists()]
        if not found:
            return

        local_m_dir = os.path.join(self.config["runs_dir"], "metrics", model_name)
        try:
            os.makedirs(local_m_dir, exist_ok=True)
            for f in found:
                shutil.copy2(f, os.path.join(local_m_dir, f.name))
        except Exception:
            pass

        if not push_network:
            return

        net_m_base = self.config.get("training_metrics_dir", "").strip()
        if net_m_base:
            try:
                net_m_dir = os.path.join(net_m_base, model_name)
                os.makedirs(net_m_dir, exist_ok=True)
                for f in found:
                    shutil.copy2(f, os.path.join(net_m_dir, f.name))
                self.log(f"   Updated training metrics saved: {net_m_dir}")
            except Exception as exc:
                self.log(f"   Network metrics export note: {exc}")


# ── Custom Widgets ─────────────────────────────────────────────────────────
class _FineTuneCentralWidget(QWidget):
    """Central widget that forwards theme updates and auto-scans each time it is opened."""

    def __init__(self, owner: "FineTuneUI"):
        super().__init__(owner)
        self._owner = owner

    def apply_theme_from_config(self):
        self._owner.apply_theme_from_config()

    def showEvent(self, event):
        super().showEvent(event)
        if not event.spontaneous() and not (
            self._owner.training_active
            or self._owner.copy_active
            or self._owner.eval_active
        ):
            QTimer.singleShot(80, self._owner.refresh_models_list)


class NumericTableWidgetItem(QTableWidgetItem):
    """Table item that sorts numerically rather than lexicographically."""

    def __init__(self, value: int):
        super().__init__(str(value))
        self.setData(Qt.UserRole, int(value))
        self.setTextAlignment(Qt.AlignCenter)

    def __lt__(self, other):
        if isinstance(other, NumericTableWidgetItem):
            return int(self.data(Qt.UserRole)) < int(other.data(Qt.UserRole))
        return super().__lt__(other)


class ZoomableImageView(QGraphicsView):
    """Interactive zoomable and pannable image viewer for component inspection."""

    zoom_changed = pyqtSignal(int)

    def __init__(self, placeholder: str = "Select an unknown image to inspect", parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap_item = QGraphicsPixmapItem()
        self._pixmap_item.setTransformationMode(Qt.SmoothTransformation)
        self._scene.addItem(self._pixmap_item)

        self._placeholder = placeholder
        self._has_image = False
        self._fit_mode = True
        self._zoom_factor = 1.0
        self._min_zoom = 1.0
        self._max_zoom = 10.0

        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setFrameShape(QFrame.NoFrame)
        self.setDragMode(QGraphicsView.NoDrag)

    def set_pixmap(self, pix: QPixmap):
        if pix.isNull():
            self.clear_image("Image preview unavailable")
            return
        self._has_image = True
        self._pixmap_item.setPixmap(pix)
        rect = QRectF(pix.rect())
        self._scene.setSceneRect(rect)
        self.reset_zoom()

    def clear_image(self, placeholder: str = "Select an unknown image to inspect"):
        self._has_image = False
        self._placeholder = placeholder
        self._pixmap_item.setPixmap(QPixmap())
        self._scene.setSceneRect(QRectF())
        self.resetTransform()
        self._fit_mode = True
        self._zoom_factor = 1.0
        self.setDragMode(QGraphicsView.NoDrag)
        self.viewport().update()
        self.zoom_changed.emit(100)

    def _fit_to_viewport(self):
        if not self._has_image:
            return
        rect = self._scene.sceneRect()
        if rect.isEmpty():
            return
        if self.viewport().width() > 2 and self.viewport().height() > 2:
            self.fitInView(rect, Qt.KeepAspectRatio)

    def _apply_zoom_factor(self, new_factor: float):
        if not self._has_image:
            return
        clamped = max(self._min_zoom, min(self._max_zoom, float(new_factor)))
        if clamped <= 1.01:
            self.reset_zoom()
            return
        self._fit_mode = False
        self._fit_to_viewport()
        self.scale(clamped, clamped)
        self._zoom_factor = clamped
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.zoom_changed.emit(int(round(self._zoom_factor * 100)))

    def zoom_in(self):
        if not self._has_image:
            return
        self._apply_zoom_factor(self._zoom_factor * 1.25)

    def zoom_out(self):
        if not self._has_image:
            return
        self._apply_zoom_factor(self._zoom_factor * 0.8)

    def reset_zoom(self):
        self._fit_mode = True
        self._zoom_factor = 1.0
        self.resetTransform()
        self._fit_to_viewport()
        self.setDragMode(QGraphicsView.NoDrag)
        self.zoom_changed.emit(100)

    def wheelEvent(self, event):
        if not self._has_image:
            event.ignore()
            return
        delta = event.angleDelta().y()
        if delta == 0:
            event.ignore()
            return
        factor = 1.20 if delta > 0 else (1.0 / 1.20)
        new_zoom = max(self._min_zoom, min(self._max_zoom, self._zoom_factor * factor))
        if new_zoom <= 1.01:
            self.reset_zoom()
        else:
            step = new_zoom / max(self._zoom_factor, 1e-6)
            self._fit_mode = False
            self._zoom_factor = new_zoom
            self.scale(step, step)
            self.setDragMode(QGraphicsView.ScrollHandDrag)
            self.zoom_changed.emit(int(round(self._zoom_factor * 100)))
        event.accept()

    def mouseDoubleClickEvent(self, event):
        if not self._has_image:
            super().mouseDoubleClickEvent(event)
            return
        if self._zoom_factor > 1.05:
            self.reset_zoom()
        else:
            # Zoom into clicked region at 2.5x
            scene_pt = self.mapToScene(event.pos())
            self._apply_zoom_factor(2.5)
            self.centerOn(scene_pt)
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._has_image and self._fit_mode:
            self._fit_to_viewport()

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        if not self._has_image and self._placeholder:
            painter.save()
            painter.resetTransform()
            painter.setPen(QColor("#94a3b8"))
            painter.drawText(
                self.viewport().rect(),
                Qt.AlignCenter | Qt.TextWordWrap,
                self._placeholder,
            )
            painter.restore()


class OutlinedCheckBox(QCheckBox):
    """Custom QCheckBox with a high-visibility outlined card and crisp indicator box."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self._hovered = False
        self._text_color = "#0f172a"
        self._card_bg = "#f8fafc"
        self._card_border = "#94a3b8"
        self._box_bg = "#ffffff"
        self._box_border = "#475569"
        self._accent = "#1d4ed8"
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)

    def set_theme_colors(
        self,
        text: str,
        card_bg: str,
        card_border: str,
        box_bg: str,
        box_border: str,
        accent: str,
    ):
        self._text_color = text
        self._card_bg = card_bg
        self._card_border = card_border
        self._box_bg = box_bg
        self._box_border = box_border
        self._accent = accent
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        w = fm.horizontalAdvance(self.text()) + 34
        h = max(26, fm.height() + 8)
        return QSize(w, h)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        rect = self.rect()
        enabled = self.isEnabled()
        checked = self.isChecked()

        # 18x18 indicator box with strong 2px outline
        box_sz = 18
        box_x = rect.left() + 2
        box_y = rect.top() + (rect.height() - box_sz) // 2

        if checked:
            ind_fill = QColor(self._accent)
            ind_border = QColor(self._accent)
        else:
            ind_fill = QColor(self._box_bg)
            ind_border = QColor(self._accent if (self._hovered and enabled) else self._box_border)

        if not enabled:
            ind_fill.setAlpha(120)
            ind_border.setAlpha(120)

        painter.setPen(QPen(ind_border, 2.0))
        painter.setBrush(ind_fill)
        painter.drawRoundedRect(box_x, box_y, box_sz, box_sz, 4, 4)

        if checked:
            check_pen = QPen(
                QColor("#ffffff"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin
            )
            painter.setPen(check_pen)
            painter.drawLine(box_x + 4, box_y + 9, box_x + 7, box_y + 13)
            painter.drawLine(box_x + 7, box_y + 13, box_x + 14, box_y + 5)

        # Label text
        txt_col = QColor(self._text_color)
        if not enabled:
            txt_col.setAlpha(130)
        painter.setPen(txt_col)
        painter.setFont(self.font())
        txt_rect = rect.adjusted(28, 0, -4, 0)
        painter.drawText(txt_rect, Qt.AlignVCenter | Qt.AlignLeft, self.text())
        painter.end()


# ── Main Fine-Tuning UI ────────────────────────────────────────────────────
class FineTuneUI(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Model Fine-Tuning System — Unknown Defect Inspector")
        self.resize(1280, 840)

        self.cfg = load_runtime_config()
        self.training_active = False
        self.copy_active = False
        self.eval_active = False
        self.worker: Optional[FineTuneWorker] = None
        self.copy_worker: Optional[CopyInspectedWorker] = None
        self._eval_worker: Optional[UnknownEvalWorker] = None
        self._models_scan_req_id = 0
        self._details_req_id = 0
        self._thumb_req_id = 0
        self._eval_req_id = 0
        self._active_workers = set()
        self._thumb_worker: Optional[ThumbnailLoadWorker] = None

        self.models_catalog = []
        self.models_by_key = {}   # model_name.lower() -> model_info dict
        self.current_model_info: Optional[dict] = None
        self.current_items = []
        self.items_by_path = {}   # primary_path -> canonical item dict
        self.filtered_items = []
        self.item_widgets = {}    # primary_path -> QListWidgetItem
        self.thumb_cache = {}     # primary_path -> QImage
        self._preview_pix_cache = {}  # primary_path -> QPixmap (bounded LRU)
        self._verdict_memory = {} # normcase(primary_path) -> verdict
        self._session_copied_items = []
        self._last_eval_report: Optional[dict] = None
        self.defect_chips = {}    # defect_name -> QPushButton
        self._syncing_defect_filter = False
        self._selected_preview_item: Optional[dict] = None
        self._shortcuts = []
        self._verdict_buttons = []
        self._styled_checkboxes = []
        self._focus_connected = False
        self._pending_force_reload_current = False

        self.signals = FTSignals()
        self._setup_ui()

        self.signals.log.connect(self.append_log)
        self.signals.progress.connect(self.progress_bar.setValue)
        self.signals.copy_synced.connect(self._on_worker_copy_synced)
        self.signals.eval_ready.connect(self._on_eval_report_ready)
        self.signals.finished.connect(self.on_finished)

        self.blink_state = False
        self.blink_timer = QTimer(self)
        self.blink_timer.timeout.connect(self.toggle_blink)

        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.shutdown_workers)
            if not self._focus_connected:
                app.focusChanged.connect(self._on_focus_changed)
                self._focus_connected = True

        self.apply_theme_from_config()

    @staticmethod
    def _norm_path_key(path: str) -> str:
        """Normalize file path for session verdict memory lookup."""
        if not path:
            return ""
        if path.startswith("\\\\"):
            return os.path.normcase(os.path.normpath(path))
        return os.path.normcase(os.path.abspath(path))

    def _dialog_parent(self) -> QWidget:
        """Return visible root widget when embedded in dashboard, else self."""
        if hasattr(self, "_root_widget") and self._root_widget.isVisible():
            return self._root_widget
        return self

    def _item_from_widget(self, w_item: Optional[QListWidgetItem]) -> Optional[dict]:
        """Resolve canonical item dict from a QListWidgetItem storing primary_path."""
        if w_item is None:
            return None
        key = w_item.data(Qt.UserRole)
        if isinstance(key, str):
            return self.items_by_path.get(key)
        return None

    # ── UI Construction ────────────────────────────────────────────────────
    def _setup_ui(self):
        self._root_widget = _FineTuneCentralWidget(self)
        self.setCentralWidget(self._root_widget)
        root = QVBoxLayout(self._root_widget)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # 1. Top Control & Summary Bar
        control_frame = QFrame()
        control_frame.setObjectName("controlFrame")
        ctrl = QHBoxLayout(control_frame)
        ctrl.setContentsMargins(12, 10, 12, 10)
        ctrl.setSpacing(10)

        status_col = QVBoxLayout()
        status_col.setSpacing(2)
        self.status_indicator = QLabel("⚪ OFFLINE")
        self.status_indicator.setObjectName("statusIndicator")
        self.status_indicator.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.summary_badge = QLabel(
            "Model: —  |  Unknown: 0  |  Inspected: 0 FC / 0 TC"
        )
        self.summary_badge.setObjectName("summaryBadge")
        self.summary_badge.setFont(QFont("Segoe UI", 10))
        status_col.addWidget(self.status_indicator)
        status_col.addWidget(self.summary_badge)
        ctrl.addLayout(status_col, 2)

        self.copy_data_btn = QPushButton("Copy Inspected Data")
        self.copy_data_btn.setObjectName("copyDataButton")
        self.copy_data_btn.setMinimumHeight(40)
        self.copy_data_btn.setCursor(Qt.PointingHandCursor)
        self.copy_data_btn.setToolTip(
            "Copy all inspected False Call / True Call images into retraining data folders."
        )
        self.copy_data_btn.clicked.connect(self._copy_inspected_to_data)

        self.start_btn = QPushButton("Fine-Tune")
        self.start_btn.setObjectName("startButton")
        self.start_btn.setMinimumHeight(40)
        self.start_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.setProperty("status", "idle")
        self.start_btn.clicked.connect(self._start)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("stopButton")
        self.stop_btn.setMinimumHeight(40)
        self.stop_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setProperty("status", "idle")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop)

        self.reset_session_btn = QPushButton("↺ Reset")
        self.reset_session_btn.setObjectName("resetButton")
        self.reset_session_btn.setMinimumHeight(40)
        self.reset_session_btn.setCursor(Qt.PointingHandCursor)
        self.reset_session_btn.clicked.connect(self.reset_session)

        for b in (
            self.copy_data_btn,
            self.start_btn,
            self.stop_btn,
            self.reset_session_btn,
        ):
            ctrl.addWidget(b)

        root.addWidget(control_frame)

        # 2. Overall Progress Bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(26)
        self.progress_bar.setFormat("Overall Progress: %p%")
        root.addWidget(self.progress_bar)

        # 3. Main Horizontal Splitter (Model Selector | Inspection & Retraining Tabs)
        main_splitter = QSplitter(Qt.Horizontal)
        main_splitter.setChildrenCollapsible(False)
        main_splitter.addWidget(self._build_left_model_panel())
        main_splitter.addWidget(self._build_right_tabs_panel())
        main_splitter.setStretchFactor(0, 0)
        main_splitter.setStretchFactor(1, 1)
        main_splitter.setSizes([350, 910])
        root.addWidget(main_splitter, 1)

        self._bind_shortcuts()

    def _build_left_model_panel(self) -> QWidget:
        panel = QWidget()
        panel.setMinimumWidth(315)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(10)

        # Model Selection Group
        mdl_group = QGroupBox("1. Choose Model with Unknown Images")
        mg = QVBoxLayout(mdl_group)
        mg.setSpacing(8)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self.model_search_edit = QLineEdit()
        self.model_search_edit.setPlaceholderText("Search model name...")
        self.model_search_edit.textChanged.connect(self._render_models_table)
        self.refresh_models_btn = QPushButton("↻")
        self.refresh_models_btn.setFixedWidth(36)
        self.refresh_models_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_models_btn.setToolTip("Rescan Unknown_Collection folders")
        self.refresh_models_btn.clicked.connect(
            lambda: self.refresh_models_list(force_reload_current=True)
        )
        filter_row.addWidget(self.model_search_edit, 1)
        filter_row.addWidget(self.refresh_models_btn)
        mg.addLayout(filter_row)

        self.models_count_lbl = QLabel("Models with unknown images: —")
        self.models_count_lbl.setObjectName("mutedLabel")
        mg.addWidget(self.models_count_lbl)

        self.models_table = QTableWidget(0, 2)
        self.models_table.setHorizontalHeaderLabels(["Model Name", "Unknown"])
        self.models_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.models_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.models_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.models_table.setAlternatingRowColors(True)
        self.models_table.verticalHeader().setVisible(False)
        self.models_table.setSortingEnabled(True)
        hdr = self.models_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.models_table.itemSelectionChanged.connect(self._on_model_row_selected)
        mg.addWidget(self.models_table, 1)

        layout.addWidget(mdl_group, 1)

        # Retraining Data Pool Summary Card
        pool_group = QGroupBox("Retraining Data Pool Summary")
        pg = QGridLayout(pool_group)
        pg.setSpacing(6)

        pg.addWidget(QLabel("Active Learning:"), 0, 0)
        self.pool_al_lbl = QLabel("—")
        pg.addWidget(self.pool_al_lbl, 0, 1)

        pg.addWidget(QLabel("Previous Zip:"), 1, 0)
        self.pool_zip_lbl = QLabel("—")
        self.pool_zip_lbl.setWordWrap(True)
        pg.addWidget(self.pool_zip_lbl, 1, 1)

        pg.addWidget(QLabel("Good Templates:"), 2, 0)
        self.pool_gt_lbl = QLabel("—")
        pg.addWidget(self.pool_gt_lbl, 2, 1)

        pg.addWidget(QLabel("Project Learning:"), 3, 0)
        self.pool_pl_lbl = QLabel("—")
        pg.addWidget(self.pool_pl_lbl, 3, 1)

        pg.addWidget(QLabel("Newly Staged:"), 4, 0)
        self.pool_staged_lbl = QLabel("0 FC | 0 TC")
        pg.addWidget(self.pool_staged_lbl, 4, 1)

        pg.addWidget(QLabel("Weights Target:"), 5, 0)
        self.pool_weights_lbl = QLabel("—")
        self.pool_weights_lbl.setWordWrap(True)
        pg.addWidget(self.pool_weights_lbl, 5, 1)

        layout.addWidget(pool_group)
        return panel

    def _build_right_tabs_panel(self) -> QWidget:
        self.tabs = QTabWidget()
        self.tabs.addTab(
            self._build_inspector_tab(), " Inspect Images"
        )
        self.tabs.addTab(
            self._build_retrain_tab(), " Settings"
        )
        self.tabs.addTab(
            self._build_eval_tab(), " Test && Evaluation"
        )
        return self.tabs

    def _build_inspector_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # Filter Controls Row
        filter_frame = QFrame()
        filter_frame.setObjectName("subCardFrame")
        fl_main = QVBoxLayout(filter_frame)
        fl_main.setContentsMargins(10, 8, 10, 8)
        fl_main.setSpacing(8)

        top_filters = QHBoxLayout()
        top_filters.setSpacing(10)

        top_filters.addWidget(QLabel("<b>Defect Filter:</b>"))
        self.defect_filter_combo = QComboBox()
        self.defect_filter_combo.setMinimumWidth(200)
        self.defect_filter_combo.addItem("All Defects (0)", "ALL")
        self.defect_filter_combo.currentIndexChanged.connect(
            self._on_defect_combo_changed
        )
        top_filters.addWidget(self.defect_filter_combo)

        top_filters.addWidget(QLabel("<b>Status:</b>"))
        self.status_filter_combo = QComboBox()
        self.status_filter_combo.addItem("All Statuses", "ALL")
        self.status_filter_combo.addItem("Pending Inspection", "pending")
        self.status_filter_combo.addItem("False Call (Good)", "falsecall")
        self.status_filter_combo.addItem("True Call (Defect)", "truecall")
        self.status_filter_combo.addItem("Skipped", "skip")
        self.status_filter_combo.currentIndexChanged.connect(self._apply_image_filters)
        top_filters.addWidget(self.status_filter_combo)

        self.img_search_edit = QLineEdit()
        self.img_search_edit.setPlaceholderText("Filter by RefDes, serial, or filename...")
        self.img_search_edit.textChanged.connect(self._apply_image_filters)
        top_filters.addWidget(self.img_search_edit, 1)

        fl_main.addLayout(top_filters)

        # Quick Defect Chips Bar
        chips_scroll = QScrollArea()
        chips_scroll.setWidgetResizable(True)
        chips_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        chips_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        chips_scroll.setFixedHeight(46)
        chips_scroll.setFrameShape(QFrame.NoFrame)

        self.chips_container = QWidget()
        self.chips_container.setObjectName("chipsContainer")
        self.chips_layout = QHBoxLayout(self.chips_container)
        self.chips_layout.setContentsMargins(0, 2, 0, 2)
        self.chips_layout.setSpacing(6)
        self.chips_layout.addStretch()
        chips_scroll.setWidget(self.chips_container)
        fl_main.addWidget(chips_scroll)

        layout.addWidget(filter_frame)

        # Batch Action Toolbar
        batch_row = QHBoxLayout()
        batch_row.setSpacing(8)

        btn_sel_all = QPushButton("Select All Visible")
        btn_sel_all.clicked.connect(self._select_all_visible)
        btn_clr_sel = QPushButton("Clear Selection")
        btn_clr_sel.clicked.connect(lambda: self.gallery_list.clearSelection())

        btn_mark_skip = QPushButton("Skip")
        btn_mark_skip.setCursor(Qt.PointingHandCursor)
        btn_mark_skip.setToolTip("Skip selected image(s) — excluded from Copy (Shortcut: S or 3)")
        btn_mark_skip.clicked.connect(lambda: self._mark_selected_verdict("skip"))

        btn_mark_reset = QPushButton("Reset Label")
        btn_mark_reset.setCursor(Qt.PointingHandCursor)
        btn_mark_reset.setToolTip("Reset selected image(s) back to Pending (Shortcut: R or 0)")
        btn_mark_reset.clicked.connect(lambda: self._mark_selected_verdict("pending"))

        self.gallery_stats_lbl = QLabel("Showing 0 / 0 | Selected: 0")
        self.gallery_stats_lbl.setObjectName("mutedLabel")
        self.gallery_stats_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        batch_row.addWidget(btn_sel_all)
        batch_row.addWidget(btn_clr_sel)
        batch_row.addWidget(btn_mark_skip)
        batch_row.addWidget(btn_mark_reset)
        batch_row.addStretch()
        batch_row.addWidget(self.gallery_stats_lbl)
        layout.addLayout(batch_row)

        # Inspector Splitter (Thumbnail Grid | Large Preview & Quick Verdict)
        inspector_split = QSplitter(Qt.Horizontal)
        inspector_split.setChildrenCollapsible(False)

        self.gallery_list = QListWidget()
        self.gallery_list.setViewMode(QListView.IconMode)
        self.gallery_list.setResizeMode(QListView.Adjust)
        self.gallery_list.setMovement(QListView.Static)
        self.gallery_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.gallery_list.setIconSize(QSize(160, 128))
        self.gallery_list.setGridSize(QSize(182, 182))
        self.gallery_list.setWordWrap(True)
        self.gallery_list.setSpacing(6)
        self.gallery_list.itemSelectionChanged.connect(self._on_gallery_selection_changed)
        self.gallery_list.itemDoubleClicked.connect(self._open_item_external)

        preview_card = QFrame()
        preview_card.setObjectName("subCardFrame")
        preview_card.setMinimumWidth(290)
        pv = QVBoxLayout(preview_card)
        pv.setContentsMargins(12, 12, 12, 12)
        pv.setSpacing(10)

        pv_hdr_row = QHBoxLayout()
        pv_hdr_row.setSpacing(6)
        pv_hdr = QLabel("Image Preview & Inspection")
        pv_hdr.setFont(QFont("Segoe UI", 11, QFont.Bold))
        pv_hdr_row.addWidget(pv_hdr)
        pv_hdr_row.addStretch()

        self.zoom_out_btn = QPushButton("−")
        self.zoom_out_btn.setFixedSize(36, 30)
        self.zoom_out_btn.setStyleSheet("padding: 2px 6px;")
        self.zoom_out_btn.setCursor(Qt.PointingHandCursor)
        self.zoom_out_btn.setToolTip("Zoom Out (Mouse Wheel Down)")

        self.zoom_pct_lbl = QLabel("100%")
        self.zoom_pct_lbl.setObjectName("mutedLabel")
        self.zoom_pct_lbl.setAlignment(Qt.AlignCenter)
        self.zoom_pct_lbl.setFixedWidth(54)

        self.zoom_in_btn = QPushButton("+")
        self.zoom_in_btn.setFixedSize(36, 30)
        self.zoom_in_btn.setStyleSheet("padding: 2px 6px;")
        self.zoom_in_btn.setCursor(Qt.PointingHandCursor)
        self.zoom_in_btn.setToolTip("Zoom In (Mouse Wheel Up)")

        self.zoom_reset_btn = QPushButton("Fit")
        self.zoom_reset_btn.setFixedHeight(30)
        self.zoom_reset_btn.setStyleSheet("padding: 2px 10px;")
        self.zoom_reset_btn.setCursor(Qt.PointingHandCursor)
        self.zoom_reset_btn.setToolTip("Reset Zoom to Fit (or Double-Click Image)")

        pv_hdr_row.addWidget(self.zoom_out_btn)
        pv_hdr_row.addWidget(self.zoom_pct_lbl)
        pv_hdr_row.addWidget(self.zoom_in_btn)
        pv_hdr_row.addWidget(self.zoom_reset_btn)
        pv.addLayout(pv_hdr_row)

        self.preview_view = ZoomableImageView("Select an unknown image to inspect")
        self.preview_view.setObjectName("previewBox")
        self.preview_view.setMinimumSize(250, 220)
        self.preview_view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.preview_view.setToolTip(
            "Scroll wheel to zoom in/out • Drag to pan when zoomed • Double-click to toggle zoom"
        )
        self.zoom_out_btn.clicked.connect(self.preview_view.zoom_out)
        self.zoom_in_btn.clicked.connect(self.preview_view.zoom_in)
        self.zoom_reset_btn.clicked.connect(self.preview_view.reset_zoom)
        self.preview_view.zoom_changed.connect(
            lambda pct: self.zoom_pct_lbl.setText(f"{pct}%")
        )
        pv.addWidget(self.preview_view, 1)

        meta_grid = QGridLayout()
        meta_grid.setSpacing(4)
        meta_grid.addWidget(QLabel("<b>File:</b>"), 0, 0)
        self.pv_file_lbl = QLabel("—")
        self.pv_file_lbl.setWordWrap(True)
        meta_grid.addWidget(self.pv_file_lbl, 0, 1)

        meta_grid.addWidget(QLabel("<b>Defect:</b>"), 1, 0)
        self.pv_defect_lbl = QLabel("—")
        meta_grid.addWidget(self.pv_defect_lbl, 1, 1)

        meta_grid.addWidget(QLabel("<b>RefDes:</b>"), 2, 0)
        self.pv_crd_lbl = QLabel("—")
        meta_grid.addWidget(self.pv_crd_lbl, 2, 1)

        meta_grid.addWidget(QLabel("<b>Serial / MC:</b>"), 3, 0)
        self.pv_serial_lbl = QLabel("—")
        self.pv_serial_lbl.setWordWrap(True)
        meta_grid.addWidget(self.pv_serial_lbl, 3, 1)

        meta_grid.addWidget(QLabel("<b>Date:</b>"), 4, 0)
        self.pv_date_lbl = QLabel("—")
        meta_grid.addWidget(self.pv_date_lbl, 4, 1)

        meta_grid.addWidget(QLabel("<b>Label:</b>"), 5, 0)
        self.pv_verdict_lbl = QLabel("—")
        meta_grid.addWidget(self.pv_verdict_lbl, 5, 1)
        pv.addLayout(meta_grid)

        self.pv_fc_btn = QPushButton("False Call")
        self.pv_fc_btn.setObjectName("fcButton")
        self.pv_fc_btn.setMinimumHeight(36)
        self.pv_fc_btn.setCursor(Qt.PointingHandCursor)
        self.pv_fc_btn.setToolTip("Mark False Call and advance (Shortcut: F or 1)")
        self.pv_fc_btn.clicked.connect(lambda: self._verdict_current_and_advance("falsecall"))

        self.pv_tc_btn = QPushButton("True Call")
        self.pv_tc_btn.setObjectName("tcButton")
        self.pv_tc_btn.setMinimumHeight(36)
        self.pv_tc_btn.setCursor(Qt.PointingHandCursor)
        self.pv_tc_btn.setToolTip("Mark True Call and advance (Shortcut: T or 2)")
        self.pv_tc_btn.clicked.connect(lambda: self._verdict_current_and_advance("truecall"))

        self.pv_skip_btn = QPushButton("Skip")
        self.pv_skip_btn.setMinimumHeight(32)
        self.pv_skip_btn.setCursor(Qt.PointingHandCursor)
        self.pv_skip_btn.setToolTip("Skip image — excluded from Copy (Shortcut: S or 3)")
        self.pv_skip_btn.clicked.connect(lambda: self._verdict_current_and_advance("skip"))

        self.pv_reset_btn = QPushButton("Reset to Pending")
        self.pv_reset_btn.setMinimumHeight(30)
        self.pv_reset_btn.setCursor(Qt.PointingHandCursor)
        self.pv_reset_btn.setToolTip("Reset image back to Pending (Shortcut: R or 0)")
        self.pv_reset_btn.clicked.connect(lambda: self._verdict_current_and_advance("pending"))

        self._verdict_buttons = [
            btn_mark_skip,
            btn_mark_reset,
            self.pv_fc_btn,
            self.pv_tc_btn,
            self.pv_skip_btn,
            self.pv_reset_btn,
        ]

        pv.addWidget(self.pv_fc_btn)
        pv.addWidget(self.pv_tc_btn)
        pv.addWidget(self.pv_skip_btn)
        pv.addWidget(self.pv_reset_btn)

        inspector_split.addWidget(self.gallery_list)
        inspector_split.addWidget(preview_card)
        inspector_split.setStretchFactor(0, 1)
        inspector_split.setStretchFactor(1, 0)
        inspector_split.setSizes([600, 310])

        layout.addWidget(inspector_split, 1)
        return tab

    def _build_retrain_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # 1. Data Folders & Staging Configuration
        data_group = QGroupBox("Retraining Data Folders && Staging")
        dg = QVBoxLayout(data_group)
        dg.setSpacing(8)

        data_row = QHBoxLayout()
        data_row.addWidget(QLabel("Finetuning Data:"))
        self.data_root_edit = QLineEdit(self.cfg["active_learning_dir"])
        self.data_root_edit.textChanged.connect(self._update_data_dest_preview)
        self.data_root_edit.editingFinished.connect(self._refresh_active_learning_pool_label)
        btn_d_browse = QPushButton("Browse")
        btn_d_browse.clicked.connect(self._browse_data_root)
        data_row.addWidget(self.data_root_edit, 1)
        data_row.addWidget(btn_d_browse)
        dg.addLayout(data_row)

        arc_row = QHBoxLayout()
        arc_row.addWidget(QLabel("Training Zip Archive:"))
        self.archive_dir_edit = QLineEdit(self.cfg["training_archive_dir"])
        self.archive_dir_edit.setToolTip(
            "Folder containing previous model training .zip archives (falls back to Good Templates + Project Learning if missing)."
        )
        btn_arc_browse = QPushButton("Browse")
        btn_arc_browse.clicked.connect(self._browse_archive_dir)
        arc_row.addWidget(self.archive_dir_edit, 1)
        arc_row.addWidget(btn_arc_browse)
        dg.addLayout(arc_row)

        opts_grid = QGridLayout()
        opts_grid.setSpacing(8)
        self.mirror_local_cb = OutlinedCheckBox(
            "Copy to local Training Data"
        )
        self.mirror_local_cb.setChecked(True)
        self.mirror_local_cb.setToolTip(
            "Save a local backup copy of labeled False Call / True Call images in training_data/<Model>."
        )
        self._styled_checkboxes = [
            self.mirror_local_cb,
        ]

        opts_grid.addWidget(self.mirror_local_cb, 0, 0)
        dg.addLayout(opts_grid)
        layout.addWidget(data_group)

        # 2. Weights Replacement & Hyperparameters
        w_group = QGroupBox("Model Weights (.pt) && Fine-Tuning Parameters")
        wg = QGridLayout(w_group)
        wg.setSpacing(8)

        wg.addWidget(QLabel("Base Model (.pt) to Fine-Tune:"), 0, 0)
        self.model_path_edit = QLineEdit()
        self.model_path_edit.setPlaceholderText(
            r"Auto-resolved from weights\<ModelName>.pt (or browse)"
        )
        self.model_path_edit.textChanged.connect(self._update_weights_status_lbl)
        btn_m_browse = QPushButton("Browse .pt")
        btn_m_browse.clicked.connect(self._browse_model_pt)
        wg.addWidget(self.model_path_edit, 0, 1, 1, 4)
        wg.addWidget(btn_m_browse, 0, 5)

        wg.addWidget(QLabel("Network Weights Target:"), 1, 0)
        self.net_weights_edit = QLineEdit(self.cfg["weights_dir"])
        btn_nw_browse = QPushButton("Browse")
        btn_nw_browse.clicked.connect(self._browse_net_weights)
        wg.addWidget(self.net_weights_edit, 1, 1, 1, 4)
        wg.addWidget(btn_nw_browse, 1, 5)

        wg.addWidget(QLabel("Local Weights Target:"), 2, 0)
        self.local_weights_edit = QLineEdit(self.cfg["local_weights_dir"])
        wg.addWidget(self.local_weights_edit, 2, 1, 1, 4)

        self.weights_status_lbl = QLabel("—")
        self.weights_status_lbl.setWordWrap(True)
        wg.addWidget(self.weights_status_lbl, 3, 0, 1, 6)

        wg.addWidget(QLabel("Epochs:"), 4, 0)
        self.epochs_spin = QSpinBox()
        self.epochs_spin.setRange(5, 500)
        self.epochs_spin.setValue(int(self.cfg["epochs"]))
        wg.addWidget(self.epochs_spin, 4, 1)

        wg.addWidget(QLabel("Learning Rate (lr0):"), 4, 2)
        self.lr_spin = QDoubleSpinBox()
        self.lr_spin.setRange(0.00005, 0.01)
        self.lr_spin.setDecimals(5)
        self.lr_spin.setSingleStep(0.0001)
        self.lr_spin.setValue(float(self.cfg["lr"]))
        wg.addWidget(self.lr_spin, 4, 3)

        wg.addWidget(QLabel("Freeze Layers:"), 4, 4)
        self.freeze_spin = QSpinBox()
        self.freeze_spin.setRange(0, 21)
        self.freeze_spin.setValue(int(self.cfg["freeze"]))
        wg.addWidget(self.freeze_spin, 4, 5)

        layout.addWidget(w_group)

        # 3. Execution Console
        log_group = QGroupBox("Execution Console")
        lg = QVBoxLayout(log_group)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 11))
        self.log_text.setPlaceholderText(
            "Copy operations, retraining dataset counts, epoch metrics, and .pt replacement logs appear here..."
        )
        lg.addWidget(self.log_text)
        layout.addWidget(log_group, 1)

        return tab

    def _build_eval_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # 1. Evaluation Controls Bar
        ctrl_card = QFrame()
        ctrl_card.setObjectName("subCardFrame")
        ctrl_row = QHBoxLayout(ctrl_card)
        ctrl_row.setContentsMargins(10, 8, 10, 8)
        ctrl_row.setSpacing(10)

        ctrl_row.addWidget(QLabel("<b>Confidence Threshold:</b>"))
        self.eval_conf_spin = QDoubleSpinBox()
        self.eval_conf_spin.setRange(0.50, 0.999)
        self.eval_conf_spin.setDecimals(3)
        self.eval_conf_spin.setSingleStep(0.01)
        self.eval_conf_spin.setValue(float(self.cfg.get("confidence_threshold", 0.98)))
        self.eval_conf_spin.setToolTip(
            "Production classification threshold (predictions below this become Unknown)."
        )
        ctrl_row.addWidget(self.eval_conf_spin)

        self.test_unknowns_btn = QPushButton("Test Current Model on Unknowns")
        self.test_unknowns_btn.setObjectName("startButton")
        self.test_unknowns_btn.setCursor(Qt.PointingHandCursor)
        self.test_unknowns_btn.setToolTip(
            "Run the selected .pt model on current Unknown_Collection & inspected images."
        )
        self.test_unknowns_btn.clicked.connect(self._run_unknown_eval)
        ctrl_row.addWidget(self.test_unknowns_btn)

        self.force_deploy_btn = QPushButton("Deploy Candidate Anyway")
        self.force_deploy_btn.setObjectName("tcButton")
        self.force_deploy_btn.setCursor(Qt.PointingHandCursor)
        self.force_deploy_btn.setToolTip(
            "Manually deploy the blocked candidate weights (best.pt) after reviewing the evaluation table."
        )
        self.force_deploy_btn.setVisible(False)
        self.force_deploy_btn.clicked.connect(self._deploy_blocked_candidate)
        ctrl_row.addWidget(self.force_deploy_btn)

        ctrl_row.addStretch()
        ctrl_row.addWidget(QLabel("<b>Filter:</b>"))
        self.eval_filter_combo = QComboBox()
        self.eval_filter_combo.addItem("All Results", "ALL")
        self.eval_filter_combo.addItem("Improved (Resolved)", "resolved")
        self.eval_filter_combo.addItem("Still Unknown", "still_unknown")
        self.eval_filter_combo.addItem("Regressed / Mismatch", "problem")
        self.eval_filter_combo.addItem("Unseen Unknowns Only", "unseen")
        self.eval_filter_combo.addItem("Inspected Only", "inspected")
        self.eval_filter_combo.addItem("Regression Guard Only", "regression")
        self.eval_filter_combo.currentIndexChanged.connect(self._render_eval_table)
        ctrl_row.addWidget(self.eval_filter_combo)
        layout.addWidget(ctrl_card)

        # 2. Verdict Banner
        self.eval_banner_lbl = QLabel(
            "Run 'Test Current Model on Unknowns' for a baseline, or run 'Fine-Tune' for automatic Before vs. After evaluation."
        )
        self.eval_banner_lbl.setObjectName("subCardFrame")
        self.eval_banner_lbl.setWordWrap(True)
        self.eval_banner_lbl.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.eval_banner_lbl.setContentsMargins(12, 10, 12, 10)
        layout.addWidget(self.eval_banner_lbl)

        # 3. 4 KPI Summary Cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)

        def _make_kpi(title: str):
            card = QFrame()
            card.setObjectName("subCardFrame")
            vl = QVBoxLayout(card)
            vl.setContentsMargins(10, 8, 10, 8)
            vl.setSpacing(2)
            t_lbl = QLabel(title)
            t_lbl.setObjectName("mutedLabel")
            t_lbl.setFont(QFont("Segoe UI", 10, QFont.Bold))
            v_lbl = QLabel("—")
            v_lbl.setFont(QFont("Segoe UI", 13, QFont.Bold))
            vl.addWidget(t_lbl)
            vl.addWidget(v_lbl)
            kpi_row.addWidget(card, 1)
            return v_lbl

        self.kpi_unknown_lbl = _make_kpi("Unknowns (Before → After)")
        self.kpi_unseen_lbl = _make_kpi("Unseen Unknown Reduction")
        self.kpi_conf_lbl = _make_kpi("Avg Top-1 Confidence")
        self.kpi_acc_lbl = _make_kpi("Inspected Agreement")
        layout.addLayout(kpi_row)

        # 4. Per-Image Comparison Table
        self.eval_table = QTableWidget(0, 7)
        self.eval_table.setHorizontalHeaderLabels(
            [
                "Image",
                "Source",
                "Defect",
                "Before (Old .pt)",
                "After (New .pt)",
                "Conf Δ",
                "Outcome",
            ]
        )
        self.eval_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.eval_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.eval_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.eval_table.setAlternatingRowColors(True)
        self.eval_table.verticalHeader().setVisible(False)
        self.eval_table.setSortingEnabled(True)
        ehdr = self.eval_table.horizontalHeader()
        ehdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for col in range(1, 7):
            ehdr.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.eval_table.itemDoubleClicked.connect(self._open_eval_table_item)
        layout.addWidget(self.eval_table, 1)

        return tab

    def _deploy_blocked_candidate(self):
        report = self._last_eval_report
        if not report or report.get("deployed") is not False:
            return
        cand_str = report.get("candidate_pt") or ""
        cand_pt = Path(cand_str) if cand_str else None
        if not cand_pt or not cand_pt.is_file():
            QMessageBox.warning(
                self._dialog_parent(),
                "Candidate Not Found",
                f"Candidate weights file was not found:\n{cand_str or '(empty)'}",
            )
            return

        model_name = report.get("model_name") or (
            self.current_model_info.get("model_name", "")
            if self.current_model_info
            else cand_pt.parent.parent.name
        )
        reasons = report.get("block_reasons") or []
        reasons_txt = "\n".join(f"• {r}" for r in reasons) if reasons else "• Blocked by pre-deployment gate."
        reply = QMessageBox.warning(
            self._dialog_parent(),
            "Confirm Manual Deployment",
            f"Candidate model '{model_name}' was blocked by the pre-deployment gate:\n\n"
            f"{reasons_txt}\n\n"
            f"Candidate file:\n{cand_pt}\n\n"
            "Are you sure you want to back up the current weights and deploy this candidate anyway?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        runs_dir = self.cfg.get("runs_dir", "")
        if runs_dir:
            try:
                bk = _backup_existing_weight(
                    self.model_path_edit.text().strip(),
                    os.path.join(runs_dir, "backups", model_name),
                    model_name,
                    stamp=stamp,
                )
                if bk:
                    report["backup_pt"] = str(bk)
                    self.append_log(f"Manual deploy backup saved: {bk}")
            except Exception as bk_err:
                self.append_log(f"Manual deploy backup note: {bk_err}")

        replaced = []
        for label, dest_dir in (
            ("Network", self.net_weights_edit.text().strip()),
            ("Local", self.local_weights_edit.text().strip()),
        ):
            if not dest_dir:
                continue
            try:
                existing = os.path.join(dest_dir, f"{model_name}.pt")
                if os.path.isfile(existing):
                    try:
                        _backup_existing_weight(
                            existing,
                            os.path.join(dest_dir, "backups"),
                            model_name,
                            stamp=stamp,
                        )
                    except Exception:
                        pass
                dest = _atomic_replace_weight(cand_pt, dest_dir, model_name)
                replaced.append(str(dest))
                self.append_log(f"Manual deploy — {label} weights replaced: {dest}")
            except Exception as err:
                self.append_log(f"Manual deploy — {label} weights replacement failed: {err}")

        cache_weights_dir = self.cfg.get("cache_weights_dir", "").strip()
        if cache_weights_dir:
            cached_target = Path(cache_weights_dir) / f"{model_name}.pt"
            if cached_target.exists():
                try:
                    c_dest = _atomic_replace_weight(cand_pt, cache_weights_dir, model_name)
                    self.append_log(f"Manual deploy — Sync cache weights refreshed: {c_dest}")
                except Exception as c_err:
                    self.append_log(f"Manual deploy — Cache refresh failed: {c_err}")

        net_m_base = self.cfg.get("training_metrics_dir", "").strip()
        if net_m_base and runs_dir:
            local_m_dir = os.path.join(runs_dir, "metrics", model_name)
            if os.path.isdir(local_m_dir):
                try:
                    net_m_dir = os.path.join(net_m_base, model_name)
                    os.makedirs(net_m_dir, exist_ok=True)
                    for fn in os.listdir(local_m_dir):
                        fp = os.path.join(local_m_dir, fn)
                        if os.path.isfile(fp):
                            shutil.copy2(fp, os.path.join(net_m_dir, fn))
                except Exception as m_err:
                    self.append_log(f"Manual deploy — Network metrics sync note: {m_err}")

        report["deployed"] = True
        self._on_eval_report_ready(report)
        self._update_weights_status_lbl()
        locs = "\n".join(f"• {p}" for p in replaced)
        QMessageBox.information(
            self._dialog_parent(),
            "Candidate Deployed",
            f"Candidate weights for '{model_name}' were manually deployed.\n\n{locs}",
        )

    def _bind_shortcuts(self):
        self._shortcuts.clear()
        tab_insp = self.tabs.widget(0)
        for key, verdict in (
            ("1", "falsecall"),
            ("F", "falsecall"),
            ("2", "truecall"),
            ("T", "truecall"),
            ("3", "skip"),
            ("S", "skip"),
            ("0", "pending"),
            ("R", "pending"),
        ):
            sc = QShortcut(QKeySequence(key), tab_insp)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(
                lambda v=verdict: self._verdict_current_and_advance(v)
            )
            self._shortcuts.append(sc)

    def _on_focus_changed(self, _old, new):
        """Disable single-key verdict shortcuts while typing in text/numeric inputs."""
        typing = isinstance(
            new, (QLineEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox)
        )
        for sc in self._shortcuts:
            try:
                sc.setEnabled(not typing)
            except RuntimeError:
                pass

    # ── Model Discovery & Selection ────────────────────────────────────────
    def _get_unknown_roots(self) -> list:
        candidates = [
            self.cfg.get("unknown_server_dir", ""),
            UNKNOWN_COLLECTION_SERVER_DIR,
        ]
        local_cache_unknown = os.path.join(
            self.cfg.get("app_dir", ""), "cache", "unknown_collection"
        )
        if local_cache_unknown and os.path.isdir(local_cache_unknown):
            candidates.append(local_cache_unknown)

        roots = []
        seen = set()
        for idx, p in enumerate(candidates):
            p = (p or "").strip()
            if not p:
                continue
            k = os.path.normcase(os.path.normpath(p))
            if k in seen:
                continue
            if idx == 0 or os.path.isdir(p):
                seen.add(k)
                roots.append(p)
        return roots or [UNKNOWN_COLLECTION_SERVER_DIR]

    def refresh_models_list(self, force_reload_current: bool = False):
        if self.training_active or self.copy_active or self.eval_active:
            return
        self.cfg = load_runtime_config()
        self._models_scan_req_id += 1
        req_id = self._models_scan_req_id
        self._pending_force_reload_current = (
            self._pending_force_reload_current or force_reload_current
        )

        self.models_count_lbl.setText("Scanning Unknown_Collection folders...")
        self.status_indicator.setText("SCANNING")

        worker = UnknownModelsScanWorker(
            request_id=req_id,
            unknown_roots=self._get_unknown_roots(),
            weights_dir=self.net_weights_edit.text().strip() or self.cfg["weights_dir"],
            local_weights_dir=self.local_weights_edit.text().strip() or self.cfg["local_weights_dir"],
            parent=self,
        )
        self._active_workers.add(worker)
        worker.scan_done.connect(self._on_models_scanned)
        worker.scan_error.connect(self._on_models_scan_error)
        worker.finished.connect(lambda *_, w=worker: self._cleanup_worker(w))
        worker.start()

    def _on_models_scanned(self, req_id: int, results: list):
        if req_id != self._models_scan_req_id:
            return
        force_reload = self._pending_force_reload_current
        self._pending_force_reload_current = False
        self.models_catalog = results
        if not self.training_active and not self.copy_active and not self.eval_active:
            self.status_indicator.setText("⚪ OFFLINE")
        self._render_models_table()
        if force_reload and self.current_model_info:
            key = self.current_model_info["model_name"].lower()
            updated = self.models_by_key.get(key)
            if updated:
                self._load_model_details(updated)

    def _on_models_scan_error(self, req_id: int, err: str):
        if req_id != self._models_scan_req_id:
            return
        self._pending_force_reload_current = False
        if not self.training_active and not self.copy_active and not self.eval_active:
            self.status_indicator.setText("⚪ OFFLINE")
        self.models_count_lbl.setText(f"Scan error: {err}")

    def _render_models_table(self):
        search = self.model_search_edit.text().strip().lower()
        prev_selected = (
            self.current_model_info["model_name"].lower()
            if self.current_model_info
            else ""
        )
        self.models_by_key = {m["model_name"].lower(): m for m in self.models_catalog}

        # Sync active model metadata in-place without dropping current inspection verdicts
        if prev_selected and prev_selected in self.models_by_key and self.current_model_info:
            latest = self.models_by_key[prev_selected]
            self.current_model_info["unknown_count"] = latest["unknown_count"]
            self.current_model_info["unknown_dirs"] = list(latest.get("unknown_dirs", []))
            self.current_model_info["has_weights"] = latest.get("has_weights", False)
            self.current_model_info["weights_path"] = latest.get("weights_path", "")
            self.current_model_info["weights_mtime"] = latest.get("weights_mtime", 0.0)
            self.current_model_info["weights_is_network"] = latest.get("weights_is_network", False)

        rows = []
        for m in self.models_catalog:
            if search and search not in m["model_name"].lower():
                continue
            rows.append(m)

        total_imgs = sum(m["unknown_count"] for m in rows)
        self.models_count_lbl.setText(
            f"Models: {len(rows)} / {len(self.models_catalog)} ({total_imgs} unknown images)"
        )

        self.models_table.blockSignals(True)
        self.models_table.setSortingEnabled(False)
        self.models_table.setRowCount(len(rows))
        reselect_row = -1

        for row_idx, m in enumerate(rows):
            m_key = m["model_name"].lower()
            name_item = QTableWidgetItem(m["model_name"])
            name_item.setData(Qt.UserRole, m_key)
            cnt_item = NumericTableWidgetItem(m["unknown_count"])

            self.models_table.setItem(row_idx, 0, name_item)
            self.models_table.setItem(row_idx, 1, cnt_item)

            if prev_selected and m_key == prev_selected:
                reselect_row = row_idx

        self.models_table.setSortingEnabled(True)
        if reselect_row >= 0:
            # Find row after sorting in case sort order moved it
            for r in range(self.models_table.rowCount()):
                item0 = self.models_table.item(r, 0)
                if item0 and item0.data(Qt.UserRole) == prev_selected:
                    self.models_table.selectRow(r)
                    break
        self.models_table.blockSignals(False)

    def _on_model_row_selected(self):
        if self.training_active or self.copy_active or self.eval_active:
            return
        sel = self.models_table.selectedItems()
        if not sel:
            return
        row = sel[0].row()
        name_item = self.models_table.item(row, 0)
        if not name_item:
            return
        model_key = name_item.data(Qt.UserRole)
        model_info = self.models_by_key.get(model_key) if isinstance(model_key, str) else None
        if not model_info:
            return
        self._load_model_details(model_info)

    def _load_model_details(self, model_info: dict):
        prev_name = (
            self.current_model_info["model_name"].lower()
            if self.current_model_info
            else ""
        )
        self.current_model_info = dict(model_info)
        model_name = model_info["model_name"]
        if prev_name != model_name.lower():
            self._session_copied_items.clear()
            self._clear_eval_tab()
        self._details_req_id += 1
        req_id = self._details_req_id

        # Auto-resolve weights path for Tab 2
        if model_info.get("weights_path") and os.path.isfile(model_info["weights_path"]):
            self.model_path_edit.setText(model_info["weights_path"])
        else:
            fallback_pt = os.path.join(self.cfg["app_dir"], "yolov8n-cls.pt")
            self.model_path_edit.setText(fallback_pt if os.path.isfile(fallback_pt) else "")

        self._update_data_dest_preview()
        self._update_weights_status_lbl()

        self.gallery_stats_lbl.setText(f"Loading unknown images & defects for {model_name}...")
        self.gallery_list.clear()
        self.item_widgets.clear()
        self.items_by_path.clear()
        self._clear_preview_panel()

        worker = ModelDetailsLoadWorker(
            request_id=req_id,
            model_info=model_info,
            cfg=self.cfg,
            data_root=self.data_root_edit.text().strip() or self.cfg["active_learning_dir"],
            training_archive_dir=(
                self.archive_dir_edit.text().strip()
                or self.cfg["training_archive_dir"]
            ),
            parent=self,
        )
        self._active_workers.add(worker)
        worker.loaded.connect(self._on_model_details_loaded)
        worker.error.connect(self._on_model_details_error)
        worker.finished.connect(lambda *_, w=worker: self._cleanup_worker(w))
        worker.start()

    def _on_model_details_loaded(self, req_id: int, payload: dict):
        if req_id != self._details_req_id:
            return
        items = payload.get("items", [])
        self.current_items = items
        self.items_by_path = {}
        for it in items:
            self.items_by_path[it["primary_path"]] = it
            saved = self._verdict_memory.get(self._norm_path_key(it["primary_path"]))
            if saved in ("falsecall", "truecall", "skip"):
                it["verdict"] = saved

        pool = payload.get("pool", {})
        self.pool_al_lbl.setText(f"{pool.get('al_fc', 0)} FC | {pool.get('al_tc', 0)} TC")
        if pool.get("source_mode") == "zip":
            self.pool_zip_lbl.setText(
                f"{pool.get('zip_fc', 0)} FC | {pool.get('zip_tc', 0)} TC"
            )
            self.pool_zip_lbl.setToolTip(
                pool.get("zip_path") or pool.get("zip_name") or ""
            )
            self.pool_gt_lbl.setText("Skipped (using Zip)")
            self.pool_pl_lbl.setText("Skipped (using Zip)")
        else:
            self.pool_zip_lbl.setText("Not found (Fallback)")
            self.pool_zip_lbl.setToolTip(
                "No previous training zip archive found; falling back to Good Templates + Project Learning."
            )
            self.pool_gt_lbl.setText(
                f"{pool.get('gt_fc', 0)} FC | {pool.get('gt_tc', 0)} TC"
            )
            self.pool_pl_lbl.setText(
                f"{pool.get('pl_fc', 0)} FC | {pool.get('pl_tc', 0)} TC"
            )

        self._rebuild_defect_filters()
        self._apply_image_filters()
        self._update_summary_badges()

        # Start async thumbnail loading for current model
        self._start_thumbnail_loader([it["primary_path"] for it in self.current_items])

    def _on_model_details_error(self, req_id: int, err: str):
        if req_id != self._details_req_id:
            return
        self.gallery_stats_lbl.setText(f"Error loading images: {err}")

    # ── Defect Filtering & Gallery Rendering ───────────────────────────────
    def _rebuild_defect_filters(self):
        counts = {}
        for it in self.current_items:
            d = it["defect"]
            counts[d] = counts.get(d, 0) + 1

        sorted_defects = sorted(counts.items(), key=lambda x: (-x[1], x[0].lower()))
        total = len(self.current_items)

        self._syncing_defect_filter = True
        self.defect_filter_combo.clear()
        self.defect_filter_combo.addItem(f"All Defects ({total})", "ALL")
        for defect, cnt in sorted_defects:
            self.defect_filter_combo.addItem(f"{defect} ({cnt})", defect)
        self.defect_filter_combo.setCurrentIndex(0)

        # Clear old chips
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self.defect_chips.clear()

        def _make_chip(label: str, key: str, checked: bool = False):
            btn = QPushButton(label)
            btn.setObjectName("defectChip")
            btn.setCheckable(True)
            btn.setChecked(checked)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _chk, k=key: self._on_defect_chip_clicked(k))
            self.chips_layout.addWidget(btn)
            self.defect_chips[key] = btn

        _make_chip(f"All ({total})", "ALL", checked=True)
        for defect, cnt in sorted_defects:
            _make_chip(f"{defect} ({cnt})", defect, checked=False)
        self.chips_layout.addStretch()
        self._syncing_defect_filter = False

    def _on_defect_chip_clicked(self, key: str):
        if self._syncing_defect_filter:
            return
        self._syncing_defect_filter = True
        for k, btn in self.defect_chips.items():
            btn.setChecked(k == key)
        idx = self.defect_filter_combo.findData(key)
        if idx >= 0:
            self.defect_filter_combo.setCurrentIndex(idx)
        self._syncing_defect_filter = False
        self._apply_image_filters()

    def _on_defect_combo_changed(self):
        if self._syncing_defect_filter:
            return
        key = self.defect_filter_combo.currentData() or "ALL"
        self._syncing_defect_filter = True
        for k, btn in self.defect_chips.items():
            btn.setChecked(k == key)
        self._syncing_defect_filter = False
        self._apply_image_filters()

    def _apply_image_filters(self):
        defect_key = self.defect_filter_combo.currentData() or "ALL"
        status_key = self.status_filter_combo.currentData() or "ALL"
        search_txt = self.img_search_edit.text().strip().lower()

        filtered = []
        for it in self.current_items:
            if defect_key != "ALL" and it["defect"] != defect_key:
                continue
            if status_key != "ALL" and it["verdict"] != status_key:
                continue
            if search_txt:
                hay = f"{it['filename']} {it['crd']} {it['defect']} {it['serial']}".lower()
                if search_txt not in hay:
                    continue
            filtered.append(it)

        self.filtered_items = filtered
        self._render_gallery()

    def _render_gallery(self):
        prev_path = (
            self._selected_preview_item["primary_path"]
            if self._selected_preview_item
            else None
        )
        self.gallery_list.blockSignals(True)
        self.gallery_list.clear()
        self.item_widgets.clear()

        select_row = -1
        for idx, it in enumerate(self.filtered_items):
            item = QListWidgetItem()
            item.setData(Qt.UserRole, it["primary_path"])
            item.setText(f"[{it['defect']}] {it['crd']}\n{it['filename']}")
            item.setToolTip(
                f"File: {it['filename']}\nDefect: {it['defect']}\n"
                f"RefDes: {it['crd']}\nSerial: {it['serial']}\nMachine: {it['machine']}"
            )
            item.setIcon(self._build_tile_icon(it))
            self.gallery_list.addItem(item)
            self.item_widgets[it["primary_path"]] = item
            if prev_path and it["primary_path"] == prev_path:
                select_row = idx

        self.gallery_list.blockSignals(False)
        if select_row >= 0:
            self._select_gallery_row(select_row)
        elif self.filtered_items:
            self._select_gallery_row(0)
        else:
            self._clear_preview_panel()
        self._update_gallery_stats()

    def _cleanup_worker(self, w):
        self._active_workers.discard(w)
        if self._thumb_worker is w:
            self._thumb_worker = None
        if self.copy_worker is w:
            self.copy_worker = None
        if self._eval_worker is w:
            self._eval_worker = None
        try:
            w.deleteLater()
        except RuntimeError:
            pass

    def _start_thumbnail_loader(self, paths: list):
        if _is_qthread_running(self._thumb_worker):
            try:
                self._thumb_worker.stop()
            except RuntimeError:
                pass
        self._thumb_worker = None
        self._thumb_req_id += 1
        req_id = self._thumb_req_id
        pending_paths = [p for p in paths if p not in self.thumb_cache]
        if not pending_paths:
            return
        worker = ThumbnailLoadWorker(req_id, pending_paths, parent=self)
        self._thumb_worker = worker
        self._active_workers.add(worker)
        worker.thumb_ready.connect(self._on_thumb_ready)
        worker.finished.connect(lambda *_, w=worker: self._cleanup_worker(w))
        worker.start()

    def _on_thumb_ready(self, req_id: int, path: str, qimg: QImage):
        if req_id != self._thumb_req_id:
            return
        self.thumb_cache[path] = qimg
        w_item = self.item_widgets.get(path)
        if w_item is not None:
            try:
                it = self._item_from_widget(w_item)
                if it:
                    w_item.setIcon(self._build_tile_icon(it))
            except RuntimeError:
                pass

    def _build_tile_icon(self, it: dict) -> QIcon:
        w, h = 160, 128
        pix = QPixmap(w, h)
        pix.fill(QColor("#0f172a"))
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.Antialiasing)

        qimg = self.thumb_cache.get(it["primary_path"])
        if qimg and not qimg.isNull():
            sub_pix = QPixmap.fromImage(qimg)
            x = (w - sub_pix.width()) // 2
            y = 18 + max(0, (h - 42 - sub_pix.height()) // 2)
            painter.drawPixmap(x, y, sub_pix)
        else:
            painter.setPen(QColor("#94a3b8"))
            load_font = QFont("Segoe UI")
            load_font.setPixelSize(12)
            painter.setFont(load_font)
            painter.drawText(pix.rect(), Qt.AlignCenter, "Loading...")

        label_txt, border_hex, _ = _VERDICT_META.get(
            it["verdict"], _VERDICT_META["pending"]
        )
        border_col = QColor(border_hex)
        painter.setPen(QPen(border_col, 3))
        painter.drawRect(1, 1, w - 2, h - 2)

        # Top status pill
        painter.setPen(Qt.NoPen)
        painter.setBrush(border_col)
        painter.drawRoundedRect(6, 5, 92, 20, 4, 4)
        painter.setPen(QColor("#ffffff"))
        pill_font = QFont("Segoe UI")
        pill_font.setPixelSize(11)
        pill_font.setBold(True)
        painter.setFont(pill_font)
        painter.drawText(6, 5, 92, 20, Qt.AlignCenter, label_txt)

        # Bottom defect tag
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(15, 23, 42, 215))
        painter.drawRect(2, h - 23, w - 4, 21)
        painter.setPen(QColor("#e2e8f0"))
        tag_font = QFont("Segoe UI")
        tag_font.setPixelSize(11)
        painter.setFont(tag_font)
        painter.drawText(6, h - 23, w - 12, 21, Qt.AlignVCenter | Qt.AlignLeft, it["defect"])

        painter.end()
        return QIcon(pix)

    # ── Inspection & Preview Actions ───────────────────────────────────────
    def _on_gallery_selection_changed(self):
        self._update_gallery_stats()
        sel = self.gallery_list.selectedItems()
        if not sel:
            cur = self.gallery_list.currentItem()
            it = self._item_from_widget(cur) if cur else None
            if it:
                self._show_item_in_preview(it)
            else:
                self._clear_preview_panel()
            return
        it = self._item_from_widget(sel[-1])
        if it:
            self._show_item_in_preview(it)

    def _clear_preview_panel(self):
        self._selected_preview_item = None
        self.preview_view.clear_image("Select an unknown image to inspect")
        for lbl in (
            self.pv_file_lbl,
            self.pv_defect_lbl,
            self.pv_crd_lbl,
            self.pv_serial_lbl,
            self.pv_date_lbl,
            self.pv_verdict_lbl,
        ):
            lbl.setText("—")

    def _update_preview_verdict_label(self, it: Optional[dict]):
        if not it:
            self.pv_verdict_lbl.setText("—")
            return
        v_txt, v_col, _ = _VERDICT_META.get(it["verdict"], _VERDICT_META["pending"])
        copied_note = (
            " (Copied)"
            if it.get("copied_verdict") == it["verdict"]
            and it["verdict"] in ("falsecall", "truecall")
            else ""
        )
        self.pv_verdict_lbl.setText(
            f'<span style="color:{v_col}; font-weight:bold;">{v_txt}{copied_note}</span>'
        )

    def _show_item_in_preview(self, it: dict):
        self._selected_preview_item = it
        path = it["primary_path"]
        pix = self._preview_pix_cache.get(path)
        if pix is None:
            loaded = QPixmap(path)
            if not loaded.isNull():
                if len(self._preview_pix_cache) >= 24:
                    oldest_key = next(iter(self._preview_pix_cache))
                    self._preview_pix_cache.pop(oldest_key, None)
                self._preview_pix_cache[path] = loaded
                pix = loaded
        if pix and not pix.isNull():
            self.preview_view.set_pixmap(pix)
        else:
            self.preview_view.clear_image("Image preview unavailable")

        self.pv_file_lbl.setText(it["filename"])
        self.pv_defect_lbl.setText(f"<b>{it['defect']}</b>")
        self.pv_crd_lbl.setText(it["crd"])
        self.pv_serial_lbl.setText(f"{it['serial']} ({it['machine']})")
        self.pv_date_lbl.setText(it["date"])
        self._update_preview_verdict_label(it)

    def _open_item_external(self, list_item: QListWidgetItem):
        it = self._item_from_widget(list_item)
        if it and os.path.isfile(it["primary_path"]):
            try:
                os.startfile(it["primary_path"])
            except Exception:
                pass

    def _select_all_visible(self):
        self.gallery_list.selectAll()

    def _select_gallery_row(self, row: int):
        cnt = self.gallery_list.count()
        if cnt <= 0:
            return
        row = max(0, min(cnt - 1, row))
        self.gallery_list.setCurrentRow(
            row, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Current
        )
        w_item = self.gallery_list.item(row)
        if w_item is not None:
            self.gallery_list.scrollToItem(w_item)

    def _get_target_gallery_items(self) -> list:
        sel = self.gallery_list.selectedItems()
        if sel:
            return sel
        cur = self.gallery_list.currentItem()
        if cur is not None:
            return [cur]
        if self._selected_preview_item:
            w_item = self.item_widgets.get(self._selected_preview_item["primary_path"])
            if w_item is not None:
                return [w_item]
        return []

    def _mark_selected_verdict(self, verdict: str):
        if self.training_active or self.copy_active or self.eval_active:
            return
        targets = self._get_target_gallery_items()
        if not targets:
            return
        for w_item in targets:
            it = self._item_from_widget(w_item)
            if not it:
                continue
            it["verdict"] = verdict
            norm_k = self._norm_path_key(it["primary_path"])
            if verdict in ("falsecall", "truecall", "skip"):
                self._verdict_memory[norm_k] = verdict
            else:
                self._verdict_memory.pop(norm_k, None)
            w_item.setIcon(self._build_tile_icon(it))

        if self._selected_preview_item:
            self._update_preview_verdict_label(self._selected_preview_item)
        self._update_summary_badges()
        self._update_gallery_stats()

        # Re-apply filter if user is currently viewing a specific status tab
        if (self.status_filter_combo.currentData() or "ALL") != "ALL":
            self._apply_image_filters()

    def _verdict_current_and_advance(self, verdict: str):
        if self.training_active or self.copy_active or self.eval_active:
            return
        targets = self._get_target_gallery_items()
        if not targets:
            return
        if len(targets) > 1:
            self._mark_selected_verdict(verdict)
            return

        row = self.gallery_list.row(targets[0])
        status_filtered = (self.status_filter_combo.currentData() or "ALL") != "ALL"
        self._mark_selected_verdict(verdict)
        cnt = self.gallery_list.count()
        if cnt > 0:
            if status_filtered:
                self._select_gallery_row(min(row, cnt - 1))
            elif verdict in ("falsecall", "truecall", "skip"):
                self._select_gallery_row(min(row + 1, cnt - 1))

    def _update_gallery_stats(self):
        shown = self.gallery_list.count()
        total = len(self.current_items)
        sel = len(self.gallery_list.selectedItems())
        self.gallery_stats_lbl.setText(f"Showing {shown} / {total} | Selected: {sel}")

    def _update_summary_badges(self):
        m_name = self.current_model_info["model_name"] if self.current_model_info else "—"
        total_u = len(self.current_items)
        fc_cnt = sum(1 for it in self.current_items if it["verdict"] == "falsecall")
        tc_cnt = sum(1 for it in self.current_items if it["verdict"] == "truecall")
        skip_cnt = sum(1 for it in self.current_items if it["verdict"] == "skip")
        pending_cnt = max(0, total_u - fc_cnt - tc_cnt - skip_cnt)
        pend_fc = sum(
            1
            for it in self.current_items
            if it["verdict"] == "falsecall" and it.get("copied_verdict") != "falsecall"
        )
        pend_tc = sum(
            1
            for it in self.current_items
            if it["verdict"] == "truecall" and it.get("copied_verdict") != "truecall"
        )
        ready_cnt = pend_fc + pend_tc
        self.summary_badge.setText(
            f"Model: {m_name}  |  Unknown: {total_u}  |  "
            f"FC: {fc_cnt}  |  TC: {tc_cnt}  |  Skip: {skip_cnt}  |  Pending: {pending_cnt}"
        )
        skip_note = f" ({skip_cnt} skipped)" if skip_cnt else ""
        self.pool_staged_lbl.setText(f"{pend_fc} FC | {pend_tc} TC ready{skip_note}")
        self.copy_data_btn.setText(
            f"Copy Training Data ({ready_cnt})" if ready_cnt else "Copy Training Data"
        )

    # ── Data Folders & Weights Helpers ─────────────────────────────────────
    def _refresh_active_learning_pool_label(self):
        if not self.current_model_info:
            return
        root = self.data_root_edit.text().strip() or self.cfg["active_learning_dir"]
        al_dir = find_model_folder(root, self.current_model_info["model_name"])
        al_fc = count_images_recursive(_find_class_subdir(al_dir, True)) if al_dir else 0
        al_tc = count_images_recursive(_find_class_subdir(al_dir, False)) if al_dir else 0
        self.pool_al_lbl.setText(f"{al_fc} FC | {al_tc} TC")

    def _browse_data_root(self):
        d = QFileDialog.getExistingDirectory(
            self._dialog_parent(),
            "Select Retraining Data Root",
            self.data_root_edit.text().strip(),
        )
        if d:
            self.data_root_edit.setText(os.path.normpath(d))
            self._refresh_active_learning_pool_label()

    def _browse_archive_dir(self):
        d = QFileDialog.getExistingDirectory(
            self._dialog_parent(),
            "Select Training Zip Archive Folder",
            self.archive_dir_edit.text().strip(),
        )
        if d:
            self.archive_dir_edit.setText(os.path.normpath(d))
            if self.current_model_info:
                self._on_model_row_selected()

    def _open_model_data_folder(self):
        root = self.data_root_edit.text().strip() or self.cfg["active_learning_dir"]
        target = (
            os.path.join(root, self.current_model_info["model_name"])
            if self.current_model_info
            else root
        )
        os.makedirs(target, exist_ok=True)
        try:
            os.startfile(target)
        except Exception as exc:
            QMessageBox.warning(
                self._dialog_parent(), "Error", f"Could not open folder:\n{exc}"
            )

    def _browse_model_pt(self):
        start_dir = self.net_weights_edit.text().strip() or self.cfg["weights_dir"]
        path, _ = QFileDialog.getOpenFileName(
            self._dialog_parent(),
            "Select Base Model (.pt)",
            start_dir,
            "PyTorch Models (*.pt)",
        )
        if path:
            self.model_path_edit.setText(os.path.normpath(path))

    def _browse_net_weights(self):
        d = QFileDialog.getExistingDirectory(
            self._dialog_parent(),
            "Select Network Weights Folder",
            self.net_weights_edit.text().strip(),
        )
        if d:
            self.net_weights_edit.setText(os.path.normpath(d))

    def _update_data_dest_preview(self):
        root = self.data_root_edit.text().strip() or self.cfg["active_learning_dir"]
        m_name = (
            self.current_model_info["model_name"]
            if self.current_model_info
            else "<ModelName>"
        )

    def _update_weights_status_lbl(self):
        m_name = (
            self.current_model_info["model_name"] if self.current_model_info else ""
        )
        src_pt = self.model_path_edit.text().strip()
        net_dir = self.net_weights_edit.text().strip() or self.cfg["weights_dir"]
        target_pt = os.path.join(net_dir, f"{m_name}.pt") if m_name else ""

        if target_pt and os.path.isfile(target_pt):
            dt_str = datetime.datetime.fromtimestamp(
                os.path.getmtime(target_pt)
            ).strftime("%Y-%m-%d %H:%M")
            self.pool_weights_lbl.setText(
                f'<span style="color:#16a34a;">✅ {m_name}.pt ({dt_str})</span>'
            )
            self.weights_status_lbl.setText(
                f'<span style="color:#16a34a;">✅ Existing {m_name}.pt found (Updated: {dt_str}). Will replace upon completion.</span>'
            )
        elif m_name and src_pt and os.path.isfile(src_pt):
            self.pool_weights_lbl.setText(
                f'<span style="color:#d97706;">⚠️ New {m_name}.pt (from {os.path.basename(src_pt)})</span>'
            )
            self.weights_status_lbl.setText(
                f'<span style="color:#d97706;">⚠️ {m_name}.pt not yet in weights folder. Will fine-tune from {os.path.basename(src_pt)} and save {m_name}.pt.</span>'
            )
        else:
            self.pool_weights_lbl.setText("—")
            self.weights_status_lbl.setText(
                '<span style="color:#ef4444;">❌ Select a valid .pt model file.</span>'
            )

    def _set_busy_state(self, busy: bool, mode: str = "idle"):
        """Lock/unlock interactive controls during copy, evaluation, or fine-tuning."""
        enabled = not busy
        self.copy_data_btn.setEnabled(enabled)
        self.start_btn.setEnabled(enabled)
        self.reset_session_btn.setEnabled(enabled)
        self.refresh_models_btn.setEnabled(enabled)
        self.test_unknowns_btn.setEnabled(enabled)
        if hasattr(self, "force_deploy_btn"):
            can_force = (
                enabled
                and bool(self._last_eval_report)
                and self._last_eval_report.get("deployed") is False
                and os.path.isfile(self._last_eval_report.get("candidate_pt") or "")
            )
            self.force_deploy_btn.setEnabled(can_force)
        self.models_table.setEnabled(enabled)
        self.data_root_edit.setEnabled(enabled)
        if hasattr(self, "archive_dir_edit"):
            self.archive_dir_edit.setEnabled(enabled)
        for btn in self._verdict_buttons:
            btn.setEnabled(enabled)
        if busy and mode == "copy":
            self.stop_btn.setEnabled(False)
            self.status_indicator.setText("🔄 COPYING")
        elif busy and mode == "eval":
            self.stop_btn.setEnabled(False)
            self.status_indicator.setText("TESTING UNKNOWNS")
        elif busy and mode == "train":
            self.stop_btn.setEnabled(True)
            self.status_indicator.setText("🟢 ONLINE • FINE-TUNING")
        else:
            self.stop_btn.setEnabled(False)
            self.status_indicator.setText("⚪ OFFLINE")

    # ── Unknown Image Evaluation UI & Actions ──────────────────────────────
    def _clear_eval_tab(self):
        self._last_eval_report = None
        if hasattr(self, "force_deploy_btn"):
            self.force_deploy_btn.setVisible(False)
            self.force_deploy_btn.setEnabled(False)
        self.eval_banner_lbl.setText(
            "Run 'Test Current Model on Unknowns' for a baseline, or run 'Fine-Tune' for automatic Before vs. After evaluation."
        )
        self.eval_banner_lbl.setStyleSheet("")
        self.kpi_unknown_lbl.setText("—")
        self.kpi_unseen_lbl.setText("—")
        self.kpi_conf_lbl.setText("—")
        self.kpi_acc_lbl.setText("—")
        self.eval_table.setRowCount(0)

    def _collect_eval_items_for_current_model(
        self, max_unseen: int = 150, max_inspected: int = 50
    ) -> list:
        """Collect unseen unknowns (pending/skip) + session-inspected items for testing."""
        eval_items = []
        seen_keys = set()

        unseen_cnt = 0
        for it in self.current_items:
            if it.get("verdict") in ("falsecall", "truecall"):
                continue
            p = it.get("primary_path", "")
            if not p or not os.path.isfile(p):
                continue
            k = self._norm_path_key(p)
            if k in seen_keys:
                continue
            seen_keys.add(k)
            eval_items.append(
                {
                    "eval_id": f"unseen::{k}",
                    "path": p,
                    "filename": it.get("filename", os.path.basename(p)),
                    "defect": it.get("defect", "Unclassified"),
                    "crd": it.get("crd", "-"),
                    "group": "unseen",
                    "expected": None,
                }
            )
            unseen_cnt += 1
            if unseen_cnt >= max_unseen:
                break

        insp_cnt = 0
        seen_insp_names = set()
        for it in self.current_items:
            v = it.get("verdict")
            if v not in ("falsecall", "truecall"):
                continue
            p = it.get("primary_path", "")
            if not p or not os.path.isfile(p):
                continue
            k = self._norm_path_key(p)
            if k in seen_keys:
                continue
            seen_keys.add(k)
            fn = it.get("filename", os.path.basename(p))
            seen_insp_names.add(fn.lower())
            seen_insp_names.add(os.path.basename(p).lower())
            eval_items.append(
                {
                    "eval_id": f"insp::{k}",
                    "path": p,
                    "filename": fn,
                    "defect": it.get("defect", "Unclassified"),
                    "crd": it.get("crd", "-"),
                    "group": "inspected",
                    "expected": v,
                }
            )
            insp_cnt += 1
            if insp_cnt >= max_inspected:
                break

        if insp_cnt < max_inspected:
            for cit in self._session_copied_items:
                p = cit.get("path", "")
                if not p or not os.path.isfile(p):
                    continue
                k = self._norm_path_key(p)
                fn_low = (cit.get("filename") or os.path.basename(p)).lower()
                if k in seen_keys or fn_low in seen_insp_names or os.path.basename(p).lower() in seen_insp_names:
                    continue
                seen_keys.add(k)
                seen_insp_names.add(fn_low)
                eval_items.append(
                    {
                        "eval_id": f"copied::{k}",
                        "path": p,
                        "filename": cit.get("filename", os.path.basename(p)),
                        "defect": cit.get("defect", "Unclassified"),
                        "crd": cit.get("crd", "-"),
                        "group": "inspected",
                        "expected": cit.get("expected"),
                    }
                )
                insp_cnt += 1
                if insp_cnt >= max_inspected:
                    break

        return eval_items

    def _run_unknown_eval(self):
        if self.training_active or self.copy_active or self.eval_active:
            return
        if not self.current_model_info:
            QMessageBox.information(
                self._dialog_parent(),
                "No Model Selected",
                "Please select a model from the list first.",
            )
            return
        model_path = self.model_path_edit.text().strip()
        if not model_path or not os.path.isfile(model_path):
            QMessageBox.warning(
                self._dialog_parent(),
                "Model Not Found",
                f"Base/current model (.pt) file not found:\n{model_path or '(empty)'}",
            )
            return

        eval_items = self._collect_eval_items_for_current_model()
        if not eval_items:
            QMessageBox.information(
                self._dialog_parent(),
                "No Unknown Images",
                "There are no unknown or inspected images available on disk to evaluate for this model.",
            )
            return

        self.eval_active = True
        self._eval_req_id += 1
        req_id = self._eval_req_id
        self._set_busy_state(True, mode="eval")
        self.progress_bar.setValue(0)
        self.tabs.setCurrentIndex(2)

        worker = UnknownEvalWorker(
            request_id=req_id,
            model_path=model_path,
            eval_items=eval_items,
            conf_threshold=self.eval_conf_spin.value(),
            parent=self,
        )
        self._eval_worker = worker
        self._active_workers.add(worker)
        worker.log.connect(self.append_log)
        worker.progress.connect(self.progress_bar.setValue)
        worker.eval_done.connect(self._on_unknown_eval_done)
        worker.eval_error.connect(self._on_unknown_eval_error)
        worker.finished.connect(lambda *_, w=worker: self._cleanup_worker(w))
        worker.start()

    def _on_unknown_eval_done(self, req_id: int, report: dict):
        if req_id != self._eval_req_id:
            return
        self.eval_active = False
        self._set_busy_state(False)
        self._on_eval_report_ready(report)
        self._prompt_delete_unknown_images(report)

    def _on_unknown_eval_error(self, req_id: int, err: str):
        if req_id != self._eval_req_id:
            return
        self.eval_active = False
        self._set_busy_state(False)
        QMessageBox.critical(self._dialog_parent(), "Evaluation Error", err)

    def _on_eval_report_ready(self, report: dict):
        self._last_eval_report = report
        status = report.get("status", "single_test")
        is_blocked = report.get("deployed") is False
        banner_colors = {
            "improved": ("#16a34a", "rgba(22, 163, 74, 0.14)"),
            "warning_escape": ("#dc2626", "rgba(220, 38, 38, 0.14)"),
            "regressed": ("#dc2626", "rgba(220, 38, 38, 0.14)"),
            "neutral": ("#d97706", "rgba(217, 119, 6, 0.14)"),
            "single_test": ("#0284c7", "rgba(2, 132, 199, 0.14)"),
        }
        fg, bg = (
            ("#dc2626", "rgba(220, 38, 38, 0.14)")
            if is_blocked
            else banner_colors.get(status, banner_colors["single_test"])
        )
        verdict_txt = report.get("verdict_text", "")
        if is_blocked:
            verdict_txt = f"⛔ DEPLOYMENT BLOCKED (Old weights kept) — {verdict_txt}"
        self.eval_banner_lbl.setText(verdict_txt)
        self.eval_banner_lbl.setStyleSheet(
            f"QLabel {{ color: {fg}; background-color: {bg}; border: 1px solid {fg}; border-radius: 6px; padding: 8px 12px; font-size: 13px; }}"
        )

        if hasattr(self, "force_deploy_btn"):
            can_force = (
                report.get("mode") == "before_after"
                and is_blocked
                and os.path.isfile(report.get("candidate_pt") or "")
            )
            self.force_deploy_btn.setVisible(can_force)
            self.force_deploy_btn.setEnabled(
                can_force and not (self.training_active or self.copy_active or self.eval_active)
            )

        total = report.get("total", 0)
        after_unk = report.get("after_unknown", 0)
        if report.get("mode") == "before_after":
            before_unk = report.get("before_unknown", 0)
            red_pct = report.get("unknown_reduction_pct", 0.0)
            self.kpi_unknown_lbl.setText(
                f"{before_unk} → {after_unk} / {total} ({-red_pct:+.1f}%)"
            )
            if report.get("unseen_total", 0) > 0:
                ub = report.get("unseen_before_unknown", 0)
                ua = report.get("unseen_after_unknown", 0)
                ut = report.get("unseen_total", 0)
                ured = report.get("unseen_reduction_pct", 0.0)
                self.kpi_unseen_lbl.setText(f"{ub} → {ua} / {ut} ({-ured:+.1f}%)")
            else:
                self.kpi_unseen_lbl.setText("0 unseen images")
            b_conf = (report.get("before_avg_conf") or 0.0) * 100.0
            a_conf = (report.get("after_avg_conf") or 0.0) * 100.0
            self.kpi_conf_lbl.setText(f"{b_conf:.1f}% → {a_conf:.1f}%")
        else:
            self.kpi_unknown_lbl.setText(f"{after_unk} / {total} Unknown")
            if report.get("unseen_total", 0) > 0:
                ua = report.get("unseen_after_unknown", 0)
                ut = report.get("unseen_total", 0)
                self.kpi_unseen_lbl.setText(f"{ua} / {ut} Unknown")
            else:
                self.kpi_unseen_lbl.setText("0 unseen images")
            a_conf = (report.get("after_avg_conf") or 0.0) * 100.0
            self.kpi_conf_lbl.setText(f"{a_conf:.1f}%")

        insp_tot = report.get("inspected_total", 0)
        if insp_tot > 0:
            insp_ok = report.get("inspected_correct", 0)
            esc = report.get("escape_risk_count", 0)
            esc_txt = f" | 🚨 {esc} escape!" if esc > 0 else ""
            self.kpi_acc_lbl.setText(f"{insp_ok} / {insp_tot} match{esc_txt}")
        else:
            self.kpi_acc_lbl.setText("No inspected samples")

        self._render_eval_table()

    def _render_eval_table(self):
        report = self._last_eval_report
        if not report:
            self.eval_table.setRowCount(0)
            return
        flt = self.eval_filter_combo.currentData() or "ALL"
        rows = []
        for r in report.get("rows", []):
            ok_key = r.get("outcome_key", "")
            if flt == "resolved" and ok_key != "resolved":
                continue
            elif flt == "still_unknown" and ok_key != "still_unknown":
                continue
            elif flt == "problem" and ok_key not in ("escape_risk", "mismatch", "regressed"):
                continue
            elif flt == "unseen" and r.get("group") != "unseen":
                continue
            elif flt == "inspected" and r.get("group") != "inspected":
                continue
            elif flt == "regression" and r.get("group") != "regression":
                continue
            rows.append(r)

        def _fmt_pred(pred: Optional[str], raw_cls: Optional[str], conf: Optional[float]) -> str:
            if pred is None or conf is None:
                return "—"
            if pred == "unknown":
                hint = f" [{raw_cls}]" if raw_cls and raw_cls != "unknown" else ""
                return f"UNKNOWN{hint} ({conf * 100:.1f}%)"
            return f"{pred.upper()} ({conf * 100:.1f}%)"

        self.eval_table.setSortingEnabled(False)
        self.eval_table.setRowCount(len(rows))
        for idx, r in enumerate(rows):
            img_item = QTableWidgetItem(r.get("filename", ""))
            img_item.setData(Qt.UserRole, r.get("path", ""))
            img_item.setToolTip(r.get("path", ""))

            src_txt = r.get("source_label", "")
            if r.get("expected"):
                src_txt += f" ({r['expected'].upper()})"
            src_item = QTableWidgetItem(src_txt)
            def_item = QTableWidgetItem(f"{r.get('defect', '')} ({r.get('crd', '-')})")
            bef_item = QTableWidgetItem(
                _fmt_pred(r.get("before_pred"), r.get("before_raw"), r.get("before_conf"))
            )
            aft_item = QTableWidgetItem(
                _fmt_pred(r.get("after_pred"), r.get("after_raw"), r.get("after_conf"))
            )
            cd = r.get("conf_delta")
            delta_item = QTableWidgetItem(f"{cd * 100:+.1f}%" if cd is not None else "—")
            delta_item.setTextAlignment(Qt.AlignCenter)

            out_item = QTableWidgetItem(r.get("outcome_label", ""))
            ok_key = r.get("outcome_key", "")
            if ok_key in ("escape_risk", "mismatch", "regressed"):
                out_item.setForeground(QColor("#dc2626"))
            elif ok_key == "resolved":
                out_item.setForeground(QColor("#16a34a"))
            elif ok_key == "still_unknown":
                out_item.setForeground(QColor("#d97706"))

            for col_i, cell in enumerate(
                (img_item, src_item, def_item, bef_item, aft_item, delta_item, out_item)
            ):
                self.eval_table.setItem(idx, col_i, cell)
        self.eval_table.setSortingEnabled(True)

    def _open_eval_table_item(self, item: QTableWidgetItem):
        row = item.row()
        img_item = self.eval_table.item(row, 0)
        p = img_item.data(Qt.UserRole) if img_item else ""
        if isinstance(p, str) and os.path.isfile(p):
            try:
                os.startfile(p)
            except Exception:
                pass

    def _delete_unknown_images(self, paths_to_delete: list, unknown_dirs: list) -> int:
        """Delete selected Unknown_Collection image files and refresh UI state."""
        norm_unknown_roots = [
            self._norm_path_key(d).rstrip("\\/") + os.sep
            for d in (unknown_dirs or [])
            if d
        ]
        target_keys = {self._norm_path_key(p) for p in paths_to_delete if p}
        expanded_paths = []
        seen_paths = set()

        def _add_if_unknown(p: str):
            if not p:
                return
            nk = self._norm_path_key(p)
            if nk in seen_paths:
                return
            if norm_unknown_roots and not any(
                nk.startswith(r) or nk == r.rstrip("\\/") for r in norm_unknown_roots
            ):
                return
            seen_paths.add(nk)
            expanded_paths.append((nk, p))

        for it in self.current_items:
            all_p = it.get("all_paths") or [it["primary_path"]]
            if any(self._norm_path_key(p) in target_keys for p in all_p):
                for p in all_p:
                    _add_if_unknown(p)

        for p in paths_to_delete:
            _add_if_unknown(p)

        deleted_keys = set()
        deleted_cnt = 0
        for nk, p in expanded_paths:
            if os.path.isfile(p):
                try:
                    os.remove(p)
                    deleted_keys.add(nk)
                    deleted_cnt += 1
                except Exception as exc:
                    self.append_log(f"⚠️  Could not delete {p}: {exc}")
            else:
                deleted_keys.add(nk)

        for u_dir in unknown_dirs or []:
            if os.path.isdir(u_dir) and count_images_recursive(u_dir) == 0:
                try:
                    safe_rmtree(u_dir)
                except Exception:
                    pass

        remaining = []
        for it in self.current_items:
            p = it["primary_path"]
            nk = self._norm_path_key(p)
            if nk in deleted_keys or not os.path.isfile(p):
                self._verdict_memory.pop(nk, None)
                self.thumb_cache.pop(p, None)
                self._preview_pix_cache.pop(p, None)
                continue
            remaining.append(it)

        self.current_items = remaining
        self.items_by_path = {it["primary_path"]: it for it in self.current_items}
        self._rebuild_defect_filters()
        self._apply_image_filters()
        self._update_summary_badges()
        self.refresh_models_list(force_reload_current=False)
        self.append_log(
            f"Deleted {deleted_cnt} unknown image(s) from Unknown_Collection."
        )
        return deleted_cnt

    def _prompt_delete_unknown_images(self, report: Optional[dict]):
        """After evaluation, ask user whether to delete or keep Unknown_Collection images."""
        if not self.current_model_info:
            return
        model_name = self.current_model_info.get("model_name", "")
        unknown_dirs = list(self.current_model_info.get("unknown_dirs", []))

        all_unknown_files = []
        seen_all = set()
        for u_dir in unknown_dirs:
            if not u_dir or not os.path.isdir(u_dir):
                continue
            for root, _, files in os.walk(u_dir):
                for fn in files:
                    if fn.lower().endswith(IMG_EXT):
                        fp = os.path.join(root, fn)
                        nk = self._norm_path_key(fp)
                        if nk not in seen_all:
                            seen_all.add(nk)
                            all_unknown_files.append(fp)

        if not all_unknown_files:
            return

        inspected_unknown_files = []
        seen_insp = set()
        for it in self.current_items:
            if it.get("copied_verdict") in ("falsecall", "truecall"):
                for p in it.get("all_paths", [it["primary_path"]]):
                    if os.path.isfile(p):
                        nk = self._norm_path_key(p)
                        if nk in seen_all and nk not in seen_insp:
                            seen_insp.add(nk)
                            inspected_unknown_files.append(p)

        verdict_line = (
            f"\n{report.get('verdict_text', '')}\n"
            if report and report.get("verdict_text")
            else ""
        )
        copied_note = (
            f"\nCopied to Active Learning: {len(inspected_unknown_files)} image(s)"
            if inspected_unknown_files
            else ""
        )

        box = QMessageBox(self._dialog_parent())
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Delete Unknown Images?")
        box.setText(
            f"Unknown Test & Evaluation finished for '{model_name}'.{verdict_line}\n"
            f"Unknown_Collection remaining: {len(all_unknown_files)} image(s){copied_note}\n\n"
            "Do you want to delete the unknown images from Unknown_Collection or keep them?"
        )

        btn_del_insp = None
        if 0 < len(inspected_unknown_files) < len(all_unknown_files):
            btn_del_insp = box.addButton(
                f"Delete Inspected Only ({len(inspected_unknown_files)})",
                QMessageBox.ActionRole,
            )
            btn_del_all = box.addButton(
                f"Delete All Unknowns ({len(all_unknown_files)})",
                QMessageBox.DestructiveRole,
            )
        else:
            btn_del_all = box.addButton(
                f"Delete Unknown Images ({len(all_unknown_files)})",
                QMessageBox.DestructiveRole,
            )
        btn_keep = box.addButton("Keep Images", QMessageBox.RejectRole)
        box.setDefaultButton(btn_keep)
        box.setEscapeButton(btn_keep)
        box.exec_()

        clicked = box.clickedButton()
        if clicked == btn_del_all:
            self._delete_unknown_images(all_unknown_files, unknown_dirs)
        elif btn_del_insp is not None and clicked == btn_del_insp:
            self._delete_unknown_images(inspected_unknown_files, unknown_dirs)
        else:
            self.append_log("Kept unknown images in Unknown_Collection.")

    # ── Copy Inspected Images Action ───────────────────────────────────────
    def _copy_inspected_to_data(self):
        if self.training_active or self.copy_active or self.eval_active:
            return
        if not self.current_model_info:
            QMessageBox.information(
                self._dialog_parent(),
                "No Model Selected",
                "Please select a model from the list first.",
            )
            return

        to_copy = [
            it
            for it in self.current_items
            if it["verdict"] in ("falsecall", "truecall")
            and it.get("copied_verdict") != it["verdict"]
        ]
        if not to_copy:
            fc_cnt = sum(1 for it in self.current_items if it["verdict"] == "falsecall")
            tc_cnt = sum(1 for it in self.current_items if it["verdict"] == "truecall")
            skipped_cnt = sum(1 for it in self.current_items if it["verdict"] == "skip")
            already_copied_cnt = sum(
                1
                for it in self.current_items
                if it["verdict"] in ("falsecall", "truecall")
                and it.get("copied_verdict") == it["verdict"]
            )
            if skipped_cnt > 0 and fc_cnt == 0 and tc_cnt == 0:
                msg = (
                    f"{skipped_cnt} image(s) are marked as Skip and are excluded from copying.\n\n"
                    "Mark at least one image as False Call or True Call before copying."
                )
            elif already_copied_cnt > 0:
                msg = (
                    f"All {already_copied_cnt} marked image(s) have already been copied "
                    "to the retraining data folder."
                )
            else:
                msg = "Mark unknown images as False Call or True Call first before copying."
            QMessageBox.information(self._dialog_parent(), "Nothing to Copy", msg)
            return

        self.copy_active = True
        self._set_busy_state(True, mode="copy")
        self.progress_bar.setValue(0)
        self.tabs.setCurrentIndex(1)

        worker = CopyInspectedWorker(
            model_name=self.current_model_info["model_name"],
            items=to_copy,
            data_root=self.data_root_edit.text().strip() or self.cfg["active_learning_dir"],
            local_mirror_root=self.cfg["local_training_data_dir"],
            mirror_local=self.mirror_local_cb.isChecked(),
            remove_from_unknown=False,
            unknown_dirs=self.current_model_info.get("unknown_dirs", []),
            parent=self,
        )
        self.copy_worker = worker
        self._active_workers.add(worker)
        worker.log.connect(self.append_log)
        worker.progress.connect(self.progress_bar.setValue)
        worker.finished.connect(self._on_copy_finished)
        worker.finished.connect(lambda *_, w=worker: self._cleanup_worker(w))
        worker.start()

    def _on_copy_finished(self, ok: bool, res: dict):
        self.copy_active = False
        self._set_busy_state(False)
        if not ok:
            QMessageBox.critical(
                self._dialog_parent(), "Copy Failed", res.get("error", "Unknown error")
            )
            return

        copied_items = res.get("copied_items", [])
        dest_map = res.get("copied_dest_map", {})
        seen_copied = {self._norm_path_key(x.get("path", "")) for x in self._session_copied_items}
        for cit in copied_items:
            src_p = cit.get("primary_path", "")
            dest_p = dest_map.get(src_p, src_p)
            nk = self._norm_path_key(dest_p)
            if dest_p and nk not in seen_copied:
                seen_copied.add(nk)
                self._session_copied_items.append(
                    {
                        "path": dest_p,
                        "filename": cit.get("filename", os.path.basename(dest_p)),
                        "defect": cit.get("defect", "Unclassified"),
                        "crd": cit.get("crd", "-"),
                        "expected": cit.get("verdict"),
                    }
                )
        self._on_worker_copy_synced(copied_items)
        self._refresh_active_learning_pool_label()
        QMessageBox.information(
            self._dialog_parent(),
            "Copy Complete",
            f"Copied inspected images to retraining data folders:\n\n"
            f"False Call: {res.get('copied_fc', 0)}\n"
            f"True Call: {res.get('copied_tc', 0)}\n"
            f"Folder: {os.path.dirname(res.get('fc_dir', ''))}",
        )
        self.refresh_models_list(force_reload_current=False)

    def _on_worker_copy_synced(self, copied_items: list):
        copied_paths = {it["primary_path"]: it["verdict"] for it in copied_items}
        remaining = []
        for it in self.current_items:
            p = it["primary_path"]
            if p in copied_paths:
                it["copied_verdict"] = copied_paths[p]
            if not os.path.isfile(p):
                self._verdict_memory.pop(self._norm_path_key(p), None)
                self.thumb_cache.pop(p, None)
                self._preview_pix_cache.pop(p, None)
                continue
            remaining.append(it)
        self.current_items = remaining
        self.items_by_path = {it["primary_path"]: it for it in self.current_items}
        self._rebuild_defect_filters()
        self._apply_image_filters()
        self._update_summary_badges()
        self._refresh_active_learning_pool_label()
        if self._selected_preview_item:
            self._update_preview_verdict_label(self._selected_preview_item)

    # ── Fine-Tune Start / Stop ─────────────────────────────────────────────
    def _validate(self):
        if not self.current_model_info:
            return False, "Please select a model from the 'Choose Model' list."
        src_pt = self.model_path_edit.text().strip()
        if not src_pt or not os.path.isfile(src_pt):
            return False, f"Base model (.pt) file not found:\n{src_pt or '(empty)'}"
        data_root = self.data_root_edit.text().strip()
        if not data_root:
            return False, "Please specify a Retraining Data Root folder."
        return True, ""

    def _start(self):
        if self.training_active or self.copy_active or self.eval_active:
            return
        ok, reason = self._validate()
        if not ok:
            QMessageBox.warning(self._dialog_parent(), "Cannot Fine-Tune", reason)
            return

        model_name = self.current_model_info["model_name"]
        eval_items = self._collect_eval_items_for_current_model()
        conf_threshold = self.eval_conf_spin.value()
        config = {
            "model_name": model_name,
            "model_path": self.model_path_edit.text().strip(),
            "data_root": self.data_root_edit.text().strip(),
            "local_training_data_dir": self.cfg["local_training_data_dir"],
            "mirror_local": self.mirror_local_cb.isChecked(),
            "remove_from_unknown": False,
            "include_historical": True,
            "auto_balance": True,
            "unknown_dirs": self.current_model_info.get("unknown_dirs", []),
            "inspected_items": [dict(it) for it in self.current_items],
            "eval_items": eval_items,
            "confidence_threshold": conf_threshold,
            "good_sample_dir": self.cfg["good_sample_dir"],
            "project_learning_paths": self.cfg["project_learning_paths"],
            "training_archive_dir": (
                self.archive_dir_edit.text().strip()
                or self.cfg["training_archive_dir"]
            ),
            "max_images_per_crd": int(
                self.cfg.get("max_images_per_crd", DEFAULT_MAX_IMAGES_PER_CRD)
            ),
            "network_weights_dir": self.net_weights_edit.text().strip(),
            "local_weights_dir": self.local_weights_edit.text().strip(),
            "cache_weights_dir": self.cfg["cache_weights_dir"],
            "training_metrics_dir": self.cfg["training_metrics_dir"],
            "runs_dir": self.cfg["runs_dir"],
            "temp_dataset_root": self.cfg["temp_dataset_root"],
            "epochs": self.epochs_spin.value(),
            "lr": self.lr_spin.value(),
            "freeze": self.freeze_spin.value(),
            "patience": int(self.cfg.get("patience", 8)),
        }

        self._last_eval_report = None
        self.training_active = True
        self.tabs.setCurrentIndex(1)
        self._set_busy_state(True, mode="train")
        self.start_btn.setProperty("status", "running")
        self.stop_btn.setProperty("status", "idle")
        self._refresh_btn_styles()
        self.progress_bar.setValue(0)
        self.log_text.clear()
        self.blink_timer.start(500)

        self.worker = FineTuneWorker(config, self.signals)
        self.worker.start()

    def _stop(self):
        if self.worker and self.training_active:
            self.worker.stop()
            self.append_log("🛑 Stop command sent. Halting after current epoch...")
            self.stop_btn.setEnabled(False)
            self.stop_btn.setProperty("status", "stopped")
            self._refresh_btn_styles()
            self.blink_timer.stop()
            self.status_indicator.setText("⚪ OFFLINE")

    def on_finished(self, success: bool, msg: str):
        self.training_active = False
        self.blink_timer.stop()
        self._set_busy_state(False)
        self.start_btn.setProperty("status", "idle")

        if msg == "Cancelled by user.":
            self.stop_btn.setProperty("status", "stopped")
            self._refresh_btn_styles()
            QMessageBox.warning(
                self._dialog_parent(), "Stopped", "Fine-Tuning was cancelled by the user."
            )
            return

        self.stop_btn.setProperty("status", "idle")
        self._refresh_btn_styles()

        if success:
            parts = msg.split("|")
            m_name = parts[0]
            state = parts[1] if len(parts) > 1 else "DEPLOYED"
            if state == "BLOCKED":
                cand_pt = parts[2] if len(parts) > 2 else ""
                reasons_str = parts[3] if len(parts) > 3 else ""
                reasons_fmt = "\n".join(
                    f"• {r.strip()}" for r in reasons_str.split(";") if r.strip()
                )
                self._update_weights_status_lbl()
                self.tabs.setCurrentIndex(2)
                QMessageBox.warning(
                    self._dialog_parent(),
                    "Fine-Tuning Complete — Deployment Blocked",
                    f"Model '{m_name}' finished fine-tuning, but automatic deployment was BLOCKED "
                    f"so your existing production weights were preserved.\n\n"
                    f"Reasons:\n{reasons_fmt or '• Failed pre-deployment checks.'}\n\n"
                    f"Candidate weights saved at:\n{cand_pt}\n\n"
                    "Review the Evaluation tab (you may still click 'Deploy Candidate Anyway' if desired).",
                )
            else:
                if state == "DEPLOYED":
                    backup_pt = parts[2] if len(parts) > 2 else ""
                    locs_list = [p for p in parts[3:] if p]
                else:
                    backup_pt = ""
                    locs_list = [p for p in parts[1:] if p]
                locs = "\n".join(f"• {p}" for p in locs_list)
                bk_info = f"\n\nBackup of previous weights:\n• {backup_pt}" if backup_pt else ""
                self._update_weights_status_lbl()
                self.refresh_models_list(force_reload_current=False)
                eval_summary = ""
                if self._last_eval_report:
                    eval_summary = f"\n\nUnknown Test Result:\n{self._last_eval_report.get('verdict_text', '')}"
                    self.tabs.setCurrentIndex(2)
                QMessageBox.information(
                    self._dialog_parent(),
                    "Fine-Tuning Complete",
                    f"Model '{m_name}' fine-tuned and weights replaced!\n\n{locs}{bk_info}{eval_summary}",
                )
                if self._last_eval_report:
                    self._prompt_delete_unknown_images(self._last_eval_report)
        else:
            QMessageBox.critical(self._dialog_parent(), "Fine-Tuning Failed", msg)

    def reset_session(self):
        """Clear session logs, reset progress, and refresh model list."""
        if self.training_active or self.copy_active or self.eval_active:
            return
        self.log_text.clear()
        self.progress_bar.setValue(0)
        self.model_search_edit.clear()
        self.img_search_edit.clear()
        self.status_filter_combo.setCurrentIndex(0)
        self.models_table.clearSelection()
        self.current_model_info = None
        self.models_by_key.clear()
        self.current_items = []
        self.items_by_path.clear()
        self.filtered_items = []
        self._verdict_memory.clear()
        self._session_copied_items.clear()
        self.thumb_cache.clear()
        self._preview_pix_cache.clear()
        self.gallery_list.clear()
        self.item_widgets.clear()
        self.pool_al_lbl.setText("—")
        self.pool_zip_lbl.setText("—")
        self.pool_zip_lbl.setToolTip("")
        self.pool_gt_lbl.setText("—")
        self.pool_pl_lbl.setText("—")
        self._clear_eval_tab()
        self._rebuild_defect_filters()
        self._clear_preview_panel()
        self._update_summary_badges()
        self._update_gallery_stats()
        self._update_data_dest_preview()
        self._update_weights_status_lbl()
        self.refresh_models_list()

    def shutdown_workers(self):
        """Stop thumbnail/scan QThreads gracefully before Qt teardown."""
        app = QApplication.instance()
        if app is not None and self._focus_connected:
            try:
                app.focusChanged.disconnect(self._on_focus_changed)
            except (RuntimeError, TypeError):
                pass
            self._focus_connected = False

        if _is_qthread_running(self._thumb_worker):
            try:
                self._thumb_worker.stop()
            except RuntimeError:
                pass
        if _is_qthread_running(self._eval_worker):
            try:
                self._eval_worker.stop()
            except RuntimeError:
                pass
        self._thumb_worker = None
        self.copy_worker = None
        self._eval_worker = None

        if self.worker and self.training_active:
            self.worker.stop()

        for w in list(self._active_workers):
            try:
                if hasattr(w, "stop"):
                    w.stop()
                if _is_qthread_running(w):
                    w.wait(3000)
            except RuntimeError:
                pass
            except Exception:
                pass
            finally:
                self._active_workers.discard(w)

    def closeEvent(self, event):
        self.shutdown_workers()
        super().closeEvent(event)

    def append_log(self, msg: str):
        self.log_text.append(msg)

    def toggle_blink(self):
        self.blink_state = not self.blink_state
        color = "#10b981" if self.blink_state else "#064e3b"
        self.status_indicator.setStyleSheet(f"color: {color};")

    def _refresh_btn_styles(self):
        for btn in (self.start_btn, self.stop_btn):
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    # ── Themes (Light & Night Mode) ────────────────────────────────────────
    def apply_theme_from_config(self):
        cfg = load_runtime_config()
        if "Night" in cfg.get("theme", "Light Mode"):
            self.apply_dark_theme()
        else:
            self.apply_light_theme()

    def apply_light_theme(self):
        self._apply_palette(
            bg="#f1f5f9",
            card="#ffffff",
            sub_card="#f8fafc",
            text="#0f172a",
            muted="#475569",
            border="#cbd5e1",
            accent="#1e3a8a",
            input_bg="#ffffff",
            chip_bg="#e2e8f0",
            chip_checked_bg="#1d4ed8",
            chip_checked_fg="#ffffff",
        )

    def apply_dark_theme(self):
        self._apply_palette(
            bg="#0b0f19",
            card="#0f172a",
            sub_card="#111c33",
            text="#f8fafc",
            muted="#94a3b8",
            border="#1e293b",
            accent="#38bdf8",
            input_bg="#070a13",
            chip_bg="#1e293b",
            chip_checked_bg="#0284c7",
            chip_checked_fg="#ffffff",
        )

    def _apply_palette(
        self,
        bg: str,
        card: str,
        sub_card: str,
        text: str,
        muted: str,
        border: str,
        accent: str,
        input_bg: str,
        chip_bg: str,
        chip_checked_bg: str,
        chip_checked_fg: str,
    ):
        css = f"""
            QMainWindow, QWidget {{
                background-color: {bg};
                color: {text};
                font-family: 'Segoe UI', sans-serif;
                font-size: 13px;
            }}
            QFrame#controlFrame, QGroupBox {{
                background-color: {card};
                border: 1px solid {border};
                border-radius: 6px;
            }}
            QFrame#subCardFrame {{
                background-color: {sub_card};
                border: 1px solid {border};
                border-radius: 6px;
            }}
            QGroupBox {{
                font-size: 13px;
                font-weight: bold;
                color: {accent};
                margin-top: 14px;
                padding: 14px 10px 10px 10px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 6px;
                left: 10px;
            }}
            QLabel {{ background: transparent; color: {text}; font-size: 13px; }}
            QLabel#mutedLabel, QLabel#summaryBadge {{ color: {muted}; font-size: 12px; }}
            QLabel#previewBox, QGraphicsView#previewBox {{
                background-color: {input_bg};
                border: 1px solid {border};
                border-radius: 6px;
                color: {muted};
                font-size: 13px;
            }}
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit {{
                background-color: {input_bg};
                color: {text};
                border: 1px solid {border};
                border-radius: 4px;
                padding: 5px;
                font-size: 13px;
            }}
            QTableWidget, QListWidget {{
                background-color: {input_bg};
                color: {text};
                border: 1px solid {border};
                border-radius: 4px;
                alternate-background-color: {sub_card};
                font-size: 12px;
            }}
            QHeaderView::section {{
                background-color: {card};
                color: {accent};
                border: 1px solid {border};
                padding: 6px;
                font-size: 12px;
                font-weight: bold;
            }}
            QPushButton {{
                background-color: {card};
                color: {text};
                border: 1px solid {border};
                border-radius: 4px;
                padding: 6px 12px;
                font-size: 13px;
                font-weight: bold;
            }}
            QPushButton:hover {{ border-color: {accent}; }}
            QPushButton#startButton {{
                background-color: #1d4ed8; color: #ffffff; border: 1px solid #1e40af;
            }}
            QPushButton#startButton:hover {{ background-color: #1e40af; }}
            QPushButton#startButton:disabled {{
                background-color: {border}; color: {muted}; border-color: {border};
            }}
            QPushButton#copyDataButton {{
                background-color: #0d9488; color: #ffffff; border: 1px solid #0f766e;
            }}
            QPushButton#copyDataButton:hover {{ background-color: #0f766e; }}
            QPushButton#copyDataButton:disabled {{
                background-color: {border}; color: {muted}; border-color: {border};
            }}
            QPushButton#stopButton {{
                background-color: #dc2626; color: #ffffff; border: 1px solid #b91c1c;
            }}
            QPushButton#stopButton:hover {{ background-color: #b91c1c; }}
            QPushButton#stopButton:disabled {{
                background-color: {border}; color: {muted}; border-color: {border};
            }}
            QPushButton#fcButton {{
                background-color: #16a34a; color: #ffffff; border: 1px solid #15803d;
            }}
            QPushButton#fcButton:hover {{ background-color: #15803d; }}
            QPushButton#tcButton {{
                background-color: #dc2626; color: #ffffff; border: 1px solid #b91c1c;
            }}
            QPushButton#tcButton:hover {{ background-color: #b91c1c; }}
            QPushButton#defectChip {{
                background-color: {chip_bg};
                color: {text};
                border: 1px solid {border};
                border-radius: 14px;
                padding: 5px 13px;
                font-size: 12px;
                font-weight: normal;
            }}
            QPushButton#defectChip:checked {{
                background-color: {chip_checked_bg};
                color: {chip_checked_fg};
                border-color: {chip_checked_bg};
                font-weight: bold;
            }}
            QTabWidget::pane {{
                border: 1px solid {border};
                border-radius: 6px;
                background-color: {card};
            }}
            QTabBar::tab {{
                background-color: {chip_bg};
                color: {muted};
                border: 1px solid {border};
                padding: 8px 16px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                margin-right: 4px;
                font-size: 13px;
                font-weight: bold;
            }}
            QTabBar::tab:selected {{
                background-color: {card};
                color: {accent};
                border-bottom-color: {card};
            }}
            QProgressBar {{
                background-color: {chip_bg};
                color: {text};
                border: 1px solid {border};
                border-radius: 4px;
                text-align: center;
                font-size: 12px;
                font-weight: bold;
            }}
            QProgressBar::chunk {{
                background-color: #10b981;
                border-radius: 4px;
            }}
            QCheckBox {{ background: transparent; color: {text}; spacing: 6px; font-size: 13px; }}
            QScrollArea, QWidget#chipsContainer {{ background: transparent; }}
        """
        self.setStyleSheet(css)
        if hasattr(self, "_root_widget"):
            self._root_widget.setStyleSheet(css)
        is_dark = bg.lower() == "#0b0f19"
        box_border = "#94a3b8" if is_dark else "#475569"
        card_border = "#334155" if is_dark else "#94a3b8"
        for cb in getattr(self, "_styled_checkboxes", ()):
            cb.set_theme_colors(
                text=text,
                card_bg=sub_card,
                card_border=card_border,
                box_bg=input_bg,
                box_border=box_border,
                accent=chip_checked_bg,
            )


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    w = FineTuneUI()
    w.show()
    sys.exit(app.exec_())
