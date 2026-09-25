"""
good_image_learning.py
======================
Good Image Learning – Engineering View Page
Scans the Good Template Learning network folder and displays
per-model completion status for YOLO training readiness.

Network output root:
    \\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning

Structure read/written:
    <root>\<Model Name>\False Call\<SN>_<component_image>.jpg

Target: 10 unique PASS serial numbers per model.
"""

from __future__ import annotations

import csv
import os
import re
import shutil
import socket
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

# pyrefly: ignore [missing-import]
from PyQt5.QtCore import Qt, QObject, QTimer, pyqtSignal, pyqtSlot, QSize

# pyrefly: ignore [missing-import]
from PyQt5.QtGui import QFont, QColor

# pyrefly: ignore [missing-import]
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QFrame, QGroupBox, QGridLayout, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QTextEdit, QLineEdit,
    QComboBox, QSplitter, QProgressBar, QMessageBox, QFileDialog,
    QSizePolicy, QScrollArea,
)

# ── Network / Config Constants ─────────────────────────────────────────────
GOOD_TEMPLATE_ROOT = Path(
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning"
)
RESULT_CSV = GOOD_TEMPLATE_ROOT / "good_image_learning_result.csv"
FALSE_CALL_FOLDER = "False Call"
BOARD_TARGET = 10  # 10 PASS SN per model = COMPLETE
IMG_EXT = (".jpg", ".jpeg", ".png", ".bmp")

# MES-TIS
MES_TIS_URL = "https://10.121.30.149/MES-TIS/TIS.asmx"
DEFAULT_CUSTOMER = "RESMED"
DEFAULT_DIVISION = "RESMED"

# Config.ini path (same folder as the script/exe)
try:
    import sys

    _base = (
        os.path.dirname(sys.executable)
        if getattr(sys, "frozen", False)
        else os.path.abspath(".")
    )
    CONFIG_FILE = Path(_base) / "Config.ini"
except Exception:
    CONFIG_FILE = Path("Config.ini")

# Source root from Config.ini or fallback
try:
    import configparser as _cp

    _cfg = _cp.ConfigParser()
    _cfg.optionxform = str
    if CONFIG_FILE.exists():
        _cfg.read(CONFIG_FILE, encoding="utf-8")
    CONFIG_SOURCE_ROOT = Path(
        _cfg.get(
            "Directory_Set",
            "SourceFile",
            fallback=r"C:\DashBoards_Python\Good_Sample_AI\AOITITLEIMAGES",
        )
    )
except Exception:
    CONFIG_SOURCE_ROOT = Path(r"C:\DashBoards_Python\Good_Sample_AI\AOITITLEIMAGES")


# ── PyQt Signals ──────────────────────────────────────────────────────────
class GILSignals(QObject):
    log = pyqtSignal(str)  # append to log pane
    progress = pyqtSignal(int)  # 0-100
    status_msg = pyqtSignal(str)  # status bar / header text
    scan_done = pyqtSignal(list)  # list[dict] summary rows
    error = pyqtSignal(str)


# ── Helpers shared with scan logic ────────────────────────────────────────
def safe_name(name: str) -> str:
    name = (name or "").strip()
    name = re.sub(r'[\\/:*?"<>|]', "_", name)
    return re.sub(r"\s+", " ", name).strip() or "UNKNOWN"


def extract_barcode(folder_name: str) -> str:
    m = re.search(r"_Rep\d+_(.+)$", folder_name)
    if not m:
        return ""
    bc = m.group(1).strip()
    bc = re.sub(r"_99999$", "", bc, flags=re.IGNORECASE).strip()
    return bc


def is_invalid_barcode(bc: str) -> bool:
    b = bc.strip().upper()
    if not b or b in ("0", "BARCODE0", "BARCODE"):
        return True
    return b.startswith("BARCODE")


def is_report_folder(folder: Path) -> bool:
    return bool(re.search(r"_Rep\d+_", folder.name, flags=re.IGNORECASE))


def clean_project(name: str) -> str:
    return re.sub(r"Rep\d+$", "", name).strip()


def get_process_step(project: str) -> str:
    p = project.upper()
    if p.endswith("-T"):
        return "AOI TOP"
    if p.endswith("-B"):
        return "AOI BOTTOM"
    return "UNKNOWN"


