import os
import sys
import time
import threading
from datetime import datetime

# IMPORTANT: PyTorch and OpenMP must be initialized before PyQt5 to prevent WinError 1114 DLL conflicts
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

if sys.platform.startswith("win"):
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(sys.executable)
        internal_dir = os.path.join(base_dir, "_internal")
        dll_dirs = [
            internal_dir,
            os.path.join(internal_dir, "torch", "lib"),
            os.path.join(internal_dir, "PyQt5", "Qt5", "bin"),
            os.path.join(internal_dir, "cv2"),
        ]
    else:
        site_packages = os.path.join(os.path.dirname(sys.executable), "..", "lib", "site-packages")
        dll_dirs = [
            os.path.abspath(os.path.join(site_packages, "torch", "lib")),
            os.path.abspath(os.path.join(site_packages, "cv2")),
        ]
    for d in dll_dirs:
        if os.path.exists(d):
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(d)
                except Exception:
                    pass
            os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]

# pyrefly: ignore [missing-import]
import torch

# pyrefly: ignore [missing-import]
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QTextEdit, QLabel, QFrame, QGroupBox, QGridLayout,
    QMessageBox, QInputDialog, QSizePolicy, QTabWidget, QCheckBox,
    QListWidget, QSpinBox, QDoubleSpinBox, QComboBox, QSplitter,
    QLineEdit, QFileDialog, QScrollArea, QTableWidget, QHeaderView,
    QTableWidgetItem, QFormLayout, QStackedWidget,
)

# pyrefly: ignore [missing-import]
from PyQt5.QtCore import Qt, pyqtSignal, QObject, QSize, QTimer, pyqtSlot, QRectF

# pyrefly: ignore [missing-import]
from PyQt5.QtGui import (
    QFont, QIcon, QBrush, QColor, QPixmap, QPainter, QPen, QPainterPath,
)

import logging
import glob
import re
import configparser
import json
import shutil

# pyrefly: ignore [missing-import]
from PyQt5.QtCore import Qt, pyqtSignal, QObject, QTimer, pyqtSlot

if hasattr(Qt, "AA_EnableHighDpiScaling"):
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
if hasattr(Qt, "AA_UseHighDpiPixmaps"):
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
if hasattr(Qt, "AA_ForceRasterWidgets"):
    QApplication.setAttribute(Qt.AA_ForceRasterWidgets, True)

# pyrefly: ignore [missing-import]
from PyQt5.QtWidgets import QWidget


class VectorIcon(QWidget):
    def __init__(self, icon_type, color_hex="#38bdf8", size=24, parent=None):
        super().__init__(parent)
        self.icon_type = icon_type
        self.color_hex = color_hex
        self.size_val = size
        self.setFixedSize(size, size)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.update_theme("Night Mode")  # default to Night Mode colors

    def update_theme(self, theme):
        if theme == "Night Mode":
            # Night Mode colors matching screenshot
            if self.icon_type in ("check", "pass"):
                self.color_hex = "#10b981"  # Green
            elif self.icon_type in ("x", "fail"):
                self.color_hex = "#ef4444"  # Red
            elif self.icon_type == "chart":
                self.color_hex = "#c084fc"  # Purple/violet
            elif self.icon_type in ("image", "folder"):
                self.color_hex = "#64748b"  # Dark slate
            else:
                self.color_hex = "#38bdf8"  # Cyber-blue
        else:
            # Light Mode colors
            if self.icon_type in ("check", "pass"):
                self.color_hex = "#10b981"
            elif self.icon_type in ("x", "fail"):
                self.color_hex = "#ef4444"
            elif self.icon_type == "chart":
                self.color_hex = "#1e3a8a"  # Navy
            elif self.icon_type in ("image", "folder"):
                self.color_hex = "#64748b"
            else:
                self.color_hex = "#1e3a8a"  # Navy
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = QColor(self.color_hex)
        pen = QPen(color, 2)
        painter.setPen(pen)

        w = self.width()
        h = self.height()
        rect = QRectF(2, 2, w - 4, h - 4)

        if self.icon_type == "cube":
            # Draw a 3D wireframe cube
            path = QPainterPath()
            path.moveTo(w / 2, 2)
            path.lineTo(w - 2, h / 4 + 1)
            path.lineTo(w - 2, 3 * h / 4 - 1)
            path.lineTo(w / 2, h - 2)
            path.lineTo(2, 3 * h / 4 - 1)
            path.lineTo(2, h / 4 + 1)
            path.closeSubpath()
            painter.drawPath(path)
            # inner lines
            painter.drawLine(int(w / 2), 2, int(w / 2), int(h - 2))
            painter.drawLine(int(w / 2), int(h / 2), 2, int(h / 4 + 1))
            painter.drawLine(int(w / 2), int(h / 2), int(w - 2), int(h / 4 + 1))

        elif self.icon_type == "barcode":
            # Draw vertical lines of varying thickness
            pen_thick = QPen(color, 3)
            pen_thin = QPen(color, 1.5)
            lines = [
                (4, pen_thick),
                (9, pen_thin),
                (13, pen_thick),
                (17, pen_thin),
                (20, pen_thick),
            ]
            for x, p in lines:
                painter.setPen(p)
                painter.drawLine(x, 4, x, h - 4)

        elif self.icon_type == "check":
            # Circle check mark
            painter.drawEllipse(rect)
            path = QPainterPath()
            path.moveTo(w * 0.3, h * 0.5)
            path.lineTo(w * 0.45, h * 0.65)
            path.lineTo(w * 0.7, h * 0.35)
            painter.drawPath(path)

        elif self.icon_type == "x":
            # Circle X
            painter.drawEllipse(rect)
            painter.drawLine(int(w * 0.35), int(h * 0.35), int(w * 0.65), int(h * 0.65))
            painter.drawLine(int(w * 0.65), int(h * 0.35), int(w * 0.35), int(h * 0.65))

        elif self.icon_type == "image":
            # Landscape picture frame
            painter.drawRect(rect)
            path = QPainterPath()
            path.moveTo(4, h - 4)
            path.lineTo(w / 2, h / 2)
            path.lineTo(w - 4, h - 4)
            painter.drawPath(path)
            painter.drawEllipse(QRectF(w - 10, 4, 3, 3))

        elif self.icon_type == "folder":
            # Folder icon
            path = QPainterPath()
            path.moveTo(2, h - 4)
            path.lineTo(2, 4)
            path.lineTo(w / 3, 4)
            path.lineTo(w / 2 - 2, 7)
            path.lineTo(w - 2, 7)
            path.lineTo(w - 2, h - 4)
            path.closeSubpath()
            painter.drawPath(path)

        elif self.icon_type == "chart":
            # Bar chart
            painter.drawLine(2, h - 2, w - 2, h - 2)
            painter.setBrush(QBrush(color))
            painter.drawRect(QRectF(4, h - 8, 3, 6))
            painter.drawRect(QRectF(10, h - 14, 3, 12))
            painter.drawRect(QRectF(16, h - 11, 3, 9))

        elif self.icon_type == "history":
            # Clock history
            painter.drawEllipse(rect)
            painter.drawLine(int(w / 2), int(h / 2), int(w / 2), int(h * 0.3))
            painter.drawLine(int(w / 2), int(h / 2), int(w * 0.68), int(h / 2))

        elif self.icon_type == "question":
            # Question mark circle
            painter.drawEllipse(rect)
            font = QFont("Segoe UI", int(h * 0.55), QFont.Bold)
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignCenter, "?")

        elif self.icon_type == "layers":
            # Stacked layers
            path1 = QPainterPath()
            path1.moveTo(w / 2, 4)
            path1.lineTo(w - 4, 8)
            path1.lineTo(w / 2, 12)
            path1.lineTo(4, 8)
            path1.closeSubpath()
            painter.drawPath(path1)

            path2 = QPainterPath()
            path2.moveTo(4, 11)
            path2.lineTo(w / 2, 15)
            path2.lineTo(w - 4, 11)
            painter.drawPath(path2)

            path3 = QPainterPath()
            path3.moveTo(4, 15)
            path3.lineTo(w / 2, 19)
            path3.lineTo(w - 4, 15)
            painter.drawPath(path3)

        elif self.icon_type == "log":
            # List-log lines
            painter.drawLine(6, 6, w - 4, 6)
            painter.drawLine(6, 12, w - 4, 12)
            painter.drawLine(6, 18, w - 4, 18)
            painter.drawEllipse(QRectF(2, 5, 2, 2))
            painter.drawEllipse(QRectF(2, 11, 2, 2))
            painter.drawEllipse(QRectF(2, 17, 2, 2))

        elif self.icon_type == "tray":
            # Draw empty inbox tray
            path = QPainterPath()
            path.moveTo(4, h - 8)
            path.lineTo(4, h - 4)
            path.lineTo(w - 4, h - 4)
            path.lineTo(w - 4, h - 8)
            path.lineTo(3 * w / 4, h - 8)
            path.lineTo(3 * w / 4 - 4, h - 5)
            path.lineTo(w / 4 + 4, h - 5)
            path.lineTo(w / 4, h - 8)
            path.closeSubpath()
            painter.drawPath(path)
            # top tray boundary arch
            painter.drawArc(rect, 30 * 16, 120 * 16)


def resource_path(relative_path):
    if getattr(sys, "frozen", False):
        # Check root folder first (next to .exe)
        exe_dir = os.path.dirname(sys.executable)
        root_path = os.path.join(exe_dir, relative_path)
        if os.path.exists(root_path):
            return root_path

    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

