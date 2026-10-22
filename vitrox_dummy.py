# -*- coding: utf-8 -*-
"""
ViTrox Verification Tool Solution - Dummy Test Interface
=========================================================
A simulation UI replicating the ViTrox Verification Tool Solution interface
used on production lines. Used for local testing of automated barcode entry.

Features:
- Exact window title and layout matching the production ViTrox software.
- Realistic 'Board Details' panel with Panel/Board radio buttons and Barcode input.
- Real-time logging of received barcodes with timestamp.
- Auto-close functionality upon successful barcode entry (enabled by default).
"""

import sys
import os
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGridLayout, QLabel, QLineEdit, QPushButton, QRadioButton,
    QCheckBox, QGroupBox, QFrame, QTextEdit
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont, QColor, QPalette, QIcon


class ViTroxDummyUI(QMainWindow):
    def __init__(self):
        super().__init__()

        # Match exact production title pattern
        self.setWindowTitle("ViTrox Verification Tool Solution 3.2.4.16-rc1 - Centralized - Operator [3349575]")
        self.resize(1200, 750)
        self.setMinimumSize(900, 600)

        # Countdown timer for auto-close
        self.close_timer = QTimer(self)
        self.close_timer.timeout.connect(self._countdown_step)
        self.countdown_seconds = 2

        self.init_ui()

    def init_ui(self):
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        main_layout = QVBoxLayout(main_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # -------------------------------------------------------------
        # 1. Top Menubar / Title Header (ViTrox Style Blue Header)
        # -------------------------------------------------------------
        header_bar = QWidget()
        header_bar.setFixedHeight(30)
        header_bar.setStyleSheet("background-color: #0b4594; color: white;")
        header_layout = QHBoxLayout(header_bar)
        header_layout.setContentsMargins(10, 0, 10, 0)
        header_layout.setSpacing(18)

        menus = ["File", "View", "Work", "Configuration", "Languages", "User", "Help"]
        for m in menus:
            lbl = QLabel(m)
            lbl.setFont(QFont("Segoe UI", 9))
            lbl.setStyleSheet("color: #ffffff;")
            header_layout.addWidget(lbl)
        header_layout.addStretch()

        mode_badge = QLabel("Centralized - Operator Mode (DUMMY TEST SIMULATOR)")
        mode_badge.setFont(QFont("Segoe UI", 8, QFont.Bold))
        mode_badge.setStyleSheet("color: #a8d5ff; padding-right: 5px;")
        header_layout.addWidget(mode_badge)

        main_layout.addWidget(header_bar)

        # -------------------------------------------------------------
        # 2. Main Body: Sidebar + Center Content + Right Panel
        # -------------------------------------------------------------
        body_widget = QWidget()
        body_layout = QHBoxLayout(body_widget)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        # 2A. Left Toolbar (Sidebar)
        sidebar = QWidget()
        sidebar.setFixedWidth(65)
        sidebar.setStyleSheet("background-color: #f0f4f9; border-right: 1px solid #c8d3e2;")
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(4, 8, 4, 8)
        sb_layout.setSpacing(8)

        nav_buttons = ["Work", "Open", "Image", "SPC", "Settings", "Password", "Switch", "Logout"]
        for btn_name in nav_buttons:
            btn = QPushButton(btn_name)
            btn.setFixedHeight(48)
            btn.setFont(QFont("Segoe UI", 8))
            btn.setStyleSheet("""
                QPushButton {
                    background-color: #ffffff;
                    border: 1px solid #b8c8dc;
                    border-radius: 4px;
                    color: #0b4594;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #e2eaf5;
                }
            """)
            sb_layout.addWidget(btn)
        sb_layout.addStretch()
        body_layout.addWidget(sidebar)

        # 2B. Center Inspection View Area (Placeholder)
        center_area = QWidget()
        center_area.setStyleSheet("background-color: #1e1e1e;")
        center_layout = QVBoxLayout(center_area)
        center_layout.setContentsMargins(15, 15, 15, 15)

        preview_header = QLabel("Defect Image & 3D Review Area (Simulated)")
        preview_header.setFont(QFont("Segoe UI", 12, QFont.Bold))
        preview_header.setStyleSheet("color: #88a8d0;")
        center_layout.addWidget(preview_header)

        # Test log box inside center area
        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setStyleSheet("""
            QTextEdit {
                background-color: #121212;
                color: #55ff55;
                font-family: Consolas, monospace;
                font-size: 11px;
                border: 1px solid #333333;
                border-radius: 4px;
                padding: 8px;
            }
        """)
        self.log_box.append(">>> ViTrox Verification Tool Solution (Dummy Simulator) Ready.")
        self.log_box.append(">>> Waiting for automated barcode paste from Defect Detection System...\n")
        center_layout.addWidget(self.log_box)

        # Status Banner
        self.status_banner = QLabel("STATUS: Waiting for Barcode Input")
        self.status_banner.setAlignment(Qt.AlignCenter)
        self.status_banner.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.status_banner.setStyleSheet("""
            QLabel {
                background-color: #2b3a4a;
                color: #ffffff;
                padding: 10px;
                border-radius: 4px;
            }
        """)
        center_layout.addWidget(self.status_banner)

        body_layout.addWidget(center_area, stretch=3)

        # -------------------------------------------------------------
        # 2C. Right Panel: "Board Details (Panel Waiting : 1)"
        # -------------------------------------------------------------
        right_panel = QWidget()
        right_panel.setFixedWidth(360)
        right_panel.setStyleSheet("background-color: #eef2f7; border-left: 1px solid #ccd6e4;")
        rp_layout = QVBoxLayout(right_panel)
        rp_layout.setContentsMargins(12, 12, 12, 12)
        rp_layout.setSpacing(12)

        # Header
        panel_title = QLabel("Board Details (Panel Waiting : 1)")
        panel_title.setFont(QFont("Segoe UI", 11, QFont.Bold))
        panel_title.setStyleSheet("background-color: #0b4594; color: white; padding: 6px; border-radius: 3px;")
        rp_layout.addWidget(panel_title)

        # Selection Group: By Panel / Board
        by_group = QGroupBox("Verification Mode")
        by_group.setStyleSheet("QGroupBox { font-weight: bold; }")
        by_layout = QHBoxLayout(by_group)
        self.radio_panel = QRadioButton("Panel")
        self.radio_panel.setChecked(True)
        self.radio_panel.setFont(QFont("Segoe UI", 10))
        self.radio_board = QRadioButton("Board")
        self.radio_board.setFont(QFont("Segoe UI", 10))
        by_layout.addWidget(self.radio_panel)
        by_layout.addWidget(self.radio_board)
        rp_layout.addWidget(by_group)

        # Checkbox: Open Panel Using Board Barcode
        self.chk_open_board = QCheckBox("Open Panel Using Board Barcode")
        self.chk_open_board.setFont(QFont("Segoe UI", 9))
        rp_layout.addWidget(self.chk_open_board)

        # Location Group
        loc_group = QGroupBox("Location")
        loc_layout = QGridLayout(loc_group)
        self.rb_loc_remote_local = QRadioButton("Remote And Local")
        self.rb_loc_remote = QRadioButton("Remote")
        self.rb_loc_local = QRadioButton("Local")
        self.rb_loc_archive = QRadioButton("Archive")
        self.rb_loc_archive.setChecked(True)

        for rb in (self.rb_loc_remote_local, self.rb_loc_remote, self.rb_loc_local, self.rb_loc_archive):
            rb.setFont(QFont("Segoe UI", 9))

        loc_layout.addWidget(self.rb_loc_remote_local, 0, 0)
        loc_layout.addWidget(self.rb_loc_remote, 0, 1)
        loc_layout.addWidget(self.rb_loc_local, 1, 0)
        loc_layout.addWidget(self.rb_loc_archive, 1, 1)
        rp_layout.addWidget(loc_group)

        # -------------------------------------------------------------
        # BARCODE INPUT BOX (The target control for pywinauto)
        # -------------------------------------------------------------
        barcode_container = QWidget()
        bc_layout = QVBoxLayout(barcode_container)
        bc_layout.setContentsMargins(0, 10, 0, 10)
        bc_layout.setSpacing(6)

        lbl_barcode = QLabel("Barcode :")
        lbl_barcode.setFont(QFont("Segoe UI", 10, QFont.Bold))
        lbl_barcode.setStyleSheet("color: #0b4594;")
        bc_layout.addWidget(lbl_barcode)

        self.barcode_input = QLineEdit()
        self.barcode_input.setFixedHeight(34)
        self.barcode_input.setFont(QFont("Consolas", 11, QFont.Bold))
        self.barcode_input.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                color: #000000;
                border: 2px solid #0b4594;
                border-radius: 4px;
                padding-left: 8px;
            }
            QLineEdit:focus {
                background-color: #fffde0;
                border: 2px solid #ff7700;
            }
        """)

        # Accessibility and object name for UIA / Win32 discovery
        self.barcode_input.setObjectName("Barcode")
        self.barcode_input.setAccessibleName("Barcode :")
        self.barcode_input.setAccessibleDescription("Barcode Input Field")
        self.barcode_input.setPlaceholderText("Paste or type barcode here...")

        # Signals
        self.barcode_input.returnPressed.connect(self.on_barcode_submitted)
        self.barcode_input.textChanged.connect(self.on_barcode_changed)

        bc_layout.addWidget(self.barcode_input)
        rp_layout.addWidget(barcode_container)

        # Auto Close Option Checkbox
        self.chk_auto_close = QCheckBox("Auto-close window upon successful barcode entry")
        self.chk_auto_close.setChecked(True)
        self.chk_auto_close.setFont(QFont("Segoe UI", 9, QFont.Bold))
        self.chk_auto_close.setStyleSheet("color: #b03000; margin-top: 5px;")
        rp_layout.addWidget(self.chk_auto_close)

        rp_layout.addStretch()

        # Action Buttons (Repair & Ok)
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)

        self.btn_repair = QPushButton("Repair")
        self.btn_repair.setFixedHeight(36)
        self.btn_repair.setFont(QFont("Segoe UI", 10))
        self.btn_repair.setStyleSheet("""
            QPushButton {
                background-color: #e0e5eb;
                border: 1px solid #a8b8cc;
                border-radius: 4px;
                color: #333;
            }
        """)

        self.btn_ok = QPushButton("Ok")
        self.btn_ok.setFixedHeight(36)
        self.btn_ok.setFont(QFont("Segoe UI", 10, QFont.Bold))
        self.btn_ok.setObjectName("Ok")
        self.btn_ok.setAccessibleName("Ok")
        self.btn_ok.setStyleSheet("""
            QPushButton {
                background-color: #0b4594;
                color: white;
                border: 1px solid #08346e;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #125bc4;
            }
        """)
        self.btn_ok.clicked.connect(self.on_barcode_submitted)

        btn_layout.addWidget(self.btn_repair)
        btn_layout.addWidget(self.btn_ok)
        rp_layout.addLayout(btn_layout)

        body_layout.addWidget(right_panel)
        main_layout.addWidget(body_widget)

    # -------------------------------------------------------------
    # Barcode Event Handling & Auto-Close
    # -------------------------------------------------------------
    def on_barcode_changed(self, text):
        cleaned = text.strip()
        if len(cleaned) >= 5:
            # Trigger submission if text was pasted
            QTimer.singleShot(150, self._auto_trigger_if_pasted)

    def _auto_trigger_if_pasted(self):
        text = self.barcode_input.text().strip()
        if text and not self.close_timer.isActive():
            self.on_barcode_submitted()

    def on_barcode_submitted(self):
        barcode = self.barcode_input.text().strip()
        if not barcode:
            return

        import datetime
        now_str = datetime.datetime.now().strftime("%H:%M:%S")

        mode_str = "Panel" if self.radio_panel.isChecked() else "Board"
        log_msg = f"[{now_str}] [SUCCESS] Barcode received in '{mode_str}' mode:\n       >>> {barcode} <<<"
        self.log_box.append(log_msg)

        # Highlight green success
        self.status_banner.setStyleSheet("""
            QLabel {
                background-color: #15803d;
                color: #ffffff;
                padding: 10px;
                border-radius: 4px;
                font-weight: bold;
            }
        """)
        self.status_banner.setText(f"SUCCESS: Barcode '{barcode}' Received!")

        if self.chk_auto_close.isChecked():
            self.countdown_seconds = 2
            self.status_banner.setText(f"SUCCESS: Barcode Received! Auto-closing in {self.countdown_seconds}s...")
            self.close_timer.start(1000)

    def _countdown_step(self):
        self.countdown_seconds -= 1
        if self.countdown_seconds <= 0:
            self.close_timer.stop()
            self.log_box.append(">>> Auto-closing dummy ViTrox window now.")
            self.close()
        else:
            self.status_banner.setText(f"SUCCESS: Barcode Received! Auto-closing in {self.countdown_seconds}s...")


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = ViTroxDummyUI()
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
