import os
import sys
import time
import threading
from datetime import datetime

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

from PIL import Image
import logging
import glob
import re
import configparser
import tarfile
import socket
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

        self.start_time = time.time()

        self.base_font_size = 10
        self.scale_factor = 1.0

        self.load_config()

        self.settings = {
            "enable_ai_validation": True,
            "enable_result_txt": True,
            "enable_json_process_txt": True,
            "enable_json_read": True,
            "enable_tar_creation": True,
            "enable_summary_ini": True,
            "stability_wait": self.STABILITY_WAIT,
            "stability_checks": self.STABILITY_CHECKS,
            "confidence_threshold": self.CONFIDENCE_THRESHOLD,
            "model_missing_behavior": self.MODEL_MISSING_BEHAVIOR,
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

        # Button icons removed as per user request
        # Add buttons with equal stretch factors
        control_layout.addWidget(self.start_btn, 1)
        control_layout.addWidget(self.stop_btn, 1)
        control_layout.addWidget(self.reset_session_btn, 1)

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
            self.OUTPUT_DIR_MODE = paths.get("output_dir_mode", "Direct Path")
            if "Machine" in self.OUTPUT_DIR_MODE:
                self.OUTPUT_DIR = paths.get("output_dir_machine_base", "")
                self.MACHINE_PREFIX = paths.get("output_dir_machine_prefix", "")
            else:
                self.OUTPUT_DIR = paths.get("OUTPUT_DIR", paths.get("output_dir", ""))
                self.MACHINE_PREFIX = ""
            self.WEIGHTS_DIR = paths.get("WEIGHTS_DIR", paths.get("weights_dir", ""))
            self.SUMMARY_OUTPUT_DIR = paths.get(
                "SUMMARY_OUTPUT_DIR", paths.get("summary_output_dir", "")
            )
            self.OUTPUT_STORAGE = paths.get(
                "OUTPUT_STORAGE", paths.get("output_storage", "")
            )
            self.LOGMES_DIR = paths.get("LOGMES_DIR", paths.get("logmes_dir", ""))
            self.WORKING_DIR = paths.get("WORKING_DIR", paths.get("working_dir", ""))
            self.ERROR_CODE_FILE = paths.get(
                "ERROR_CODE_FILE", paths.get("error_code_file", "errorCode.txt")
            )
            self.PROCESS_RESULT_DIR = paths.get(
                "PROCESS_RESULT_DIR",
                paths.get("process_result_dir", "C:/ProcessResults"),
            )
            self.JSON_FILENAME_PATH = paths.get(
                "JSON_FILENAME_PATH", paths.get("json_filename_path", "")
            )

            settings = self.config["Settings"]
            self.CONFIDENCE_THRESHOLD = float(
                settings.get(
                    "CONFIDENCE_THRESHOLD", settings.get("confidence_threshold", 0.98)
                )
            )
            self.STABILITY_WAIT = int(
                settings.get("STABILITY_WAIT", settings.get("stability_wait", 2))
            )
            self.STABILITY_CHECKS = int(
                settings.get("STABILITY_CHECKS", settings.get("stability_checks", 2))
            )
            self.COPY_RETRIES = int(
                settings.get("COPY_RETRIES", settings.get("copy_retries", 3))
            )
            self.COPY_VERIFY_WAIT = int(
                settings.get("COPY_VERIFY_WAIT", settings.get("copy_verify_wait", 1))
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

            self.SUPPORTED_EXTENSIONS = (".jpg",)

            for _dir, _name in [
                (self.SUMMARY_OUTPUT_DIR, "SUMMARY_OUTPUT_DIR"),
                (self.WORKING_DIR, "WORKING_DIR"),
                (self.PROCESS_RESULT_DIR, "PROCESS_RESULT_DIR"),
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

            self.signals.log.emit("[OK] Configuration loaded successfully")

        except Exception as e:
            # Log but do NOT re-raise — a config error must not crash the whole dashboard
            self.signals.log.emit(f"[ERROR] Error loading configuration: {e}")
            # Set safe defaults so the rest of the UI still initialises
            if not hasattr(self, "CONFIDENCE_THRESHOLD"):
                self.CONFIDENCE_THRESHOLD = 0.98
            if not hasattr(self, "STABILITY_WAIT"):
                self.STABILITY_WAIT = 2
            if not hasattr(self, "STABILITY_CHECKS"):
                self.STABILITY_CHECKS = 2
            if not hasattr(self, "COPY_RETRIES"):
                self.COPY_RETRIES = 3
            if not hasattr(self, "COPY_VERIFY_WAIT"):
                self.COPY_VERIFY_WAIT = 1
            if not hasattr(self, "MODEL_MISSING_BEHAVIOR"):
                self.MODEL_MISSING_BEHAVIOR = 0
            if not hasattr(self, "SUMMARY_MAX_ENTRIES"):
                self.SUMMARY_MAX_ENTRIES = 5000
            if not hasattr(self, "SUMMARY_OUTPUT_DIR"):
                self.SUMMARY_OUTPUT_DIR = ""
            if not hasattr(self, "WORKING_DIR"):
                self.WORKING_DIR = ""
            if not hasattr(self, "PROCESS_RESULT_DIR"):
                self.PROCESS_RESULT_DIR = "C:/ProcessResults"
            if not hasattr(self, "customer_config"):
                self.customer_config = configparser.ConfigParser()
                self.customer_config["CLIENT"] = {}
            if not hasattr(self, "error_code_map"):
                self.error_code_map = {}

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
        try:
            for f in os.listdir(self.OUTPUT_DIR):
                if "[@$@]" in f:
                    full_path = os.path.join(self.OUTPUT_DIR, f)
                    if os.path.isdir(full_path):
                        folders.append(full_path)
        except Exception as e:
            self.signals.log.emit(f"[WARN] Error reading {self.OUTPUT_DIR}: {e}")

        if getattr(self, "MACHINE_PREFIX", ""):
            folders = [
                f
                for f in folders
                if os.path.basename(f).startswith(self.MACHINE_PREFIX)
            ]
        return sorted(folders, key=os.path.getmtime)

    def get_active_summary_path(self):
        """Find the active summary file based on entry limit"""
        base_name = "summary.ini"
        max_entries = getattr(self, "SUMMARY_MAX_ENTRIES", 5000)

        # 1. Start with summary.ini
        current_path = os.path.join(self.SUMMARY_OUTPUT_DIR, base_name)

        if not os.path.exists(current_path):
            return current_path, base_name

        # 2. Check if current file is full
        try:
            config = configparser.ConfigParser()
            config.optionxform = str
            config.read(current_path)
            if "Data" not in config or len(config["Data"]) < max_entries:
                return current_path, base_name
        except Exception:
            return current_path, base_name

        # 3. Look for summary2.ini, summary3.ini...
        i = 2
        while True:
            file_name = f"summary{i}.ini"
            current_path = os.path.join(self.SUMMARY_OUTPUT_DIR, file_name)
            if not os.path.exists(current_path):
                return current_path, file_name

            try:
                config = configparser.ConfigParser()
                config.optionxform = str
                config.read(current_path)
                if "Data" not in config or len(config["Data"]) < max_entries:
                    return current_path, file_name
            except Exception:
                return current_path, file_name

            i += 1
            if i > 1000:  # Safety break
                break

        return os.path.join(self.SUMMARY_OUTPUT_DIR, "summary.ini"), "summary.ini"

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
            return barcode_map
        except Exception as e:
            self.signals.log.emit(
                f"Error extracting barcode from extraBarcode.json in {folder}: {e}"
            )
            return barcode_map

    def extract_refdes_from_filename(self, filename):
        match = re.search(r"([a-z]\d+)", filename, re.IGNORECASE)
        return match.group(1).lower() if match else None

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

    def is_folder_stable(self, folder, wait=None, checks=None):
        wait = wait if wait is not None else self.STABILITY_WAIT
        checks = checks if checks is not None else self.STABILITY_CHECKS

        try:
            last = self._folder_snapshot(folder)
            for i in range(checks):
                for _ in range(wait):
                    if not self.running:
                        return False
                    time.sleep(1)

                current = self._folder_snapshot(folder)
                if current != last:
                    self.signals.log.emit(
                        f"Folder {os.path.basename(folder)} not stable (iteration {i+1}/{checks})."
                    )
                    last = current
                else:
                    self.signals.log.emit(
                        f"Folder {os.path.basename(folder)} stable check {i+1}/{checks}."
                    )
                    last = current
                    continue

            return True
        except Exception as e:
            self.signals.log.emit(f"Error checking folder stability for {folder}: {e}")
            return False

    def copy_and_verify(self, src, dst):
        for attempt in range(1, self.COPY_RETRIES + 1):
            try:
                if os.path.exists(dst):
                    shutil.rmtree(dst, ignore_errors=True)

                shutil.copytree(src, dst)
                self.signals.log.emit(
                    f"Copied folder (attempt {attempt}) {os.path.basename(src)} -> working dir."
                )

                src_snap = self._folder_snapshot(src)
                dst_snap = self._folder_snapshot(dst)

                mismatch = []
                for rel, sstat in src_snap.items():
                    dstat = dst_snap.get(rel)
                    if sstat is None or dstat is None:
                        mismatch.append(rel)
                        continue
                    if sstat[0] != dstat[0]:
                        mismatch.append(rel)

                if not mismatch:
                    self.signals.log.emit(
                        f"Verification OK for {os.path.basename(src)} on attempt {attempt}."
                    )
                    return True
                else:
                    self.signals.log.emit(
                        f"Verification mismatch on attempt {attempt} for {os.path.basename(src)}: {len(mismatch)} files."
                    )
                    time.sleep(self.COPY_VERIFY_WAIT)
            except PermissionError as e:
                self.signals.log.emit(
                    f"Permission error copying {src} (attempt {attempt}): {e}"
                )
                time.sleep(self.COPY_VERIFY_WAIT)
            except Exception as e:
                self.signals.log.emit(f"Error copying {src} (attempt {attempt}): {e}")
                time.sleep(self.COPY_VERIFY_WAIT)

        self.signals.log.emit(
            f"Failed to copy and verify {os.path.basename(src)} after {self.COPY_RETRIES} attempts."
        )
        try:
            shutil.rmtree(dst, ignore_errors=True)
        except Exception:
            pass
        return False

    def get_json_base_filename(self, max_wait_seconds=10, check_interval=0.5):
        if not self.JSON_FILENAME_PATH:
            self.signals.log.emit(
                "[WARN] JSON_FILENAME_PATH not configured in config.ini. Cannot use JSON filename."
            )
            return None

        monitor_directory = os.path.abspath(self.JSON_FILENAME_PATH)
        self.signals.log.emit(
            f"⏳ Monitoring directory for JSON files: '{monitor_directory}'"
        )

        if not os.path.isdir(monitor_directory):
            self.signals.log.emit(
                f"[ERROR] Configured JSON_FILENAME_PATH is not a valid directory: '{monitor_directory}'. Please check config.ini."
            )
            return None

        elapsed_time = 0
        json_file_path = None

        while elapsed_time < max_wait_seconds:
            found_json_files = glob.glob(os.path.join(monitor_directory, "*.json"))

            if not found_json_files:
                self.signals.log.emit(
                    f"   No JSON files found in '{os.path.basename(monitor_directory)}'. Waiting... ({elapsed_time:.1f}s/{max_wait_seconds}s)"
                )
            else:
                found_json_files.sort(key=os.path.getmtime, reverse=True)
                latest_json_path = found_json_files[0]

                try:
                    file_size = os.path.getsize(latest_json_path)
                    if file_size == 0:
                        self.signals.log.emit(
                            f"   Latest JSON file '{os.path.basename(latest_json_path)}' found but is empty. Waiting for content... ({elapsed_time:.1f}s/{max_wait_seconds}s)"
                        )
                        time.sleep(check_interval)
                        elapsed_time += check_interval
                        QApplication.processEvents()
                        continue

                    with open(latest_json_path, "r", encoding="utf-8") as f:
                        content_check = f.read(1024)
                        if not content_check.strip().startswith(
                            "{"
                        ) and not content_check.strip().startswith("["):
                            self.signals.log.emit(
                                f"   Latest JSON file '{os.path.basename(latest_json_path)}' content doesn't start with '{{' or '['. Not valid JSON structure. ({elapsed_time:.1f}s/{max_wait_seconds}s)"
                            )
                        else:
                            self.signals.log.emit(
                                f"[OK] Found and successfully read latest JSON file: '{os.path.basename(latest_json_path)}' ({elapsed_time:.1f}s/{max_wait_seconds}s)"
                            )
                            json_file_path = latest_json_path
                            break
                except IOError as e:
                    self.signals.log.emit(
                        f"   Latest JSON file '{os.path.basename(latest_json_path)}' found but cannot be opened (locked/permission?): {e} ({elapsed_time:.1f}s/{max_wait_seconds}s)"
                    )
                except Exception as e:
                    self.signals.log.emit(
                        f"   Unexpected error processing JSON file '{os.path.basename(latest_json_path)}': {e} ({elapsed_time:.1f}s/{max_wait_seconds}s)"
                    )

            time.sleep(check_interval)
            elapsed_time += check_interval
            QApplication.processEvents()

        if not json_file_path:
            self.signals.log.emit(
                f"[ERROR] Failed to find or read a stable JSON file in '{monitor_directory}' after {max_wait_seconds} seconds."
            )
            return None

        base_filename = os.path.splitext(os.path.basename(json_file_path))[0]
        self.signals.log.emit(
            f"📄 Successfully extracted base filename from '{os.path.basename(json_file_path)}': '{base_filename}'"
        )
        return base_filename

    def create_process_result_file(self, serial_number, final_result, start_time):
        try:
            json_base_filename = self.get_json_base_filename()

            if json_base_filename:
                filename = f"Process_{json_base_filename}.txt"
                self.signals.log.emit(f"📄 Using JSON-based filename: {filename}")
            else:
                timestamp_str = start_time.strftime("%Y%m%d%H%M%S")
                filename = f"Process_{timestamp_str}_{serial_number}.txt"
                self.signals.log.emit(
                    f"[WARN] Fallback to timestamp-based filename: {filename}"
                )

            filepath = os.path.join(self.PROCESS_RESULT_DIR, filename)

            result_code = "1,1" if final_result == "PASS" else "1,0"

            with open(filepath, "w") as f:
                f.write(result_code)

            self.signals.log.emit(
                f"[OK] Process result file created: {filename} ({result_code})"
            )

        except Exception as e:
            self.signals.log.emit(
                f"[WARN] Failed to create process result file for {serial_number}: {e}"
            )

    def save_unknown_image(self, img_path, model_filename):
        try:
            unknown_root = os.path.join(
                self.OUTPUT_STORAGE,
                "Unknown_Collection",
                model_filename.replace(".pt", ""),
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
                    f"🚨 Could not extract alphabetic prefix from board_code: '{board_code}'."
                )
                return "UnknownCustomer", "UnknownDivision"

            if "CLIENT" not in self.customer_config:
                self.signals.log.emit(
                    f"🚨 Section [CLIENT] not present in confcustomer.ini."
                )
                return "UnknownCustomer", "UnknownDivision"

            if prefix not in self.customer_config["CLIENT"]:
                self.signals.log.emit(
                    f"🚨 Board prefix '{prefix}' not found in [CLIENT] section of confcustomer.ini."
                )
                return "UnknownCustomer", "UnknownDivision"

            raw_value = self.customer_config["CLIENT"][prefix]
            if "|" in raw_value:
                customer, division = raw_value.split("|", 1)
                return customer.strip(), division.strip()
            else:
                self.signals.log.emit(
                    f"🚨 Value for prefix '{prefix}' in confcustomer.ini does not contain '|' separator: '{raw_value}'."
                )
                return "UnknownCustomer", "UnknownDivision"

        except Exception as e:
            self.signals.log.emit(
                f"🚨 Error extracting customer info for '{board_code}': {e}"
            )
            return f"ErrorCustomer({type(e).__name__})", "ErrorDivision"

    def start_process(self):
        if self.running:
            return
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

                    processed_folder_path = os.path.join(
                        self.OUTPUT_STORAGE, os.path.basename(folder)
                    )
                    if os.path.isdir(processed_folder_path):
                        self.signals.log.emit(
                            f"Skipping {os.path.basename(folder)} - already processed."
                        )
                        with self.lock:
                            self.processed_folders.add(folder)
                        continue

                    self.signals.log.emit(
                        f"Checking stability for {os.path.basename(folder)} ..."
                    )
                    stable = self.is_folder_stable(folder)
                    if not stable:
                        self.signals.log.emit(
                            f"{os.path.basename(folder)} not stable; skipping this cycle."
                        )
                        continue

                    dest_folder = os.path.join(
                        self.WORKING_DIR, os.path.basename(folder)
                    )
                    ok = self.copy_and_verify(folder, dest_folder)
                    if not ok:
                        self.signals.log.emit(
                            f"Skipping processing for {os.path.basename(folder)} due to copy/verify failure."
                        )
                        continue

                    txt_path = os.path.join(dest_folder, "3D_rep.txt")
                    if not os.path.isfile(txt_path):
                        self.signals.log.emit(
                            f"No 3D_rep.txt found in {os.path.basename(dest_folder)}, skipping."
                        )
                        shutil.rmtree(dest_folder, ignore_errors=True)
                        with self.lock:
                            self.processed_folders.add(folder)
                        continue

                    board_code = self.extract_board_model(txt_path)
                    if not board_code:
                        self.signals.log.emit(
                            f"Board code not found in {os.path.basename(dest_folder)}, skipping."
                        )
                        shutil.rmtree(dest_folder, ignore_errors=True)
                        with self.lock:
                            self.processed_folders.add(folder)
                        continue

                    model_filename = f"{board_code}.pt"
                    model_path = os.path.join(self.WEIGHTS_DIR, model_filename)

                    behavior = self.settings["model_missing_behavior"]

                    if not os.path.isfile(model_path):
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

                        # Clean up and skip
                        shutil.rmtree(dest_folder, ignore_errors=True)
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
                        f"Loading model {model_filename} for folder {os.path.basename(folder)}"
                    )

                    try:
                        # pyrefly: ignore [missing-import]
                        from ultralytics import YOLO
                    except Exception as e:
                        self.signals.log.emit(f"Failed to import ultralytics: {e}")
                        shutil.rmtree(dest_folder, ignore_errors=True)
                        with self.lock:
                            self.processed_folders.add(folder)
                        continue

                    try:
                        model = YOLO(model_path)
                    except Exception as e:
                        self.signals.log.emit(
                            f"Failed to load model {model_filename}: {e}"
                        )
                        shutil.rmtree(dest_folder, ignore_errors=True)
                        with self.lock:
                            self.processed_folders.add(folder)
                        continue

                    try:
                        self.process_folder(
                            dest_folder, board_code, model_filename, model
                        )
                    except Exception as e:
                        self.signals.log.emit(
                            f"Error while processing folder {os.path.basename(dest_folder)}: {e}"
                        )
                    finally:
                        try:
                            shutil.rmtree(dest_folder, ignore_errors=True)
                            self.signals.log.emit(
                                f"Cleaned up working folder {os.path.basename(dest_folder)}"
                            )
                        except Exception as e:
                            self.signals.log.emit(
                                f"Failed to cleanup working folder {dest_folder}: {e}"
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
        output_root = os.path.join(self.OUTPUT_STORAGE, machine_folder_name)
        output_subdir = os.path.join(output_root, "AI_Output")
        os.makedirs(output_subdir, exist_ok=True)

        self.signals.log.emit(f"📁 Processing folder: {machine_folder_name}")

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
        failed_image_details_for_tar = []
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

        txt_summary_path = os.path.join(output_root, "AI_Validation.txt")

        for serial_number, image_files_in_group in serial_groups.items():
            if not self.running:
                self.signals.log.emit("Stop requested, aborting current folder...")
                return

            if not has_actual_images:
                self.signals.log.emit(
                    f"No actual images to process for serial {serial_number}. Marking as PASS."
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
                failed_image_details_for_tar = []
                all_image_info = []

                total_folder_time = (datetime.now() - folder_start_time).total_seconds()

                self.signals.log.emit(
                    f"[OK] Folder processing complete: {serial_number} - {final_result} (No images processed)"
                )
                self.signals.log.emit(f"   Total folder time: {total_folder_time:.2f}s")

            else:
                # reset
                falsecall_count = truecall_count = total_unknown = total_images = 0
                failed_image_details_for_tar = []
                all_image_info = []
                all_image_times = []
                classification_results = []  # Clear for actual image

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

                        if refdes:
                            if standardized_comment_from_rep:
                                self.signals.log.emit(
                                    f"  🔍 Found defect in REP for {refdes}: {standardized_comment_from_rep}"
                                )
                            else:
                                self.signals.log.emit(
                                    f"  ℹ️ No defect found in REP for {refdes}"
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
                            # Override the AI's class_name to force a FAIL in the TAR file!
                            class_name = "truecall"
                            self.signals.log.emit(
                                f"  ⚠️ [FORCE FAIL] Critical 3D Defect matched: {standardized_comment_from_rep.upper()}"
                            )
                        # ----------------------------------

                        actual_defect_comment_for_tar = ""
                        class_name_for_filename_suffix = class_name

                        if class_name.lower() in ["unknown", "truecall"]:
                            if standardized_comment_from_rep:
                                actual_defect_comment_for_tar = (
                                    standardized_comment_from_rep
                                )
                                class_name_for_filename_suffix = f"{class_name}_{standardized_comment_from_rep.replace(' ', '')}"
                            else:
                                actual_defect_comment_for_tar = (
                                    ""  # truecall -> Truecall
                                )
                                class_name_for_filename_suffix = class_name

                        if class_name.lower() == "falsecall":
                            result_status = "PASS"
                            falsecall_count += 1
                        else:
                            result_status = "FAIL"
                            if class_name.lower() == "unknown":
                                total_unknown += 1
                                self.save_unknown_image(img_path, model_filename)
                            elif class_name.lower() == "truecall":
                                truecall_count += 1

                            if refdes:
                                defect_desc = (
                                    actual_defect_comment_for_tar
                                    if actual_defect_comment_for_tar
                                    else class_name.upper()
                                )
                                defect_entry = (
                                    serial_number,
                                    refdes.upper(),
                                    defect_desc,
                                )
                                self.detected_defects.append(defect_entry)
                                self.signals.log.emit(
                                    f"  📌 Defect Added: {serial_number} (RefDes: {refdes.upper()}) - {defect_desc}"
                                )

                            failed_image_details_for_tar.append(
                                {
                                    "refdes": refdes,
                                    "yolo_class_name": class_name,
                                    "actual_defect_comment_for_tar": actual_defect_comment_for_tar,
                                    "start_time": img_process_start_time,
                                    "end_time": datetime.now(),
                                }
                            )

                        classification_results.append(result_status)

                        # Save image with appropriate suffix
                        new_filename = f"{os.path.splitext(img_file)[0]}_{class_name_for_filename_suffix}.png"
                        output_path = os.path.join(output_subdir, new_filename)
                        Image.open(img_path).save(output_path)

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
                                actual_defect_comment_for_tar,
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

                if self.settings["enable_json_process_txt"]:
                    self.create_process_result_file(
                        serial_number, final_result, start_time
                    )

                if self.settings["enable_ai_validation"]:
                    entry = (
                        f"--- Serial: {serial_number} ---\n"
                        f"Board Folder: {machine_folder_name}\n"
                        f"ModelUsed: {model_filename}\n"
                        f"StartTime: {start_time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                        f"EndTime: {end_time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                        f"Result: {final_result}\n"
                        f"Total Images Classified: {total_images}\n"
                        f"Unknown Detected: {total_unknown}\n\n"
                    )
                    with open(txt_summary_path, "a") as txt_file:
                        txt_file.write(entry)

            if self.settings["enable_summary_ini"]:
                try:
                    summary_ini, file_name = self.get_active_summary_path()
                    summary_config = configparser.ConfigParser()
                    summary_config.optionxform = str
                    if os.path.exists(summary_ini):
                        summary_config.read(summary_ini)

                    if "Data" not in summary_config:
                        summary_config["Data"] = {}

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
                            defect_comment_for_tar,
                        ) in processed_image_details:
                            base_name_img = os.path.splitext(original_img_file)[0]
                            if yolo_class_name.lower() == "falsecall":
                                all_image_info.append(f"{base_name_img}_falsecall")
                            elif yolo_class_name.lower() == "truecall":
                                if defect_comment_for_tar:
                                    all_image_info.append(
                                        f"{base_name_img}_truecall_{defect_comment_for_tar.replace(' ', '')}"
                                    )
                                else:
                                    all_image_info.append(f"{base_name_img}_truecall")
                            elif yolo_class_name.lower() == "unknown":
                                if defect_comment_for_tar:
                                    all_image_info.append(
                                        f"{base_name_img}_unknown_{defect_comment_for_tar.replace(' ', '')}"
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
                    summary_config["Data"][summary_key] = summary_line

                    os.makedirs(self.SUMMARY_OUTPUT_DIR, exist_ok=True)
                    with open(summary_ini, "w") as configfile:
                        summary_config.write(configfile)

                    self.signals.log.emit(
                        f"Summary updated in {file_name} for {summary_key}"
                    )

                except Exception as e:
                    self.signals.log.emit(
                        f"Failed to update summary.ini for {serial_number}: {e}"
                    )

                if self.settings["enable_tar_creation"]:
                    try:
                        import io

                        os.makedirs(self.LOGMES_DIR, exist_ok=True)

                        customer_name, division_name = self.get_customer_info(
                            board_code
                        )
                        pc_name = socket.gethostname()
                        result_short = "P" if final_result == "PASS" else "F"

                        suffix_flag = "X"
                        if "-" in board_code:
                            last_part = board_code.split("-")[-1].strip()
                            if last_part.upper() in ["T", "B"]:
                                suffix_flag = last_part.upper()

                        tar_inner_name = f"{pc_name}_{serial_number}_{final_result}"
                        tar_filename = f"{tar_inner_name}.tar"
                        tar_path = os.path.join(self.LOGMES_DIR, tar_filename)

                        info_lines = [
                            f"S{serial_number}",
                            f"C{customer_name}",
                            f"I{division_name}",
                            f"N{pc_name}{suffix_flag}",
                            "PAOIAUTO ",
                            f"n{board_code}",
                            f"T{result_short}",
                            "OAIYOLO ",
                            "p6 ",
                            f"[{start_time.strftime('%Y-%m-%d %H:%M:%S')}",
                            f"]{end_time.strftime('%Y-%m-%d %H:%M:%S')}",
                        ]
                        info_content = "\n".join(info_lines) + ""

                        if truecall_count > 0 or total_unknown > 0:
                            self.signals.log.emit(
                                f"Adding {len(failed_image_details_for_tar)} defect entries to TAR"
                            )

                            for idx, item in enumerate(
                                failed_image_details_for_tar, start=1
                            ):
                                refdes = item.get("refdes", "N/A")
                                yolo_class = item.get("yolo_class_name", "")
                                defect_comment_for_tar_line = item.get(
                                    "actual_defect_comment_for_tar", ""
                                )

                                if not defect_comment_for_tar_line:
                                    defect_comment_for_tar_line = yolo_class.upper()

                                start_t = item.get("start_time")
                                end_t = item.get("end_time")
                                start_t_str = (
                                    start_t.strftime("%Y-%m-%d %H:%M:%S")
                                    if isinstance(start_t, datetime)
                                    else ""
                                )
                                end_t_str = (
                                    end_t.strftime("%Y-%m-%d %H:%M:%S")
                                    if isinstance(end_t, datetime)
                                    else ""
                                )

                                info_content += (
                                    f"\nF{refdes}"
                                    f"\n>{refdes} {defect_comment_for_tar_line}"
                                    f"\n~"
                                    f"\nA{defect_comment_for_tar_line}"
                                    f"\nc{refdes}"
                                    f"\nzC"
                                    f"\n){start_t_str}"
                                    f"\n({end_t_str}"
                                    f"\nAOI_YOLO"
                                    f"\n~"
                                )

                                self.signals.log.emit(
                                    f"  TAR entry {idx}: {refdes} - {yolo_class} - {defect_comment_for_tar_line}"
                                )

                        info_bytes = info_content.encode("utf-8")

                        with tarfile.open(
                            tar_path, "w", format=tarfile.GNU_FORMAT
                        ) as tar:
                            tarinfo = tarfile.TarInfo(tar_inner_name)
                            tarinfo.size = len(info_bytes)
                            try:
                                tarinfo.mtime = int(end_time.timestamp())
                            except Exception:
                                pass
                            tar.addfile(tarinfo, io.BytesIO(info_bytes))

                        self.signals.log.emit(f"[OK] TAR created: {tar_path} ")

                    except Exception as e:
                        self.signals.log.emit(
                            f"[WARN] TAR creation failed for {serial_number}: {e}"
                        )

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