# Ensure log path is absolute relative to EXE
_log_base = (
    os.path.dirname(sys.executable)
    if getattr(sys, "frozen", False)
    else os.path.abspath(".")
)
LOG_PATH = os.path.join(_log_base, "app_error.log")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(LOG_PATH, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger(__name__)


class WorkerSignals(QObject):
    """Signals for thread communication"""

    log = pyqtSignal(str)
    stats = pyqtSignal(dict)
    request_barcode = pyqtSignal(str, str)
    show_error = pyqtSignal(str, str)


class DefectDetectionUI(QMainWindow):

    finished_processing = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_root = parent
        self.is_dark_theme = True

        self.setWindowTitle("Defect Detection System")
        self.resize(1400, 900)
        self.setMinimumSize(800, 600)

        icon_path = resource_path("logo.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self.running = False
        self.processed_folders = set()
        self.lock = threading.Lock()
        self.signals = WorkerSignals()

        self.barcode_event = threading.Event()
        self.barcode_result = (None, False)

        self.stats = {
            "total_processed": 0,
            "pass_count": 0,
            "fail_count": 0,
            "unknown_count": 0,
            "current_board": "N/A",
            "current_time": datetime.now().strftime("%H:%M:%S"),
            "current_serial": "N/A",
            "last_result": "N/A",
            "time_taken": "0.00",
            "time_per_folder": "0.00",
        }

        self.model_stats = {}  # Track pass/total per model
        self.current_model_name = "N/A"
        self.blink_state = False
        self.blink_timer = QTimer()
        self.blink_timer.timeout.connect(self.toggle_blink)

        self.current_model = None
        self.detected_defects = []
        self.processed_models = set()

        self.current_cached_model = None
        self.SYNC_ENABLED = False
        self.CACHE_DIR = ""
        self.SYNC_CACHE_WEIGHTS = True
        self.SYNC_DELETE_MODEL = True
        self.SYNC_PUSH_SERVER = True
        self.SYNC_CLEANUP_MODE = "Delete When Switching to Next Model (Recommended)"

        self.start_time = time.time()

        self.base_font_size = 10
        self.scale_factor = 1.0

        self.load_config()

        self.settings = {
            "enable_json_read": True,
            "enable_summary_ini": True,
            "confidence_threshold": self.CONFIDENCE_THRESHOLD,
            "model_missing_behavior": self.MODEL_MISSING_BEHAVIOR,
            "dry_run": getattr(self, "DRY_RUN", False),
            "enable_vitrox_paste": getattr(self, "ENABLE_VITROX_PASTE", True),
            "vitrox_window_title": getattr(self, "VITROX_WINDOW_TITLE", "ViTrox Verification Tool Solution"),
            "vitrox_barcode_mode": getattr(self, "VITROX_BARCODE_MODE", "Auto"),
            "vitrox_space_handling": getattr(self, "VITROX_SPACE_HANDLING", "none"),
            "vitrox_press_enter": getattr(self, "VITROX_PRESS_ENTER", True),
        }

        self.stat_labels = {}
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_current_time)

        self.setup_modern_ui()
        self.apply_theme_from_config()
        self.timer.start(1000)

        self.signals.log.connect(self.append_log)
        self.signals.stats.connect(self.update_statistics)
        self.signals.request_barcode.connect(self.show_barcode_dialog)
        self.signals.show_error.connect(self.show_error_dialog)

    def resizeEvent(self, event):
        """Handle window resize to update scaling"""
        super().resizeEvent(event)

        width = self.width()
        self.scale_factor = max(0.7, min(1.5, width / 1400))

        self.update_font_sizes()

    def update_font_sizes(self):
        """Dynamically update font sizes based on scale factor"""
        if hasattr(self, "title_label"):
            self.title_label.setFont(
                QFont("Segoe UI", int(20 * self.scale_factor), QFont.Bold)
            )

        if hasattr(self, "status_indicator"):
            self.status_indicator.setFont(
                QFont("Segoe UI", int(12 * self.scale_factor), QFont.Bold)
            )

        if hasattr(self, "start_btn"):
            self.start_btn.setFont(
                QFont("Segoe UI", int(14 * self.scale_factor), QFont.Bold)
            )

        if hasattr(self, "stop_btn"):
            self.stop_btn.setFont(
                QFont("Segoe UI", int(14 * self.scale_factor), QFont.Bold)
            )

    def setup_modern_ui(self):
        """Create premium dashboard matching the mockup"""
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        # Keep a direct reference so theme methods work even when embedded
        self._main_content_widget = central_widget

        # Main Layout (Vertical)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # Dummy widgets for background updates to avoid crashes
        self.status_indicator = QLabel("  OFFLINE")
        self.current_time_header = QLabel(datetime.now().strftime("%H:%M:%S"))
        self.raw_image_lbl = QLabel()
        self.annotated_image_lbl = QLabel()

        # 2. Main Content Dashboard
        main_tab = self.create_main_tab()
        main_layout.addWidget(main_tab)

    def create_main_tab(self):
        """Create the main monitoring tab designed after the mockup"""
        main_widget = QWidget()
        main_widget.setObjectName("mainWidget")
        layout = QVBoxLayout(main_widget)
        layout.setSpacing(15)
        layout.setContentsMargins(15, 15, 15, 15)

        # Keep process_table and res_table instantiated as dummy widgets
        # (they are updated by signals but not added to the layout)
        self.process_table = QTableWidget(0, 5)
        self.res_table = QTableWidget(2, 3)
        self.current_image_lbl = QLabel()
        self.res_time_lbl = QLabel()
        self.current_result_card = QFrame()

        # ============ CONTROL PANEL =============
        control_frame = QFrame()
        control_frame.setObjectName("controlFrame")
        control_layout = QHBoxLayout(control_frame)
        control_layout.setContentsMargins(12, 10, 12, 10)
        control_layout.setSpacing(15)

        self.start_btn = QPushButton("Start")
        self.start_btn.setMinimumHeight(45)
        self.start_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.clicked.connect(self.start_process)
        self.start_btn.setObjectName("startButton")

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setMinimumHeight(45)
        self.stop_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.clicked.connect(self.stop_process)
        self.stop_btn.setEnabled(False)
        self.stop_btn.setObjectName("stopButton")

        self.reset_session_btn = QPushButton("Reset Session")
        self.reset_session_btn.setMinimumHeight(45)
        self.reset_session_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.reset_session_btn.setCursor(Qt.PointingHandCursor)
        self.reset_session_btn.clicked.connect(self.reset_session_stats)
        self.reset_session_btn.setObjectName("resetButton")

        self.dry_run_cb = QCheckBox("Dry-Run Mode")
        self.dry_run_cb.setObjectName("dryRunCheckBox")
        self.dry_run_cb.setFont(QFont("Segoe UI", 10, QFont.Bold))
        self.dry_run_cb.setChecked(getattr(self, "DRY_RUN", False))
        self.dry_run_cb.setCursor(Qt.PointingHandCursor)
        self.dry_run_cb.setToolTip(
            "When enabled, operates directly on original machine folders without modifying, moving, or copying any images.\n"
            "Only modified report/ticket files (3D_rep, 3D_info, repairTicket, etc.) and yoloAI.json are saved to working_dir."
        )
        self.dry_run_cb.toggled.connect(self.on_dry_run_toggled)

        # Button icons removed as per user request
        # Add buttons with equal stretch factors
        control_layout.addWidget(self.start_btn, 1)
        control_layout.addWidget(self.stop_btn, 1)
        control_layout.addWidget(self.reset_session_btn, 1)
        control_layout.addWidget(self.dry_run_cb, 0)

        layout.addWidget(control_frame)

        # ============ ROW 2: 3 STATUS CARDS =============
        row2_layout = QHBoxLayout()
        row2_layout.setSpacing(15)

        # 1. Current Model & Serial Card (Model on top of Serial)
        card_model_serial = QFrame()
        card_model_serial.setProperty("card", "true")
        model_serial_layout = QVBoxLayout(card_model_serial)
        model_serial_layout.setContentsMargins(15, 12, 15, 12)
        model_serial_layout.setSpacing(4)

        # Model Header with Cube Icon
        hdr_model = QHBoxLayout()
        hdr_model.setSpacing(8)
        self.icon_model = VectorIcon("cube")
        lbl_model_title = QLabel("CURRENT MODEL")
        lbl_model_title.setObjectName("subtitleLabel")
        lbl_model_title.setFont(QFont("Segoe UI", 9, QFont.Bold))
        hdr_model.addWidget(self.icon_model)
        hdr_model.addWidget(lbl_model_title)
        hdr_model.addStretch()

        self.val_model = QLabel("N/A")
        self.val_model.setFont(QFont("Segoe UI", 12, QFont.Bold))
        self.val_model.setObjectName("cardValueLabel")
        self.val_model.setWordWrap(True)

        # Separator line between Model and Serial
        sep_inner = QFrame()
        sep_inner.setObjectName("innerSep")
        sep_inner.setFrameShape(QFrame.HLine)
        sep_inner.setFixedHeight(1)

        # Serial Header with Barcode Icon
        hdr_serial = QHBoxLayout()
        hdr_serial.setSpacing(8)
        self.icon_serial = VectorIcon("barcode")
        lbl_serial_title = QLabel("CURRENT SERIAL")
        lbl_serial_title.setObjectName("subtitleLabel")
        lbl_serial_title.setFont(QFont("Segoe UI", 9, QFont.Bold))
        hdr_serial.addWidget(self.icon_serial)
        hdr_serial.addWidget(lbl_serial_title)
        hdr_serial.addStretch()

        self.current_serial_val = QLabel("N/A")
        self.current_serial_val.setFont(QFont("Segoe UI", 15, QFont.Bold))
        self.current_serial_val.setObjectName("accentValueLabel")
        self.current_serial_val.setWordWrap(True)

        self.stat_labels["current_board"] = self.val_model
        self.stat_labels["current_serial"] = self.current_serial_val

        model_serial_layout.addLayout(hdr_model)
        model_serial_layout.addWidget(self.val_model)
        model_serial_layout.addWidget(sep_inner)
        model_serial_layout.addLayout(hdr_serial)
        model_serial_layout.addWidget(self.current_serial_val)
        model_serial_layout.addStretch()

        # 2. Result Card
        card_result = QFrame()
        card_result.setProperty("card", "true")
        result_layout = QVBoxLayout(card_result)
        result_layout.setContentsMargins(15, 15, 15, 15)
        result_layout.setSpacing(8)

        lbl_result_title = QLabel("RESULT")
        lbl_result_title.setFont(QFont("Segoe UI", 9, QFont.Bold))
        lbl_result_title.setObjectName("subtitleLabel")
        lbl_result_title.setAlignment(Qt.AlignCenter)

        self.banner_container = QFrame()
        self.banner_container.setObjectName("bannerContainer")
        banner_layout = QHBoxLayout(self.banner_container)
        banner_layout.setContentsMargins(15, 10, 15, 10)
        banner_layout.setSpacing(10)

        self.result_icon = VectorIcon("check", size=28)
        self.overall_banner = QLabel("READY")
        self.overall_banner.setObjectName("overallBanner")
        self.overall_banner.setFont(QFont("Segoe UI", 18, QFont.Bold))
        self.overall_banner.setAlignment(Qt.AlignCenter)

        banner_layout.addStretch()
        banner_layout.addWidget(self.result_icon)
        banner_layout.addWidget(self.overall_banner)
        banner_layout.addStretch()
        self.stat_labels["last_result"] = self.overall_banner

        result_layout.addWidget(lbl_result_title)
        result_layout.addWidget(self.banner_container)
        result_layout.addStretch()

        # 3. Processing Time Card
        card_time = QFrame()
        card_time.setProperty("card", "true")
        time_layout = QVBoxLayout(card_time)
        time_layout.setContentsMargins(15, 15, 15, 15)
        time_layout.setSpacing(6)

        lbl_time_title = QLabel("PROCESSING TIME")
        lbl_time_title.setFont(QFont("Segoe UI", 9, QFont.Bold))
        lbl_time_title.setObjectName("subtitleLabel")
        lbl_time_title.setAlignment(Qt.AlignCenter)

        separator = QFrame()
        separator.setObjectName("innerSep")
        separator.setFrameShape(QFrame.HLine)
        separator.setFixedHeight(1)

        # Image Row
        img_row = QHBoxLayout()
        img_row.setSpacing(8)
        self.icon_image_time = VectorIcon("image")
        lbl_img_time = QLabel("Image:")
        lbl_img_time.setFont(QFont("Segoe UI", 10))
        self.val_img_time = QLabel("0.000")
        self.val_img_time.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.val_img_time.setAlignment(Qt.AlignRight)
        self.stat_labels["time_per_image"] = self.val_img_time
        img_row.addWidget(self.icon_image_time)
        img_row.addWidget(lbl_img_time)
        img_row.addStretch()
        img_row.addWidget(self.val_img_time)

        # Folder Row
        fld_row = QHBoxLayout()
        fld_row.setSpacing(8)
        self.icon_folder_time = VectorIcon("folder")
        lbl_fld_time = QLabel("Folder:")
        lbl_fld_time.setFont(QFont("Segoe UI", 10))
        self.val_fld_time = QLabel("0.00")
        self.val_fld_time.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.val_fld_time.setAlignment(Qt.AlignRight)
        self.stat_labels["time_per_folder"] = self.val_fld_time
        fld_row.addWidget(self.icon_folder_time)
        fld_row.addWidget(lbl_fld_time)
        fld_row.addStretch()
        fld_row.addWidget(self.val_fld_time)

        time_layout.addWidget(lbl_time_title)
        time_layout.addWidget(separator)
        time_layout.addLayout(img_row)
        time_layout.addLayout(fld_row)
        time_layout.addStretch()

        row2_layout.addWidget(card_model_serial, 1)
        row2_layout.addWidget(card_result, 1)
        row2_layout.addWidget(card_time, 1)

        layout.addLayout(row2_layout)

        # ============ REAL-TIME STATISTICS SECTION =============
        hdr_stats = QHBoxLayout()
        hdr_stats.setSpacing(8)
        self.icon_stats = VectorIcon("chart")
        lbl_stats_section = QLabel("REAL-TIME STATISTICS")
        lbl_stats_section.setFont(QFont("Segoe UI", 11, QFont.Bold))
        lbl_stats_section.setObjectName("sectionHeaderLabel")
        hdr_stats.addWidget(self.icon_stats)
        hdr_stats.addWidget(lbl_stats_section)
        hdr_stats.addStretch()
        layout.addLayout(hdr_stats)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(15)

        # Card 1: Total Processed
        card_total = QFrame()
        card_total.setProperty("card", "true")
        total_layout = QVBoxLayout(card_total)
        total_layout.setContentsMargins(12, 12, 12, 12)
        total_layout.setSpacing(4)

        hdr_total = QHBoxLayout()
        hdr_total.setSpacing(6)
        self.icon_total = VectorIcon("layers")
        lbl_total = QLabel("Total Processed")
        lbl_total.setFont(QFont("Segoe UI", 9, QFont.Bold))
        lbl_total.setStyleSheet("color: #64748b;")
        hdr_total.addWidget(self.icon_total)
        hdr_total.addWidget(lbl_total)
        hdr_total.addStretch()

        self.val_total = QLabel("0")
        self.val_total.setFont(QFont("Segoe UI", 16, QFont.Bold))
        self.val_total.setAlignment(Qt.AlignCenter)
        self.stat_labels["total_processed"] = self.val_total
        total_layout.addLayout(hdr_total)
        total_layout.addWidget(self.val_total)
        total_layout.addStretch()
        stats_row.addWidget(card_total, 1)

        # Card 2: Pass Count
        card_pass = QFrame()
        card_pass.setProperty("card", "true")
        pass_layout = QVBoxLayout(card_pass)
        pass_layout.setContentsMargins(12, 12, 12, 12)
        pass_layout.setSpacing(4)

        hdr_pass = QHBoxLayout()
        hdr_pass.setSpacing(6)
        self.icon_pass = VectorIcon("check")
        lbl_pass = QLabel("Pass Count")
        lbl_pass.setFont(QFont("Segoe UI", 9, QFont.Bold))
        lbl_pass.setStyleSheet("color: #10b981;")
        hdr_pass.addWidget(self.icon_pass)
        hdr_pass.addWidget(lbl_pass)
        hdr_pass.addStretch()

        self.session_pass_lbl = QLabel("0")
        self.session_pass_lbl.setFont(QFont("Segoe UI", 16, QFont.Bold))
        self.session_pass_lbl.setAlignment(Qt.AlignCenter)
        self.stat_labels["pass_count"] = self.session_pass_lbl
        pass_layout.addLayout(hdr_pass)
        pass_layout.addWidget(self.session_pass_lbl)
        pass_layout.addStretch()
        stats_row.addWidget(card_pass, 1)

        # Card 3: Fail Count
        card_fail = QFrame()
        card_fail.setProperty("card", "true")
        fail_layout = QVBoxLayout(card_fail)
        fail_layout.setContentsMargins(12, 12, 12, 12)
        fail_layout.setSpacing(4)

        hdr_fail = QHBoxLayout()
        hdr_fail.setSpacing(6)
        self.icon_fail = VectorIcon("x")
        lbl_fail = QLabel("Fail Count")
        lbl_fail.setFont(QFont("Segoe UI", 9, QFont.Bold))
        lbl_fail.setStyleSheet("color: #ef4444;")
        hdr_fail.addWidget(self.icon_fail)
        hdr_fail.addWidget(lbl_fail)
        hdr_fail.addStretch()

        self.session_fail_lbl = QLabel("0")
        self.session_fail_lbl.setFont(QFont("Segoe UI", 16, QFont.Bold))
        self.session_fail_lbl.setAlignment(Qt.AlignCenter)
        self.stat_labels["fail_count"] = self.session_fail_lbl
        fail_layout.addLayout(hdr_fail)
        fail_layout.addWidget(self.session_fail_lbl)
        fail_layout.addStretch()
        stats_row.addWidget(card_fail, 1)

        # Card 4: Unpredicted
        card_unpred = QFrame()
        card_unpred.setProperty("card", "true")
        unpred_layout = QVBoxLayout(card_unpred)
        unpred_layout.setContentsMargins(12, 12, 12, 12)
        unpred_layout.setSpacing(4)

        hdr_unpred = QHBoxLayout()
        hdr_unpred.setSpacing(6)
        self.icon_unpred = VectorIcon("question")
        lbl_unpred = QLabel("Unpredicted")
        lbl_unpred.setFont(QFont("Segoe UI", 9, QFont.Bold))
        lbl_unpred.setStyleSheet("color: #64748b;")
        hdr_unpred.addWidget(self.icon_unpred)
        hdr_unpred.addWidget(lbl_unpred)
        hdr_unpred.addStretch()

        self.val_unpred = QLabel("0")
        self.val_unpred.setFont(QFont("Segoe UI", 16, QFont.Bold))
        self.val_unpred.setAlignment(Qt.AlignCenter)
        self.stat_labels["unknown_count"] = self.val_unpred
        unpred_layout.addLayout(hdr_unpred)
        unpred_layout.addWidget(self.val_unpred)
        unpred_layout.addStretch()
        stats_row.addWidget(card_unpred, 1)

        # Card 5: Yield per Model
        card_yield = QFrame()
        card_yield.setProperty("card", "true")
        yield_layout = QVBoxLayout(card_yield)
        yield_layout.setContentsMargins(12, 12, 12, 12)
        yield_layout.setSpacing(4)

        hdr_yield = QHBoxLayout()
        hdr_yield.setSpacing(6)
        self.icon_yield = VectorIcon("chart")
        lbl_yield = QLabel("Yield per Model")
        lbl_yield.setFont(QFont("Segoe UI", 9, QFont.Bold))
        lbl_yield.setStyleSheet("color: #1e3a8a;")
        hdr_yield.addWidget(self.icon_yield)
        hdr_yield.addWidget(lbl_yield)
        hdr_yield.addStretch()

        self.val_yield = QLabel("0.00%")
        self.val_yield.setFont(QFont("Segoe UI", 14, QFont.Bold))
        self.val_yield.setAlignment(Qt.AlignCenter)
        self.stat_labels["yield_per_model"] = self.val_yield
        yield_layout.addLayout(hdr_yield)
        yield_layout.addWidget(self.val_yield)
        yield_layout.addStretch()
        stats_row.addWidget(card_yield, 1)

        layout.addLayout(stats_row)

        # ============ BOTTOM SPLITTER: LOGS & HISTORY =============
        bottom_splitter = QSplitter(Qt.Horizontal)
        bottom_splitter.setStyleSheet(
            "QSplitter::handle { background-color: #cbd5e1; }"
        )

        # 1. Process Log
        log_group = QGroupBox()
        log_layout = QVBoxLayout(log_group)
        log_layout.setContentsMargins(10, 15, 10, 10)

        hdr_log = QHBoxLayout()
        hdr_log.setSpacing(8)
        self.icon_log = VectorIcon("log")
        lbl_log = QLabel("PROCESS LOG")
        lbl_log.setFont(QFont("Segoe UI", 10, QFont.Bold))
        lbl_log.setObjectName("sectionHeaderLabel")
        hdr_log.addWidget(self.icon_log)
        hdr_log.addWidget(lbl_log)
        hdr_log.addStretch()

        # Clear log button
        btn_clear = QPushButton("Clear Log")
        btn_clear.setObjectName("clearLogBtn")
        btn_clear.setFont(QFont("Segoe UI", 8, QFont.Bold))
        btn_clear.setMinimumHeight(24)
        btn_clear.clicked.connect(lambda: self.log_text.clear())
        btn_clear.setCursor(Qt.PointingHandCursor)
        hdr_log.addWidget(btn_clear)

        log_layout.addLayout(hdr_log)

        self.log_text = QTextEdit()
        self.log_text.setObjectName("logTextEdit")
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 9))
        self.log_text.setPlaceholderText("System logs will appear here...")
        log_layout.addWidget(self.log_text)

        # 2. Model History
        history_group = QGroupBox()
        history_layout = QVBoxLayout(history_group)
        history_layout.setContentsMargins(10, 15, 10, 10)

        hdr_history = QHBoxLayout()
        hdr_history.setSpacing(8)
        self.icon_history = VectorIcon("history")
        lbl_history = QLabel("MODEL HISTORY")
        lbl_history.setFont(QFont("Segoe UI", 10, QFont.Bold))
        lbl_history.setObjectName("sectionHeaderLabel")
        hdr_history.addWidget(self.icon_history)
        hdr_history.addWidget(lbl_history)
        hdr_history.addStretch()
        history_layout.addLayout(hdr_history)

        # Stacked history widget for Empty state vs List
        self.history_stack = QStackedWidget()

        # Empty placeholder state matching mockup
        self.history_empty_widget = QWidget()
        empty_layout = QVBoxLayout(self.history_empty_widget)
        empty_layout.setAlignment(Qt.AlignCenter)
        self.icon_empty_tray = VectorIcon("tray", size=48)
        lbl_empty = QLabel("No history available")
        lbl_empty.setFont(QFont("Segoe UI", 10, QFont.Bold))
        lbl_empty.setObjectName("subtitleLabel")
        lbl_empty.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(self.icon_empty_tray, 0, Qt.AlignCenter)
        empty_layout.addWidget(lbl_empty, 0, Qt.AlignCenter)

        self.model_history_list = QListWidget()
        self.model_history_list.setObjectName("historyList")
        self.model_history_list.setFont(QFont("Segoe UI", 9))

        self.history_stack.addWidget(self.history_empty_widget)
        self.history_stack.addWidget(self.model_history_list)
        self.history_stack.setCurrentIndex(0)  # start as empty

        history_layout.addWidget(self.history_stack)

        bottom_splitter.addWidget(log_group)
        bottom_splitter.addWidget(history_group)

        bottom_splitter.setSizes([700, 300])

        layout.addWidget(
            bottom_splitter, 1
        )  # Set stretch factor to 1 to fill remaining space

        return main_widget

    # =========== Status Action ============
    def create_massive_status_card(self, label, value, color=None):
        """Create a massive banner status card for industrial PASS/FAIL readability"""
        card_widget = QFrame()
        card_widget.setObjectName("largeStatusCard")
        # Increase the thickness of the border for massive banner
        card_widget.setStyleSheet(
            "QFrame#largeStatusCard { background-color: #ffffff; border: 4px solid #000080; border-radius: 0px; }"
        )
        card_layout = QVBoxLayout(card_widget)
        card_layout.setSpacing(5)
        card_layout.setContentsMargins(15, 15, 15, 15)

        label_widget = QLabel(label)
        label_widget.setFont(QFont("Segoe UI", 12, QFont.Bold))
        label_widget.setStyleSheet(f"color: #000080; font-weight: bold;")
        label_widget.setAlignment(Qt.AlignCenter)
        label_widget.setWordWrap(True)

        value_widget = QLabel(value)
        # Massive font for PASS/FAIL
        value_widget.setFont(QFont("Segoe UI", 36, QFont.Bold))
        if color:
            value_widget.setStyleSheet(f"color: {color}; font-weight: bold;")
        else:
            value_widget.setStyleSheet(f"color: #000000; font-weight: bold;")
        value_widget.setAlignment(Qt.AlignCenter)
        value_widget.setWordWrap(True)

        card_layout.addWidget(label_widget)
        card_layout.addWidget(value_widget)
        card_layout.addStretch()

        return {"widget": card_widget, "value_label": value_widget}

    def create_large_status_card(self, label, value, color=None):
        """Create a responsive large status card"""
        card_widget = QFrame()
        card_widget.setObjectName("largeStatusCard")
        card_layout = QVBoxLayout(card_widget)
        card_layout.setSpacing(5)
        card_layout.setContentsMargins(15, 15, 15, 15)

        label_widget = QLabel(label)
        label_widget.setFont(QFont("Segoe UI", 10, QFont.Bold))
        if color:
            label_widget.setStyleSheet(f"color: {color}; font-weight: bold;")
        label_widget.setAlignment(Qt.AlignCenter)
        label_widget.setWordWrap(True)

        value_widget = QLabel(value)
        value_widget.setFont(QFont("Segoe UI", 22, QFont.Bold))
        if color:
            value_widget.setStyleSheet(f"color: {color};")
        value_widget.setAlignment(Qt.AlignCenter)
        value_widget.setWordWrap(True)

        card_layout.addWidget(label_widget)
        card_layout.addWidget(value_widget)
        card_layout.addStretch()

        return {"widget": card_widget, "value_label": value_widget}

    # Customized Section --time taken
    def create_dual_timing_card(self):
        """Create a responsive timing card"""
        card_widget = QFrame()
        card_widget.setObjectName("largeStatusCard")
        card_layout = QVBoxLayout(card_widget)
        card_layout.setSpacing(5)
        card_layout.setContentsMargins(15, 15, 15, 15)

        title_label = QLabel(" PROCESSING TIME")
        title_label.setFont(QFont("Segoe UI", 12, QFont.Bold))
        # Use theme color by not setting it
        title_label.setAlignment(Qt.AlignCenter)
        card_layout.addWidget(title_label)

        separator = QFrame()
        separator.setFrameShape(QFrame.HLine)
        separator.setStyleSheet("background-color: #000000;")
        separator.setMaximumHeight(2)
        card_layout.addWidget(separator)

        card_layout.addSpacing(5)

        # Image timing
        image_row = QHBoxLayout()
        image_label_text = QLabel("Image:")
        image_label_text.setFont(QFont("Segoe UI", 12))

        image_value = QLabel("0.00s")
        image_value.setFont(QFont("Segoe UI", 14, QFont.Bold))
        image_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        image_row.addWidget(image_label_text)
        image_row.addStretch()
        image_row.addWidget(image_value)
        card_layout.addLayout(image_row)

        # Folder timing
        folder_row = QHBoxLayout()
        folder_label_text = QLabel("Folder:")
        folder_label_text.setFont(QFont("Segoe UI", 12))

        folder_value = QLabel("0.00s")
        folder_value.setFont(QFont("Segoe UI", 14, QFont.Bold))
        folder_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        folder_row.addWidget(folder_label_text)
        folder_row.addStretch()
        folder_row.addWidget(folder_value)
        card_layout.addLayout(folder_row)

        card_layout.addStretch()

        return {
            "widget": card_widget,
            "image_value": image_value,
            "folder_value": folder_value,
        }

        card_layout.addStretch()

        return {
            "widget": card_widget,
            "image_label": image_value,
            "folder_label": folder_value,
        }

    # Widget Boxes
    def create_stat_card(self, label, value, color=None):
        """Create a responsive stat card"""
        card_widget = QFrame()
        card_widget.setObjectName("statCard")
        card_widget.setMinimumHeight(45)
        card_layout = QVBoxLayout(card_widget)
        card_layout.setSpacing(5)
        card_layout.setContentsMargins(10, 10, 10, 10)

        label_widget = QLabel(label)
        label_widget.setFont(QFont("Segoe UI", 11))
        if color:
            label_widget.setStyleSheet(f"color: {color}; font-weight: bold;")
        label_widget.setAlignment(Qt.AlignCenter)
        label_widget.setWordWrap(True)

        value_widget = QLabel(value)
        value_widget.setFont(QFont("Segoe UI", 14, QFont.Bold))
        if color:
            value_widget.setStyleSheet(f"color: {color};")
        value_widget.setAlignment(Qt.AlignCenter)
        value_widget.setWordWrap(True)

        card_layout.addWidget(label_widget)
        card_layout.addWidget(value_widget)
        card_layout.addStretch()

        return {"widget": card_widget, "value_label": value_widget}

    def apply_industrial_theme(self):
        """Industrial / Light Mode theme for child module"""
        self.current_theme = "Light Mode"

        # Update all VectorIcons in this page
        for icon in self.findChildren(VectorIcon):
            icon.update_theme("Light Mode")

        # Update button icons
        # Icons removed

        # Reset result banner container style for light mode
        is_pass = self.overall_banner.text() == "PASS"
        is_fail = self.overall_banner.text() == "FAIL"
        if is_pass:
            self.result_icon.icon_type = "check"
            self.result_icon.color_hex = "#10b981"
            self.banner_container.setStyleSheet(
                "#bannerContainer { background-color: #d1fae5; border: 1px solid #10b981; border-radius: 6px; }"
            )
        elif is_fail:
            self.result_icon.icon_type = "x"
            self.result_icon.color_hex = "#ef4444"
            self.banner_container.setStyleSheet(
                "#bannerContainer { background-color: #fee2e2; border: 1px solid #ef4444; border-radius: 6px; }"
            )
        else:
            self.result_icon.icon_type = "check"
            self.result_icon.color_hex = "#1e3a8a"
            self.banner_container.setStyleSheet(
                "#bannerContainer { background-color: #e0f2fe; border: 1px solid #bae6fd; border-radius: 6px; }"
            )

        # Use stored widget reference — works even when embedded in dashboard
        target = (
            self._main_content_widget
            if hasattr(self, "_main_content_widget")
            else self.centralWidget()
        )
        if target is None:
            return
        target.setStyleSheet("""
            /* Base Style to prevent general override */
            QMainWindow, QWidget#mainWidget {
                background-color: #f1f5f9;
            }
            
            QWidget {
                color: #0f172a;
                font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif;
            }
            
            /* Control Frame (Start/Stop/Reset Button Box) */
            QFrame#controlFrame {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
            }
            
            /* Cards Style */
            QFrame[card="true"] {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
            }
            
            /* Group Boxes (Process Log & Model History) */
            QGroupBox { 
                font-weight: bold; 
                color: #1e3a8a;
                border: 1px solid #cbd5e1; 
                border-radius: 6px;
                margin-top: 1.2em; 
                padding-top: 12px; 
                background-color: #ffffff;
            }
            QGroupBox::title {
                subcontrol-origin: margin; 
                subcontrol-position: top left;
                padding: 0 8px; 
                left: 12px;
                background-color: #ffffff;
            }
            
            /* Named labels */
            QLabel#subtitleLabel { color: #64748b; }
            QLabel#sectionHeaderLabel { color: #1e3a8a; }
            QLabel#cardValueLabel { color: #0f172a; }
            QLabel#accentValueLabel { color: #1e3a8a; }
            QFrame#innerSep { background-color: #cbd5e1; }
            QCheckBox#dryRunCheckBox { color: #1e3a8a; font-weight: bold; }
            
            /* Log and History widgets */
            QTextEdit#logTextEdit, QListWidget#historyList {
                background-color: #ffffff;
                color: #0f172a;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
            }
            
            /* Buttons general */
            QPushButton {
                font-weight: bold;
                border-radius: 4px;
                padding: 8px 16px;
            }
            QPushButton#clearLogBtn {
                background-color: #f1f5f9;
                color: #475569;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                padding: 4px 10px;
            }
            QPushButton#clearLogBtn:hover { background-color: #e2e8f0; }
            
            /* Start Button - Blue */
            QPushButton#startButton { 
                background-color: #1d4ed8; 
                color: #ffffff; 
                border: 1px solid #1e40af;
            }
            QPushButton#startButton:hover { background-color: #1e40af; }
            QPushButton#startButton:disabled { 
                background-color: #cbd5e1; color: #94a3b8; border: 1px solid #cbd5e1; 
            }
            
            /* Stop Button - Red when active */
            QPushButton#stopButton { 
                background-color: #dc2626; 
                color: #ffffff; 
                border: 1px solid #b91c1c;
            }
            QPushButton#stopButton[status="stopped"] { 
                background-color: #dc2626; color: #ffffff; border: 1px solid #b91c1c;
            }
            QPushButton#stopButton:hover { background-color: #b91c1c; }
            QPushButton#stopButton:disabled { 
                background-color: #cbd5e1; color: #94a3b8; border: 1px solid #cbd5e1; 
            }
            
            /* Reset Button - White/outline */
            QPushButton#resetButton { 
                background-color: #ffffff; 
                color: #0f172a; 
                border: 1px solid #cbd5e1;
            }
            QPushButton#resetButton:hover { background-color: #f1f5f9; }
            QPushButton#resetButton:disabled { 
                background-color: #f8fafc; color: #94a3b8; border: 1px solid #e2e8f0; 
            }
            
            QScrollBar:vertical { 
                background: #f8fafc; width: 12px; border-radius: 6px;
            }
            QScrollBar::handle:vertical { 
                background: #cbd5e1; border-radius: 6px; 
            }
            QScrollBar::handle:vertical:hover { background: #94a3b8; }
        """)

    def browse_folder(self, line_edit):
        """Helper to browse folders for paths"""
        dir_path = QFileDialog.getExistingDirectory(
            self, "Select Directory", line_edit.text()
        )
        if dir_path:
            line_edit.setText(dir_path)

    def resource_path(self, relative_path):
        """Get absolute path to resource"""
        if getattr(sys, "frozen", False):
            # Check root folder first (next to .exe)
            exe_dir = os.path.dirname(sys.executable)
            root_path = os.path.join(exe_dir, relative_path)
            if os.path.exists(root_path):
                return root_path

        if hasattr(sys, "_MEIPASS"):
            return os.path.join(sys._MEIPASS, relative_path)
        return os.path.join(os.path.abspath("."), relative_path)

    def load_config(self):
        """Load configuration"""
        try:
            self.config = configparser.ConfigParser()
            self.config.optionxform = str
            if getattr(sys, "frozen", False):
                base_dir = os.path.dirname(sys.executable)
            else:
                base_dir = os.path.abspath(".")
            config_path = os.path.join(base_dir, "config.ini")

            if not os.path.isfile(config_path):
                raise FileNotFoundError(f"Config file not found: {config_path}")
            self.config.read(config_path)

            paths = self.config["Paths"]
            self.OUTPUT_DIR_MODE = paths.get("output_dir_mode", "").strip() or "Direct Path"
            if "Machine" in self.OUTPUT_DIR_MODE:
                machine_base = paths.get("output_dir_machine_base", "").strip()
                self.OUTPUT_DIR = machine_base if machine_base else paths.get("OUTPUT_DIR", paths.get("output_dir", "")).strip()
                self.MACHINE_PREFIX = paths.get("output_dir_machine_prefix", "").strip()
            else:
                self.OUTPUT_DIR = paths.get("OUTPUT_DIR", paths.get("output_dir", "")).strip()
                self.MACHINE_PREFIX = ""
            self.WEIGHTS_DIR = paths.get("WEIGHTS_DIR", paths.get("weights_dir", "")).strip()
            self.SUMMARY_OUTPUT_DIR = paths.get(
                "SUMMARY_OUTPUT_DIR", paths.get("summary_output_dir", "")
            ).strip()
            self.OUTPUT_STORAGE = paths.get(
                "OUTPUT_STORAGE",
                paths.get(
                    "output_storage",
                    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Temporary Test result",
                ),
            ).strip()
            if not self.OUTPUT_STORAGE:
                self.OUTPUT_STORAGE = (
                    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Temporary Test result"
                )
            self.WORKING_DIR = paths.get("WORKING_DIR", paths.get("working_dir", "")).strip()
            self.ERROR_CODE_FILE = paths.get(
                "ERROR_CODE_FILE", paths.get("error_code_file", "errorCode.txt")
            ).strip()

            settings = self.config["Settings"]
            self.CONFIDENCE_THRESHOLD = float(
                settings.get(
                    "CONFIDENCE_THRESHOLD", settings.get("confidence_threshold", 0.98)
                )
            )
            self.MODEL_MISSING_BEHAVIOR = int(
                settings.get(
                    "MODEL_MISSING_BEHAVIOR", settings.get("model_missing_behavior", 0)
                )
            )
            self.SUMMARY_MAX_ENTRIES = int(
                settings.get(
                    "SUMMARY_MAX_ENTRIES", settings.get("summary_max_entries", 5000)
                )
            )
            if hasattr(self, "dry_run_cb"):
                self.DRY_RUN = self.dry_run_cb.isChecked()
            else:
                dry_run_val = str(
                    settings.get("dry_run", settings.get("dry_run_mode", "False"))
                ).strip().lower()
                self.DRY_RUN = dry_run_val in ("true", "1", "yes")

            # ViTrox Automation Settings
            vitrox_sec = self.config["ViTroxAutomation"] if self.config.has_section("ViTroxAutomation") else {}
            self.ENABLE_VITROX_PASTE = vitrox_sec.getboolean("enable_vitrox_paste", fallback=True) if hasattr(vitrox_sec, "getboolean") else True
            self.VITROX_WINDOW_TITLE = vitrox_sec.get("window_title", fallback="ViTrox Verification Tool Solution") if hasattr(vitrox_sec, "get") else "ViTrox Verification Tool Solution"
            self.VITROX_BARCODE_MODE = vitrox_sec.get("barcode_mode", fallback="Auto") if hasattr(vitrox_sec, "get") else "Auto"
            self.VITROX_SPACE_HANDLING = vitrox_sec.get("space_handling", fallback="none") if hasattr(vitrox_sec, "get") else "none"
            self.VITROX_PRESS_ENTER = vitrox_sec.getboolean("press_enter", fallback=True) if hasattr(vitrox_sec, "getboolean") else True

            if hasattr(self, "settings"):
                self.settings.update(
                    {
                        "enable_summary_ini": settings.getboolean(
                            "enable_summary_ini", fallback=True
                        ),
                        "enable_json_read": settings.getboolean(
                            "enable_json_read", fallback=False
                        ),
                        "confidence_threshold": self.CONFIDENCE_THRESHOLD,
                        "model_missing_behavior": self.MODEL_MISSING_BEHAVIOR,
                        "dry_run": self.DRY_RUN,
                        "enable_vitrox_paste": self.ENABLE_VITROX_PASTE,
                        "vitrox_window_title": self.VITROX_WINDOW_TITLE,
                        "vitrox_barcode_mode": self.VITROX_BARCODE_MODE,
                        "vitrox_space_handling": self.VITROX_SPACE_HANDLING,
                        "vitrox_press_enter": self.VITROX_PRESS_ENTER,
                    }
                )

            self.SUPPORTED_EXTENSIONS = (".jpg",)

            for _dir, _name in [
                (self.SUMMARY_OUTPUT_DIR, "SUMMARY_OUTPUT_DIR"),
                (self.WORKING_DIR, "WORKING_DIR"),
                (self.OUTPUT_STORAGE, "OUTPUT_STORAGE"),
            ]:
                if _dir:
                    try:
                        os.makedirs(_dir, exist_ok=True)
                    except OSError as e:
                        self.signals.log.emit(
                            f"[WARN] Could not create {_name} ({_dir}): {e} — will retry when network is available."
                        )

            self.customer_config = configparser.ConfigParser()
            self.customer_config.optionxform = str
            self.customer_config_path = self.resource_path("confcustomer.ini")

            if not os.path.isfile(self.customer_config_path):
                self.signals.log.emit("[WARN] confcustomer.ini NOT FOUND.")
                if "CLIENT" not in self.customer_config:
                    self.customer_config["CLIENT"] = {}
            else:
                self.customer_config.read(self.customer_config_path)
                self.signals.log.emit("[OK] confcustomer.ini loaded")

            self.error_code_map = self.load_error_code_map(self.ERROR_CODE_FILE)

            # --- SYNC / LOCAL CACHE CONFIGURATION ---
            # Local Cache Folder Structure (hardcoded):
            # cache/
            # ├── weights/            (Temporary AI model weights .pt)
            # ├── summary/            (Temporary summary.ini output logs)
            # └── unknown_collection/ (Temporary unclassified defect images before server sync)
            self.CACHE_DIR = os.path.join(base_dir, "cache")
            self.CACHE_WEIGHTS_DIR = os.path.join(self.CACHE_DIR, "weights")
            self.CACHE_SUMMARY_DIR = os.path.join(self.CACHE_DIR, "summary")
            self.CACHE_UNKNOWN_DIR = os.path.join(self.CACHE_DIR, "unknown_collection")

            if self.config.has_section("Sync"):
                sync_sec = self.config["Sync"]
            else:
                sync_sec = {}

            self.SYNC_ENABLED = sync_sec.getboolean("enable_sync_cache", fallback=False)
            self.SYNC_CACHE_WEIGHTS = sync_sec.getboolean("cache_weights", fallback=True)
            self.SYNC_DELETE_MODEL = sync_sec.getboolean("delete_model_after_process", fallback=True)
            self.SYNC_PUSH_SERVER = sync_sec.getboolean("push_data_to_server", fallback=True)
            self.SYNC_PUSH_UNKNOWN = sync_sec.getboolean("push_unknown", fallback=True)
            self.SYNC_CLEANUP_MODE = sync_sec.get(
                "cleanup_mode", "Delete When Switching to Next Model (Recommended)"
            ).strip()

            # Automatically ensure all empty cache subfolders exist
            for sub_dir in [self.CACHE_DIR, self.CACHE_WEIGHTS_DIR, self.CACHE_SUMMARY_DIR, self.CACHE_UNKNOWN_DIR]:
                try:
                    os.makedirs(sub_dir, exist_ok=True)
                except Exception:
                    pass

            if self.SYNC_ENABLED:
                self.signals.log.emit(f"    [SYNC] Local Cache Pipeline ENABLED: '{self.CACHE_DIR}'")

            self.signals.log.emit("[OK] Configuration loaded successfully")
            self.signals.log.emit(
                f"Monitored path: '{self.OUTPUT_DIR}' | Prefix: '{self.MACHINE_PREFIX or 'None'}' (Mode: {self.OUTPUT_DIR_MODE})"
            )

        except Exception as e:
            # Log but do NOT re-raise — a config error must not crash the whole dashboard
            self.signals.log.emit(f"[ERROR] Error loading configuration: {e}")
            # Set safe defaults so the rest of the UI still initialises
            if not hasattr(self, "CONFIDENCE_THRESHOLD"):
                self.CONFIDENCE_THRESHOLD = 0.98
            if not hasattr(self, "MODEL_MISSING_BEHAVIOR"):
                self.MODEL_MISSING_BEHAVIOR = 0
            if not hasattr(self, "SUMMARY_MAX_ENTRIES"):
                self.SUMMARY_MAX_ENTRIES = 5000
            if not hasattr(self, "SUMMARY_OUTPUT_DIR"):
                self.SUMMARY_OUTPUT_DIR = ""
            if not hasattr(self, "OUTPUT_STORAGE") or not self.OUTPUT_STORAGE:
                self.OUTPUT_STORAGE = (
                    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Temporary Test result"
                )
            if not hasattr(self, "WORKING_DIR"):
                self.WORKING_DIR = ""
            if not hasattr(self, "DRY_RUN"):
                self.DRY_RUN = False
            if not hasattr(self, "customer_config"):
                self.customer_config = configparser.ConfigParser()
                self.customer_config["CLIENT"] = {}
            if not hasattr(self, "error_code_map"):
                self.error_code_map = {}

    def import_model_to_cache(self, model_filename):
        """
        Import/download weights model (.pt) from server/network WEIGHTS_DIR
        into local cache/weights directory for fast local classification.
        Returns: (model_path, success_bool)
        """
        if not getattr(self, "SYNC_ENABLED", False) or not getattr(self, "SYNC_CACHE_WEIGHTS", False):
            direct_path = os.path.join(self.WEIGHTS_DIR, model_filename)
            return direct_path, os.path.isfile(direct_path)

        weights_target_dir = getattr(self, "CACHE_WEIGHTS_DIR", os.path.join(self.CACHE_DIR, "weights"))
        os.makedirs(weights_target_dir, exist_ok=True)
        local_model_path = os.path.join(weights_target_dir, model_filename)
        server_model_path = os.path.join(self.WEIGHTS_DIR, model_filename)

        # Check if model exists on server
        if not os.path.isfile(server_model_path):
            # Check if already in local cache/weights as fallback
            if os.path.isfile(local_model_path):
                self.signals.log.emit(
                    f"[SYNC] Model {model_filename} not found on server, but found in local cache/weights. Using local copy."
                )
                self.current_cached_model = model_filename
                return local_model_path, True
            return local_model_path, False

        # If already cached locally, check file integrity (size match)
        if os.path.isfile(local_model_path):
            try:
                server_size = os.path.getsize(server_model_path)
                local_size = os.path.getsize(local_model_path)
                if server_size == local_size and local_size > 0:
                    self.signals.log.emit(
                        f"[SYNC] Using cached local model: {model_filename} ({local_size / (1024*1024):.2f} MB)"
                    )
                    self.current_cached_model = model_filename
                    return local_model_path, True
            except Exception:
                pass

        # Copy model from server to local cache/weights
        try:
            self.signals.log.emit(
                f"[SYNC] Importing weights model {model_filename} from network to local cache/weights..."
            )
            shutil.copy2(server_model_path, local_model_path)
            model_size_mb = os.path.getsize(local_model_path) / (1024 * 1024)
            self.signals.log.emit(
                f"[SYNC] Successfully imported {model_filename} to local cache/weights ({model_size_mb:.2f} MB)"
            )
            self.current_cached_model = model_filename
            return local_model_path, True
        except Exception as e:
            self.signals.log.emit(
                f"[SYNC] Failed to cache model {model_filename} locally: {e}. Falling back to server path."
            )
            return server_model_path, os.path.isfile(server_model_path)

    def cleanup_cached_model(self, model_filename=None):
        """
        Delete cache/temporary model weights on local drive (cache/weights) to free space and prepare for next model.
        """
        target_dir = getattr(self, "CACHE_WEIGHTS_DIR", os.path.join(getattr(self, "CACHE_DIR", ""), "weights"))
        if not target_dir or not os.path.exists(target_dir):
            return

        target_file = model_filename or getattr(self, "current_cached_model", None)
        if target_file:
            local_path = os.path.join(target_dir, target_file)
            if os.path.isfile(local_path):
                try:
                    os.remove(local_path)
                    self.signals.log.emit(
                        f"[SYNC] Deleted local cached model: {target_file}"
                    )
                except Exception as e:
                    self.signals.log.emit(
                        f"[SYNC] Failed to delete local cached model {target_file}: {e}"
                    )
            if self.current_cached_model == target_file:
                self.current_cached_model = None
        else:
            # Clean all .pt files in cache/weights directory
            try:
                for f in os.listdir(target_dir):
                    if f.endswith(".pt"):
                        p = os.path.join(target_dir, f)
                        try:
                            os.remove(p)
                            self.signals.log.emit(f"[SYNC] Cleaned cached model: {f}")
                        except Exception:
                            pass
                self.current_cached_model = None
            except Exception as e:
                self.signals.log.emit(f"[SYNC] Error cleaning weights cache dir: {e}")

    def push_data_to_server(self, original_folder, target_folder, board_code=None, model_filename=None):
        """
        When classification is finished, push all output data (yoloAI.json, updated logs, unknown collections)
        from local working/target folder to the network / server folder.
        """
        if getattr(self, "DRY_RUN", False):
            self.signals.log.emit("   [SYNC] Dry-Run mode active: skipping push to server/machine folder.")
            return

        if not getattr(self, "SYNC_ENABLED", False) or not getattr(self, "SYNC_PUSH_SERVER", False):
            return

        try:
            self.signals.log.emit(
                f"[SYNC] Pushing processed data to server for {os.path.basename(original_folder)}..."
            )
            # If target_folder differs from original_folder (e.g. processed locally / dry-run), push results
            if os.path.abspath(original_folder) != os.path.abspath(target_folder):
                local_yolo_json = os.path.join(target_folder, "yoloAI.json")
                if os.path.isfile(local_yolo_json):
                    remote_yolo_json = os.path.join(original_folder, "yoloAI.json")
                    try:
                        shutil.copy2(local_yolo_json, remote_yolo_json)
                        self.signals.log.emit(f"   [SYNC] Pushed yoloAI.json to server folder.")
                    except Exception as e:
                        self.signals.log.emit(f"   [SYNC] Failed to push yoloAI.json: {e}")

                for root, dirs, files in os.walk(target_folder):
                    for file in files:
                        if file.endswith(("_annotated.jpg", ".txt", ".json")) and file != "3D_rep.txt":
                            rel_path = os.path.relpath(os.path.join(root, file), target_folder)
                            dest_file = os.path.join(original_folder, rel_path)
                            try:
                                os.makedirs(os.path.dirname(dest_file), exist_ok=True)
                                shutil.copy2(os.path.join(root, file), dest_file)
                            except Exception:
                                pass

            # Push unknown collections from cache/unknown_collection to server OUTPUT_STORAGE
            if (
                getattr(self, "SYNC_PUSH_UNKNOWN", True)
                and hasattr(self, "CACHE_UNKNOWN_DIR")
                and os.path.exists(self.CACHE_UNKNOWN_DIR)
            ):
                storage_base = (
                    getattr(self, "OUTPUT_STORAGE", "")
                    or r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Temporary Test result"
                )
                server_unknown_root = os.path.join(storage_base, "Unknown_Collection")
                try:
                    pushed_unknown = 0
                    for root, dirs, files in os.walk(self.CACHE_UNKNOWN_DIR):
                        for file in files:
                            if file == ".gitkeep":
                                continue
                            src_file = os.path.join(root, file)
                            rel_p = os.path.relpath(src_file, self.CACHE_UNKNOWN_DIR)
                            dst_file = os.path.join(server_unknown_root, rel_p)
                            os.makedirs(os.path.dirname(dst_file), exist_ok=True)
                            shutil.copy2(src_file, dst_file)
                            try:
                                os.remove(src_file)
                            except Exception:
                                pass
                            pushed_unknown += 1
                    if pushed_unknown > 0:
                        self.signals.log.emit(f"   [SYNC] Pushed {pushed_unknown} unknown defect image(s) to server Storage.")
                except Exception as e:
                    self.signals.log.emit(f"   [WARN] Error pushing unknown images to server: {e}")

            # Push summary logs from cache/summary to server SUMMARY_OUTPUT_DIR
            if hasattr(self, "CACHE_SUMMARY_DIR") and os.path.exists(self.CACHE_SUMMARY_DIR):
                try:
                    for file in os.listdir(self.CACHE_SUMMARY_DIR):
                        if file.endswith(".ini") and file != ".gitkeep":
                            src_sum = os.path.join(self.CACHE_SUMMARY_DIR, file)
                            dst_sum = os.path.join(self.SUMMARY_OUTPUT_DIR, file)
                            os.makedirs(self.SUMMARY_OUTPUT_DIR, exist_ok=True)
                            shutil.copy2(src_sum, dst_sum)
                except Exception as e:
                    self.signals.log.emit(f"   [WARN] Error pushing summary log to server: {e}")

            self.signals.log.emit(
                f"[SYNC] Data synchronization to server completed for {os.path.basename(original_folder)}."
            )
        except Exception as e:
            self.signals.log.emit(
                f"[SYNC] Error pushing data to server for {os.path.basename(original_folder)}: {e}"
            )

    @pyqtSlot(str, str)
    def show_barcode_dialog(self, folder_name, message):
        user_barcode, ok = QInputDialog.getText(self, "Barcode Missing", message)
        self.barcode_result = (user_barcode, ok)
        self.barcode_event.set()

    @pyqtSlot(str, str)
    def show_error_dialog(self, title, message):
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Warning)
        msg.setWindowTitle(title)
        msg.setText(message)
        msg.exec_()

    def get_all_run_folders(self):
        folders = []
        if not getattr(self, "OUTPUT_DIR", ""):
            return folders
        if not os.path.isdir(self.OUTPUT_DIR):
            self.signals.log.emit(
                f"[WARN] Monitored directory not found or inaccessible: '{self.OUTPUT_DIR}'"
            )
            return folders
        try:
            for f in os.listdir(self.OUTPUT_DIR):
                if "[@$@]" in f:
                    full_path = os.path.join(self.OUTPUT_DIR, f)
                    if os.path.isdir(full_path):
                        folders.append(full_path)
        except Exception as e:
            self.signals.log.emit(f"[WARN] Error reading {self.OUTPUT_DIR}: {e}")

        prefix = getattr(self, "MACHINE_PREFIX", "").strip()
        if prefix:
            folders = [
                f
                for f in folders
                if os.path.basename(f).lower().startswith(prefix.lower())
            ]
        return sorted(folders, key=os.path.getmtime)

    def is_folder_processed(self, folder):
        """Check if folder has already been processed by checking for yoloAI.json."""
        return os.path.isfile(os.path.join(folder, "yoloAI.json"))

    def write_yolo_ai_json(
        self,
        folder,
        board_code,
        model_filename,
        serial_number,
        final_result,
        start_time,
        end_time,
        total_images,
        falsecall_count,
        truecall_count,
        total_unknown,
        processed_image_details,
    ):
        """Write or update yoloAI.json directly in folder (or working_dir in dry-run) to mark it as processed."""
        os.makedirs(folder, exist_ok=True)
        log_path = os.path.join(folder, "yoloAI.json")
        tmp_path = os.path.join(folder, "yoloAI.json.tmp")

        customer_name, division_name = self.get_customer_info(board_code)

        entry = {
            "serial_number": serial_number,
            "final_result": final_result,
            "start_time": (
                start_time.strftime("%Y-%m-%d %H:%M:%S")
                if isinstance(start_time, datetime)
                else str(start_time)
            ),
            "end_time": (
                end_time.strftime("%Y-%m-%d %H:%M:%S")
                if isinstance(end_time, datetime)
                else str(end_time)
            ),
            "total_images": total_images,
            "falsecall": falsecall_count,
            "truecall": truecall_count,
            "unknown": total_unknown,
            "processed_images": [
                {
                    "original_image": item[0],
                    "class_name": item[1],
                    "output_image": item[2],
                    "defect_comment": item[3] if len(item) > 3 else "",
                }
                for item in processed_image_details
            ],
        }

        payload = {
            "model_name": board_code,
            "model_file": model_filename,
            "customer": customer_name,
            "division": division_name,
            "last_processed": datetime.now().isoformat(),
            "final_result": final_result,
            "serials": [entry],
        }

        if os.path.isfile(log_path):
            try:
                with open(log_path, "r", encoding="utf-8") as f:
                    existing = json.load(f)
                if isinstance(existing, dict) and "serials" in existing:
                    existing["serials"].append(entry)
                    if final_result == "FAIL":
                        existing["final_result"] = "FAIL"
                    existing["last_processed"] = datetime.now().isoformat()
                    payload = existing
            except Exception:
                pass

        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            os.replace(tmp_path, log_path)
            is_dry = getattr(self, "DRY_RUN", False)
            log_msg = (
                f"[DRY-RUN] Wrote yoloAI.json to working_dir for {os.path.basename(folder)}"
                if is_dry
                else f"[OK] Wrote yoloAI.json to {os.path.basename(folder)}"
            )
            self.signals.log.emit(log_msg)
            return True
        except Exception as e:
            self.signals.log.emit(
                f"[WARN] Failed to write yoloAI.json in {folder}: {e}"
            )
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
            return False

    def _move_file_safe(self, src_path, dest_dir):
        """
        Safely move src_path into dest_dir by copying, verifying file size, and only
        then removing the original. Leaves src_path untouched on any failure.
        """
        if not src_path or not os.path.isfile(src_path) or not dest_dir:
            return False
        try:
            os.makedirs(dest_dir, exist_ok=True)
            dest_path = os.path.join(dest_dir, os.path.basename(src_path))
            src_size = os.path.getsize(src_path)
            shutil.copy2(src_path, dest_path)
            if not os.path.isfile(dest_path) or os.path.getsize(dest_path) != src_size:
                self.signals.log.emit(
                    f"  [WARN] Verification failed moving {os.path.basename(src_path)} to {dest_dir}; keeping original in machine folder."
                )
                return False
            os.remove(src_path)
            return True
        except Exception as e:
            self.signals.log.emit(
                f"  [WARN] Failed to move {os.path.basename(src_path)} to {dest_dir}: {e}; keeping original in machine folder."
            )
            return False

    def _backup_original_file(self, src_path, backup_dir):
        """
        Copy the untouched original file into backup_dir before editing in-place.
        Does not overwrite an existing backup so multi-serial panels keep the true original.
        """
        if not backup_dir:
            return True
        if not src_path or not os.path.isfile(src_path):
            return False
        try:
            os.makedirs(backup_dir, exist_ok=True)
            dest_path = os.path.join(backup_dir, os.path.basename(src_path))
            if os.path.exists(dest_path):
                return True
            src_size = os.path.getsize(src_path)
            shutil.copy2(src_path, dest_path)
            if not os.path.isfile(dest_path) or os.path.getsize(dest_path) != src_size:
                self.signals.log.emit(
                    f"  [ERROR] Backup verification failed for {os.path.basename(src_path)} in {backup_dir} — skipping edit to protect original file."
                )
                return False
            self.signals.log.emit(
                f"  [BACKUP] Copied original {os.path.basename(src_path)} to output_storage before editing."
            )
            return True
        except Exception as e:
            self.signals.log.emit(
                f"  [ERROR] Failed to backup original {os.path.basename(src_path)} to {backup_dir}: {e} — skipping edit to protect original file."
            )
            return False

    def delete_pass_component_files(
        self,
        folder,
        primary_img_path,
        refdes=None,
        is_dry_run=False,
        dry_dest_folder=None,
        output_subdir=None,
    ):
        """
        In production (Real Run):
          Move the PASS (falsecall) image, plus any companion / follower images and .pgm
          files with the same reference designator (refdes), from the original machine folder
          into output_subdir (under output_storage) after verified copy.
        In dry-run:
          Do NOT delete, move, or copy any images.
        """
        if is_dry_run:
            self.signals.log.emit(
                f"🧪 [DRY-RUN] Skipping image move/delete for PASS refdes '{refdes}' (images left untouched)."
            )
            return

        if not output_subdir:
            self.signals.log.emit(
                f"  [WARN] No output_storage destination configured; keeping PASS files for refdes '{refdes}' in machine folder."
            )
            return

        moved_files = []
        moved_paths = set()

        # 1. Move the primary PASS image
        if os.path.isfile(primary_img_path):
            if self._move_file_safe(primary_img_path, output_subdir):
                moved_paths.add(os.path.abspath(primary_img_path))
                moved_files.append(os.path.basename(primary_img_path))

        # 2. Move direct companion .pgm file (same stem as primary image)
        primary_stem = os.path.splitext(primary_img_path)[0]
        companion_pgm = primary_stem + ".pgm"
        if (
            os.path.isfile(companion_pgm)
            and os.path.abspath(companion_pgm) not in moved_paths
        ):
            if self._move_file_safe(companion_pgm, output_subdir):
                moved_paths.add(os.path.abspath(companion_pgm))
                moved_files.append(os.path.basename(companion_pgm))

        # 3. If refdes is provided, move all companion/follower images and .pgm files with matching refdes
        if refdes:
            ref_lower = refdes.lower()
            try:
                for fn in os.listdir(folder):
                    full_p = os.path.join(folder, fn)
                    if (
                        not os.path.isfile(full_p)
                        or os.path.abspath(full_p) in moved_paths
                    ):
                        continue
                    stem, ext = os.path.splitext(fn)
                    ext_lower = ext.lower()
                    if ext_lower in (".jpg", ".jpeg", ".png", ".pgm"):
                        tokens = [t.lower() for t in re.split(r"[_\-]", stem)]
                        extracted = self.extract_refdes_from_filename(fn)
                        if ref_lower in tokens or (
                            extracted and extracted.lower() == ref_lower
                        ):
                            if self._move_file_safe(full_p, output_subdir):
                                moved_paths.add(os.path.abspath(full_p))
                                moved_files.append(fn)
            except Exception as e:
                self.signals.log.emit(
                    f"  [WARN] Error scanning folder for refdes {refdes} cleanup: {e}"
                )

        if moved_files:
            unique_moved = list(dict.fromkeys(moved_files))
            self.signals.log.emit(
                f"[MOVE PASS] Moved {len(unique_moved)} file(s) for refdes '{refdes}' to output_storage: {', '.join(unique_moved[:5])}{'...' if len(unique_moved) > 5 else ''}"
            )

    # ============================================================
    # POST-CLASSIFICATION CLEANUP HELPERS (PASS COMPONENTS)
    # ============================================================

    def _prune_components_recursive(self, obj, passed_lower):
        """Recursively walk JSON and remove component dicts whose ref_des is in passed_lower."""
        removed = 0
        if isinstance(obj, list):
            result = []
            for item in obj:
                if isinstance(item, dict):
                    meta = item.get("metadata")
                    ai_r = item.get("ai_result")
                    if (
                        isinstance(meta, dict)
                        and "ref_des" in meta
                        and isinstance(ai_r, list)
                    ):
                        raw_rd = str(meta["ref_des"]).strip().lower()
                        clean_rd = raw_rd.split(":")[-1].strip() if ":" in raw_rd else raw_rd
                        if raw_rd in passed_lower or clean_rd in passed_lower:
                            removed += 1
                            continue
                    elif "ref_des" in item:
                        raw_rd = str(item["ref_des"]).strip().lower()
                        clean_rd = raw_rd.split(":")[-1].strip() if ":" in raw_rd else raw_rd
                        if raw_rd in passed_lower or clean_rd in passed_lower:
                            removed += 1
                            continue
                pruned_item, sub = self._prune_components_recursive(item, passed_lower)
                result.append(pruned_item)
                removed += sub
            return result, removed
        elif isinstance(obj, dict):
            result_dict = {}
            for k, v in obj.items():
                pruned_v, sub = self._prune_components_recursive(v, passed_lower)
                result_dict[k] = pruned_v
                removed += sub
            return result_dict, removed
        return obj, 0

    def prune_airesult_json(self, folder, passed_lower, dry_dest_folder=None, backup_dir=None):
        """Feature 1: Remove pass component records from AIRESULT.json based on refdes."""
        json_path = os.path.join(folder, "AIRESULT.json")
        if not os.path.isfile(json_path):
            return
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            pruned_data, removed = self._prune_components_recursive(data, passed_lower)
            if removed > 0:
                if dry_dest_folder:
                    os.makedirs(dry_dest_folder, exist_ok=True)
                    dest_json_path = os.path.join(dry_dest_folder, "AIRESULT.json")
                    tmp_path = dest_json_path + ".tmp"
                    with open(tmp_path, "w", encoding="utf-8") as f:
                        json.dump(pruned_data, f, indent=2)
                    os.replace(tmp_path, dest_json_path)
                    self.signals.log.emit(
                        f"🧪 [DRY-RUN] Copied modified AIRESULT.json to working_dir: {removed} pass component record(s) removed."
                    )
                else:
                    if backup_dir and not self._backup_original_file(json_path, backup_dir):
                        return
                    tmp_path = json_path + ".tmp"
                    with open(tmp_path, "w", encoding="utf-8") as f:
                        json.dump(pruned_data, f, indent=2)
                    os.replace(tmp_path, json_path)
                    self.signals.log.emit(
                        f"  [CLEANUP-1] AIRESULT.json: {removed} pass component record(s) removed."
                    )
        except Exception as e:
            self.signals.log.emit(f"  [WARN] Error pruning AIRESULT.json: {e}")

    def zero_errcode_in_rep(self, folder, passed_lower, dry_dest_folder=None, backup_dir=None):
        """Feature 2: In cpi*.rep, change ErrCode (col 8) to '0' and clear defect desc for passed refdes."""
        try:
            rep_files = [
                f for f in os.listdir(folder)
                if f.lower().startswith("cpi") and f.lower().endswith(".rep")
            ]
            if not rep_files:
                return

            rep_path = os.path.join(folder, rep_files[0])
            with open(rep_path, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()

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

                raw_rd = parts[0]
                refdes = raw_rd.split(":")[-1].lower() if ":" in raw_rd else raw_rd.lower()

                if refdes in passed_lower and parts[8] != "0":
                    parts[8] = "0"
                    # Zero out / drop columns 9+
                    new_parts = parts[:9]
                    leading_ws = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
                    new_lines[i] = leading_ws + " ".join(new_parts) + "\n"
                    modified_count += 1

            if modified_count > 0:
                if dry_dest_folder:
                    os.makedirs(dry_dest_folder, exist_ok=True)
                    dest_rep_path = os.path.join(dry_dest_folder, rep_files[0])
                    tmp_path = dest_rep_path + ".tmp"
                    with open(tmp_path, "w", encoding="utf-8") as f:
                        f.writelines(new_lines)
                    os.replace(tmp_path, dest_rep_path)
                    self.signals.log.emit(
                        f"🧪 [DRY-RUN] Copied modified {rep_files[0]} to working_dir: ErrCode zeroed for {modified_count} line(s)."
                    )
                else:
                    if backup_dir and not self._backup_original_file(rep_path, backup_dir):
                        return
                    tmp_path = rep_path + ".tmp"
                    with open(tmp_path, "w", encoding="utf-8") as f:
                        f.writelines(new_lines)
                    os.replace(tmp_path, rep_path)
                    self.signals.log.emit(
                        f"  [CLEANUP-2] {os.path.basename(rep_path)}: ErrCode zeroed for {modified_count} line(s)."
                    )
        except Exception as e:
            self.signals.log.emit(f"  [WARN] Error modifying .rep file: {e}")

    def remove_from_3d_info(self, folder, passed_lower, dry_dest_folder=None, backup_dir=None):
        """Feature 3: Remove lines from 3D_info.txt matching passed refdes."""
        info_path = os.path.join(folder, "3D_info.txt")
        if not os.path.isfile(info_path):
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
            if removed > 0:
                if dry_dest_folder:
                    os.makedirs(dry_dest_folder, exist_ok=True)
                    dest_info_path = os.path.join(dry_dest_folder, "3D_info.txt")
                    tmp_path = dest_info_path + ".tmp"
                    with open(tmp_path, "w", encoding="utf-8") as f:
                        f.writelines(kept)
                    os.replace(tmp_path, dest_info_path)
                    self.signals.log.emit(
                        f"🧪 [DRY-RUN] Copied modified 3D_info.txt to working_dir: {removed} line(s) removed."
                    )
                else:
                    if backup_dir and not self._backup_original_file(info_path, backup_dir):
                        return
                    tmp_path = info_path + ".tmp"
                    with open(tmp_path, "w", encoding="utf-8") as f:
                        f.writelines(kept)
                    os.replace(tmp_path, info_path)
                    self.signals.log.emit(
                        f"  [CLEANUP-3] 3D_info.txt: {removed} line(s) removed."
                    )
        except Exception as e:
            self.signals.log.emit(f"  [WARN] Error modifying 3D_info.txt: {e}")

    def remove_from_3d_rep(self, folder, passed_lower, dry_dest_folder=None, backup_dir=None):
        """Feature 4: Remove lines from 3D_rep.txt matching passed refdes."""
        rep_path = os.path.join(folder, "3D_rep.txt")
        if not os.path.isfile(rep_path):
            return
        try:
            with open(rep_path, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()
            kept, removed = [], 0
            for line in lines:
                line_lower = line.lower()
                if line.startswith("Board:"):
                    kept.append(line)
                    continue
                if any(rd in line_lower for rd in passed_lower):
                    removed += 1
                else:
                    kept.append(line)
            if removed > 0:
                if dry_dest_folder:
                    os.makedirs(dry_dest_folder, exist_ok=True)
                    dest_rep_path = os.path.join(dry_dest_folder, "3D_rep.txt")
                    tmp_path = dest_rep_path + ".tmp"
                    with open(tmp_path, "w", encoding="utf-8") as f:
                        f.writelines(kept)
                    os.replace(tmp_path, dest_rep_path)
                    self.signals.log.emit(
                        f"🧪 [DRY-RUN] Copied modified 3D_rep.txt to working_dir: {removed} line(s) removed."
                    )
                else:
                    if backup_dir and not self._backup_original_file(rep_path, backup_dir):
                        return
                    tmp_path = rep_path + ".tmp"
                    with open(tmp_path, "w", encoding="utf-8") as f:
                        f.writelines(kept)
                    os.replace(tmp_path, rep_path)
                    self.signals.log.emit(
                        f"  [CLEANUP-4] 3D_rep.txt: {removed} line(s) removed."
                    )
        except Exception as e:
            self.signals.log.emit(f"  [WARN] Error modifying 3D_rep.txt: {e}")

    def modify_repair_ticket(self, folder, passed_lower, dry_dest_folder=None, backup_dir=None):
        """
        Feature 5: Edit repairTicket_pre.txt for all components classified as PASS.

        Line format (space-separated tokens):
          <refdes> ... <errcode> [#]pass ... <2D.jpg> <3D.jpg> - <status>

        For every line containing a passed refdes AND a [#]... token:
          1. Token immediately BEFORE the [#]... token  ->  '0'  (error code)
          2. Force the [#] token itself to '[#]pass'
          3. Last 4 tokens  ->  'noImage noImage - -'   (image section cleared)

        Before:  j4 ... 200 [#]pass 0 date user E_3428_j4.jpg D_j4.jpg - noImage
        After:   j4 ... 0 [#]pass 0 date user noImage noImage - -
        """
        ticket_path = os.path.join(folder, "repairTicket_pre.txt")
        if not os.path.isfile(ticket_path):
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

            if modified_count > 0:
                if dry_dest_folder:
                    os.makedirs(dry_dest_folder, exist_ok=True)
                    dest_ticket_path = os.path.join(dry_dest_folder, "repairTicket_pre.txt")
                    tmp_path = dest_ticket_path + ".tmp"
                    with open(tmp_path, "w", encoding="utf-8") as f:
                        f.writelines(new_lines)
                    os.replace(tmp_path, dest_ticket_path)
                    self.signals.log.emit(
                        f"🧪 [DRY-RUN] Copied modified repairTicket_pre.txt to working_dir: {modified_count} line(s) modified."
                    )
                else:
                    if backup_dir and not self._backup_original_file(ticket_path, backup_dir):
                        return
                    tmp_path = ticket_path + ".tmp"
                    with open(tmp_path, "w", encoding="utf-8") as f:
                        f.writelines(new_lines)
                    os.replace(tmp_path, ticket_path)
                    self.signals.log.emit(
                        f"  [CLEANUP-5] repairTicket_pre.txt: {modified_count} line(s) modified."
                    )
        except Exception as e:
            self.signals.log.emit(
                f"  [WARN] Error modifying repairTicket_pre.txt: {e}"
            )

    def post_classify_cleanup(self, folder, passed_refdes, dry_dest_folder=None, backup_dir=None):
        """Orchestrate post-classification cleanup for all PASS components."""
        if not passed_refdes:
            return

        passed_lower = {r.strip().lower() for r in passed_refdes if r and r.strip()}
        if not passed_lower:
            return

        mode_tag = "🧪 [DRY-RUN CLEANUP]" if dry_dest_folder else "🧹 [POST-CLEANUP]"
        dest_tag = f" -> working_dir ({os.path.basename(dry_dest_folder)})" if dry_dest_folder else ""
        self.signals.log.emit(
            f"{mode_tag} Cleaning files for {len(passed_lower)} passed refdes: {', '.join(sorted(passed_lower))}{dest_tag}"
        )
        self.prune_airesult_json(folder, passed_lower, dry_dest_folder=dry_dest_folder, backup_dir=backup_dir)
        self.zero_errcode_in_rep(folder, passed_lower, dry_dest_folder=dry_dest_folder, backup_dir=backup_dir)
        self.remove_from_3d_info(folder, passed_lower, dry_dest_folder=dry_dest_folder, backup_dir=backup_dir)
        self.remove_from_3d_rep(folder, passed_lower, dry_dest_folder=dry_dest_folder, backup_dir=backup_dir)
        self.modify_repair_ticket(folder, passed_lower, dry_dest_folder=dry_dest_folder, backup_dir=backup_dir)

    def read_summary_config_safe(self, summary_ini):
        """Safely read an INI file, auto-repairing or filtering any malformed lines if needed."""
        config = configparser.ConfigParser(strict=False)
        config.optionxform = str
        if not os.path.exists(summary_ini):
            config["Data"] = {}
            return config

        try:
            config.read(summary_ini, encoding="utf-8")
            if "Data" not in config:
                config["Data"] = {}
            return config
        except Exception as e:
            self.signals.log.emit(
                f"[WARN] Error reading {os.path.basename(summary_ini)}: {e}. Attempting auto-recovery..."
            )
            try:
                with open(summary_ini, "r", encoding="utf-8", errors="ignore") as f:
                    raw_lines = f.readlines()
                clean_lines = []
                for line in raw_lines:
                    s = line.strip()
                    if not s or s.startswith("#") or s.startswith(";") or s.startswith("[") or "=" in line or ":" in line:
                        clean_lines.append(line)
                config.read_string("".join(clean_lines))
                if "Data" not in config:
                    config["Data"] = {}
                return config
            except Exception as e_recovery:
                self.signals.log.emit(f"[ERROR] Could not recover {os.path.basename(summary_ini)}: {e_recovery}")
                config["Data"] = {}
                return config

    def get_active_summary_path(self):
        """Find the active summary file based on entry limit (directly targets highest index)"""
        max_entries = getattr(self, "SUMMARY_MAX_ENTRIES", 5000)

        if not getattr(self, "SUMMARY_OUTPUT_DIR", ""):
            return "summary.ini", "summary.ini"

        os.makedirs(self.SUMMARY_OUTPUT_DIR, exist_ok=True)

        try:
            existing_files = os.listdir(self.SUMMARY_OUTPUT_DIR)
        except Exception as e:
            self.signals.log.emit(f"[WARN] Failed to list summary directory: {e}")
            return os.path.join(self.SUMMARY_OUTPUT_DIR, "summary.ini"), "summary.ini"

        indices = []
        for f in existing_files:
            m = re.match(r"^summary(\d*)\.ini$", f, re.IGNORECASE)
            if m:
                num = int(m.group(1)) if m.group(1) else 1
                indices.append(num)

        highest = max(indices) if indices else 1
        file_name = "summary.ini" if highest == 1 else f"summary{highest}.ini"
        current_path = os.path.join(self.SUMMARY_OUTPUT_DIR, file_name)

        if not os.path.exists(current_path):
            return current_path, file_name

        config = self.read_summary_config_safe(current_path)
        count = len(config["Data"]) if "Data" in config else 0

        if count < max_entries:
            return current_path, file_name
        else:
            next_idx = highest + 1
            next_file = f"summary{next_idx}.ini"
            return os.path.join(self.SUMMARY_OUTPUT_DIR, next_file), next_file

    def extract_board_model(self, txt_path):
        try:
            with open(txt_path, "r") as f:
                for line in f:
                    if line.startswith("Board:"):
                        return line.split("Board:")[1].split(",")[0].strip()
        except Exception as e:
            self.signals.log.emit(f"Failed to read board code: {e}")
        return None

    def load_error_code_map(self, file_path):
        mapping = {}
        try:
            with open(
                self.resource_path(file_path), "r", encoding="utf-8", errors="ignore"
            ) as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue

                    parts = [p.strip() for p in line.split(";") if p.strip()]
                    if len(parts) >= 3:
                        mapping[parts[1].lower()] = parts[2]
            self.signals.log.emit(
                f"[OK] Loaded {len(mapping)} standardized error mappings from {file_path}"
            )
        except FileNotFoundError:
            self.signals.log.emit(
                f"[WARN] Error code file not found: {file_path}. Raw comments will be used."
            )
        except Exception as e:
            self.signals.log.emit(f"[WARN] Error loading {file_path}: {e}")
        return mapping

    def get_standardized_comment(self, raw_comment):
        if raw_comment:
            standardized = self.error_code_map.get(raw_comment.lower())
            if standardized:
                return standardized
            for key, value in self.error_code_map.items():
                if key in raw_comment.lower():
                    return value
        return raw_comment

    def extract_barcode_from_json(self, folder):
        if not self.settings["enable_json_read"]:
            self.signals.log.emit(
                "JSON reading is disabled in settings. Will prompt for barcode."
            )
            return {}

        barcode_map = {}

        try:
            json_path = os.path.join(folder, "extraBarcode.json")
            if not os.path.isfile(json_path):
                self.signals.log.emit(f"extraBarcode.json not found in {folder}")
                return barcode_map

            with open(json_path, "r", encoding="utf-8", errors="ignore") as f:
                data = json.load(f)

            boards = data.get("board", [])
            if not boards:
                self.signals.log.emit(
                    f"No board entries found in extraBarcode.json ({folder})"
                )
                return barcode_map

            for b in boards:
                board_number = str(b.get("board_number", "")).strip()
                board_barcode = b.get("board_barcode", "").strip()
                if board_number and board_barcode:
                    barcode_map[board_number] = {
                        "barcode": board_barcode,
                        "board_number": board_number,
                    }

            if barcode_map:
                self.signals.log.emit(
                    f"[OK] Extracted {len(barcode_map)} board barcodes from extraBarcode.json"
                )
            else:
                self.signals.log.emit(
                    f"No board_barcode found in extraBarcode.json ({folder})"
                )

            return barcode_map

        except json.JSONDecodeError:
            self.signals.log.emit(
                f"Invalid JSON format in extraBarcode.json ({folder})"
            )
        except Exception as e:
            self.signals.log.emit(
                f"Error extracting barcode from extraBarcode.json in {folder}: {e}"
            )

        # Fallback to vvtsBarcodes.txt if barcode_map is still empty
        if not barcode_map:
            vvts_path = os.path.join(folder, "vvtsBarcodes.txt")
            if os.path.isfile(vvts_path):
                try:
                    with open(vvts_path, "r", encoding="utf-8", errors="ignore") as f:
                        for line in f:
                            line = line.strip()
                            if ":" in line and not line.lower().startswith("panelbarcode:"):
                                parts = line.split(":", 1)
                                b_num = parts[0].strip()
                                b_bc = parts[1].strip()
                                if b_bc:
                                    barcode_map[b_num] = {"barcode": b_bc, "board_number": b_num}
                    if barcode_map:
                        self.signals.log.emit(
                            f"[OK] Extracted {len(barcode_map)} board barcodes from vvtsBarcodes.txt"
                        )
                except Exception as e:
                    self.signals.log.emit(f"Error reading vvtsBarcodes.txt: {e}")

        # Fallback to barcodes.txt if barcode_map is still empty
        if not barcode_map:
            bc_path = os.path.join(folder, "barcodes.txt")
            if os.path.isfile(bc_path):
                try:
                    with open(bc_path, "r", encoding="utf-8", errors="ignore") as f:
                        idx = 0
                        for line in f:
                            line = line.strip()
                            if "board barcode" in line.lower() and ":" in line:
                                b_bc = line.split(":", 1)[1].strip()
                                if b_bc:
                                    barcode_map[str(idx)] = {"barcode": b_bc, "board_number": str(idx)}
                                    idx += 1
                    if barcode_map:
                        self.signals.log.emit(
                            f"[OK] Extracted {len(barcode_map)} board barcodes from barcodes.txt"
                        )
                except Exception as e:
                    self.signals.log.emit(f"Error reading barcodes.txt: {e}")

        return barcode_map

    def extract_refdes_from_filename(self, filename):
        """
        Extract the reference designator (e.g. 'cr4', 'c549', 'ds1816', 'u200', 'j4')
        from a component image filename. Supports multi-letter prefixes (CR, DS, TP, SJ, etc.).
        """
        if not filename:
            return None
        stem = os.path.splitext(os.path.basename(filename))[0]
        # Remove known status/action suffixes at the end
        stem_cleaned = re.sub(
            r"_(?:falsecall|truecall|unknown|pass|fail|crop).*$",
            "",
            stem,
            flags=re.IGNORECASE,
        )

        # 1. Check tokens separated by _ or - (from right to left)
        # RefDes is typically the last token before any status suffix
        tokens = [t for t in re.split(r"[_\-]", stem_cleaned) if t]
        for token in reversed(tokens):
            if re.match(r"^[a-zA-Z]+\d+[a-zA-Z0-9]*$", token):
                return token.lower()

        # 2. Match token preceded by delimiter [_-] or start of string
        m = re.search(r"(?:^|[_\-])([a-zA-Z]+\d+[a-zA-Z0-9]*)", stem_cleaned)
        if m:
            return m.group(1).lower()

        # 3. Fallback: match 1+ letters followed by 1+ digits anywhere
        m = re.search(r"([a-zA-Z]+\d+)", stem_cleaned)
        return m.group(1).lower() if m else None

    def read_rep_file(self, folder):
        """Read and parse the .rep file to extract defect information"""
        rep_dict = {}
        try:
            rep_files = [
                f
                for f in os.listdir(folder)
                if f.lower().startswith("cpi") and f.lower().endswith(".rep")
            ]
            if not rep_files:
                self.signals.log.emit(f"[WARN] No .rep file found in {folder}")
                return {}

            rep_path = os.path.join(folder, rep_files[0])
            self.signals.log.emit(f"Reading rep file: {rep_path}")

            with open(rep_path, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()

            # Find where the actual data starts (after the header line with "RefDes")
            data_start_idx = 0
            for idx, line in enumerate(lines):
                if "RefDes" in line and "Feeder" in line:
                    data_start_idx = idx + 1
                    break

            # Parse each data line
            for line_num, line in enumerate(
                lines[data_start_idx:], start=data_start_idx + 1
            ):
                line = line.strip()
                if not line:
                    continue

                # Split by whitespace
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
                    # Check if there's an error code that's not 0
                    err_code = parts[8]
                    if err_code != "0":
                        # Join everything after index 8 as the defect description
                        raw_comment = (
                            " ".join(parts[9:]).strip()
                            if len(parts) > 9
                            else "Unknown Defect"
                        )

                        # Standardize the comment
                        standardized_comment = self.get_standardized_comment(
                            raw_comment
                        )
                        rep_dict[refdes] = standardized_comment

                        # Debug logging
                        if len(rep_dict) <= 5:
                            self.signals.log.emit(
                                f"  Line {line_num}: {refdes} → ErrCode: {err_code}, Raw: '{raw_comment}', Standardized: '{standardized_comment}'"
                            )

            self.signals.log.emit(
                f"[OK] Parsed {len(rep_dict)} defect entries from rep file"
            )
            return rep_dict

        except Exception as e:
            self.signals.log.emit(f"[WARN] Error reading .rep file in {folder}: {e}")
            import traceback

            self.signals.log.emit(traceback.format_exc())
            return {}

    def _folder_snapshot(self, folder):
        snapshot = {}
        for root, _, files in os.walk(folder):
            for fn in files:
                full = os.path.join(root, fn)
                try:
                    stat = os.stat(full)
                    rel = os.path.relpath(full, folder)
                    snapshot[rel] = (stat.st_size, stat.st_mtime)
                except Exception:
                    snapshot[rel] = None
        return snapshot

    def wait_before_process(self, seconds=1):
        """Fixed short wait before starting process/copy (replaces stability checks)."""
        end = time.time() + seconds
        while time.time() < end:
            if not self.running:
                return False
            time.sleep(0.1)
        return True

    def copy_and_verify(self, src, dst):
        # Single attempt, no retries and no extra waits.
        try:
            if os.path.exists(dst):
                shutil.rmtree(dst, ignore_errors=True)

            shutil.copytree(src, dst)
            self.signals.log.emit(
                f"Copied folder {os.path.basename(src)} -> working dir."
            )

            src_snap = self._folder_snapshot(src)
            dst_snap = self._folder_snapshot(dst)

            mismatch = []
            for rel, sstat in src_snap.items():
                dstat = dst_snap.get(rel)
                if sstat is None or dstat is None or sstat[0] != dstat[0]:
                    mismatch.append(rel)

            if not mismatch:
                self.signals.log.emit(
                    f"Verification OK for {os.path.basename(src)}."
                )
                return True
            self.signals.log.emit(
                f"Verification mismatch for {os.path.basename(src)}: {len(mismatch)} files."
            )
        except Exception as e:
            self.signals.log.emit(f"Error copying {src}: {e}")

        self.signals.log.emit(f"Failed to copy {os.path.basename(src)}.")
        try:
            shutil.rmtree(dst, ignore_errors=True)
        except Exception:
            pass
        return False

    def save_unknown_image(self, img_path, model_filename):
        try:
            model_sub = model_filename.replace(".pt", "")
            # If Sync to Server is enabled, save locally to cache/unknown_collection first
            if getattr(self, "SYNC_ENABLED", False) and hasattr(self, "CACHE_UNKNOWN_DIR"):
                unknown_root = os.path.join(self.CACHE_UNKNOWN_DIR, model_sub)
            else:
                storage_base = (
                    getattr(self, "OUTPUT_STORAGE", "")
                    or r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Temporary Test result"
                )
                unknown_root = os.path.join(
                    storage_base,
                    "Unknown_Collection",
                    model_sub,
                )
            os.makedirs(unknown_root, exist_ok=True)

            destination = os.path.join(unknown_root, os.path.basename(img_path))
            shutil.copy2(img_path, destination)

            self.signals.log.emit(f"Copied unknown image to {destination}")
        except Exception as e:
            self.signals.log.emit(
                f"[WARN] Failed to copy unknown image {img_path}: {e}"
            )

    def get_customer_info(self, board_code):
        try:
            match = re.match(r"^([A-Z]+)", board_code, re.IGNORECASE)
            if match:
                prefix = match.group(1).upper()
            else:
                self.signals.log.emit(
                    f"Could not extract alphabetic prefix from board_code: '{board_code}'."
                )
                return "UnknownCustomer", "UnknownDivision"

            if "CLIENT" not in self.customer_config:
                self.signals.log.emit(
                    f"Section [CLIENT] not present in confcustomer.ini."
                )
                return "UnknownCustomer", "UnknownDivision"

            if prefix not in self.customer_config["CLIENT"]:
                self.signals.log.emit(
                    f"Board prefix '{prefix}' not found in [CLIENT] section of confcustomer.ini."
                )
                return "UnknownCustomer", "UnknownDivision"

            raw_value = self.customer_config["CLIENT"][prefix]
            if "|" in raw_value:
                customer, division = raw_value.split("|", 1)
                return customer.strip(), division.strip()
            else:
                self.signals.log.emit(
                    f"Value for prefix '{prefix}' in confcustomer.ini does not contain '|' separator: '{raw_value}'."
                )
                return "UnknownCustomer", "UnknownDivision"

        except Exception as e:
            self.signals.log.emit(
                f"Error extracting customer info for '{board_code}': {e}"
            )
            return f"ErrorCustomer({type(e).__name__})", "ErrorDivision"

    def on_dry_run_toggled(self, checked):
        self.DRY_RUN = checked
        self.settings["dry_run"] = checked
        if checked:
            self.signals.log.emit(
                "[MODE] Dry-Run Mode ENABLED: Operating directly on original folder (read-only). No images are moved, copied, or deleted; modified report/ticket files and yoloAI.json will be saved to working_dir."
            )
        else:
            self.signals.log.emit(
                "[MODE] Dry-Run Mode DISABLED: PASS images/companions and pre-edit original files will be moved/backed up to output_storage, and cleanups will run on original machine folders."
            )

    def start_process(self):
        if self.running:
            return

        # Reload configuration so changes to path, prefix, or settings are picked up dynamically
        prev_output_dir = getattr(self, "OUTPUT_DIR", "")
        prev_prefix = getattr(self, "MACHINE_PREFIX", "")
        self.load_config()

        if self.OUTPUT_DIR != prev_output_dir or self.MACHINE_PREFIX != prev_prefix:
            with self.lock:
                self.processed_folders.clear()
            self.signals.log.emit(
                f"Path/Prefix changed. Scanning: {self.OUTPUT_DIR} (Prefix: '{self.MACHINE_PREFIX or 'None'}')"
            )
        else:
            self.signals.log.emit(
                f"Monitoring folder: {self.OUTPUT_DIR} (Prefix: '{self.MACHINE_PREFIX or 'None'}')"
            )

        self.running = True
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.start_btn.setProperty("status", "running")
        self.stop_btn.setProperty("status", "idle")
        self.update_button_styles()

        self.status_indicator.setText("🟢 ONLINE")

        if self.is_dark_theme:
            self.status_indicator.setStyleSheet("color: #00ff88; padding: 10px;")
        else:
            self.status_indicator.setStyleSheet(
                "color: #4caf50; padding: 10px; font-weight: bold;"
            )

        self.blink_timer.start(500)  # Start blinking
        threading.Thread(target=self.monitor_folders, daemon=True).start()
        self.append_log("[OK] System started")

    def stop_process(self):
        if not self.running:
            return
        self.running = False
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.start_btn.setProperty("status", "idle")
        self.stop_btn.setProperty("status", "stopped")
        self.update_button_styles()

        self.status_indicator.setText(" OFFLINE")

        if self.is_dark_theme:
            self.status_indicator.setStyleSheet("color: #ff4444; padding: 10px;")
        else:
            self.status_indicator.setStyleSheet(
                "color: #f44336; padding: 10px; font-weight: bold;"
            )

        self.blink_timer.stop()
        self.status_indicator.setGraphicsEffect(None)  # Reset any effects
        if getattr(self, "SYNC_ENABLED", False) and getattr(self, "SYNC_DELETE_MODEL", False):
            self.cleanup_cached_model()
        self.append_log("⏹ System stopped")

    def monitor_folders(self):
        """Monitor folders for new boards to process"""
        while self.running:
            try:
                folders = self.get_all_run_folders()
                for folder in folders:
                    if not self.running:
                        break

                    with self.lock:
                        if folder in self.processed_folders:
                            continue

                    is_dry = getattr(self, "DRY_RUN", False)

                    # Check if already processed
                    if is_dry:
                        dry_dest_folder = os.path.join(
                            self.WORKING_DIR, os.path.basename(folder)
                        )
                        if self.is_folder_processed(dry_dest_folder) or self.is_folder_processed(folder):
                            self.signals.log.emit(
                                f"Skipping {os.path.basename(folder)} - already processed (yoloAI.json found in dry-run/original folder)."
                            )
                            with self.lock:
                                self.processed_folders.add(folder)
                            continue
                    else:
                        if self.is_folder_processed(folder):
                            self.signals.log.emit(
                                f"Skipping {os.path.basename(folder)} - already processed (yoloAI.json found)."
                            )
                            with self.lock:
                                self.processed_folders.add(folder)
                            continue

                    if not self.wait_before_process(1):
                        continue

                    # In both modes, operate directly inside the original machine folder to eliminate slow folder copies.
                    # In Dry-Run mode, all original files and images remain untouched; only modified report/ticket files
                    # and yoloAI.json are saved to working_dir/<folder_name>.
                    target_folder = folder
                    if is_dry:
                        self.signals.log.emit(
                            f"🧪 [DRY-RUN] Operating directly in original folder: {os.path.basename(folder)} (Working dir: {dry_dest_folder})"
                        )

                    txt_path = os.path.join(target_folder, "3D_rep.txt")
                    if not os.path.isfile(txt_path):
                        self.signals.log.emit(
                            f"No 3D_rep.txt found in {os.path.basename(target_folder)}, skipping."
                        )
                        if self.settings.get("enable_vitrox_paste", True):
                            self.signals.log.emit(
                                f"[ViTrox Automation] No 3D_rep.txt found. Auto-pasting barcode to ViTrox..."
                            )
                            self.trigger_vitrox_auto_paste(target_folder or folder)
                        with self.lock:
                            self.processed_folders.add(folder)
                        continue

                    board_code = self.extract_board_model(txt_path)
                    if not board_code:
                        self.signals.log.emit(
                            f"Board code not found in {os.path.basename(target_folder)}, skipping."
                        )
                        if self.settings.get("enable_vitrox_paste", True):
                            self.signals.log.emit(
                                f"[ViTrox Automation] Board code missing. Auto-pasting barcode to ViTrox..."
                            )
                            self.trigger_vitrox_auto_paste(target_folder or folder)
                        with self.lock:
                            self.processed_folders.add(folder)
                        continue

                    model_filename = f"{board_code}.pt"

                    # --- SYNC / LOCAL CACHE MODEL INTEGRATION ---
                    if getattr(self, "SYNC_ENABLED", False) and getattr(self, "SYNC_CACHE_WEIGHTS", False):
                        # If switching models, clean up previous cached model from local before importing next model
                        if self.current_cached_model and self.current_cached_model != model_filename:
                            cleanup_mode = getattr(self, "SYNC_CLEANUP_MODE", "")
                            if "Next Model" in cleanup_mode or "Switching" in cleanup_mode:
                                self.signals.log.emit(
                                    f"SYNC Switching model: cleaning previous model {self.current_cached_model} from local cache before importing {model_filename}..."
                                )
                                self.cleanup_cached_model(self.current_cached_model)

                        model_path, model_found = self.import_model_to_cache(model_filename)
                    else:
                        model_path = os.path.join(self.WEIGHTS_DIR, model_filename)
                        model_found = os.path.isfile(model_path)

                    behavior = self.settings["model_missing_behavior"]

                    if not model_found:
                        self.signals.log.emit(f"[WARN] Missing model: {model_filename}")

                        if behavior == 0:  # Popup Error
                            self.signals.show_error.emit(
                                "Model Missing",
                                f"Model {model_filename} not found!\nThis board is untrained.",
                            )
                            self.signals.log.emit(
                                f"Skipping {model_filename} due to missing model (Popup Error Mode)"
                            )

                        elif behavior == 1:  # Skip Silently
                            self.signals.log.emit(
                                f"Skipping {model_filename} silently (Skip Silently Mode)"
                            )

                        elif behavior == 2:  # Skip & Log Only
                            self.signals.log.emit(
                                f"Skipping {model_filename} (Skip & Log Only Mode)"
                            )

                        # Auto-paste barcode to ViTrox even when model is not learned/untrained
                        if self.settings.get("enable_vitrox_paste", True):
                            self.signals.log.emit(
                                f"[ViTrox Automation] Model {model_filename} not learned. Auto-pasting barcode to ViTrox..."
                            )
                            self.trigger_vitrox_auto_paste(target_folder or folder)

                        with self.lock:
                            self.processed_folders.add(folder)
                        continue

                    if self.current_model != model_filename:
                        self.current_model = model_filename
                        self.detected_defects = []
                        self.signals.log.emit(
                            f" Switched to new model: {model_filename}"
                        )

                    if model_filename not in self.processed_models:
                        self.processed_models.add(model_filename)
                        self.model_history_list.addItem(f"{model_filename}")
                        self.signals.log.emit(
                            f"Added {model_filename} to model history"
                        )

                    self.signals.stats.emit({"current_board": board_code})
                    self.current_model_name = model_filename

                    self.signals.log.emit(
                        f"Loading model {model_filename} for folder {os.path.basename(target_folder)}"
                    )

                    try:
                        # pyrefly: ignore [missing-import]
                        from ultralytics import YOLO
                    except Exception as e:
                        self.signals.log.emit(f"Failed to import ultralytics: {e}")
                        with self.lock:
                            self.processed_folders.add(folder)
                        continue

                    try:
                        model = YOLO(model_path)
                    except Exception as e:
                        self.signals.log.emit(
                            f"Failed to load model {model_filename}: {e}"
                        )
                        with self.lock:
                            self.processed_folders.add(folder)
                        continue

                    try:
                        self.process_folder(
                            target_folder, board_code, model_filename, model
                        )
                    except Exception as e:
                        self.signals.log.emit(
                            f"Error while processing folder {os.path.basename(target_folder)}: {e}"
                        )

                    # --- POST-PROCESSING: PUSH ALL DATA TO SERVER & CLEAN CACHE ---
                    if getattr(self, "SYNC_ENABLED", False):
                        if getattr(self, "SYNC_PUSH_SERVER", False):
                            self.push_data_to_server(
                                original_folder=folder,
                                target_folder=target_folder,
                                board_code=board_code,
                                model_filename=model_filename,
                            )

                        cleanup_mode = getattr(self, "SYNC_CLEANUP_MODE", "")
                        if getattr(self, "SYNC_DELETE_MODEL", False) and "Folder" in cleanup_mode:
                            del model
                            import gc
                            gc.collect()
                            self.cleanup_cached_model(model_filename)

                    # --- POST-PROCESSING: AUTO-PASTE BARCODE TO VITROX ---
                    if self.settings.get("enable_vitrox_paste", True):
                        self.trigger_vitrox_auto_paste(
                            target_folder or folder,
                            fallback_barcode=getattr(self, "last_processed_serial", None),
                        )

                    with self.lock:
                        self.processed_folders.add(folder)

                    time.sleep(1)

            except Exception as e:
                self.signals.log.emit(f"Error in monitoring thread: {e}")
                if not self.running:
                    self.signals.log.emit("Monitoring stopped.")
                    self.finished_processing.emit("stopped")
                    break
                time.sleep(1)

    def process_folder(self, folder, board_code, model_filename, model):
        """Process a folder with YOLO model"""
        start_time = datetime.now()
        folder_start_time = datetime.now()
        machine_folder_name = os.path.basename(folder)
        is_dry = getattr(self, "DRY_RUN", False)
        dry_dest_folder = (
            os.path.join(self.WORKING_DIR, machine_folder_name)
            if is_dry and getattr(self, "WORKING_DIR", "")
            else None
        )
        output_storage_base = (
            getattr(self, "OUTPUT_STORAGE", "")
            or r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Temporary Test result"
        )
        output_subdir = os.path.join(output_storage_base, machine_folder_name)

        self.signals.log.emit(f"Processing folder: {machine_folder_name}")
        if not is_dry:
            self.signals.log.emit(f"Storage destination: {output_subdir}")

        serial_map = self.extract_barcode_from_json(folder)

        if not serial_map:
            folder_name = os.path.basename(folder)
            self.signals.log.emit(
                f"No valid barcode found in extraBarcode.json. Requesting user input..."
            )

            self.barcode_event.clear()
            self.signals.request_barcode.emit(
                folder_name,
                f"No barcode detected in extraBarcode.json for folder:\n{folder_name}\n\n"
                f"Please scan or manually enter the barcode to proceed:",
            )

            if not self.barcode_event.wait(timeout=300):
                self.signals.log.emit(
                    f"Barcode input timeout for {folder_name}. Skipping."
                )
                return

            user_barcode, ok = self.barcode_result

            if not ok or not user_barcode:
                self.signals.log.emit(
                    f"User cancelled barcode entry for {folder_name}. Skipping."
                )
                return

            self.signals.log.emit(f"User provided barcode: {user_barcode}")

            # Create a dummy serial_map entry.
            serial_map = {
                "no_image_file.dummy": {"barcode": user_barcode, "board_number": "000"}
            }

        image_files = [
            f
            for f in os.listdir(folder)
            if f.lower().endswith((".png", ".jpg", ".jpeg"))
            and f.upper().startswith("E")
        ]

        classification_results = []
        processed_image_details = []
        falsecall_count = truecall_count = total_unknown = total_images = 0
        all_image_info = []
        all_image_times = []
        final_result = "PASS"  # Default result
        total_folder_time = 0.0
        avg_time_per_image = 0.0

        # --- Determine if we actually have images to process ---
        has_actual_images = bool(image_files)

        if not has_actual_images:
            self.signals.log.emit(
                f"No E images found in {folder}. Assuming perfect product and logging as PASS."
            )

            if not image_files:
                image_files = ["no_image_file.dummy"]

            if "no_image_file.dummy" not in serial_map and serial_map:
                first_barcode = next(iter(serial_map.values()))["barcode"]
                serial_map["no_image_file.dummy"] = {
                    "barcode": first_barcode,
                    "board_number": "000",
                }
            elif not serial_map:
                serial_map = {
                    "no_image_file.dummy": {
                        "barcode": "UNKNOWN_BARCODE",
                        "board_number": "000",
                    }
                }

        mapped_serials = {}
        for img_file in image_files:
            if img_file == "no_image_file.dummy":
                if "no_image_file.dummy" in serial_map:
                    mapped_serials[img_file] = serial_map["no_image_file.dummy"]
                else:  # Fallback if dummy not explicitly mapped (should be caught by initial `if not serial_map` block)
                    mapped_serials[img_file] = {
                        "barcode": "UNKNOWN_BARCODE_FALLBACK",
                        "board_number": "000",
                    }
                continue  # Skip board number matching for dummy file

            match = re.match(r"E[_-]\d+[_-](\d+)", img_file, re.IGNORECASE)
            if match:
                board_num = match.group(1)
                found_mapping = False
                for key, info in serial_map.items():
                    if str(info.get("board_number", "")).strip() == board_num:
                        mapped_serials[img_file] = info
                        found_mapping = True
                        break
                if not found_mapping:
                    default_barcode = (
                        list(serial_map.values())[0]["barcode"]
                        if serial_map
                        else "UNKNOWN"
                    )
                    mapped_serials[img_file] = {
                        "barcode": default_barcode,
                        "board_number": board_num,
                    }
            else:
                default_barcode = (
                    list(serial_map.values())[0]["barcode"] if serial_map else "UNKNOWN"
                )
                mapped_serials[img_file] = {
                    "barcode": default_barcode,
                    "board_number": "N/A",
                }

            self.signals.log.emit(
                f"Mapping image {img_file}, board_num={mapped_serials[img_file]['board_number']}, "
                f"barcode={mapped_serials[img_file]['barcode']}"
            )
        serial_map = mapped_serials

        serial_groups = {}
        for img_file, info in serial_map.items():
            barcode = info.get("barcode", "UNKNOWN")
            serial_groups.setdefault(barcode, []).append(img_file)

        if not serial_groups:
            if serial_map:
                first_barcode = next(iter(serial_map.values()))["barcode"]
                serial_groups[first_barcode] = ["no_image_file.dummy"]
            elif user_barcode:
                serial_groups[user_barcode] = ["no_image_file.dummy"]
            else:
                self.signals.log.emit(
                    f"No valid serial numbers derived, even with extraBarcode.json or user input. Skipping folder {machine_folder_name}."
                )
                return

            end_time = datetime.now()

        for serial_number, image_files_in_group in serial_groups.items():
            if not self.running:
                self.signals.log.emit("Stop requested, aborting current folder...")
                return

            if not has_actual_images:
                self.signals.log.emit(
                    f"No actual images to process for serial {serial_number}. Marking as PASS."
                )
                if self.settings.get("enable_vitrox_paste", True):
                    self.signals.log.emit(
                        f"[ViTrox Automation] No images in folder (perfect board). Will paste barcode {serial_number} to ViTrox."
                    )
                classification_results = ["PASS"]
                final_result = "PASS"
                total_images = 0
                falsecall_count = 0
                truecall_count = 0
                total_unknown = 0
                avg_time_per_image = 0.0

                end_time = datetime.now()
                processed_image_details = []
                all_image_info = []

                total_folder_time = (datetime.now() - folder_start_time).total_seconds()

                self.signals.log.emit(
                    f"[OK] Folder processing complete: {serial_number} - {final_result} (No images processed)"
                )
                self.signals.log.emit(f"   Total folder time: {total_folder_time:.2f}s")

            else:
                # reset
                falsecall_count = truecall_count = total_unknown = total_images = 0
                all_image_info = []
                all_image_times = []
                classification_results = []  # Clear for actual image
                passed_refdes = set()

                rep_dict = self.read_rep_file(folder)
                self.signals.log.emit(
                    f"Loaded {len(rep_dict)} refdes entries from .rep file."
                )

                for img_file in image_files_in_group:
                    if img_file == "no_image_file.dummy":
                        continue

                    if not self.running:
                        self.signals.log.emit(
                            "Stop requested, aborting current folder..."
                        )
                        return

                    img_path = os.path.join(folder, img_file)
                    if not os.path.isfile(img_path):
                        self.signals.log.emit(
                            f"Image {img_file} missing in {machine_folder_name}, skipped."
                        )
                        continue

                    img_process_start_time = datetime.now()

                    try:
                        results = model(img_path)
                        probs = results[0].probs
                        top1_conf = float(probs.top1conf.item())
                        class_idx = int(probs.top1)
                        class_name = (
                            results[0].names[class_idx]
                            if top1_conf >= self.CONFIDENCE_THRESHOLD
                            else "unknown"
                        )

                        refdes = self.extract_refdes_from_filename(img_file)
                        standardized_comment_from_rep = (
                            rep_dict.get(refdes, "") if refdes else ""
                        )
                        if refdes and not standardized_comment_from_rep:
                            for k, v in rep_dict.items():
                                if k == refdes or k.startswith(f"{refdes}-") or k.startswith(f"{refdes}_") or refdes.startswith(f"{k}-") or refdes.startswith(f"{k}_"):
                                    standardized_comment_from_rep = v
                                    break

                        if refdes:
                            if standardized_comment_from_rep:
                                self.signals.log.emit(
                                    f"Found defect in REP for {refdes}: {standardized_comment_from_rep}"
                                )
                            else:
                                self.signals.log.emit(
                                    f"No defect found in REP for {refdes}"
                                )

                        # --- 3D Defect Failure Override ---
                        defect_3d_list = [
                            "BILLBOARD",
                            "COPLANARITY",
                            "LIFTED LEAD",
                            "MISSING",
                            "NON WETTING",
                            "RAISED",
                            "TOMBSTONED",
                        ]
                        if standardized_comment_from_rep.upper() in defect_3d_list:
                            # Override the AI's class_name to force a FAIL!
                            class_name = "truecall"
                            self.signals.log.emit(
                                f"[FORCE FAIL] Critical 3D Defect matched: {standardized_comment_from_rep.upper()}"
                            )
                        # ----------------------------------

                        actual_defect_comment = ""
                        class_name_for_filename_suffix = class_name

                        if class_name.lower() in ["unknown", "truecall"]:
                            if standardized_comment_from_rep:
                                actual_defect_comment = (
                                    standardized_comment_from_rep
                                )
                                class_name_for_filename_suffix = f"{class_name}_{standardized_comment_from_rep.replace(' ', '')}"
                            else:
                                actual_defect_comment = ""
                                class_name_for_filename_suffix = class_name

                        new_filename = f"{os.path.splitext(img_file)[0]}_{class_name_for_filename_suffix}.png"

                        if class_name.lower() == "falsecall":
                            result_status = "PASS"
                            falsecall_count += 1
                            if refdes:
                                passed_refdes.add(refdes.lower())
                            # In Real Run: move the PASS image and companion/follower images or .pgm files to output_storage
                            # In Dry Run: leave all images untouched
                            self.delete_pass_component_files(
                                folder,
                                img_path,
                                refdes,
                                is_dry_run=is_dry,
                                dry_dest_folder=dry_dest_folder,
                                output_subdir=output_subdir,
                            )
                        else:
                            result_status = "FAIL"
                            if class_name.lower() == "unknown":
                                total_unknown += 1
                                if not is_dry:
                                    self.save_unknown_image(img_path, model_filename)
                            elif class_name.lower() == "truecall":
                                truecall_count += 1

                            if refdes:
                                defect_desc = (
                                    actual_defect_comment
                                    if actual_defect_comment
                                    else class_name.upper()
                                )
                                defect_entry = (
                                    serial_number,
                                    refdes.upper(),
                                    defect_desc,
                                )
                                self.detected_defects.append(defect_entry)
                                self.signals.log.emit(
                                    f"Defect Added: {serial_number} (RefDes: {refdes.upper()}) - {defect_desc}"
                                )

                        classification_results.append(result_status)

                        board_num = serial_map[img_file].get("board_number", "N/A")
                        self.signals.log.emit(
                            f"[{'✅' if result_status == 'PASS' else '❌'}] Processed {img_file} | Barcode: {serial_number} | Board: {board_num} "
                            f"→ {class_name.upper()} (Conf: {top1_conf:.2f}) → {result_status}"
                        )

                        total_images += 1
                        processed_image_details.append(
                            (
                                img_file,
                                class_name,
                                new_filename,
                                actual_defect_comment,
                            )
                        )

                        img_process_end_time = datetime.now()
                        img_time_taken = (
                            img_process_end_time - img_process_start_time
                        ).total_seconds()
                        all_image_times.append(img_time_taken)

                        # Calculate timings within the loop to keep them updated
                        folder_end_time_current = datetime.now()
                        total_folder_time = (
                            folder_end_time_current - folder_start_time
                        ).total_seconds()
                        avg_time_per_image = (
                            sum(all_image_times) / len(all_image_times)
                            if all_image_times
                            else 0.0
                        )

                        self.signals.stats.emit(
                            {
                                "time_per_image": f"{avg_time_per_image:.3f}s",
                                "time_per_folder": f"{total_folder_time:.2f}s",
                                "new_process_row": {
                                    "folder": machine_folder_name,
                                    "image": img_file,
                                    "score": f"{top1_conf:.2f}",
                                    "time": f"{img_time_taken:.3f}s",
                                    "result": result_status,
                                },
                            }
                        )

                    except Exception as e:
                        self.signals.log.emit(f"Error processing {img_file}: {e}")
                        import traceback

                        self.signals.log.emit(traceback.format_exc())

                # Post-classification cleanup on machine folder (after backing up originals to output_storage in Real Run;
                # or selective copies to working_dir in Dry Run) for PASS components
                self.post_classify_cleanup(
                    folder,
                    passed_refdes,
                    dry_dest_folder=dry_dest_folder if is_dry else None,
                    backup_dir=output_subdir if not is_dry else None,
                )

                end_time = datetime.now()
                final_result = (
                    "PASS"
                    if all(r == "PASS" for r in classification_results)
                    and classification_results
                    else "FAIL"
                )

                self.signals.log.emit(
                    f"[OK] Folder processing complete: {serial_number} - {final_result}"
                )
                self.signals.log.emit(f"   Total folder time: {total_folder_time:.2f}s")
                self.signals.log.emit(
                    f"   Average time per image: {avg_time_per_image:.3f}s"
                )
                self.signals.log.emit(f"   Total images processed: {total_images}")

                # Update per-model stats
                m_stats = self.model_stats.setdefault(
                    model_filename, {"pass": 0, "total": 0}
                )
                m_stats["total"] += 1
                if final_result == "PASS":
                    m_stats["pass"] += 1
                    self.signals.stats.emit(
                        {"session_pass_inc": True, "last_result": "PASS"}
                    )
                else:
                    self.signals.stats.emit(
                        {"session_fail_inc": True, "last_result": "FAIL"}
                    )

                self.finished_processing.emit(
                    f"Processed board {board_code} with final result: {final_result}"
                )

            if self.settings["enable_summary_ini"]:
                try:
                    summary_ini, file_name = self.get_active_summary_path()
                    summary_config = self.read_summary_config_safe(summary_ini)

                    time_taken = (end_time - start_time).total_seconds()

                    if not processed_image_details and not has_actual_images:
                        all_image_info = []
                    elif not processed_image_details and has_actual_images:
                        all_image_info = []
                    else:
                        all_image_info = []
                        for (
                            original_img_file,
                            yolo_class_name,
                            _,
                            defect_comment,
                        ) in processed_image_details:
                            base_name_img = os.path.splitext(original_img_file)[0]
                            if yolo_class_name.lower() == "falsecall":
                                all_image_info.append(f"{base_name_img}_falsecall")
                            elif yolo_class_name.lower() == "truecall":
                                if defect_comment:
                                    all_image_info.append(
                                        f"{base_name_img}_truecall_{defect_comment.replace(' ', '')}"
                                    )
                                else:
                                    all_image_info.append(f"{base_name_img}_truecall")
                            elif yolo_class_name.lower() == "unknown":
                                if defect_comment:
                                    all_image_info.append(
                                        f"{base_name_img}_unknown_{defect_comment.replace(' ', '')}"
                                    )
                                else:
                                    all_image_info.append(f"{base_name_img}_unknown")
                            else:
                                all_image_info.append(
                                    f"{base_name_img}_{yolo_class_name}"
                                )

                    summary_line = (
                        f"{start_time.strftime('%Y-%m-%d %H:%M:%S')},"
                        f"{end_time.strftime('%Y-%m-%d %H:%M:%S')},"
                        f"{final_result},{model_filename},{total_images},"
                        f"{falsecall_count},{truecall_count},{total_unknown},"
                        f"{time_taken:.2f},{'|'.join(all_image_info)},{output_subdir}"
                    )

                    summary_key = f"{machine_folder_name}|{serial_number}"

                    os.makedirs(self.SUMMARY_OUTPUT_DIR, exist_ok=True)
                    if not os.path.exists(summary_ini):
                        with open(summary_ini, "w", encoding="utf-8") as f:
                            f.write("[Data]\n")
                            f.write(f"{summary_key} = {summary_line}\n")
                    elif summary_key in summary_config["Data"]:
                        summary_config["Data"][summary_key] = summary_line
                        with open(summary_ini, "w", encoding="utf-8") as configfile:
                            summary_config.write(configfile)
                    else:
                        with open(summary_ini, "a", encoding="utf-8") as configfile:
                            configfile.write(f"{summary_key} = {summary_line}\n")

                    self.signals.log.emit(
                        f"Summary updated in {file_name} for {summary_key}"
                    )

                except Exception as e:
                    self.signals.log.emit(
                        f"Failed to update summary.ini for {serial_number}: {e}"
                    )

            # Write yoloAI.json: directly in machine folder for production, or in working_dir for dry-run
            target_json_folder = dry_dest_folder if (is_dry and dry_dest_folder) else folder
            self.write_yolo_ai_json(
                folder=target_json_folder,
                board_code=board_code,
                model_filename=model_filename,
                serial_number=serial_number,
                final_result=final_result,
                start_time=start_time,
                end_time=end_time,
                total_images=total_images,
                falsecall_count=falsecall_count,
                truecall_count=truecall_count,
                total_unknown=total_unknown,
                processed_image_details=processed_image_details,
            )

            self.last_processed_serial = serial_number
            self.signals.stats.emit(
                {
                    "total_processed": self.stats["total_processed"] + 1,
                    "pass_count": self.stats["pass_count"]
                    + (1 if final_result == "PASS" else 0),
                    "fail_count": self.stats["fail_count"]
                    + (1 if final_result == "FAIL" else 0),
                    "unknown_count": self.stats["unknown_count"] + total_unknown,
                    "current_serial": serial_number,
                    "last_result": final_result,
                    "time_per_image": f"{avg_time_per_image:.3f}",
                    "time_per_folder": f"{total_folder_time:.2f}",
                    "update_yield": True,  # Flag to trigger yield update
                }
            )

    def trigger_vitrox_auto_paste(self, folder, fallback_barcode=None):
        """
        After folder processing settles, automatically extracts the barcode
        and pastes it into the ViTrox Verification Tool Solution window.
        """
        if not self.settings.get("enable_vitrox_paste", True):
            return

        try:
            from vitrox_automation import (
                ViTroxAutomation,
                extract_folder_barcodes,
                is_placeholder_barcode,
            )

            barcodes = extract_folder_barcodes(folder)

            def _add_fallback_board(val):
                bc = str(val or "").strip()
                if not bc or is_placeholder_barcode(bc):
                    return
                if bc not in barcodes["board_barcodes"]:
                    barcodes["board_barcodes"].append(bc)
                if not barcodes.get("primary_barcode") or is_placeholder_barcode(barcodes.get("primary_barcode")):
                    barcodes["primary_barcode"] = bc

            if fallback_barcode:
                _add_fallback_board(fallback_barcode)

            # Fallback to extract_barcode_from_json if no real barcode was found yet
            if not barcodes.get("primary_barcode") or is_placeholder_barcode(barcodes.get("primary_barcode")):
                json_serials = self.extract_barcode_from_json(folder)
                if json_serials:
                    for info in json_serials.values():
                        _add_fallback_board((info or {}).get("barcode", ""))

            # If still no usable barcode found, request input from user so paste can proceed
            if not barcodes.get("primary_barcode") or is_placeholder_barcode(barcodes.get("primary_barcode")):
                folder_name = os.path.basename(folder)
                self.signals.log.emit(
                    f"[ViTrox Automation] No valid barcode found in {folder_name}. Requesting user input..."
                )
                self.barcode_event.clear()
                self.signals.request_barcode.emit(
                    folder_name,
                    f"No barcode detected for folder:\n{folder_name}\n\n"
                    f"Please scan or manually enter the barcode to paste into ViTrox:",
                )
                if self.barcode_event.wait(timeout=300):
                    user_barcode, ok = self.barcode_result
                    if ok and user_barcode:
                        user_bc = user_barcode.strip()
                        if user_bc:
                            barcodes["primary_barcode"] = user_bc
                            if user_bc not in barcodes["board_barcodes"]:
                                barcodes["board_barcodes"].append(user_bc)
                            if not barcodes.get("panel_barcode") or is_placeholder_barcode(barcodes.get("panel_barcode")):
                                barcodes["panel_barcode"] = user_bc

            self.signals.log.emit(
                f"[ViTrox Automation] Extracted barcodes for {os.path.basename(folder)} | "
                f"panel='{barcodes.get('panel_barcode', '')}', "
                f"boards={barcodes.get('board_barcodes', [])[:3]}, "
                f"sources={barcodes.get('sources_found', [])}"
            )

            paster = ViTroxAutomation(
                window_title=self.settings.get(
                    "vitrox_window_title", "ViTrox Verification Tool Solution"
                ),
                barcode_mode=self.settings.get("vitrox_barcode_mode", "Auto"),
                press_enter=self.settings.get("vitrox_press_enter", True),
                space_handling=self.settings.get("vitrox_space_handling", "none"),
                log_callback=self.signals.log.emit,
            )
            paster.paste_barcode_async(barcodes)
        except Exception as e:
            self.signals.log.emit(
                f"[ViTrox Automation] Error initiating auto-paste: {e}"
            )

    @pyqtSlot(str)
    def append_log(self, message):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.log_text.append(f"[{timestamp}] {message}")
        scrollbar = self.log_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def update_current_time(self):
        current_time_str = datetime.now().strftime("%H:%M:%S")
        if hasattr(self, "current_time_header"):
            self.current_time_header.setText(current_time_str)
        if "current_time" in self.stat_labels:
            self.stat_labels["current_time"].setText(current_time_str)

    def toggle_blink(self):
        """Toggle status indicator visibility for blinking effect"""
        if not self.running:
            return
        self.blink_state = not self.blink_state
        if self.blink_state:
            self.status_indicator.setStyleSheet(
                "color: #00ff88; padding: 10px; background-color: rgba(0, 255, 136, 0.1); border-radius: 5px;"
            )
        else:
            self.status_indicator.setStyleSheet("color: #00ff88; padding: 10px;")

    def update_model_history_yield(self):
        """Update the model history list with current yields"""
        self.model_history_list.clear()
        for model_name in sorted(self.processed_models):
            stats = self.model_stats.get(model_name, {"pass": 0, "total": 0})
            total = stats["total"]
            pass_c = stats["pass"]
            yield_val = (pass_c / total * 100) if total > 0 else 0.0
            self.model_history_list.addItem(
                f"{model_name} | Yield: {yield_val:.1f}% ({pass_c}/{total})"
            )

        if self.model_history_list.count() == 0:
            self.history_stack.setCurrentIndex(0)
        else:
            self.history_stack.setCurrentIndex(1)

    @pyqtSlot(dict)
    def update_statistics(self, stats_dict):
        for key, value in stats_dict.items():
            if key == "new_process_row":
                # value is a dict: {'folder': ..., 'image': ..., 'score': ..., 'time': ..., 'result': ...}
                row_idx = self.process_table.rowCount()
                self.process_table.insertRow(row_idx)

                self.process_table.setItem(
                    row_idx, 0, QTableWidgetItem(str(value.get("folder", "")))
                )
                self.process_table.setItem(
                    row_idx, 1, QTableWidgetItem(str(value.get("image", "")))
                )
                self.process_table.setItem(
                    row_idx, 2, QTableWidgetItem(str(value.get("score", "")))
                )
                self.process_table.setItem(
                    row_idx, 3, QTableWidgetItem(str(value.get("time", "")))
                )

                result_str = str(value.get("result", ""))
                res_item = QTableWidgetItem(result_str)
                if result_str == "PASS":
                    res_item.setForeground(QBrush(QColor("#059669")))
                    res_item.setFont(QFont("Segoe UI", 10, QFont.Bold))
                elif result_str == "FAIL":
                    res_item.setForeground(QBrush(QColor("#dc2626")))
                    res_item.setFont(QFont("Segoe UI", 10, QFont.Bold))

                self.process_table.setItem(row_idx, 4, res_item)
                self.process_table.scrollToBottom()

                # Update current result card
                self.current_image_lbl.setText(
                    f"Current Test: {value.get('image', 'N/A')}"
                )
                self.res_time_lbl.setText(f"Time: {value.get('time', '0ms')}")

                # Dynamic visual PCB image loader matching mockup
                self.load_inspection_images(result_str == "FAIL")

                score_val = value.get("score", "0.0")
                if result_str == "PASS":
                    self.res_table.setItem(0, 2, QTableWidgetItem(str(score_val)))
                    self.res_table.setItem(1, 2, QTableWidgetItem("0.0"))
                else:
                    self.res_table.setItem(0, 2, QTableWidgetItem("0.0"))
                    self.res_table.setItem(1, 2, QTableWidgetItem(str(score_val)))

            elif key == "session_pass_inc":
                curr = int(self.session_pass_lbl.text())
                self.session_pass_lbl.setText(str(curr + 1))
            elif key == "session_fail_inc":
                curr = int(self.session_fail_lbl.text())
                self.session_fail_lbl.setText(str(curr + 1))

            elif key in self.stat_labels:
                if isinstance(self.stat_labels[key], QLabel):
                    self.stat_labels[key].setText(str(value))
                self.stats[key] = value

                # Dynamic color for result status
                if key == "last_result":
                    is_dark = (
                        getattr(self, "current_theme", "Night Mode") == "Night Mode"
                    )
                    if value == "PASS":
                        self.result_icon.icon_type = "check"
                        self.result_icon.color_hex = "#10b981"
                        self.result_icon.update()
                        self.overall_banner.setStyleSheet(
                            "color: #10b981; border: none; background: transparent;"
                        )
                        if is_dark:
                            self.overall_banner.parentWidget().setStyleSheet(
                                "#bannerContainer { background-color: #064e3b; border: 1px solid #065f46; border-radius: 6px; }"
                            )
                        else:
                            self.overall_banner.parentWidget().setStyleSheet(
                                "#bannerContainer { background-color: #d1fae5; border: 1px solid #10b981; border-radius: 6px; }"
                            )
                    elif value == "FAIL":
                        self.result_icon.icon_type = "x"
                        self.result_icon.color_hex = "#ef4444"
                        self.result_icon.update()
                        self.overall_banner.setStyleSheet(
                            "color: #ef4444; border: none; background: transparent;"
                        )
                        if is_dark:
                            self.overall_banner.parentWidget().setStyleSheet(
                                "#bannerContainer { background-color: #7f1d1d; border: 1px solid #991b1b; border-radius: 6px; }"
                            )
                        else:
                            self.overall_banner.parentWidget().setStyleSheet(
                                "#bannerContainer { background-color: #fee2e2; border: 1px solid #ef4444; border-radius: 6px; }"
                            )

        # Calculate and update model yield if requested
        if stats_dict.get("update_yield") or "current_board" in stats_dict:
            model_filename = getattr(self, "current_model_name", "N/A")
            if model_filename in self.model_stats:
                stats = self.model_stats[model_filename]
                total = stats["total"]
                pass_c = stats["pass"]
                yield_val = (pass_c / total * 100) if total > 0 else 0.0
                yield_text = f"{yield_val:.2f}% ({pass_c}/{total})"
                if "yield_per_model" in self.stat_labels:
                    self.stat_labels["yield_per_model"].setText(yield_text)

                self.update_model_history_yield()

    def reset_session_stats(self):
        self.session_pass_lbl.setText("0")
        self.session_fail_lbl.setText("0")
        self.overall_banner.setText("READY")

        # Reset result icon
        self.result_icon.icon_type = "check"
        self.result_icon.color_hex = "#10b981"
        self.result_icon.update()

        is_dark = getattr(self, "current_theme", "Night Mode") == "Night Mode"
        self.overall_banner.setStyleSheet(
            "color: #38bdf8; border: none; background: transparent;"
            if is_dark
            else "color: #1e3a8a; border: none; background: transparent;"
        )
        self.overall_banner.parentWidget().setStyleSheet(
            "#bannerContainer { background-color: #0f172a; border: 1px solid #1e293b; border-radius: 6px; }"
            if is_dark
            else "#bannerContainer { background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 6px; }"
        )

        # Reset labels
        if "total_processed" in self.stat_labels:
            self.stat_labels["total_processed"].setText("0")
        if "unknown_count" in self.stat_labels:
            self.stat_labels["unknown_count"].setText("0")
        if "current_board" in self.stat_labels:
            self.stat_labels["current_board"].setText("N/A")
        if "yield_per_model" in self.stat_labels:
            self.stat_labels["yield_per_model"].setText("0.00%")
        if "current_serial" in self.stat_labels:
            self.stat_labels["current_serial"].setText("N/A")
        if "time_per_image" in self.stat_labels:
            self.stat_labels["time_per_image"].setText("0.000")
        if "time_per_folder" in self.stat_labels:
            self.stat_labels["time_per_folder"].setText("0.00")

        # Reset internal tracking
        self.stats["total_processed"] = 0
        self.stats["pass_count"] = 0
        self.stats["fail_count"] = 0
        self.stats["unknown_count"] = 0
        self.stats["current_board"] = "N/A"
        self.stats["current_serial"] = "N/A"
        self.stats["time_taken"] = "0.00"
        self.stats["time_per_folder"] = "0.00"
        self.model_stats.clear()
        self.processed_models.clear()
        with self.lock:
            self.processed_folders.clear()

        self.process_table.setRowCount(0)
        self.model_history_list.clear()
        self.signals.log.emit("Session stats reset.")

    def load_inspection_images(self, is_fail):
        raw_path = self.resource_path("train_3d.png")
        annotated_path = self.resource_path(
            "defect_3d.png" if is_fail else "finetune_3d.png"
        )

        if os.path.exists(raw_path):
            pix = QPixmap(raw_path)
            self.raw_image_lbl.setPixmap(
                pix.scaled(280, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
        if os.path.exists(annotated_path):
            pix = QPixmap(annotated_path)
            self.annotated_image_lbl.setPixmap(
                pix.scaled(280, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )

    def update_button_styles(self):
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)
        self.stop_btn.style().unpolish(self.stop_btn)
        self.stop_btn.style().polish(self.stop_btn)

    def apply_dark_theme(self):
        """Apply the night mode dashboard theme"""
        self.current_theme = "Night Mode"

        # Update all VectorIcons in this page
        for icon in self.findChildren(VectorIcon):
            icon.update_theme("Night Mode")

        # Update button icons to white
        # Icons removed

        # Reset result banner container style for dark mode
        is_pass = self.overall_banner.text() == "PASS"
        is_fail = self.overall_banner.text() == "FAIL"
        if is_pass:
            self.result_icon.icon_type = "check"
            self.result_icon.color_hex = "#10b981"
            self.banner_container.setStyleSheet(
                "#bannerContainer { background-color: #064e3b; border: 1px solid #065f46; border-radius: 6px; }"
            )
        elif is_fail:
            self.result_icon.icon_type = "x"
            self.result_icon.color_hex = "#ef4444"
            self.banner_container.setStyleSheet(
                "#bannerContainer { background-color: #7f1d1d; border: 1px solid #991b1b; border-radius: 6px; }"
            )
        else:
            self.result_icon.icon_type = "check"
            self.result_icon.color_hex = "#38bdf8"
            self.banner_container.setStyleSheet(
                "#bannerContainer { background-color: #0c1a2e; border: 1px solid #1e293b; border-radius: 6px; }"
            )

        # Use stored widget reference — works even when embedded in dashboard
        target = (
            self._main_content_widget
            if hasattr(self, "_main_content_widget")
            else self.centralWidget()
        )
        if target is None:
            return
        target.setStyleSheet("""
            /* Base Style for Main Widget */
            QMainWindow, QWidget#mainWidget {
                background-color: #0b0f19;
            }
            
            QWidget {
                color: #f8fafc;
                font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif;
            }
            
            /* Control Frame (Start/Stop/Reset Button Box) */
            QFrame#controlFrame {
                background-color: #0f172a;
                border: 1px solid #1e293b;
                border-radius: 6px;
            }
            
            /* Cards Style */
            QFrame[card="true"] {
                background-color: #0f172a;
                border: 1px solid #1e293b;
                border-radius: 6px;
            }
            
            /* Group Boxes (Process Log & Model History) */
            QGroupBox { 
                font-weight: bold; 
                color: #38bdf8;
                border: 1px solid #1e293b; 
                border-radius: 6px;
                margin-top: 1.2em; 
                padding-top: 12px; 
                background-color: #0f172a;
            }
            QGroupBox::title {
                subcontrol-origin: margin; 
                subcontrol-position: top left;
                padding: 0 8px; 
                left: 12px;
                background-color: #0f172a;
            }
            
            /* Named labels (dark variants) */
            QLabel#subtitleLabel { color: #64748b; }
            QLabel#sectionHeaderLabel { color: #38bdf8; }
            QLabel#cardValueLabel { color: #f8fafc; }
            QLabel#accentValueLabel { color: #38bdf8; }
            QFrame#innerSep { background-color: #1e293b; }
            QCheckBox#dryRunCheckBox { color: #38bdf8; font-weight: bold; }
            
            /* Log and History widgets */
            QTextEdit#logTextEdit, QListWidget#historyList {
                background-color: #070a13;
                color: #f8fafc;
                border: 1px solid #1e293b;
                border-radius: 4px;
            }
            
            /* Buttons general */
            QPushButton {
                font-weight: bold;
                border-radius: 4px;
                padding: 8px 16px;
            }
            QPushButton#clearLogBtn {
                background-color: #1e293b;
                color: #94a3b8;
                border: 1px solid #334155;
                border-radius: 4px;
                padding: 4px 10px;
            }
            QPushButton#clearLogBtn:hover { background-color: #334155; }
            
            /* Start Button - Blue */
            QPushButton#startButton { 
                background-color: #1d4ed8; color: #ffffff; border: 1px solid #1e40af;
            }
            QPushButton#startButton:hover { background-color: #1e40af; }
            QPushButton#startButton:disabled { 
                background-color: #1e293b; color: #64748b; border: 1px solid #1e293b; 
            }
            
            /* Stop Button - Red */
            QPushButton#stopButton { 
                background-color: #b91c1c; color: #ffffff; border: 1px solid #991b1b;
            }
            QPushButton#stopButton[status="stopped"] { 
                background-color: #b91c1c; color: #ffffff; border: 1px solid #991b1b;
            }
            QPushButton#stopButton:hover { background-color: #991b1b; }
            QPushButton#stopButton:disabled { 
                background-color: #1e293b; color: #64748b; border: 1px solid #1e293b; 
            }
            
            /* Reset Button - Dark outline */
            QPushButton#resetButton { 
                background-color: #0f172a; color: #f8fafc; border: 1px solid #334155;
            }
            QPushButton#resetButton:hover { background-color: #1e293b; }
            QPushButton#resetButton:disabled { 
                background-color: #070a13; color: #64748b; border: 1px solid #1e293b; 
            }
            
            QScrollBar:vertical { 
                background: #0f172a; width: 12px; border-radius: 6px;
            }
            QScrollBar::handle:vertical { 
                background: #1e293b; border-radius: 6px; 
            }
            QScrollBar::handle:vertical:hover { background: #475569; }
        """)

    def apply_theme_from_config(self):
        import configparser

        config = configparser.ConfigParser()
        config.read("config.ini")
        theme = config.get("Settings", "theme", fallback="Light Mode")

        if theme == "Night Mode":
            self.apply_dark_theme()
        else:
            self.apply_industrial_theme()

    def create_vector_icon_pixmap(self, icon_type, color_hex, size=16):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        color = QColor(color_hex)
        pen = QPen(color, 2)
        painter.setPen(pen)
        w = size
        h = size
        rect = QRectF(1.5, 1.5, w - 3, h - 3)

        if icon_type == "play":
            painter.drawEllipse(rect)
            path = QPainterPath()
            path.moveTo(w * 0.4, h * 0.3)
            path.lineTo(w * 0.7, h * 0.5)
            path.lineTo(w * 0.4, h * 0.7)
            path.closeSubpath()
            painter.setBrush(QBrush(color))
            painter.drawPath(path)
        elif icon_type == "stop":
            painter.drawEllipse(rect)
            painter.setBrush(QBrush(color))
            painter.drawRect(QRectF(w * 0.35, h * 0.35, w * 0.3, h * 0.3))
        elif icon_type == "reset":
            painter.drawEllipse(rect)
            painter.drawArc(rect, 45 * 16, 270 * 16)
            path = QPainterPath()
            path.moveTo(w * 0.7, h * 0.3)
            path.lineTo(w * 0.85, h * 0.15)
            path.lineTo(w * 0.85, h * 0.45)
            path.closeSubpath()
            painter.setBrush(QBrush(color))
            painter.drawPath(path)

        painter.end()
        return pixmap

    def closeEvent(self, event):
        self.running = False
        event.accept()


def main(parent_root=None):
    """Main entry point"""
    app = QApplication(sys.argv)

    app.setFont(QFont("Segoe UI", 10))
    window = DefectDetectionUI()
    window.show()

    sys.exit(app.exec_())


if __name__ == "__main__":

    app = QApplication(sys.argv)
    window = DefectDetectionUI()
    window.show()
    sys.exit(app.exec_())