def get_customer_info(project: str, cfg=None) -> tuple[str, str, str]:
    prefix = ""
    m = re.match(r"^([A-Z0-9]{2})[-_]", project.strip().upper())
    if m:
        prefix = m.group(1)
    if cfg and cfg.has_section("CustomerList"):
        for key, val in cfg.items("CustomerList"):
            if key.strip().upper() == prefix:
                parts = [x.strip() for x in val.split("|")]
                cust = parts[0] if parts else DEFAULT_CUSTOMER
                div = parts[1] if len(parts) > 1 and parts[1] else cust
                return cust, div, prefix
    return DEFAULT_CUSTOMER, DEFAULT_DIVISION, prefix


def format_serial(serial: str, customer: str) -> str:
    s = (serial or "").strip()
    c = (customer or "").upper()
    if c == "LAMRESEARCH":
        return s.replace("_", " ")
    if c == "RESMED":
        return re.sub(r"_NONE$", "", s, flags=re.IGNORECASE).strip()
    return s


# ── MES-TIS SOAP (same as reference) ─────────────────────────────────────
def mes_tis_check(
    serial: str, process_step: str, customer: str, division: str
) -> Optional[str]:
    """Return 'P' for pass, or None / other string for non-pass / error."""
    try:
        import requests, urllib3

        urllib3.disable_warnings()
        body = f"""<?xml version="1.0" encoding="utf-8"?>
<soap12:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
xmlns:xsd="http://www.w3.org/2001/XMLSchema"
xmlns:soap12="http://www.w3.org/2003/05/soap-envelope">
<soap12:Body>
<GetLastTestResult xmlns="http://jabil.com/GMS/MES_TIS">
<SerialNumber>{serial}</SerialNumber>
<CustomerName>{customer}</CustomerName>
<Division>{division}</Division>
<ProcessStep>{process_step}</ProcessStep>
</GetLastTestResult>
</soap12:Body>
</soap12:Envelope>"""
        r = requests.post(
            MES_TIS_URL,
            data=body.encode("utf-8"),
            headers={"Content-Type": "application/soap+xml; charset=utf-8"},
            verify=False,
            timeout=30,
        )
        xml = r.text
        s = xml.find("<TestStatus>")
        e = xml.find("</TestStatus>")
        if s == -1 or e == -1:
            return None
        return xml[s + len("<TestStatus>") : e].strip().upper()
    except Exception:
        return None


# ── Image counting helpers ─────────────────────────────────────────────────
def count_sn_in_false_call(model: str) -> tuple[int, int]:
    """
    Count unique serial numbers and total images in
    GOOD_TEMPLATE_ROOT / model / False Call.
    Returns (sn_count, image_count).
    """
    folder = GOOD_TEMPLATE_ROOT / safe_name(model) / FALSE_CALL_FOLDER
    if not folder.exists():
        return 0, 0
    serials: set[str] = set()
    img_count = 0
    for f in folder.iterdir():
        if f.is_file() and f.suffix.lower() in IMG_EXT:
            img_count += 1
            # filename pattern: <SN>_<original_name>.jpg
            # SN is everything before the first underscore that matches a source component name
            # We just grab everything before the first '_' occurrence after a known SN pattern
            # Simple heuristic: SN = prefix before "_D_" or "_B_" or split by first underscore
            # that is not immediately followed by a digit (component prefix)
            parts = f.stem.split("_", 1)
            if parts:
                serials.add(parts[0])
    return len(serials), img_count


def read_sn_list_in_false_call(model: str) -> list[str]:
    """Return sorted list of unique serial numbers found in False Call folder."""
    folder = GOOD_TEMPLATE_ROOT / safe_name(model) / FALSE_CALL_FOLDER
    if not folder.exists():
        return []
    serials: set[str] = set()
    for f in folder.iterdir():
        if f.is_file() and f.suffix.lower() in IMG_EXT:
            parts = f.stem.split("_", 1)
            if parts:
                serials.add(parts[0])
    return sorted(serials)


