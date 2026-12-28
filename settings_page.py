import os
import shutil
import configparser

# pyrefly: ignore [missing-import]
from PyQt5.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QListWidget,
    QStackedWidget,
    QLabel,
    QFrame,
    QGroupBox,
    QGridLayout,
    QCheckBox,
    QSpinBox,
    QComboBox,
    QLineEdit,
    QPushButton,
    QDoubleSpinBox,
    QFormLayout,
    QFileDialog,
    QMessageBox,
    QScrollArea,
)

# pyrefly: ignore [missing-import]
from PyQt5.QtCore import Qt

# pyrefly: ignore [missing-import]
from PyQt5.QtGui import QFont, QIcon

import sys

if getattr(sys, "frozen", False):
    CONFIG_FILE = os.path.join(os.path.dirname(sys.executable), "config.ini")
else:
    CONFIG_FILE = os.path.join(os.path.abspath("."), "config.ini")


class SettingsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_dashboard = parent
        self.config = configparser.ConfigParser()
        self.config.read(CONFIG_FILE)

        if not self.config.has_section("Settings"):
            self.config.add_section("Settings")
        if not self.config.has_section("Paths"):
            self.config.add_section("Paths")
        if not self.config.has_section("ModelTraining"):
            self.config.add_section("ModelTraining")
        if not self.config.has_section("FineTuning"):
            self.config.add_section("FineTuning")
        if not self.config.has_section("Sync"):
            self.config.add_section("Sync")

        self.gb_style = ""

        self.init_ui()
        self.load_settings()

    def init_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Left Navigation Menu
        nav_frame = QFrame()
        nav_frame.setObjectName("settingsNav")
        nav_frame.setFixedWidth(260)
        nav_layout = QVBoxLayout(nav_frame)
        nav_layout.setContentsMargins(0, 0, 0, 0)

        title_lbl = QLabel("Settings")
        title_lbl.setFont(QFont("Segoe UI", 24, QFont.Bold))
        title_lbl.setStyleSheet("padding: 25px 20px 10px 20px;")
        nav_layout.addWidget(title_lbl)

        self.nav_list = QListWidget()
        self.nav_list.addItem("Production View")
        self.nav_list.addItem("Model Training")
        self.nav_list.addItem("Fine-Tuning")
        self.nav_list.addItem("Access Control")
        self.nav_list.addItem("Sync Settings")
        self.nav_list.setCurrentRow(0)
        self.nav_list.currentRowChanged.connect(self.switch_settings_page)
        nav_layout.addWidget(self.nav_list)
        nav_layout.addStretch()

        # 2. Right Content Area
        content_frame = QFrame()
        content_frame.setObjectName("settingsContentFrame")
        content_layout = QVBoxLayout(content_frame)
        content_layout.setContentsMargins(40, 40, 40, 40)

        self.stacked_widget = QStackedWidget()
        self.stacked_widget.addWidget(self.build_production_settings())
        self.stacked_widget.addWidget(self.build_training_settings())
        self.stacked_widget.addWidget(self.build_finetuning_settings())
        self.stacked_widget.addWidget(self.build_access_control())
        self.stacked_widget.addWidget(self.build_sync_settings())

        content_layout.addWidget(self.stacked_widget)

        main_layout.addWidget(nav_frame)
        main_layout.addWidget(content_frame)

    def switch_settings_page(self, index):
        self.stacked_widget.setCurrentIndex(index)

    def _browse_path(self, line_edit):
        folder = QFileDialog.getExistingDirectory(
            self, "Select Directory", line_edit.text()
        )
        if folder:
            line_edit.setText(os.path.normpath(folder))

    def build_production_settings(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(15)

        lbl = QLabel("Production View Settings")
        lbl.setFont(QFont("Segoe UI", 18, QFont.Bold))
        lbl.setStyleSheet("padding-bottom: 4px;")
        layout.addWidget(lbl)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        columns_widget = QWidget()
        columns_layout = QHBoxLayout(columns_widget)
        columns_layout.setContentsMargins(0, 0, 6, 0)
        columns_layout.setSpacing(20)

        left_col = QVBoxLayout()
        left_col.setSpacing(15)

        right_col = QVBoxLayout()
        right_col.setSpacing(15)

        # --- Left Column ---
        # Automation & Outputs
        automation_group = QGroupBox(" Automation && Outputs")
        automation_group.setStyleSheet(self.gb_style)
        automation_layout = QGridLayout(automation_group)
        automation_layout.setSpacing(15)
        automation_layout.setContentsMargins(15, 20, 15, 15)

        self.summary_ini_cb = QCheckBox("Update Summary.ini File")
        self.json_read_cb = QCheckBox("Read barcode from extraBarcode.json")

        for cb in (
            self.summary_ini_cb,
            self.json_read_cb,
        ):
            cb.setFont(QFont("Segoe UI", 10))

        automation_layout.addWidget(self.summary_ini_cb, 0, 0)
        automation_layout.addWidget(self.json_read_cb, 0, 1)
        left_col.addWidget(automation_group)

        # ViTrox Automation (VVTS)
        vitrox_group = QGroupBox(" ViTrox Verification Tool Solution (VVTS) Auto-Paste")
        vitrox_group.setStyleSheet(self.gb_style)
        vitrox_layout = QFormLayout(vitrox_group)
        vitrox_layout.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        vitrox_layout.setSpacing(12)
        vitrox_layout.setContentsMargins(15, 20, 15, 15)

        self.vitrox_paste_cb = QCheckBox("Auto-paste barcode into ViTrox after process settles")
        self.vitrox_paste_cb.setFont(QFont("Segoe UI", 10, QFont.Bold))
        vitrox_layout.addRow(self.vitrox_paste_cb)

        self.vitrox_title_edit = QLineEdit("ViTrox Verification Tool Solution")
        self.vitrox_title_edit.setFont(QFont("Segoe UI", 10))
        self.vitrox_title_edit.setMinimumHeight(34)
        vitrox_layout.addRow("ViTrox Window Title:", self.vitrox_title_edit)

        self.vitrox_mode_combo = QComboBox()
        self.vitrox_mode_combo.addItems([
            "Auto",
            "Panel Barcode",
            "Board Barcode"
        ])
        self.vitrox_mode_combo.setFont(QFont("Segoe UI", 10))
        self.vitrox_mode_combo.setMinimumHeight(34)
        vitrox_layout.addRow("Barcode Paste Mode:", self.vitrox_mode_combo)

        self.vitrox_space_combo = QComboBox()
        self.vitrox_space_combo.addItems([
            "Keep spaces",
            "Replace with underscore",
        ])
        self.vitrox_space_combo.setFont(QFont("Segoe UI", 10))
        self.vitrox_space_combo.setMinimumHeight(34)
        vitrox_layout.addRow("Space Handling:", self.vitrox_space_combo)

        self.vitrox_enter_cb = QCheckBox("Send {ENTER} key after pasting")
        self.vitrox_enter_cb.setChecked(True)
        self.vitrox_enter_cb.setFont(QFont("Segoe UI", 10))
        vitrox_layout.addRow("Automation Options:", self.vitrox_enter_cb)

        btn_test_vitrox = QPushButton(" Test ViTrox Auto-Paste Connection")
        btn_test_vitrox.setMinimumHeight(34)
        btn_test_vitrox.setFont(QFont("Segoe UI", 9, QFont.Bold))
        btn_test_vitrox.clicked.connect(self.test_vitrox_paste)
        vitrox_layout.addRow("", btn_test_vitrox)

        left_col.addWidget(vitrox_group)
        left_col.addStretch()

        # --- Right Column ---
        # Model & Processing
        model_group = QGroupBox(" Model && Processing Parameters")
        model_group.setStyleSheet(self.gb_style)
        model_layout = QFormLayout(model_group)
        model_layout.setSpacing(15)
        model_layout.setContentsMargins(15, 20, 15, 15)

        self.confidence_spin = QDoubleSpinBox()
        self.confidence_spin.setRange(0.1, 1.0)
        self.confidence_spin.setSingleStep(0.01)
        self.model_missing_combo = QComboBox()
        self.model_missing_combo.addItems(
            ["Popup Error (Default)", "Skip Silently", "Skip & Log Only"]
        )

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Light Mode", "Night Mode"])

        for w in (
            self.confidence_spin,
            self.model_missing_combo,
            self.theme_combo,
        ):
            w.setFont(QFont("Segoe UI", 10))
            w.setMinimumHeight(34)
            w.setFixedWidth(200 if isinstance(w, QComboBox) else 150)

        model_layout.addRow("YOLO Confidence Threshold:", self.confidence_spin)
        model_layout.addRow("Model Missing Behavior:", self.model_missing_combo)
        model_layout.addRow("App Theme Mode:", self.theme_combo)
        right_col.addWidget(model_group)

        # System Paths
        path_group = QGroupBox(" System Directories (config.ini)")
        path_group.setStyleSheet(self.gb_style)
        path_layout = QFormLayout(path_group)
        path_layout.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        path_layout.setSpacing(10)
        path_layout.setContentsMargins(15, 20, 15, 15)

        self.raw_image_mode_combo = QComboBox()
        self.raw_image_mode_combo.addItems(["Direct Path", "Machine Prefix Filter"])
        self.raw_image_mode_combo.setFont(QFont("Segoe UI", 10))
        self.raw_image_mode_combo.setMinimumHeight(34)
        self.raw_image_mode_combo.currentTextChanged.connect(
            lambda txt: self.raw_image_stack.setCurrentIndex(
                0 if "Direct" in txt else 1
            )
        )
        path_layout.addRow("Raw Source Mode:", self.raw_image_mode_combo)
        self.raw_image_stack = QStackedWidget()

        # Page 0: Direct
        page_direct = QWidget()
        pd_layout = QHBoxLayout(page_direct)
        pd_layout.setContentsMargins(0, 0, 0, 0)
        pd_layout.setAlignment(Qt.AlignTop)
        self.direct_path_edit = QLineEdit()
        self.direct_path_edit.setMinimumHeight(34)
        self.direct_path_edit.setFont(QFont("Segoe UI", 10))
        btn_d = QPushButton("...")
        btn_d.setFixedSize(40, 34)
        btn_d.clicked.connect(lambda: self._browse_path(self.direct_path_edit))
        pd_layout.addWidget(self.direct_path_edit)
        pd_layout.addWidget(btn_d)
        self.raw_image_stack.addWidget(page_direct)

        # Page 1: Filter
        page_filter = QWidget()
        pf_layout = QFormLayout(page_filter)
        pf_layout.setContentsMargins(0, 0, 0, 0)
        pf_layout.setSpacing(5)

        self.filter_date_edit = QLineEdit()
        self.filter_date_edit.setMinimumHeight(34)
        self.filter_date_edit.setFont(QFont("Segoe UI", 10))
        self.filter_date_edit.setPlaceholderText(
            "Folder path (e.g. \\\\server\\...\\2026\\07\\09)"
        )
        btn_f = QPushButton("...")
        btn_f.setFixedSize(40, 34)
        btn_f.clicked.connect(lambda: self._browse_path(self.filter_date_edit))
        date_row = QHBoxLayout()
        date_row.setContentsMargins(0, 0, 0, 0)
        date_row.addWidget(self.filter_date_edit)
        date_row.addWidget(btn_f)

        self.filter_prefix_edit = QLineEdit()
        self.filter_prefix_edit.setMinimumHeight(34)
        self.filter_prefix_edit.setFont(QFont("Segoe UI", 10))
        self.filter_prefix_edit.setPlaceholderText("Prefix (e.g. MY13500075)")

        pf_layout.addRow("Date Folder:", date_row)
        pf_layout.addRow("Machine Prefix:", self.filter_prefix_edit)
        self.raw_image_stack.addWidget(page_filter)

        def _sync_stack_height(_idx=None):
            curr = self.raw_image_stack.currentWidget()
            if curr is not None:
                self.raw_image_stack.setFixedHeight(curr.sizeHint().height())
                
        self.raw_image_stack.currentChanged.connect(_sync_stack_height)
        _sync_stack_height()

        path_layout.addRow("Source Config:", self.raw_image_stack)

        path_items = [
            ("WEIGHTS_DIR", "AI Models (Weights):"),
            ("SUMMARY_OUTPUT_DIR", "Summary Logs:"),
            ("OUTPUT_STORAGE", "Storage Destination:"),
            ("WORKING_DIR", "Working Directory:"),
        ]

        self.prod_path_edits = {}
        for key, label in path_items:
            edit_layout = QHBoxLayout()
            line_edit = QLineEdit() 
            line_edit.setMinimumHeight(34)
            line_edit.setFont(QFont("Segoe UI", 10))
            self.prod_path_edits[key] = line_edit

            btn = QPushButton("...")
            btn.setFixedSize(40, 34)
            btn.clicked.connect(lambda checked, le=line_edit: self._browse_path(le))

            edit_layout.addWidget(line_edit)
            edit_layout.addWidget(btn)
            path_layout.addRow(label, edit_layout)

        right_col.addWidget(path_group)
        right_col.addStretch()

        columns_layout.addLayout(left_col, 4)
        columns_layout.addLayout(right_col, 5)

        scroll_area.setWidget(columns_widget)
        layout.addWidget(scroll_area, 1)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.prod_save_btn = QPushButton(" Save Production Settings")
        self.prod_save_btn.setObjectName("saveButton")
        self.prod_save_btn.setMinimumHeight(45)
        self.prod_save_btn.setFont(QFont("Segoe UI", 10, QFont.Bold))
        self.prod_save_btn.clicked.connect(self.save_settings)
        btn_layout.addWidget(self.prod_save_btn)
        layout.addLayout(btn_layout)

        return page

    def build_training_settings(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(15)

        lbl = QLabel("Model Training Settings")
        lbl.setFont(QFont("Segoe UI", 18, QFont.Bold))
        lbl.setStyleSheet("padding-bottom: 10px;")
        layout.addWidget(lbl)

        # Automation
        automation_group = QGroupBox(" Automation")
        automation_group.setStyleSheet(self.gb_style)
        automation_layout = QGridLayout(automation_group)
        automation_layout.setSpacing(15)
        automation_layout.setContentsMargins(15, 20, 15, 15)

        self.train_network_cb = QCheckBox("Import from Network")
        self.train_cache_cb = QCheckBox("Cache Images (Faster)")
        self.train_balance_cb = QCheckBox("Auto-Balance Classes")
        self.train_early_cb = QCheckBox("Early Stopping")
        self.train_archive_cb = QCheckBox("Archive Dataset (.zip) to Network")

        for cb in (
            self.train_network_cb,
            self.train_cache_cb,
            self.train_balance_cb,
            self.train_early_cb,
            self.train_archive_cb,
        ):
            cb.setFont(QFont("Segoe UI", 10))

        automation_layout.addWidget(self.train_network_cb, 0, 0)
        automation_layout.addWidget(self.train_cache_cb, 0, 1)
        automation_layout.addWidget(self.train_balance_cb, 1, 0)
        automation_layout.addWidget(self.train_early_cb, 1, 1)
        automation_layout.addWidget(self.train_archive_cb, 2, 0, 1, 2)
        layout.addWidget(automation_group)

        # Model Processing
        model_group = QGroupBox(" Model Processing Parameters")
        model_group.setStyleSheet(self.gb_style)
        model_layout = QFormLayout(model_group)
        model_layout.setSpacing(15)
        model_layout.setContentsMargins(15, 20, 15, 15)

        self.train_base_model = QComboBox()
        self.train_base_model.addItems(["yolov8n", "yolov8s", "yolov8m"])
        self.train_epochs = QSpinBox()
        self.train_epochs.setRange(1, 500)
        self.train_workers = QSpinBox()
        self.train_workers.setRange(0, 99)
        self.train_max_per_crd = QSpinBox()
        self.train_max_per_crd.setRange(0, 1000)
        self.train_max_per_crd.setValue(15)
        self.train_max_per_crd.setSpecialValueText("Unlimited")
        self.train_max_per_crd.setToolTip(
            "Maximum training images per CRD (e.g. CR200, U46, C180, R567) per class. Set 0 for unlimited."
        )

        for w in (
            self.train_base_model,
            self.train_epochs,
            self.train_workers,
            self.train_max_per_crd,
        ):
            w.setFont(QFont("Segoe UI", 10))
            w.setMinimumHeight(28)
            w.setFixedWidth(200 if isinstance(w, QComboBox) else 150)

        model_layout.addRow("Base Model:", self.train_base_model)
        model_layout.addRow("Epochs:", self.train_epochs)
        model_layout.addRow("Data Workers:", self.train_workers)
        model_layout.addRow("Max Images per CRD:", self.train_max_per_crd)
        layout.addWidget(model_group)

        # Auto-Train Missing Weights Configuration
        auto_group = QGroupBox(" Auto-Train Missing Weights Settings")
        auto_group.setStyleSheet(self.gb_style)
        auto_layout = QFormLayout(auto_group)
        auto_layout.setSpacing(15)
        auto_layout.setContentsMargins(15, 20, 15, 15)

        self.auto_train_good_sample_edit = QLineEdit()
        self.auto_train_good_sample_edit.setFont(QFont("Segoe UI", 10))
        self.auto_train_good_sample_edit.setMinimumHeight(28)
        btn_good_sample = QPushButton("...")
        btn_good_sample.setFixedSize(40, 28)
        btn_good_sample.clicked.connect(
            lambda: self._browse_path(self.auto_train_good_sample_edit)
        )
        good_sample_row = QHBoxLayout()
        good_sample_row.setContentsMargins(0, 0, 0, 0)
        good_sample_row.addWidget(self.auto_train_good_sample_edit)
        good_sample_row.addWidget(btn_good_sample)

        self.auto_train_weights_edit = QLineEdit()
        self.auto_train_weights_edit.setFont(QFont("Segoe UI", 10))
        self.auto_train_weights_edit.setMinimumHeight(28)
        btn_weights = QPushButton("...")
        btn_weights.setFixedSize(40, 28)
        btn_weights.clicked.connect(
            lambda: self._browse_path(self.auto_train_weights_edit)
        )
        weights_row = QHBoxLayout()
        weights_row.setContentsMargins(0, 0, 0, 0)
        weights_row.addWidget(self.auto_train_weights_edit)
        weights_row.addWidget(btn_weights)

        self.training_archive_edit = QLineEdit()
        self.training_archive_edit.setFont(QFont("Segoe UI", 10))
        self.training_archive_edit.setMinimumHeight(28)
        btn_archive = QPushButton("...")
        btn_archive.setFixedSize(40, 28)
        btn_archive.clicked.connect(
            lambda: self._browse_path(self.training_archive_edit)
        )
        archive_row = QHBoxLayout()
        archive_row.setContentsMargins(0, 0, 0, 0)
        archive_row.addWidget(self.training_archive_edit)
        archive_row.addWidget(btn_archive)

        self.training_metrics_edit = QLineEdit()
        self.training_metrics_edit.setFont(QFont("Segoe UI", 10))
        self.training_metrics_edit.setMinimumHeight(28)
        btn_metrics = QPushButton("...")
        btn_metrics.setFixedSize(40, 28)
        btn_metrics.clicked.connect(
            lambda: self._browse_path(self.training_metrics_edit)
        )
        metrics_row = QHBoxLayout()
        metrics_row.setContentsMargins(0, 0, 0, 0)
        metrics_row.addWidget(self.training_metrics_edit)
        metrics_row.addWidget(btn_metrics)

        self.auto_train_min_img_spin = QSpinBox()
        self.auto_train_min_img_spin.setRange(1, 10000)
        self.auto_train_min_img_spin.setValue(300)
        self.auto_train_min_img_spin.setFont(QFont("Segoe UI", 10))
        self.auto_train_min_img_spin.setMinimumHeight(28)
        self.auto_train_min_img_spin.setFixedWidth(150)

        auto_layout.addRow("Good Sample Directory:", good_sample_row)
        auto_layout.addRow("Weights Directory (.pt):", weights_row)
        auto_layout.addRow("Training Archive Directory (.zip):", archive_row)
        auto_layout.addRow("Training Metrics Directory:", metrics_row)
        auto_layout.addRow(
            "Min Images Threshold (Strictly >):", self.auto_train_min_img_spin
        )
        layout.addWidget(auto_group)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.train_save_btn = QPushButton(" Save Training Settings")
        self.train_save_btn.setObjectName("saveButton")
        self.train_save_btn.setMinimumHeight(35)
        self.train_save_btn.setFixedWidth(200)
        self.train_save_btn.setFont(QFont("Segoe UI", 10, QFont.Bold))
        self.train_save_btn.clicked.connect(self.save_settings)
        btn_layout.addWidget(self.train_save_btn)
        layout.addLayout(btn_layout)

        layout.addStretch()
        return page

    def build_finetuning_settings(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(15)

        lbl = QLabel("Fine-Tuning Settings")
        lbl.setFont(QFont("Segoe UI", 18, QFont.Bold))
        lbl.setStyleSheet("padding-bottom: 10px;")
        layout.addWidget(lbl)

        # Model Processing
        model_group = QGroupBox(" Model Processing Parameters")
        model_group.setStyleSheet(self.gb_style)
        model_layout = QFormLayout(model_group)
        model_layout.setSpacing(15)
        model_layout.setContentsMargins(15, 20, 15, 15)

        self.fine_epochs = QSpinBox()
        self.fine_epochs.setRange(5, 500)
        self.fine_lr = QDoubleSpinBox()
        self.fine_lr.setRange(0.00005, 0.01)
        self.fine_lr.setDecimals(5)
        self.fine_lr.setSingleStep(0.0001)
        self.fine_freeze = QSpinBox()
        self.fine_freeze.setRange(0, 21)

        for w in (self.fine_epochs, self.fine_lr, self.fine_freeze):
            w.setFont(QFont("Segoe UI", 10))
            w.setMinimumHeight(28)
            w.setFixedWidth(150)

        model_layout.addRow("Epochs:", self.fine_epochs)
        model_layout.addRow("Learning Rate (lr0):", self.fine_lr)
        model_layout.addRow("Freeze Layers:", self.fine_freeze)
        layout.addWidget(model_group)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.fine_save_btn = QPushButton(" Save Fine-Tuning Settings")
        self.fine_save_btn.setObjectName("saveButton")
        self.fine_save_btn.setMinimumHeight(35)
        self.fine_save_btn.setFixedWidth(220)
        self.fine_save_btn.setFont(QFont("Segoe UI", 10, QFont.Bold))
        self.fine_save_btn.clicked.connect(self.save_settings)
        btn_layout.addWidget(self.fine_save_btn)
        layout.addLayout(btn_layout)

        layout.addStretch()
        return page

    def build_access_control(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(15)

        lbl = QLabel("Access Control Settings")
        lbl.setFont(QFont("Segoe UI", 18, QFont.Bold))
        lbl.setStyleSheet("padding-bottom: 10px;")
        layout.addWidget(lbl)

        group = QGroupBox(" User Roles")
        group.setStyleSheet(self.gb_style)
        group_layout = QFormLayout(group)
        group_layout.setSpacing(15)
        group_layout.setContentsMargins(15, 20, 15, 15)

        self.eng_users_edit = QLineEdit()
        self.eng_users_edit.setPlaceholderText("e.g. 4113895, 4113896")
        self.eng_users_edit.setFont(QFont("Segoe UI", 10))
        self.eng_users_edit.setMinimumHeight(28)

        self.op_users_edit = QLineEdit()
        self.op_users_edit.setPlaceholderText("e.g. 4113897, 4113898")
        self.op_users_edit.setFont(QFont("Segoe UI", 10))
        self.op_users_edit.setMinimumHeight(28)

        group_layout.addRow("Engineering User IDs:", self.eng_users_edit)
        group_layout.addRow("Operator User IDs:", self.op_users_edit)
        layout.addWidget(group)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.access_save_btn = QPushButton(" Save Access Settings")
        self.access_save_btn.setObjectName("saveButton")
        self.access_save_btn.setMinimumHeight(35)
        self.access_save_btn.setFixedWidth(220)
        self.access_save_btn.setFont(QFont("Segoe UI", 10, QFont.Bold))
        self.access_save_btn.clicked.connect(self.save_settings)
        btn_layout.addWidget(self.access_save_btn)
        layout.addLayout(btn_layout)

        layout.addStretch()
        return page

    def build_sync_settings(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(15)

        lbl = QLabel("Sync & Cache Settings")
        lbl.setFont(QFont("Segoe UI", 18, QFont.Bold))
        lbl.setStyleSheet("padding-bottom: 5px;")
        layout.addWidget(lbl)

        desc_lbl = QLabel(
            "Eliminate field network latency by caching server weights and staging files in local temporary storage."
        )
        desc_lbl.setFont(QFont("Segoe UI", 9))
        desc_lbl.setStyleSheet("color: #64748b; padding-bottom: 5px;")
        layout.addWidget(desc_lbl)

        # 1. Local Cache Configuration
        # Local Cache Folder Structure (hardcoded):
        # - cache/weights/            (Temporary AI model weights .pt)
        # - cache/summary/            (Temporary summary.ini output logs)
        # - cache/unknown_collection/ (Temporary unclassified defect images before server sync)
        cache_group = QGroupBox(" Local Cache Configuration")
        cache_group.setStyleSheet(self.gb_style)
        cache_layout = QFormLayout(cache_group)
        cache_layout.setSpacing(15)
        cache_layout.setContentsMargins(15, 20, 15, 15)

        self.sync_enable_cb = QCheckBox("Sync to Server")
        self.sync_enable_cb.setFont(QFont("Segoe UI", 10, QFont.Bold))

        self.sync_cleanup_mode_combo = QComboBox()
        self.sync_cleanup_mode_combo.addItems([
            "Delete When Switching to Next Model (Recommended)",
            "Delete Immediately After Folder Processed",
            "Keep in Local Cache (Manual Clean)",
        ])
        self.sync_cleanup_mode_combo.setFont(QFont("Segoe UI", 10))
        self.sync_cleanup_mode_combo.setMinimumHeight(28)

        cache_layout.addRow("Synchronize:", self.sync_enable_cb)
        cache_layout.addRow("Model Lifecycle Policy:", self.sync_cleanup_mode_combo)
        layout.addWidget(cache_group)

        # 2. Model Weights Sync
        model_sync_group = QGroupBox(" Model Weights Sync & Processing")
        model_sync_group.setStyleSheet(self.gb_style)
        model_sync_layout = QGridLayout(model_sync_group)
        model_sync_layout.setSpacing(15)
        model_sync_layout.setContentsMargins(15, 20, 15, 15)

        self.sync_cache_weights_cb = QCheckBox("Import Model (.pt) from Server to Local Cache for Classify")
        self.sync_delete_model_cb = QCheckBox("Delete Local Cached Model when Finished / Ready for Next Model")
        for cb in (self.sync_cache_weights_cb, self.sync_delete_model_cb):
            cb.setFont(QFont("Segoe UI", 10))

        model_sync_layout.addWidget(self.sync_cache_weights_cb, 0, 0)
        model_sync_layout.addWidget(self.sync_delete_model_cb, 1, 0)
        layout.addWidget(model_sync_group)

        # 3. Server Data Push
        push_group = QGroupBox(" Data Push to Server")
        push_group.setStyleSheet(self.gb_style)
        push_layout = QGridLayout(push_group)
        push_layout.setSpacing(15)
        push_layout.setContentsMargins(15, 20, 15, 15)

        self.sync_push_server_cb = QCheckBox("Push All Processed Data (yoloAI.json, Results) to Server")
        self.sync_push_summary_cb = QCheckBox("Synchronize Summary Logs to Server Summary Directory")
        self.sync_push_unknown_cb = QCheckBox("Push Unknown / Defect Collections to Server Storage")
        for cb in (self.sync_push_server_cb, self.sync_push_summary_cb, self.sync_push_unknown_cb):
            cb.setFont(QFont("Segoe UI", 10))

        push_layout.addWidget(self.sync_push_server_cb, 0, 0)
        push_layout.addWidget(self.sync_push_summary_cb, 1, 0)
        push_layout.addWidget(self.sync_push_unknown_cb, 2, 0)
        layout.addWidget(push_group)

        # 4. Cache Maintenance & Actions
        tools_group = QGroupBox(" Cache Operations")
        tools_group.setStyleSheet(self.gb_style)
        tools_layout = QHBoxLayout(tools_group)
        tools_layout.setSpacing(15)
        tools_layout.setContentsMargins(15, 20, 15, 15)

        btn_clear = QPushButton("Clear Local Cache")
        btn_clear.setFont(QFont("Segoe UI", 10, QFont.Bold))
        btn_clear.setMinimumHeight(35)
        btn_clear.clicked.connect(self.clear_local_cache)

        btn_open = QPushButton("Open Local Directory")
        btn_open.setFont(QFont("Segoe UI", 10))
        btn_open.setMinimumHeight(35)
        btn_open.clicked.connect(self.open_local_cache)

        btn_test = QPushButton("Test Network Path")
        btn_test.setFont(QFont("Segoe UI", 10))
        btn_test.setMinimumHeight(35)
        btn_test.clicked.connect(self.test_sync_paths)

        tools_layout.addWidget(btn_clear)
        tools_layout.addWidget(btn_open)
        tools_layout.addWidget(btn_test)
        layout.addWidget(tools_group)

        # Save Button
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.sync_save_btn = QPushButton(" Save Sync Settings")
        self.sync_save_btn.setObjectName("saveButton")
        self.sync_save_btn.setMinimumHeight(35)
        self.sync_save_btn.setFixedWidth(220)
        self.sync_save_btn.setFont(QFont("Segoe UI", 10, QFont.Bold))
        self.sync_save_btn.clicked.connect(self.save_settings)
        btn_layout.addWidget(self.sync_save_btn)
        layout.addLayout(btn_layout)

        layout.addStretch()
        return page

    def get_local_cache_dir(self):
        """Returns the hardcoded local cache directory.

        Local Cache Folder Structure (hardcoded):
        cache/
        ├── weights/            (Temporary AI model weights .pt)
        ├── summary/            (Temporary summary.ini output logs)
        └── unknown_collection/ (Temporary unclassified defect images before server sync)
        """
        base_dir = os.path.dirname(CONFIG_FILE)
        return os.path.join(base_dir, "cache")

    def clear_local_cache(self):
        folder = self.get_local_cache_dir()
        if not os.path.exists(folder):
            QMessageBox.information(self, "Cache Empty", f"Cache directory does not exist yet:\n{folder}")
            return

        reply = QMessageBox.question(
            self,
            "Confirm Clear Cache",
            f"Are you sure you want to clear all cached models and temporary files in:\n{folder}?\n\nEmpty subfolders (weights, summary, unknown_collection) will be preserved.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            count = 0
            try:
                for sub in ["weights", "summary", "unknown_collection"]:
                    sub_p = os.path.join(folder, sub)
                    if os.path.exists(sub_p):
                        for item in os.listdir(sub_p):
                            if item == ".gitkeep":
                                continue
                            p = os.path.join(sub_p, item)
                            if os.path.isfile(p) or os.path.islink(p):
                                os.unlink(p)
                                count += 1
                            elif os.path.isdir(p):
                                shutil.rmtree(p, ignore_errors=True)
                                count += 1
                    else:
                        os.makedirs(sub_p, exist_ok=True)
                QMessageBox.information(
                    self, "Success", f"Cleared {count} item(s) from local cache.\nEmpty subfolders are preserved."
                )
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to clear cache: {e}")

    def open_local_cache(self):
        folder = self.get_local_cache_dir()
        os.makedirs(folder, exist_ok=True)
        for sub in ["weights", "summary", "unknown_collection"]:
            os.makedirs(os.path.join(folder, sub), exist_ok=True)
        try:
            os.startfile(folder)
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Could not open directory:\n{e}")

    def test_sync_paths(self):
        weights_dir = self.config.get("Paths", "weights_dir", fallback="")
        summary_dir = self.config.get("Paths", "summary_output_dir", fallback="")
        output_storage = self.config.get("Paths", "output_storage", fallback="")

        results = []
        for name, p in [
            ("Weights Dir", weights_dir),
            ("Summary Dir", summary_dir),
            ("Output Storage", output_storage),
        ]:
            if not p:
                results.append(f"⚪ {name}: Not configured")
            elif os.path.exists(p):
                results.append(f"✅ {name}: Reachable ({p})")
            else:
                results.append(f"❌ {name}: Unreachable / Not Found ({p})")

        QMessageBox.information(self, "Server Path Diagnostics", "\n\n".join(results))

    def test_vitrox_paste(self):
        try:
            from vitrox_automation import ViTroxAutomation
            title = self.vitrox_title_edit.text().strip() or "ViTrox Verification Tool Solution"
            mode_map = {0: "Auto", 1: "Panel", 2: "Board"}
            space_map = {0: "none", 1: "underscore"}
            auto = ViTroxAutomation(
                window_title=title,
                barcode_mode=mode_map.get(self.vitrox_mode_combo.currentIndex(), "Auto"),
                press_enter=self.vitrox_enter_cb.isChecked(),
                space_handling=space_map.get(self.vitrox_space_combo.currentIndex(), "none"),
            )
            win_info = auto.find_vitrox_window()
            if not win_info:
                QMessageBox.warning(
                    self,
                    "ViTrox Window Not Found",
                    f"Could not locate an active window matching:\n'{title}'\n\n"
                    f"Please ensure ViTrox Verification Tool Solution is running on this PC and try again."
                )
                return

            test_barcode = "TEST BARCODE 12345"
            success, msg = auto.paste_barcode(test_barcode)
            if success:
                QMessageBox.information(
                    self,
                    "ViTrox Auto-Paste Test",
                    f"✅ Success!\n\n{msg}"
                )
            else:
                QMessageBox.warning(
                    self,
                    "ViTrox Auto-Paste Notice",
                    f"⚠️ Automation Notice:\n\n{msg}"
                )
        except Exception as e:
            QMessageBox.critical(self, "Test Error", f"Failed to test ViTrox automation:\n{e}")

    def load_settings(self):
        self.config.read(CONFIG_FILE)

        # Production (Paths & Settings)
        mode = self.config.get("Paths", "output_dir_mode", fallback="Direct Path")
        self.raw_image_mode_combo.setCurrentText(mode)

        direct_path = self.config.get(
            "Paths",
            "OUTPUT_DIR",
            fallback=self.config.get("Paths", "output_dir", fallback=""),
        )
        self.direct_path_edit.setText(direct_path)

        self.filter_date_edit.setText(
            self.config.get("Paths", "output_dir_machine_base", fallback="")
        )
        self.filter_prefix_edit.setText(
            self.config.get("Paths", "output_dir_machine_prefix", fallback="")
        )

        for key, edit in self.prod_path_edits.items():
            # Try uppercase key first (e.g. OUTPUT_DIR), then lowercase (output_dir)
            val = self.config.get("Paths", key, fallback=None)
            if val is None:
                val = self.config.get("Paths", key.lower(), fallback="")
            edit.setText(val)

        self.summary_ini_cb.setChecked(
            self.config.getboolean("Settings", "enable_summary_ini", fallback=True)
        )
        self.json_read_cb.setChecked(
            self.config.getboolean("Settings", "enable_json_read", fallback=False)
        )

        # ViTrox Automation
        self.vitrox_paste_cb.setChecked(
            self.config.getboolean("ViTroxAutomation", "enable_vitrox_paste", fallback=True)
        )
        self.vitrox_title_edit.setText(
            self.config.get("ViTroxAutomation", "window_title", fallback="ViTrox Verification Tool Solution")
        )
        v_mode = self.config.get("ViTroxAutomation", "barcode_mode", fallback="Auto")
        if "Panel" in v_mode:
            self.vitrox_mode_combo.setCurrentIndex(1)
        elif "Board" in v_mode:
            self.vitrox_mode_combo.setCurrentIndex(2)
        else:
            self.vitrox_mode_combo.setCurrentIndex(0)

        v_space = self.config.get("ViTroxAutomation", "space_handling", fallback="none").strip().lower()
        self.vitrox_space_combo.setCurrentIndex(
            1 if v_space in ("underscore", "replace_underscore", "replace_with_underscore", "_") else 0
        )

        self.vitrox_enter_cb.setChecked(
            self.config.getboolean("ViTroxAutomation", "press_enter", fallback=True)
        )

        self.confidence_spin.setValue(
            self.config.getfloat(
                "Settings",
                "CONFIDENCE_THRESHOLD",
                fallback=self.config.getfloat(
                    "Settings", "confidence_threshold", fallback=0.98
                ),
            )
        )
        self.model_missing_combo.setCurrentIndex(
            self.config.getint(
                "Settings",
                "MODEL_MISSING_BEHAVIOR",
                fallback=self.config.getint(
                    "Settings", "model_missing_behavior", fallback=0
                ),
            )
        )

        theme_val = self.config.get("Settings", "theme", fallback="Light Mode")
        self.theme_combo.setCurrentText(theme_val)

        # Training
        self.train_network_cb.setChecked(
            self.config.getboolean("ModelTraining", "import_network", fallback=False)
        )
        self.train_cache_cb.setChecked(
            self.config.getboolean("ModelTraining", "cache_images", fallback=True)
        )
        self.train_balance_cb.setChecked(
            self.config.getboolean("ModelTraining", "auto_balance", fallback=True)
        )
        self.train_early_cb.setChecked(
            self.config.getboolean("ModelTraining", "early_stopping", fallback=True)
        )
        self.train_archive_cb.setChecked(
            self.config.getboolean("ModelTraining", "enable_dataset_backup", fallback=True)
        )
        self.train_base_model.setCurrentText(
            self.config.get("ModelTraining", "base_model", fallback="yolov8n")
        )
        self.train_epochs.setValue(
            self.config.getint("ModelTraining", "epochs", fallback=100)
        )
        self.train_workers.setValue(
            self.config.getint("ModelTraining", "workers", fallback=8)
        )
        self.train_max_per_crd.setValue(
            self.config.getint("ModelTraining", "max_images_per_crd", fallback=15)
        )

        good_sample_fallback = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning\GOOD_SAMPLE"
        weights_fallback = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\weights"
        self.auto_train_good_sample_edit.setText(
            self.config.get(
                "ModelTraining",
                "auto_train_good_sample_dir",
                fallback=self.config.get(
                    "Paths", "good_sample_dir", fallback=good_sample_fallback
                ),
            )
        )
        self.auto_train_weights_edit.setText(
            self.config.get(
                "Paths",
                "WEIGHTS_DIR",
                fallback=self.config.get(
                    "Paths", "weights_dir", fallback=weights_fallback
                ),
            )
        )
        self.auto_train_min_img_spin.setValue(
            self.config.getint("ModelTraining", "auto_train_min_images", fallback=300)
        )
        archive_fallback = (
            r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Archives"
        )
        self.training_archive_edit.setText(
            self.config.get(
                "Paths",
                "training_archive_dir",
                fallback=archive_fallback,
            )
        )
        metrics_fallback = (
            r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Metrics"
        )
        self.training_metrics_edit.setText(
            self.config.get(
                "Paths",
                "training_metrics_dir",
                fallback=metrics_fallback,
            )
        )

        # Fine-Tuning
        self.fine_epochs.setValue(
            self.config.getint("FineTuning", "epochs", fallback=20)
        )
        self.fine_lr.setValue(
            self.config.getfloat("FineTuning", "learning_rate", fallback=0.0002)
        )
        self.fine_freeze.setValue(
            self.config.getint("FineTuning", "freeze_layers", fallback=5)
        )

        # Access Control
        self.eng_users_edit.setText(
            self.config.get("Settings", "engineering_users", fallback="4113895")
        )
        self.op_users_edit.setText(
            self.config.get("Settings", "operator_users", fallback="")
        )

        # Sync & Cache Settings
        self.sync_enable_cb.setChecked(
            self.config.getboolean("Sync", "enable_sync_cache", fallback=False)
        )
        self.sync_cache_weights_cb.setChecked(
            self.config.getboolean("Sync", "cache_weights", fallback=True)
        )
        self.sync_delete_model_cb.setChecked(
            self.config.getboolean("Sync", "delete_model_after_process", fallback=True)
        )
        cleanup_val = self.config.get(
            "Sync", "cleanup_mode", fallback="Delete When Switching to Next Model (Recommended)"
        )
        idx = self.sync_cleanup_mode_combo.findText(cleanup_val)
        if idx >= 0:
            self.sync_cleanup_mode_combo.setCurrentIndex(idx)
        else:
            self.sync_cleanup_mode_combo.setCurrentIndex(0)

        self.sync_push_server_cb.setChecked(
            self.config.getboolean("Sync", "push_data_to_server", fallback=True)
        )
        self.sync_push_summary_cb.setChecked(
            self.config.getboolean("Sync", "push_summary", fallback=True)
        )
        self.sync_push_unknown_cb.setChecked(
            self.config.getboolean("Sync", "push_unknown", fallback=True)
        )

        self.apply_theme_from_config()

    def save_settings(self):
        # Production (Paths & Settings)
        self.config.set(
            "Paths", "output_dir_mode", self.raw_image_mode_combo.currentText()
        )
        self.config.set("Paths", "OUTPUT_DIR", self.direct_path_edit.text())
        self.config.set(
            "Paths", "output_dir_machine_base", self.filter_date_edit.text()
        )
        self.config.set(
            "Paths", "output_dir_machine_prefix", self.filter_prefix_edit.text()
        )

        for key, edit in self.prod_path_edits.items():
            self.config.set("Paths", key, edit.text())

        self.config.set(
            "Settings", "enable_summary_ini", str(self.summary_ini_cb.isChecked())
        )
        self.config.set(
            "Settings", "enable_json_read", str(self.json_read_cb.isChecked())
        )

        # ViTrox Automation
        if not self.config.has_section("ViTroxAutomation"):
            self.config.add_section("ViTroxAutomation")
        self.config.set(
            "ViTroxAutomation", "enable_vitrox_paste", str(self.vitrox_paste_cb.isChecked())
        )
        self.config.set(
            "ViTroxAutomation", "window_title", self.vitrox_title_edit.text().strip()
        )
        mode_map = {0: "Auto", 1: "Panel", 2: "Board"}
        self.config.set(
            "ViTroxAutomation", "barcode_mode", mode_map.get(self.vitrox_mode_combo.currentIndex(), "Auto")
        )
        space_map = {0: "none", 1: "underscore"}
        self.config.set(
            "ViTroxAutomation", "space_handling", space_map.get(self.vitrox_space_combo.currentIndex(), "none")
        )
        self.config.set(
            "ViTroxAutomation", "press_enter", str(self.vitrox_enter_cb.isChecked())
        )
        for obsolete_opt in ("click_ok", "bring_to_front"):
            if self.config.has_option("ViTroxAutomation", obsolete_opt):
                self.config.remove_option("ViTroxAutomation", obsolete_opt)
        if self.config.has_option("Settings", "enable_tar_creation"):
            self.config.remove_option("Settings", "enable_tar_creation")
        if self.config.has_option("Paths", "logmes_dir"):
            self.config.remove_option("Paths", "logmes_dir")
        if self.config.has_option("Paths", "LOGMES_DIR"):
            self.config.remove_option("Paths", "LOGMES_DIR")

        self.config.set(
            "Settings", "confidence_threshold", str(self.confidence_spin.value())
        )
        self.config.set(
            "Settings", "CONFIDENCE_THRESHOLD", str(self.confidence_spin.value())
        )
        self.config.set(
            "Settings",
            "MODEL_MISSING_BEHAVIOR",
            str(self.model_missing_combo.currentIndex()),
        )
        self.config.set("Settings", "theme", self.theme_combo.currentText())
        self.config.set("Settings", "engineering_users", self.eng_users_edit.text())
        self.config.set("Settings", "operator_users", self.op_users_edit.text())

        # Training
        self.config.set(
            "ModelTraining", "import_network", str(self.train_network_cb.isChecked())
        )
        self.config.set(
            "ModelTraining", "cache_images", str(self.train_cache_cb.isChecked())
        )
        self.config.set(
            "ModelTraining", "auto_balance", str(self.train_balance_cb.isChecked())
        )
        self.config.set(
            "ModelTraining", "early_stopping", str(self.train_early_cb.isChecked())
        )
        self.config.set(
            "ModelTraining",
            "enable_dataset_backup",
            str(self.train_archive_cb.isChecked()),
        )
        self.config.set(
            "ModelTraining", "base_model", self.train_base_model.currentText()
        )
        self.config.set("ModelTraining", "epochs", str(self.train_epochs.value()))
        self.config.set("ModelTraining", "workers", str(self.train_workers.value()))
        self.config.set(
            "ModelTraining", "max_images_per_crd", str(self.train_max_per_crd.value())
        )

        self.config.set(
            "ModelTraining",
            "auto_train_good_sample_dir",
            self.auto_train_good_sample_edit.text(),
        )
        self.config.set(
            "Paths", "good_sample_dir", self.auto_train_good_sample_edit.text()
        )
        self.config.set("Paths", "WEIGHTS_DIR", self.auto_train_weights_edit.text())
        self.config.set("Paths", "weights_dir", self.auto_train_weights_edit.text())
        self.config.set(
            "ModelTraining",
            "auto_train_min_images",
            str(self.auto_train_min_img_spin.value()),
        )
        self.config.set(
            "Paths", "training_archive_dir", self.training_archive_edit.text()
        )
        self.config.set(
            "Paths", "training_metrics_dir", self.training_metrics_edit.text()
        )

        # Fine-Tuning
        self.config.set("FineTuning", "epochs", str(self.fine_epochs.value()))
        self.config.set("FineTuning", "learning_rate", str(self.fine_lr.value()))
        self.config.set("FineTuning", "freeze_layers", str(self.fine_freeze.value()))

        # Sync & Cache Settings
        if not self.config.has_section("Sync"):
            self.config.add_section("Sync")
        self.config.set("Sync", "enable_sync_cache", str(self.sync_enable_cb.isChecked()))
        self.config.set("Sync", "local_cache_dir", "cache")
        self.config.set("Sync", "cache_weights", str(self.sync_cache_weights_cb.isChecked()))
        self.config.set("Sync", "delete_model_after_process", str(self.sync_delete_model_cb.isChecked()))
        self.config.set("Sync", "cleanup_mode", self.sync_cleanup_mode_combo.currentText())
        self.config.set("Sync", "push_data_to_server", str(self.sync_push_server_cb.isChecked()))
        self.config.set("Sync", "push_summary", str(self.sync_push_summary_cb.isChecked()))
        self.config.set("Sync", "push_unknown", str(self.sync_push_unknown_cb.isChecked()))

        with open(CONFIG_FILE, "w") as f:
            self.config.write(f)

        # Notify detection_ui so any changed paths, prefix, or thresholds take effect immediately
        target_dashboard = getattr(self, "parent_dashboard", None) or self.parent()
        if target_dashboard and hasattr(target_dashboard, "detection_ui"):
            try:
                target_dashboard.detection_ui.load_config()
            except Exception as e:
                print(f"Error reloading detection_ui config: {e}")

        # Trigger theme refresh across all open windows
        for widget in QApplication.topLevelWidgets():
            if hasattr(widget, "apply_theme_from_config"):
                widget.apply_theme_from_config()

        QMessageBox.information(self, "Success", "Configuration saved successfully!")

    def apply_dark_theme(self):
        self.setStyleSheet("""
            QWidget {
                color: #f8fafc;
                background-color: #0b0f19;
                font-family: 'Segoe UI', sans-serif;
            }
            
            QFrame#settingsNav {
                background-color: #0f172a;
                border-right: 1px solid #1e293b;
            }
            
            QListWidget {
                border: none;
                background: transparent;
                outline: none;
            }
            QListWidget::item {
                padding: 18px 25px;
                color: #94a3b8;
                font-weight: bold;
                font-size: 14px;
                border-bottom: 1px solid #1e293b;
            }
            QListWidget::item:selected {
                background-color: #1e293b;
                color: #38bdf8;
                border-left: 4px solid #38bdf8;
            }
            QListWidget::item:hover:!selected {
                background-color: #1e293b;
            }
            
            QFrame#settingsContentFrame {
                background-color: #0b0f19;
            }

            QScrollArea {
                border: none;
                background: transparent;
            }
            
            QGroupBox {
                font-weight: bold;
                color: #38bdf8;
                border: 1px solid #1e293b;
                border-radius: 6px;
                margin-top: 15px;
                background-color: #0f172a;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 8px;
                left: 12px;
                background-color: #0f172a;
            }
            
            QLabel {
                color: #f8fafc;
            }
            
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
                background-color: #070a13;
                color: #f8fafc;
                border: 1px solid #1e293b;
                border-radius: 4px;
                padding: 6px;
            }
            
            QPushButton#saveButton {
                background-color: #1d4ed8;
                color: #ffffff;
                border: 1px solid #1e40af;
                border-radius: 4px;
                padding: 8px;
            }
            QPushButton#saveButton:hover {
                background-color: #1e40af;
            }
            
            QPushButton {
                background-color: #1e293b;
                color: #ffffff;
                border: 1px solid #1e293b;
                border-radius: 4px;
                padding: 5px;
            }
            QPushButton:hover {
                background-color: #334155;
            }
        """)

    def apply_light_theme(self):
        self.setStyleSheet("""
            QWidget {
                color: #0f172a;
                background-color: #f8fafc;
                font-family: 'Segoe UI', sans-serif;
            }
            
            QFrame#settingsNav {
                background-color: #ffffff;
                border-right: 1px solid #cbd5e1;
            }
            
            QListWidget {
                border: none;
                background: transparent;
                outline: none;
            }
            QListWidget::item {
                padding: 18px 25px;
                color: #475569;
                font-weight: bold;
                font-size: 14px;
                border-bottom: 1px solid #e2e8f0;
            }
            QListWidget::item:selected {
                background-color: #f1f5f9;
                color: #1e3a8a;
                border-left: 4px solid #1e3a8a;
            }
            QListWidget::item:hover:!selected {
                background-color: #f8fafc;
            }
            
            QFrame#settingsContentFrame {
                background-color: #f8fafc;
            }

            QScrollArea {
                border: none;
                background: transparent;
            }
            
            QGroupBox {
                font-weight: bold;
                color: #1e3a8a;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                margin-top: 15px;
                background-color: #ffffff;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 8px;
                left: 12px;
                background-color: #ffffff;
            }
            
            QLabel {
                color: #0f172a;
            }
            
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
                background-color: #ffffff;
                color: #0f172a;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                padding: 6px;
            }
            
            QPushButton#saveButton {
                background-color: #1e3a8a;
                color: #ffffff;
                border: 1px solid #172554;
                border-radius: 4px;
                padding: 8px;
            }
            QPushButton#saveButton:hover {
                background-color: #1d4ed8;
            }
            
            QPushButton {
                background-color: #e2e8f0;
                color: #0f172a;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                padding: 5px;
            }
            QPushButton:hover {
                background-color: #cbd5e1;
            }
        """)

    def apply_theme_from_config(self):
        config = configparser.ConfigParser()
        config.read(CONFIG_FILE)
        theme = config.get("Settings", "theme", fallback="Light Mode")
        if theme == "Night Mode":
            self.apply_dark_theme()
        else:
            self.apply_light_theme()
