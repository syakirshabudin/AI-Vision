import os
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
        lbl.setStyleSheet("padding-bottom: 10px;")
        layout.addWidget(lbl)

        # Automation & Outputs
        automation_group = QGroupBox(" Automation & Outputs")
        automation_group.setStyleSheet(self.gb_style)
        automation_layout = QGridLayout(automation_group)
        automation_layout.setSpacing(15)
        automation_layout.setContentsMargins(15, 20, 15, 15)

        self.ai_validation_cb = QCheckBox("Generate AI Validation File")
        self.json_process_txt_cb = QCheckBox("Enable Auto Stacker Signal")
        self.summary_ini_cb = QCheckBox("Update Summary.ini File")
        self.tar_creation_cb = QCheckBox("Enable TAR File Creation")
        self.json_read_cb = QCheckBox("Read barcode from extraBarcode.json")

        for cb in (
            self.ai_validation_cb,
            self.json_process_txt_cb,
            self.summary_ini_cb,
            self.tar_creation_cb,
            self.json_read_cb,
        ):
            cb.setFont(QFont("Segoe UI", 10))

        automation_layout.addWidget(self.ai_validation_cb, 0, 0)
        automation_layout.addWidget(self.json_process_txt_cb, 0, 1)
        automation_layout.addWidget(self.summary_ini_cb, 1, 0)
        automation_layout.addWidget(self.tar_creation_cb, 1, 1)
        automation_layout.addWidget(self.json_read_cb, 2, 0)
        layout.addWidget(automation_group)

        # Model & Processing
        model_group = QGroupBox(" Model & Processing Parameters")
        model_group.setStyleSheet(self.gb_style)
        model_layout = QFormLayout(model_group)
        model_layout.setSpacing(15)
        model_layout.setContentsMargins(15, 20, 15, 15)

        self.stability_wait_spin = QSpinBox()
        self.stability_wait_spin.setRange(1, 60)
        self.stability_checks_spin = QSpinBox()
        self.stability_checks_spin.setRange(1, 10)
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
            self.stability_wait_spin,
            self.stability_checks_spin,
            self.confidence_spin,
            self.model_missing_combo,
            self.theme_combo,
        ):
            w.setFont(QFont("Segoe UI", 10))
            w.setMinimumHeight(28)
            w.setFixedWidth(200 if isinstance(w, QComboBox) else 150)

        model_layout.addRow("Folder Stability Wait (s):", self.stability_wait_spin)
        model_layout.addRow("Stability Checks:", self.stability_checks_spin)
        model_layout.addRow("YOLO Confidence Threshold:", self.confidence_spin)
        model_layout.addRow("Model Missing Behavior:", self.model_missing_combo)
        model_layout.addRow("App Theme Mode:", self.theme_combo)
        layout.addWidget(model_group)

        # System Paths
        path_group = QGroupBox(" System Directories (config.ini)")
        path_group.setStyleSheet(self.gb_style)
        path_layout = QFormLayout(path_group)
        path_layout.setSpacing(10)
        path_layout.setContentsMargins(15, 20, 15, 15)

        self.raw_image_mode_combo = QComboBox()
        self.raw_image_mode_combo.addItems(["Direct Path", "Machine Prefix Filter"])
        self.raw_image_mode_combo.setFont(QFont("Segoe UI", 10))
        self.raw_image_mode_combo.setMinimumHeight(28)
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
        self.direct_path_edit = QLineEdit()
        self.direct_path_edit.setMinimumHeight(28)
        self.direct_path_edit.setFont(QFont("Segoe UI", 10))
        btn_d = QPushButton("...")
        btn_d.setFixedSize(40, 28)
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
        self.filter_date_edit.setMinimumHeight(28)
        self.filter_date_edit.setFont(QFont("Segoe UI", 10))
        self.filter_date_edit.setPlaceholderText(
            "Folder path (e.g. \\\\server\\...\\2026\\07\\09)"
        )
        btn_f = QPushButton("...")
        btn_f.setFixedSize(40, 28)
        btn_f.clicked.connect(lambda: self._browse_path(self.filter_date_edit))
        date_row = QHBoxLayout()
        date_row.setContentsMargins(0, 0, 0, 0)
        date_row.addWidget(self.filter_date_edit)
        date_row.addWidget(btn_f)

        self.filter_prefix_edit = QLineEdit()
        self.filter_prefix_edit.setMinimumHeight(28)
        self.filter_prefix_edit.setFont(QFont("Segoe UI", 10))
        self.filter_prefix_edit.setPlaceholderText("Prefix (e.g. MY13500075)")

        pf_layout.addRow("Date Folder:", date_row)
        pf_layout.addRow("Machine Prefix:", self.filter_prefix_edit)
        self.raw_image_stack.addWidget(page_filter)

        path_layout.addRow("Source Config:", self.raw_image_stack)

        path_items = [
            ("WEIGHTS_DIR", "AI Models (Weights):"),
            ("SUMMARY_OUTPUT_DIR", "Summary Logs:"),
            ("OUTPUT_STORAGE", "Storage Destination:"),
            ("LOGMES_DIR", "Log Messages:"),
            ("WORKING_DIR", "Working Directory:"),
            ("PROCESS_RESULT_DIR", "Process Results:"),
        ]

        self.prod_path_edits = {}
        for key, label in path_items:
            edit_layout = QHBoxLayout()
            line_edit = QLineEdit()
            line_edit.setMinimumHeight(28)
            line_edit.setFont(QFont("Segoe UI", 10))
            self.prod_path_edits[key] = line_edit

            btn = QPushButton("...")
            btn.setFixedSize(40, 28)
            btn.clicked.connect(lambda checked, le=line_edit: self._browse_path(le))

            edit_layout.addWidget(line_edit)
            edit_layout.addWidget(btn)
            path_layout.addRow(label, edit_layout)

        layout.addWidget(path_group)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.prod_save_btn = QPushButton(" Save Production Settings")
        self.prod_save_btn.setObjectName("saveButton")
        self.prod_save_btn.setMinimumHeight(45)
        self.prod_save_btn.setFont(QFont("Segoe UI", 10, QFont.Bold))
        self.prod_save_btn.clicked.connect(self.save_settings)
        btn_layout.addWidget(self.prod_save_btn)
        layout.addLayout(btn_layout)

        layout.addStretch()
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

        for cb in (
            self.train_network_cb,
            self.train_cache_cb,
            self.train_balance_cb,
            self.train_early_cb,
        ):
            cb.setFont(QFont("Segoe UI", 10))

        automation_layout.addWidget(self.train_network_cb, 0, 0)
        automation_layout.addWidget(self.train_cache_cb, 0, 1)
        automation_layout.addWidget(self.train_balance_cb, 1, 0)
        automation_layout.addWidget(self.train_early_cb, 1, 1)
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

        for w in (self.train_base_model, self.train_epochs, self.train_workers):
            w.setFont(QFont("Segoe UI", 10))
            w.setMinimumHeight(28)
            w.setFixedWidth(200 if isinstance(w, QComboBox) else 150)

        model_layout.addRow("Base Model:", self.train_base_model)
        model_layout.addRow("Epochs:", self.train_epochs)
        model_layout.addRow("Data Workers:", self.train_workers)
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

        self.auto_train_min_img_spin = QSpinBox()
        self.auto_train_min_img_spin.setRange(1, 10000)
        self.auto_train_min_img_spin.setValue(300)
        self.auto_train_min_img_spin.setFont(QFont("Segoe UI", 10))
        self.auto_train_min_img_spin.setMinimumHeight(28)
        self.auto_train_min_img_spin.setFixedWidth(150)

        auto_layout.addRow("Good Sample Directory:", good_sample_row)
        auto_layout.addRow("Weights Directory (.pt):", weights_row)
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
        self.fine_lr.setRange(0.0001, 0.01)
        self.fine_lr.setDecimals(4)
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

        self.ai_validation_cb.setChecked(
            self.config.getboolean("Settings", "enable_ai_validation", fallback=True)
        )
        self.json_process_txt_cb.setChecked(
            self.config.getboolean(
                "Settings", "enable_json_process_txt", fallback=False
            )
        )
        self.summary_ini_cb.setChecked(
            self.config.getboolean("Settings", "enable_summary_ini", fallback=True)
        )
        self.tar_creation_cb.setChecked(
            self.config.getboolean("Settings", "enable_tar_creation", fallback=True)
        )
        self.json_read_cb.setChecked(
            self.config.getboolean("Settings", "enable_json_read", fallback=False)
        )

        self.stability_wait_spin.setValue(
            self.config.getint(
                "Settings",
                "STABILITY_WAIT",
                fallback=self.config.getint("Settings", "stability_wait", fallback=2),
            )
        )
        self.stability_checks_spin.setValue(
            self.config.getint(
                "Settings",
                "STABILITY_CHECKS",
                fallback=self.config.getint("Settings", "stability_checks", fallback=2),
            )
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
        self.train_base_model.setCurrentText(
            self.config.get("ModelTraining", "base_model", fallback="yolov8n")
        )
        self.train_epochs.setValue(
            self.config.getint("ModelTraining", "epochs", fallback=100)
        )
        self.train_workers.setValue(
            self.config.getint("ModelTraining", "workers", fallback=8)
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

        # Fine-Tuning
        self.fine_epochs.setValue(
            self.config.getint("FineTuning", "epochs", fallback=50)
        )
        self.fine_lr.setValue(
            self.config.getfloat("FineTuning", "learning_rate", fallback=0.0010)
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
            "Settings", "enable_ai_validation", str(self.ai_validation_cb.isChecked())
        )
        self.config.set(
            "Settings",
            "enable_json_process_txt",
            str(self.json_process_txt_cb.isChecked()),
        )
        self.config.set(
            "Settings", "enable_summary_ini", str(self.summary_ini_cb.isChecked())
        )
        self.config.set(
            "Settings", "enable_tar_creation", str(self.tar_creation_cb.isChecked())
        )
        self.config.set(
            "Settings", "enable_json_read", str(self.json_read_cb.isChecked())
        )

        self.config.set(
            "Settings", "stability_wait", str(self.stability_wait_spin.value())
        )
        self.config.set(
            "Settings", "STABILITY_WAIT", str(self.stability_wait_spin.value())
        )
        self.config.set(
            "Settings", "stability_checks", str(self.stability_checks_spin.value())
        )
        self.config.set(
            "Settings", "STABILITY_CHECKS", str(self.stability_checks_spin.value())
        )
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
            "ModelTraining", "base_model", self.train_base_model.currentText()
        )
        self.config.set("ModelTraining", "epochs", str(self.train_epochs.value()))
        self.config.set("ModelTraining", "workers", str(self.train_workers.value()))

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

        # Fine-Tuning
        self.config.set("FineTuning", "epochs", str(self.fine_epochs.value()))
        self.config.set("FineTuning", "learning_rate", str(self.fine_lr.value()))
        self.config.set("FineTuning", "freeze_layers", str(self.fine_freeze.value()))

        with open(CONFIG_FILE, "w") as f:
            self.config.write(f)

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