# ── Scan Worker Thread ─────────────────────────────────────────────────────
class ScanWorker(threading.Thread):
    """
    Background thread: walks source AOI folders, checks MES-TIS,
    copies PASS board component images to Good Template Learning network folder.
    Non-PASS boards are skipped (no True Fail folder).
    """

    def __init__(
        self,
        signals: GILSignals,
        source_root: str,
        machine: str,
        year: str,
        project_filter: str,
    ):
        super().__init__(daemon=True)
        self.signals = signals
        self.source_root = Path(source_root)
        self.machine = machine.strip()
        self.year = year.strip()
        self.project_filter = project_filter.strip().upper()
        self._stopped = False

        # Load Config.ini for customer mapping
        try:
            import configparser

            self._cfg = configparser.ConfigParser()
            self._cfg.optionxform = str
            if CONFIG_FILE.exists():
                self._cfg.read(CONFIG_FILE, encoding="utf-8")
        except Exception:
            self._cfg = None

    def stop(self):
        self._stopped = True

    def log(self, msg: str):
        self.signals.log.emit(msg)

    def status(self, msg: str):
        self.signals.status_msg.emit(msg)

    # ── resolve scan roots ────────────────────────────────────────────────
    def _get_scan_roots(self) -> list[Path]:
        roots = []
        src = self.source_root
        if not src.exists():
            return roots

        if self.machine:
            machines = [src / self.machine]
        else:
            machines = [
                p
                for p in src.iterdir()
                if p.is_dir() and p.name.upper().startswith("MY")
            ]
            if not machines:
                machines = [p for p in src.iterdir() if p.is_dir()]

        for mdir in machines:
            if self.year:
                roots.append(mdir / self.year)
            else:
                if mdir.exists():
                    yrs = [
                        p
                        for p in mdir.iterdir()
                        if p.is_dir() and re.fullmatch(r"20\d{2}", p.name)
                    ]
                    roots.extend(yrs if yrs else [mdir])
                else:
                    roots.append(mdir)
        return roots

    # ── find report folders ───────────────────────────────────────────────
    def _find_report_folders(self, roots: list[Path]) -> list[Path]:
        found = []
        for root in roots:
            if self._stopped:
                break
            for dirpath, dirnames, _ in os.walk(root):
                if self._stopped:
                    break
                cp = Path(dirpath)
                self.status(f"Searching: {cp.name}")
                if is_report_folder(cp):
                    found.append(cp)
                    dirnames[:] = []
        return found

    # ── copy component images ─────────────────────────────────────────────
    def _copy_images(
        self, source_proj_folder: Path, project: str, mes_serial: str
    ) -> int:
        """Copy PASS board images into False Call. Returns count copied."""
        # Find 'component image' subfolder
        comp_folder = None
        exact = f"{project} component image".upper()
        for sub in source_proj_folder.iterdir():
            if sub.is_dir() and sub.name.upper() == exact:
                comp_folder = sub
                break
        if comp_folder is None:
            for sub in source_proj_folder.iterdir():
                if sub.is_dir() and "COMPONENT IMAGE" in sub.name.upper():
                    comp_folder = sub
                    break
        if comp_folder is None:
            self.log(
                f"  ⚠️  No component image folder found in: {source_proj_folder.name}"
            )
            return 0

        dest = GOOD_TEMPLATE_ROOT / safe_name(project) / FALSE_CALL_FOLDER
        dest.mkdir(parents=True, exist_ok=True)

        safe_sn = safe_name(mes_serial)
        copied = 0
        for img in comp_folder.rglob("*"):
            if self._stopped:
                break
            if not img.is_file() or img.suffix.lower() not in IMG_EXT:
                continue
            if img.name.upper().endswith(".TILE.JPG"):
                continue
            out_name = f"{safe_sn}_{safe_name(img.name)}"
            out_file = dest / out_name
            if not out_file.exists():
                try:
                    shutil.copy2(img, out_file)
                    copied += 1
                except Exception as ex:
                    self.log(f"  ⚠️  Copy error {img.name}: {ex}")
        return copied

    # ── main scan loop ────────────────────────────────────────────────────
    def run(self):
        try:
            GOOD_TEMPLATE_ROOT.mkdir(parents=True, exist_ok=True)
            self.log("🔍 Resolving scan roots...")
            roots = self._get_scan_roots()
            existing = [r for r in roots if r.exists()]
            if not existing:
                self.signals.error.emit(f"Scan root not found:\n{self.source_root}")
                return

            self.log(f"📁 Found {len(existing)} scan root(s):")
            for r in existing:
                self.log(f"   {r}")

            self.log("🗂️  Searching for report folders...")
            report_folders = self._find_report_folders(existing)
            # Sort latest modified first
            report_folders.sort(
                key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True
            )
            total = len(report_folders)
            self.log(f"📋 Found {total} report folders")

            if total == 0:
                self.signals.scan_done.emit([])
                return

            # Per-model pass counter to stop at 10
            model_pass_counter: dict[str, int] = {}
            barcode_counter: dict[str, int] = {}
            pass_count = 0
            skip_count = 0

            for idx, parent in enumerate(report_folders):
                if self._stopped:
                    self.log("⏹️  Scan stopped by user.")
                    break

                pct = int(((idx + 1) / total) * 100)
                self.signals.progress.emit(pct)

                barcode = extract_barcode(parent.name)
                if not barcode or is_invalid_barcode(barcode):
                    skip_count += 1
                    continue

                barcode_counter[barcode] = barcode_counter.get(barcode, 0) + 1
                if barcode_counter[barcode] > 10:
                    skip_count += 1
                    continue

                # Find project subfolder
                proj_folder = None
                project = ""
                for sub in parent.iterdir():
                    if sub.is_dir():
                        proj_folder = sub
                        project = clean_project(sub.name)
                        break
                if not proj_folder or not project:
                    skip_count += 1
                    continue

                # Project filter
                if self.project_filter:
                    proj_up = project.upper()
                    if not (
                        proj_up == self.project_filter
                        or proj_up.startswith(self.project_filter)
                        or re.sub(r"-(T|B)$", "", proj_up) == self.project_filter
                    ):
                        continue

                # Check if model already complete
                if model_pass_counter.get(project, 0) >= BOARD_TARGET:
                    continue

                customer, division, _ = get_customer_info(project, self._cfg)
                proc_step = get_process_step(project)
                if proc_step == "UNKNOWN":
                    skip_count += 1
                    continue

                mes_serial = format_serial(barcode, customer)
                self.status(f"MES check: {mes_serial} | {project}")
                self.log(f"[{idx+1}/{total}] Checking MES: {mes_serial} ({proc_step})")

                test_status = mes_tis_check(mes_serial, proc_step, customer, division)
                if test_status == "P":
                    self.log(f"  ✅ PASS → copying images to False Call [{project}]")
                    copied = self._copy_images(proj_folder, project, mes_serial)
                    self.log(f"  📷 Copied {copied} image(s)")
                    model_pass_counter[project] = model_pass_counter.get(project, 0) + 1
                    pass_count += 1
                else:
                    self.log(f"  ⏭️  Skipped (MES={test_status or 'N/A'}) — no copy")
                    skip_count += 1

            self.signals.progress.emit(100)
            self.log(
                f"\n✅ Scan complete. PASS copied: {pass_count} | Skipped: {skip_count}"
            )
            # Build and emit summary from what is now on the network drive
            summary = self._build_summary()
            self.signals.scan_done.emit(summary)

        except Exception as ex:
            self.signals.error.emit(str(ex))

    def _build_summary(self) -> list[dict]:
        """Read the Good Template Learning root and build a model summary."""
        summary = []
        if not GOOD_TEMPLATE_ROOT.exists():
            return summary
        for model_dir in sorted(GOOD_TEMPLATE_ROOT.iterdir()):
            if not model_dir.is_dir():
                continue
            fc = model_dir / FALSE_CALL_FOLDER
            sn_count, img_count = count_sn_in_false_call(model_dir.name)
            serials = read_sn_list_in_false_call(model_dir.name)
            status = "COMPLETE" if sn_count >= BOARD_TARGET else "INCOMPLETE"
            summary.append(
                {
                    "model": model_dir.name,
                    "sn_count": sn_count,
                    "img_count": img_count,
                    "status": status,
                    "serials": serials,
                    "fc_path": str(fc),
                }
            )
        return summary


# ── Read-Only Refresh Worker ───────────────────────────────────────────────
class RefreshWorker(threading.Thread):
    """Lightweight refresh: just reads the network folder, no MES check."""

    def __init__(self, signals: GILSignals):
        super().__init__(daemon=True)
        self.signals = signals

    def run(self):
        try:
            summary = []
            if not GOOD_TEMPLATE_ROOT.exists():
                self.signals.scan_done.emit(summary)
                return
            for model_dir in sorted(GOOD_TEMPLATE_ROOT.iterdir()):
                if not model_dir.is_dir():
                    continue
                fc = model_dir / FALSE_CALL_FOLDER
                sn_count, img_count = count_sn_in_false_call(model_dir.name)
                serials = read_sn_list_in_false_call(model_dir.name)
                status = "COMPLETE" if sn_count >= BOARD_TARGET else "INCOMPLETE"
                summary.append(
                    {
                        "model": model_dir.name,
                        "sn_count": sn_count,
                        "img_count": img_count,
                        "status": status,
                        "serials": serials,
                        "fc_path": str(fc),
                    }
                )
            self.signals.scan_done.emit(summary)
        except Exception as ex:
            self.signals.error.emit(str(ex))


# ── Main UI ────────────────────────────────────────────────────────────────
class GoodImageLearningUI(QMainWindow):
    """
    Good Image Learning – Engineering page.
    Embedded in the main dashboard stacked widget under Engineering View.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Good Image Learning")
        self.resize(1300, 860)

        self._scan_worker: Optional[ScanWorker] = None
        self._refresh_worker: Optional[RefreshWorker] = None
        self._signals = GILSignals()
        self._summary_rows: list[dict] = []

        self._setup_ui()
        self._connect_signals()
        # Auto-refresh on open
        QTimer.singleShot(300, self._do_refresh)

    # ── UI Construction ────────────────────────────────────────────────────
    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        # Keep a direct reference so theme works even when embedded in dashboard
        self._main_content_widget = central
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # ── Header ────────────────────────────────────────────────────────
        header_frame = QFrame()
        header_frame.setObjectName("gilHeader")
        header_layout = QHBoxLayout(header_frame)
        header_layout.setContentsMargins(16, 10, 16, 10)

        # Title removed per user request

        self._status_label = QLabel("Ready")
        self._status_label.setFont(QFont("Segoe UI", 9))
        self._status_label.setStyleSheet("color: #94a3b8;")
        self._status_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        header_layout.addWidget(self._status_label, 1)

        root.addWidget(header_frame)

        # ── KPI Row ───────────────────────────────────────────────────────
        kpi_frame = QFrame()
        kpi_layout = QHBoxLayout(kpi_frame)
        kpi_layout.setContentsMargins(0, 0, 0, 0)
        kpi_layout.setSpacing(10)

        self._kpi_total = self._make_kpi("TOTAL MODELS", "0", "#38bdf8")
        self._kpi_complete = self._make_kpi("COMPLETE", "0", "#10b981")
        self._kpi_incomplete = self._make_kpi("INCOMPLETE", "0", "#ef4444")
        self._kpi_images = self._make_kpi("TOTAL IMAGES", "0", "#a78bfa")
        self._kpi_target = self._make_kpi(
            "TARGET / MODEL", f"{BOARD_TARGET} SN", "#f59e0b"
        )

        for kpi in [
            self._kpi_total,
            self._kpi_complete,
            self._kpi_incomplete,
            self._kpi_images,
            self._kpi_target,
        ]:
            kpi_layout.addWidget(kpi["frame"])

        root.addWidget(kpi_frame)

        # ── Controls ──────────────────────────────────────────────────────
        ctrl_frame = QFrame()
        ctrl_frame.setObjectName("gilCtrlPanel")
        ctrl_layout = QGridLayout(ctrl_frame)
        ctrl_layout.setContentsMargins(12, 10, 12, 10)
        ctrl_layout.setSpacing(8)

        # Source folder
        ctrl_layout.addWidget(QLabel("Source Folder:"), 0, 0)
        self._source_input = QLineEdit(str(CONFIG_SOURCE_ROOT))
        self._source_input.setPlaceholderText("AOI title images root path")
        self._source_input.setMinimumWidth(320)
        ctrl_layout.addWidget(self._source_input, 0, 1)
        browse_btn = QPushButton("Browse")
        browse_btn.setFixedWidth(70)
        browse_btn.clicked.connect(self._browse_source)
        ctrl_layout.addWidget(browse_btn, 0, 2)

        # Machine / Year / Project filter
        ctrl_layout.addWidget(QLabel("Machine:"), 1, 0)
        self._machine_input = QLineEdit()
        self._machine_input.setPlaceholderText("AUTO  (e.g. MY13500066)")
        ctrl_layout.addWidget(self._machine_input, 1, 1)

        ctrl_layout.addWidget(QLabel("Year:"), 1, 3)
        self._year_input = QLineEdit()
        self._year_input.setPlaceholderText("AUTO  (e.g. 2026)")
        self._year_input.setFixedWidth(110)
        ctrl_layout.addWidget(self._year_input, 1, 4)

        ctrl_layout.addWidget(QLabel("Model / Project:"), 0, 3)
        self._project_input = QLineEdit()
        self._project_input.setPlaceholderText("AUTO  (e.g. LM-810-028295)")
        self._project_input.setFixedWidth(230)
        ctrl_layout.addWidget(self._project_input, 0, 4)

        # Buttons
        control_frame2 = QFrame()
        control_frame2.setObjectName("controlFrame")
        control_layout2 = QHBoxLayout(control_frame2)
        control_layout2.setContentsMargins(10, 10, 10, 10)
        control_layout2.setSpacing(10)

        self._scan_btn = QPushButton("Start")
        self._scan_btn.setObjectName("startButton")
        self._scan_btn.setMinimumHeight(45)
        self._scan_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self._scan_btn.setCursor(Qt.PointingHandCursor)
        self._scan_btn.clicked.connect(self._start_scan)

        self._stop_btn = QPushButton("Stop")
        self._stop_btn.setObjectName("stopButton")
        self._stop_btn.setMinimumHeight(45)
        self._stop_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self._stop_btn.setCursor(Qt.PointingHandCursor)
        self._stop_btn.setEnabled(False)
        self._stop_btn.clicked.connect(self._stop_scan)

        self.reset_session_btn = QPushButton("Reset Session")
        self.reset_session_btn.setObjectName("resetButton")
        self.reset_session_btn.setMinimumHeight(45)
        self.reset_session_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.reset_session_btn.setCursor(Qt.PointingHandCursor)
        self.reset_session_btn.clicked.connect(
            lambda: hasattr(self, "_log_pane") and self._log_pane.clear()
        )

        control_layout2.addWidget(self._scan_btn, 1)
        control_layout2.addWidget(self._stop_btn, 1)
        control_layout2.addWidget(self.reset_session_btn, 1)

        ctrl_layout.addWidget(control_frame2, 2, 0, 1, 5)

        # Secondary Actions
        sec_row = QHBoxLayout()
        self._refresh_btn = QPushButton("Refresh View")
        self._refresh_btn.setFixedHeight(30)
        self._refresh_btn.clicked.connect(self._do_refresh)
        sec_row.addWidget(self._refresh_btn)

        self._open_root_btn = QPushButton("Open Output Folder")
        self._open_root_btn.setFixedHeight(30)
        self._open_root_btn.clicked.connect(self._open_output_root)
        sec_row.addWidget(self._open_root_btn)

        sec_row.addStretch()
        ctrl_layout.addLayout(sec_row, 3, 0, 1, 5)

        root.addWidget(ctrl_frame)

        # ── Progress Bar ──────────────────────────────────────────────────
        self._progress = QProgressBar()
        self._progress.setFormat("Scan Progress: %p%")
        self._progress.setValue(0)
        self._progress.setFixedHeight(20)
        root.addWidget(self._progress)

        # ── Output root info ──────────────────────────────────────────────
        info_lbl = QLabel(f"📁  Output: {GOOD_TEMPLATE_ROOT}  →  <Model>\\False Call\\")
        info_lbl.setFont(QFont("Consolas", 8))
        info_lbl.setStyleSheet("color: #64748b;")
        root.addWidget(info_lbl)

        # ── Splitter: Table (top) + Log (bottom) ─────────────────────────
        splitter = QSplitter(Qt.Vertical)

        # Table
        table_frame = QFrame()
        table_frame.setObjectName("gilTableFrame")
        tf_layout = QVBoxLayout(table_frame)
        tf_layout.setContentsMargins(0, 0, 0, 0)

        lbl = QLabel("Model Summary")
        lbl.setFont(QFont("Segoe UI", 10, QFont.Bold))
        lbl.setStyleSheet("color: #f1f5f9; padding: 4px 8px;")
        tf_layout.addWidget(lbl)

        self._table = QTableWidget()
        self._table.setColumnCount(6)
        self._table.setHorizontalHeaderLabels(
            [
                "Model / Project",
                "PASS SN",
                "Images in False Call",
                "Status",
                "Serial Numbers (PASS)",
                "False Call Folder",
            ]
        )
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.verticalHeader().setVisible(False)
        self._table.setFont(QFont("Segoe UI", 9))
        self._table.doubleClicked.connect(self._open_selected_fc_folder)
        tf_layout.addWidget(self._table)

        splitter.addWidget(table_frame)

        # Log pane
        log_frame = QGroupBox("Scan Log")
        log_frame.setFont(QFont("Segoe UI", 9, QFont.Bold))
        log_layout = QVBoxLayout(log_frame)
        log_layout.setContentsMargins(8, 16, 8, 8)
        self._log = QTextEdit()
        self._log.setReadOnly(True)
        self._log.setFont(QFont("Consolas", 9))
        self._log.setPlaceholderText("Scan logs will appear here...")
        self._log.setMaximumHeight(200)
        log_layout.addWidget(self._log)
        splitter.addWidget(log_frame)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter)

    def _make_kpi(self, label: str, value: str, color: str) -> dict:
        frame = QFrame()
        frame.setObjectName("gilKpiCard")
        frame.setMinimumWidth(130)
        ly = QVBoxLayout(frame)
        ly.setContentsMargins(12, 10, 12, 10)
        ly.setSpacing(4)

        lbl = QLabel(label)
        lbl.setFont(QFont("Segoe UI", 8, QFont.Bold))
        lbl.setStyleSheet(f"color: {color};")
        lbl.setAlignment(Qt.AlignCenter)

        val = QLabel(value)
        val.setFont(QFont("Segoe UI", 26, QFont.Bold))
        val.setStyleSheet(f"color: {color};")
        val.setAlignment(Qt.AlignCenter)

        ly.addWidget(lbl)
        ly.addWidget(val)
        return {"frame": frame, "label": lbl, "value": val}

    # ── Signal Connections ─────────────────────────────────────────────────
    def _connect_signals(self):
        self._signals.log.connect(self._append_log)
        self._signals.progress.connect(self._progress.setValue)
        self._signals.status_msg.connect(self._status_label.setText)
        self._signals.scan_done.connect(self._on_scan_done)
        self._signals.error.connect(self._on_error)

    # ── Slot handlers ──────────────────────────────────────────────────────
    @pyqtSlot(str)
    def _append_log(self, msg: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self._log.append(f"[{ts}] {msg}")

    @pyqtSlot(list)
    def _on_scan_done(self, summary: list):
        self._summary_rows = summary
        self._render_table(summary)
        self._scan_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        self._refresh_btn.setEnabled(True)
        self._progress.setValue(100)
        self._status_label.setText(
            f"Ready — {len(summary)} model(s) found  |  Last refresh: {datetime.now().strftime('%H:%M:%S')}"
        )

    @pyqtSlot(str)
    def _on_error(self, msg: str):
        self._append_log(f"❌ ERROR: {msg}")
        self._scan_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        self._refresh_btn.setEnabled(True)
        self._status_label.setText("Error — check log")

    # ── Table Rendering ────────────────────────────────────────────────────
    def _render_table(self, rows: list[dict]):
        self._table.setRowCount(0)

        total = len(rows)
        complete = sum(1 for r in rows if r["status"] == "COMPLETE")
        incomplete = total - complete
        total_images = sum(r["img_count"] for r in rows)

        self._kpi_total["value"].setText(str(total))
        self._kpi_complete["value"].setText(str(complete))
        self._kpi_incomplete["value"].setText(str(incomplete))
        self._kpi_images["value"].setText(str(total_images))

        self._table.setRowCount(len(rows))
        for row_idx, r in enumerate(rows):
            is_complete = r["status"] == "COMPLETE"
            status_color = QColor("#10b981") if is_complete else QColor("#ef4444")
            bg_color = (
                QColor(16, 185, 129, 25) if is_complete else QColor(239, 68, 68, 20)
            )

            def _item(
                text: str, align=Qt.AlignLeft | Qt.AlignVCenter
            ) -> QTableWidgetItem:
                it = QTableWidgetItem(str(text))
                it.setTextAlignment(align)
                it.setBackground(bg_color)
                return it

            # Col 0: Model
            model_item = _item(r["model"])
            model_item.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self._table.setItem(row_idx, 0, model_item)

            # Col 1: PASS SN count
            sn_item = _item(f"{r['sn_count']} / {BOARD_TARGET}", Qt.AlignCenter)
            sn_item.setForeground(status_color)
            sn_item.setFont(QFont("Segoe UI", 10, QFont.Bold))
            self._table.setItem(row_idx, 1, sn_item)

            # Col 2: Images
            img_item = _item(str(r["img_count"]), Qt.AlignCenter)
            img_item.setForeground(QColor("#a78bfa"))
            self._table.setItem(row_idx, 2, img_item)

            # Col 3: Status badge
            status_item = _item(r["status"], Qt.AlignCenter)
            status_item.setForeground(status_color)
            status_item.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self._table.setItem(row_idx, 3, status_item)

            # Col 4: Serial list (comma separated)
            serials_text = ",  ".join(r.get("serials", []))
            sn_list_item = _item(serials_text)
            sn_list_item.setFont(QFont("Consolas", 8))
            sn_list_item.setForeground(QColor("#94a3b8"))
            self._table.setItem(row_idx, 4, sn_list_item)

            # Col 5: False Call path (click to open)
            fc_item = _item(r.get("fc_path", ""))
            fc_item.setForeground(QColor("#38bdf8"))
            fc_item.setData(Qt.UserRole, r.get("fc_path", ""))
            self._table.setItem(row_idx, 5, fc_item)

        self._table.resizeRowsToContents()

    # ── Actions ────────────────────────────────────────────────────────────
    def _browse_source(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Select Source Folder", self._source_input.text()
        )
        if folder:
            self._source_input.setText(folder)

    def _start_scan(self):
        if self._scan_worker and self._scan_worker.is_alive():
            QMessageBox.information(
                self, "Scan Running", "A scan is already in progress."
            )
            return

        confirm = QMessageBox.question(
            self,
            "Start Good Image Learning Scan",
            "This will scan AOI source folders, check MES-TIS for each board,\n"
            "and copy PASS board images to:\n\n"
            f"  {GOOD_TEMPLATE_ROOT}\\\n\n"
            "Non-PASS boards will be skipped (no True Fail folder).\n\n"
            "Continue?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        self._log.clear()
        self._progress.setValue(0)
        self._scan_btn.setEnabled(False)
        self._stop_btn.setEnabled(True)
        self._status_label.setText("Scanning...")

        self._scan_worker = ScanWorker(
            signals=self._signals,
            source_root=self._source_input.text().strip(),
            machine=self._machine_input.text().strip(),
            year=self._year_input.text().strip(),
            project_filter=self._project_input.text().strip(),
        )
        self._scan_worker.start()

    def _stop_scan(self):
        if self._scan_worker:
            self._scan_worker.stop()
        self._stop_btn.setEnabled(False)
        self._status_label.setText("Stopping...")

    def _do_refresh(self):
        """Quick refresh: read network folder, no MES check."""
        if self._refresh_worker and self._refresh_worker.is_alive():
            return
        self._status_label.setText("Refreshing...")
        self._refresh_worker = RefreshWorker(self._signals)
        self._refresh_worker.start()

    def _open_output_root(self):
        try:
            if GOOD_TEMPLATE_ROOT.exists():
                os.startfile(str(GOOD_TEMPLATE_ROOT))
            else:
                QMessageBox.warning(
                    self, "Not Found", f"Output folder not found:\n{GOOD_TEMPLATE_ROOT}"
                )
        except Exception as ex:
            QMessageBox.warning(self, "Error", str(ex))

    def _open_selected_fc_folder(self):
        row = self._table.currentRow()
        if row < 0:
            return
        fc_item = self._table.item(row, 5)
        if not fc_item:
            return
        fc_path = fc_item.data(Qt.UserRole) or fc_item.text()
        if fc_path:
            try:
                p = Path(fc_path)
                if p.exists():
                    os.startfile(str(p))
                else:
                    QMessageBox.information(
                        self,
                        "Folder Not Found",
                        f"False Call folder not found yet:\n{fc_path}\n\n"
                        "Run a scan first to create this folder.",
                    )
            except Exception as ex:
                QMessageBox.warning(self, "Error", str(ex))

    # ── Theme support ──────────────────────────────────────────────────────
    def apply_dark_theme(self):
        self._apply_theme(dark=True)

    def apply_light_theme(self):
        self._apply_theme(dark=False)

    def update_theme(self, is_dark: bool):
        self._apply_theme(dark=is_dark)

    # Theme styling is now fully inherited from dashboard.py for consistency


# ── Standalone entry-point (for testing outside the main app) ─────────────
if __name__ == "__main__":
    import sys

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    win = GoodImageLearningUI()
    win.apply_industrial_theme()
    win.show()
    sys.exit(app.exec_())
