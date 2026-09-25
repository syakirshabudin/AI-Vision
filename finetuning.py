import os
import random
import shutil
import threading
import concurrent.futures
from pathlib import Path
import datetime
from typing import Optional
import sys
import configparser

# pyrefly: ignore [missing-import]
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QFileDialog,
    QMessageBox,
    QGroupBox,
    QSpinBox,
    QDoubleSpinBox,
    QProgressBar,
    QFrame,
    QComboBox,
    QTextEdit,
    QTabWidget,
    QSizePolicy,
)

# pyrefly: ignore [missing-import]
from PyQt5.QtCore import Qt, pyqtSignal, QObject, QTimer

# pyrefly: ignore [missing-import]
from PyQt5.QtGui import QFont

# pyrefly: ignore [missing-import]
from ultralytics import YOLO

# ── Network Path Constants ─────────────────────────────────────────────────
WEIGHTS_DIR = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\weights"
PROJECT_LEARNING_PATHS = [
    r"\\mypenm0vdspc01\vdspc_image\Project Learning",
    r"\\mypenm0vdspc01\vdspc_image\Project learning2",
    r"\\mypenm0vdspc01\vdspc_image\Project learning3",
    r"\\mypenm0vdspc01\vdspc_image\pennypro03_Project Learning1",
]
ACTIVE_LEARNING = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Active Learning"
GOOD_TEMPLATE = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning\GOOD_SAMPLE"
TEMP_DATASET = os.path.join(os.getcwd(), "finetune_temp_data")
RUNS_DIR = os.path.join(os.getcwd(), "finetune_runs")

FC_FOLDER = "False Call"
TC_FOLDER = "True Call"
IMG_EXT = (".jpg", ".jpeg", ".png", ".bmp")


# ── Helper ─────────────────────────────────────────────────────────────────
def count_images(folder: str) -> int:
    """Return number of image files directly inside folder."""
    if not os.path.isdir(folder):
        return 0
    return sum(1 for f in os.listdir(folder) if f.lower().endswith(IMG_EXT))


def find_good_template_folder(model_name: str) -> str:
    """Find the specific model folder inside GOOD_TEMPLATE subdirectories."""
    if not os.path.exists(GOOD_TEMPLATE):
        return ""
    try:
        for machine_dir in os.listdir(GOOD_TEMPLATE):
            test_path = os.path.join(GOOD_TEMPLATE, machine_dir, model_name)
            if os.path.exists(test_path):
                return test_path
    except Exception:
        pass
    return ""


def count_images_recursive(folder: str) -> int:
    """Count all images in folder and subfolders."""
    if not folder or not os.path.exists(folder):
        return 0
    count = 0
    for root, _, files in os.walk(folder):
        count += sum(1 for f in files if f.lower().endswith(IMG_EXT))
    return count


# ── PyQt Signals ──────────────────────────────────────────────────────────
class FTSignals(QObject):
    log = pyqtSignal(str)
    progress = pyqtSignal(int)
    finished = pyqtSignal(bool, str)


# ── Epoch Callback ────────────────────────────────────────────────────────
class FTEpochCallback:
    def __init__(self, signals, total_epochs, start_offset=30, worker=None):
        self.signals = signals
        self.total_epochs = total_epochs
        self.start_offset = start_offset
        self.worker = worker

    def on_train_epoch_end(self, trainer):
        if self.worker and getattr(self.worker, "_is_stopped", False):
            trainer.stop = True
            self.signals.log.emit(
                "🛑 Stop signal received. Halting after this epoch..."
            )
            return
        epoch = trainer.epoch + 1
        pct = self.start_offset + int(
            (epoch / self.total_epochs) * (100 - self.start_offset)
        )
        self.signals.progress.emit(pct)


# ── Worker Thread ──────────────────────────────────────────────────────────
class FineTuneWorker(threading.Thread):
    def __init__(self, config: dict, signals: FTSignals):
        super().__init__(daemon=True)
        self.config = config
        self.signals = signals
        self._is_stopped = False

    def log(self, msg):
        self.signals.log.emit(msg)

    def stop(self):
        self._is_stopped = True

    def run(self):
        dataset_path = self.config["dataset_path"]
        try:
            self.log("🔍 Initializing Fine-Tuning pipeline...")

            # 1. Clean temp folder
            if os.path.exists(dataset_path):
                shutil.rmtree(dataset_path, ignore_errors=True)
            os.makedirs(dataset_path, exist_ok=True)

            # 2. Copy images from network
            self.log("📁 Phase 1/3: Copying images from network sources...")
            self.signals.progress.emit(5)
            ok = self._build_dataset(dataset_path)
            if not ok or self._is_stopped:
                self.signals.finished.emit(False, "Cancelled by user.")
                return

            # 3. Split train/val
            self.log("✂️  Phase 2/3: Splitting dataset (80% train / 20% val)...")
            self.signals.progress.emit(20)
            self._split_dataset(dataset_path)
            if self._is_stopped:
                self.signals.finished.emit(False, "Cancelled by user.")
                return

            # 4. YOLO fine-tune
            self.log("🔥 Phase 3/3: Starting YOLO Fine-Tuning...")
            self.signals.progress.emit(30)

            model = YOLO(self.config["model_path"])
            model_name = self.config["model_name"]

            callback = FTEpochCallback(self.signals, self.config["epochs"], 30, self)
            model.add_callback("on_train_epoch_end", callback.on_train_epoch_end)

            try:
                model.train(
                    data=str(Path(dataset_path).resolve()),
                    epochs=int(self.config["epochs"]),
                    lr0=float(self.config["lr"]),
                    imgsz=224,
                    freeze=int(self.config["freeze"]),
                    project=RUNS_DIR,
                    name=model_name,
                    verbose=False,
                    workers=0,
                    cache=False,
                    exist_ok=True,
                )
            except BaseException as crash_err:
                with open(r"C:\AI Vision\finetuning_crash.txt", "w") as f:
                    f.write(f"CRASH IN YOLO FINETUNE:\n{str(crash_err)}\n")
                raise crash_err

            if self._is_stopped:
                self.signals.finished.emit(False, "Cancelled by user.")
                return

            self.signals.progress.emit(95)

            # 5. Deploy
            best_pt = Path(RUNS_DIR) / model_name / "weights" / "best.pt"
            if not best_pt.exists():
                raise FileNotFoundError(
                    "YOLO did not produce best.pt. Training may have failed or was stopped too early."
                )

            self.log("📦 Deploying updated model weights...")

            # Overwrite network weights
            try:
                os.makedirs(WEIGHTS_DIR, exist_ok=True)
                net_dest = Path(WEIGHTS_DIR) / f"{model_name}.pt"
                shutil.copy2(best_pt, net_dest)
                self.log(f"✅ Network weights updated: {net_dest}")
            except Exception as e:
                self.log(f"⚠️  Network deployment failed: {e}")

            # Save local copy
            local_w = Path(os.getcwd()) / "weights"
            local_w.mkdir(exist_ok=True)
            local_dest = local_w / f"{model_name}.pt"
            shutil.copy2(best_pt, local_dest)
            self.log(f"✅ Local weights saved: {local_dest}")

            self.signals.progress.emit(100)
            self.signals.finished.emit(True, model_name)

        except Exception as e:
            self.signals.finished.emit(False, str(e))
        finally:
            if os.path.exists(dataset_path):
                shutil.rmtree(dataset_path, ignore_errors=True)
                self.log("🧹 Temporary dataset cleaned up.")

    def _build_dataset(self, dataset_path):
        """Copy Active Learning + Good Templates into flat class folders."""
        model_name = self.config["model_name"]
        tasks = []

        def collect(src_dir, cls_name):
            if not os.path.isdir(src_dir):
                return 0
            imgs = [f for f in os.listdir(src_dir) if f.lower().endswith(IMG_EXT)]
            dst = os.path.join(dataset_path, cls_name)
            os.makedirs(dst, exist_ok=True)
            for i, f in enumerate(imgs):
                new_name = f"{cls_name[:2]}_{i:05d}_{f}"
                tasks.append((os.path.join(src_dir, f), os.path.join(dst, new_name)))
            return len(imgs)

        n_al_fc = 0
        n_al_tc = 0
        if "Auto-Scan" in self.config["al_source"]:
            al_base = ACTIVE_LEARNING
            n_al_fc = collect(os.path.join(al_base, model_name, FC_FOLDER), "falsecall")
            n_al_tc = collect(os.path.join(al_base, model_name, TC_FOLDER), "truecall")
        else:
            al_base = os.path.join(self.config["al_source"], model_name)
            n_al_fc = collect(os.path.join(al_base, FC_FOLDER), "falsecall")
            n_al_tc = collect(os.path.join(al_base, TC_FOLDER), "truecall")

        self.log(
            f"   📂 Active Learning     → False Call: {n_al_fc}  | True Call: {n_al_tc}"
        )

        if "Auto-Scan" in self.config["gt_source"]:
            gt_dir = find_good_template_folder(model_name)
        else:
            gt_dir = os.path.join(self.config["gt_source"], model_name)

        n_gt_fc = 0
        n_gt_tc = 0
        if gt_dir and os.path.exists(gt_dir):
            n_gt_fc = collect(os.path.join(gt_dir, FC_FOLDER), "falsecall")
            n_gt_tc = collect(os.path.join(gt_dir, TC_FOLDER), "truecall")

        self.log(
            f"   📂 Good Images         → False Call: {n_gt_fc}  | True Call: {n_gt_tc}"
        )
        self.log(
            f"   ─── Combined Total     → False Call: {n_al_fc + n_gt_fc}  | True Call: {n_al_tc + n_gt_tc}"
        )

        if not tasks:
            raise FileNotFoundError(
                f"No images found for '{model_name}' in both Project Learning and Good Images sources."
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futures = {ex.submit(shutil.copy2, s, d): (s, d) for s, d in tasks}
            for future in concurrent.futures.as_completed(futures):
                if self._is_stopped:
                    ex.shutdown(wait=False, cancel_futures=True)
                    return False
                try:
                    future.result()
                except Exception as e:
                    s, _ = futures[future]
                    self.log(f"⚠️  Copy failed: {os.path.basename(s)} → {e}")
        self._balance_dataset(dataset_path)
        return True

    def _balance_dataset(self, dataset_path):
        fc_path = os.path.join(dataset_path, "falsecall")
        tc_path = os.path.join(dataset_path, "truecall")

        fc_imgs = (
            [f for f in os.listdir(fc_path) if f.lower().endswith(IMG_EXT)]
            if os.path.exists(fc_path)
            else []
        )
        os.makedirs(tc_path, exist_ok=True)
        tc_imgs = [f for f in os.listdir(tc_path) if f.lower().endswith(IMG_EXT)]

        needed = len(fc_imgs) - len(tc_imgs)
        if needed <= 0:
            return

        self.log(f"⚖️ Balancing: Adding {needed} True Call images...")
        truecall_source = None
        for path in [
            r"\\mypenm0tetky05\Users\Administrator\Documents\Syakir project\Dataset\truecall template",
            r"\\mypenm0vdspc01\vdspc_image\truecall template",
            r"C:\Users\Administrator\Documents\Syakir project\Dataset\truecall template",
            os.path.join(os.getcwd(), "truecall template"),
            os.path.join(os.getcwd(), "Dataset", "truecall template"),
        ]:
            if os.path.exists(path):
                truecall_source = path
                break

        if not truecall_source:
            self.log(
                "❌ External truecall template source not found. Balancing aborted."
            )
            return

        ext_imgs = []
        for root, _, f_list in os.walk(truecall_source):
            for f in f_list:
                if f.lower().endswith(IMG_EXT):
                    ext_imgs.append(os.path.join(root, f))

        if not ext_imgs:
            self.log("❌ No images found in truecall template source.")
            return

        selected = random.sample(ext_imgs, min(needed, len(ext_imgs)))
        for i, img in enumerate(selected):
            if self._is_stopped:
                break
            dst = os.path.join(tc_path, f"tc_bal_{i}_{os.path.basename(img)}")
            shutil.copy2(img, dst)

    def _split_dataset(self, dataset_path):
        """Split flat class folders into train/val (80/20)."""
        classes = [
            d
            for d in os.listdir(dataset_path)
            if os.path.isdir(os.path.join(dataset_path, d))
            and d not in ("train", "val")
        ]
        for cls in classes:
            src = os.path.join(dataset_path, cls)
            imgs = [f for f in os.listdir(src) if f.lower().endswith(IMG_EXT)]
            random.shuffle(imgs)

            split = max(1, int(len(imgs) * 0.8))
            for sub in ("train", "val"):
                os.makedirs(os.path.join(dataset_path, sub, cls), exist_ok=True)

            for i, f in enumerate(imgs):
                sub = "train" if i < split else "val"
                shutil.move(
                    os.path.join(src, f), os.path.join(dataset_path, sub, cls, f)
                )

            # Edge case: empty val → copy one train image so YOLO does not crash
            val_dir = os.path.join(dataset_path, "val", cls)
            train_dir = os.path.join(dataset_path, "train", cls)
            if not os.listdir(val_dir):
                t_imgs = os.listdir(train_dir)
                if t_imgs:
                    shutil.copy2(
                        os.path.join(train_dir, t_imgs[0]),
                        os.path.join(val_dir, t_imgs[0]),
                    )

            shutil.rmtree(src, ignore_errors=True)


# ── Main UI ────────────────────────────────────────────────────────────────
class FineTuneUI(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Model Fine-Tuning System")
        self.resize(1000, 800)
        self.training_active = False
        self.worker: Optional[FineTuneWorker] = None
        self.signals = FTSignals()

        self._setup_ui()
        self._apply_theme()

        self.signals.log.connect(self.append_log)
        self.signals.progress.connect(self.progress_bar.setValue)
        self.signals.finished.connect(self.on_finished)

        self.blink_state = False
        self.blink_timer = QTimer()
        self.blink_timer.timeout.connect(self.toggle_blink)

    # ── UI Construction ────────────────────────────────────────────────────
    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.main_tab = QWidget()
        root.addWidget(self.main_tab)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFormat("Overall Progress: %p%")

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 10))
        self.log_text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.log_text.setMinimumHeight(150)
        self.log_text.setPlaceholderText("Fine-tuning logs will appear here...")

        self._build_main_tab()

    def _build_main_tab(self):
        layout = QVBoxLayout(self.main_tab)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(15)

        # ── Start / Stop ───────────────────────────────────────────────
        control_frame = QFrame()
        control_frame.setObjectName("controlFrame")
        control_layout = QHBoxLayout(control_frame)
        control_layout.setContentsMargins(12, 10, 12, 10)
        control_layout.setSpacing(15)

        self.status_indicator = QLabel(" OFFLINE")
        self.status_indicator.setObjectName("statusIndicator")
        self.status_indicator.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.status_indicator.setStyleSheet("color: #94a3b8; padding: 10px;")

        self.start_btn = QPushButton("Start")
        self.start_btn.setObjectName("startButton")
        self.start_btn.setMinimumHeight(45)
        self.start_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.setProperty("status", "idle")
        self.start_btn.clicked.connect(self._start)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("stopButton")
        self.stop_btn.setMinimumHeight(45)
        self.stop_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setProperty("status", "idle")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop)

        self.reset_session_btn = QPushButton("Reset Session")
        self.reset_session_btn.setObjectName("resetButton")
        self.reset_session_btn.setMinimumHeight(45)
        self.reset_session_btn.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.reset_session_btn.setCursor(Qt.PointingHandCursor)
        self.reset_session_btn.clicked.connect(self.reset_session)

        control_layout.addWidget(self.status_indicator, 0, Qt.AlignVCenter)
        control_layout.addWidget(self.start_btn, 1)
        control_layout.addWidget(self.stop_btn, 1)
        control_layout.addWidget(self.reset_session_btn, 1)
        layout.addWidget(control_frame)

        # ── Model Selection ────────────────────────────────────────────
        mdl_group = QGroupBox("Model Selection")
        mdl_grid = QGridLayout(mdl_group)
        mdl_grid.setSpacing(8)

        mdl_grid.addWidget(QLabel("Model File (.pt):"), 0, 0)
        self.model_path_edit = QLineEdit()
        self.model_path_edit.setPlaceholderText(
            r"Browse or paste path …\weights\ModelName.pt"
        )
        self.model_path_edit.setToolTip(
            "Select the existing trained model (.pt) you want to fine-tune.\n"
            f"Default location: {WEIGHTS_DIR}"
        )
        self.model_path_edit.textChanged.connect(self._on_model_changed)
        mdl_grid.addWidget(self.model_path_edit, 0, 1)

        btn_browse = QPushButton("Browse")
        btn_browse.clicked.connect(self._browse_model)
        mdl_grid.addWidget(btn_browse, 0, 2)

        mdl_grid.addWidget(QLabel("Detected Name:"), 1, 0)
        self.model_name_lbl = QLabel("—")
        self.model_name_lbl.setStyleSheet("color: #38bdf8; font-weight: bold;")
        mdl_grid.addWidget(self.model_name_lbl, 1, 1, 1, 2)

        mdl_grid.addWidget(QLabel("Active Learning Source:"), 2, 0)
        self.al_source_combo = QComboBox()
        self.al_source_combo.addItems(["Auto-Scan All Paths (Recommended)"])
        self.al_source_combo.setEditable(True)
        mdl_grid.addWidget(self.al_source_combo, 2, 1, 1, 2)

        mdl_grid.addWidget(QLabel("Good Image Source:"), 3, 0)
        self.gt_source_combo = QComboBox()
        self.gt_source_combo.addItems(["Auto-Scan All Templates (Recommended)"])
        self.gt_source_combo.setEditable(True)
        mdl_grid.addWidget(self.gt_source_combo, 3, 1, 1, 2)

        mdl_grid.addWidget(QLabel("Weights File Status:"), 4, 0)
        self.weights_status_lbl = QLabel("—")
        mdl_grid.addWidget(self.weights_status_lbl, 4, 1, 1, 2)

        self.al_source_combo.currentTextChanged.connect(lambda: self._scan_sources())
        self.gt_source_combo.currentTextChanged.connect(lambda: self._scan_sources())

        layout.addWidget(mdl_group)

        # ── Data Sources Preview ───────────────────────────────────────
        src_group = QGroupBox("Data Sources  (Auto-Detected by Model Name)")
        src_grid = QGridLayout(src_group)
        src_grid.setSpacing(8)

        for col, txt in enumerate(["Source", "Class", "Images Found"]):
            lbl = QLabel(f"<b>{txt}</b>")
            src_grid.addWidget(lbl, 0, col)

        src_grid.addWidget(QLabel("Active Learning"), 1, 0)
        src_grid.addWidget(QLabel("False Call"), 1, 1)
        self.al_fc_lbl = QLabel("—")
        src_grid.addWidget(self.al_fc_lbl, 1, 2)

        src_grid.addWidget(QLabel("Active Learning"), 2, 0)
        src_grid.addWidget(QLabel("True Call"), 2, 1)
        self.al_tc_lbl = QLabel("—")
        src_grid.addWidget(self.al_tc_lbl, 2, 2)

        src_grid.addWidget(QLabel("Good Images"), 3, 0)
        src_grid.addWidget(QLabel("False Call"), 3, 1)
        self.gt_fc_lbl = QLabel("—")
        src_grid.addWidget(self.gt_fc_lbl, 3, 2)

        src_grid.addWidget(QLabel("Good Images"), 4, 0)
        src_grid.addWidget(QLabel("True Call"), 4, 1)
        self.gt_tc_lbl = QLabel("—")
        src_grid.addWidget(self.gt_tc_lbl, 4, 2)

        src_grid.addWidget(QLabel("<hr>"), 5, 0, 1, 3)

        src_grid.addWidget(QLabel("<b>Total False Call:</b>"), 6, 0, 1, 2)
        self.total_fc_lbl = QLabel("—")
        src_grid.addWidget(self.total_fc_lbl, 6, 2)

        src_grid.addWidget(QLabel("<b>Total True Call:</b>"), 7, 0, 1, 2)
        self.total_tc_lbl = QLabel("—")
        src_grid.addWidget(self.total_tc_lbl, 7, 2)

        self.data_status_lbl = QLabel("")
        self.data_status_lbl.setWordWrap(True)
        src_grid.addWidget(self.data_status_lbl, 8, 0, 1, 3)

        refresh_btn = QPushButton("🔍  Refresh Scan")
        refresh_btn.setToolTip("Re-scan network folders for available images.")
        refresh_btn.clicked.connect(self._scan_sources)
        src_grid.addWidget(refresh_btn, 9, 0, 1, 3)

        layout.addWidget(src_group)

        layout.addWidget(self.progress_bar)
        layout.addWidget(self.log_text, 1)

    def reset_session(self):
        """Clears the session state for a fresh start."""
        if hasattr(self, "log_text"):
            self.log_text.clear()
        if hasattr(self, "model_path_edit"):
            self.model_path_edit.clear()
        if hasattr(self, "progress_bar"):
            self.progress_bar.setValue(0)

    def _browse_model(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Model", str(WEIGHTS_DIR), "PyTorch Models (*.pt)"
        )
        if path:
            self.model_path_edit.setText(path)

    def _on_model_changed(self, path):
        stem = Path(path).stem if path else ""
        self.model_name_lbl.setText(stem or "—")
        if stem:
            w_path = os.path.join(WEIGHTS_DIR, f"{stem}.pt")
            if os.path.exists(w_path):
                mtime = os.path.getmtime(w_path)
                dt_str = datetime.datetime.fromtimestamp(mtime).strftime(
                    "%Y-%m-%d %H:%M"
                )
                self.weights_status_lbl.setText(
                    f'<span style="color:#16a34a;">✅ Found (Updated: {dt_str})</span>'
                )
            else:
                self.weights_status_lbl.setText(
                    '<span style="color:#ef4444;">❌ Not Found</span>'
                )
            self._scan_sources()
        else:
            self.weights_status_lbl.setText("—")
            self._reset_scan_labels()

    def _get_model_name(self):
        return Path(self.model_path_edit.text().strip()).stem

    # ── Source scanning ───────────────────────────────────────────────────
    def _scan_sources(self):
        model_name = self._get_model_name()
        if not model_name:
            return

        al_fc = 0
        al_tc = 0
        if "Auto-Scan" in self.al_source_combo.currentText():
            al_base = ACTIVE_LEARNING
            al_fc = count_images(os.path.join(al_base, model_name, FC_FOLDER))
            al_tc = count_images(os.path.join(al_base, model_name, TC_FOLDER))
        else:
            al_base = self.al_source_combo.currentText().strip()
            al_fc = count_images(os.path.join(al_base, model_name, FC_FOLDER))
            al_tc = count_images(os.path.join(al_base, model_name, TC_FOLDER))

        gt_base = (
            GOOD_TEMPLATE
            if "Auto-Scan" in self.gt_source_combo.currentText()
            else self.gt_source_combo.currentText().strip()
        )
        if "Auto-Scan" in self.gt_source_combo.currentText():
            gt_dir = find_good_template_folder(model_name)
        else:
            gt_dir = os.path.join(gt_base, model_name)
        gt_fc = count_images_recursive(os.path.join(gt_dir, FC_FOLDER)) if gt_dir else 0
        gt_tc = count_images_recursive(os.path.join(gt_dir, TC_FOLDER)) if gt_dir else 0

        total_fc = al_fc + gt_fc
        total_tc = al_tc + gt_tc

        self.al_fc_lbl.setText(self._count_html(al_fc))
        self.al_tc_lbl.setText(self._count_html(al_tc))
        self.gt_fc_lbl.setText(self._count_html(gt_fc, warn_zero=False))
        self.gt_tc_lbl.setText(self._count_html(gt_tc, warn_zero=False))
        self.total_fc_lbl.setText(self._count_html(total_fc))
        self.total_tc_lbl.setText(self._count_html(total_tc))

        msgs = []
        color = "#16a34a"

        if al_fc == 0 and al_tc == 0:
            msgs.append("⚠️  Active Learning is empty for this model.")
        if gt_fc == 0 and gt_tc == 0:
            msgs.append("ℹ️  Good Images: 0 images (not in good image source).")
        else:
            msgs.append(f"✅  Good Images: {gt_fc} False Call | {gt_tc} True Call.")

        if total_fc == 0 and total_tc == 0:
            msgs.append("❌  No data found in any source. Fine-tuning cannot proceed.")
            color = "#ef4444"
        elif total_fc == 0:
            msgs.append(
                "❌  No False Call images found. Need at least 1 image per class."
            )
            color = "#f59e0b"
        elif total_tc == 0:
            msgs.append(
                "⚠️  No True Call images found. Auto-balancing will be applied."
            )
            color = "#f59e0b"
        else:
            msgs.append("✅  Data found. Ready to fine-tune.")

        self.data_status_lbl.setText("\n".join(msgs))
        self.data_status_lbl.setStyleSheet(f"color: {color};")

    def _reset_scan_labels(self):
        for lbl in (
            self.al_fc_lbl,
            self.al_tc_lbl,
            self.gt_fc_lbl,
            self.gt_tc_lbl,
            self.total_fc_lbl,
            self.total_tc_lbl,
        ):
            lbl.setText("—")
        self.data_status_lbl.setText("")

    @staticmethod
    def _count_html(n, warn_zero=True):
        if warn_zero and n == 0:
            return f'<span style="color:#ef4444; font-weight:bold;">{n} images</span>'
        if n == 0:
            return f'<span style="color:#94a3b8;">{n} images</span>'
        return f'<span style="color:#16a34a; font-weight:bold;">{n} images</span>'

    # ── Validation ────────────────────────────────────────────────────────
    def _validate(self):
        model_path = self.model_path_edit.text().strip()
        if not model_path:
            return False, "Please select a model (.pt) file."
        if not os.path.isfile(model_path):
            return False, f"Model file not found:\n{model_path}"

        model_name = self._get_model_name()
        al_base = (
            ACTIVE_LEARNING
            if "Auto-Scan" in self.al_source_combo.currentText()
            else self.al_source_combo.currentText().strip()
        )
        al_fc = count_images(os.path.join(al_base, model_name, FC_FOLDER))
        al_tc = count_images(os.path.join(al_base, model_name, TC_FOLDER))

        gt_base = (
            GOOD_TEMPLATE
            if "Auto-Scan" in self.gt_source_combo.currentText()
            else self.gt_source_combo.currentText().strip()
        )
        if "Auto-Scan" in self.gt_source_combo.currentText():
            gt_dir = find_good_template_folder(model_name)
        else:
            gt_dir = os.path.join(gt_base, model_name)

        gt_fc = count_images(os.path.join(gt_dir, FC_FOLDER)) if gt_dir else 0
        gt_tc = count_images(os.path.join(gt_dir, TC_FOLDER)) if gt_dir else 0

        total_fc = al_fc + gt_fc
        total_tc = al_tc + gt_tc

        if total_fc == 0 and total_tc == 0:
            return False, (
                "No images found for this model in:\n"
                "  • Active Learning\n  • Good Template Learning\n\n"
                "Fine-tuning cannot proceed."
            )
        if total_fc == 0:
            return (
                False,
                "No False Call images found.\nNeed at least 1 image per class.",
            )
        return True, ""

    # ── Start / Stop ──────────────────────────────────────────────────────
    def _start(self):
        ok, reason = self._validate()
        if not ok:
            return QMessageBox.warning(self, "Cannot Fine-Tune", reason)

        ini_path = os.path.join(os.getcwd(), "config.ini")
        ini_config = configparser.ConfigParser()
        epochs, lr, freeze = 50, 0.01, 10
        if os.path.exists(ini_path):
            ini_config.read(ini_path)
            if "FineTuning" in ini_config:
                epochs = ini_config.getint("FineTuning", "epochs", fallback=epochs)
                lr = ini_config.getfloat("FineTuning", "learning_rate", fallback=lr)
                freeze = ini_config.getint(
                    "FineTuning", "freeze_layers", fallback=freeze
                )

        config = {
            "model_path": self.model_path_edit.text().strip(),
            "model_name": self._get_model_name(),
            "dataset_path": TEMP_DATASET,
            "epochs": epochs,
            "lr": lr,
            "freeze": freeze,
            "al_source": (
                ACTIVE_LEARNING
                if "Auto-Scan" in self.al_source_combo.currentText()
                else self.al_source_combo.currentText().strip()
            ),
            "gt_source": self.gt_source_combo.currentText().strip(),
        }

        self.training_active = True
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.start_btn.setProperty("status", "running")
        self.stop_btn.setProperty("status", "idle")
        self._refresh_btn_styles()
        self.progress_bar.setValue(0)
        self.log_text.clear()

        self.status_indicator.setText("🟢 ONLINE")
        self.blink_timer.start(500)

        self.worker = FineTuneWorker(config, self.signals)
        self.worker.start()

    def _stop(self):
        if self.worker and self.training_active:
            self.worker.stop()
            self.append_log("🛑 Stop command sent. Will halt after current epoch...")
            self.stop_btn.setEnabled(False)
            self.stop_btn.setProperty("status", "stopped")
            self._refresh_btn_styles()
            self.blink_timer.stop()
            self.status_indicator.setText(" OFFLINE")
            self.status_indicator.setStyleSheet("color: #94a3b8; padding: 10px;")

    def on_finished(self, success, msg):
        self.training_active = False
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.start_btn.setProperty("status", "idle")

        self.blink_timer.stop()
        self.status_indicator.setText(" OFFLINE")
        self.status_indicator.setStyleSheet("color: #94a3b8; padding: 10px;")

        if msg == "Cancelled by user.":
            self.stop_btn.setProperty("status", "stopped")
            self._refresh_btn_styles()
            QMessageBox.warning(
                self, "Stopped", "Fine-Tuning was cancelled by the user."
            )
            return

        self.stop_btn.setProperty("status", "idle")
        self._refresh_btn_styles()

        if success:
            QMessageBox.information(
                self,
                "Fine-Tuning Complete",
                f"✅ Model successfully updated!\n\n"
                f"Model   : {msg}\n"
                f"Saved to: {WEIGHTS_DIR}\\{msg}.pt",
            )
        else:
            QMessageBox.critical(self, "Fine-Tuning Failed", msg)

    def append_log(self, msg):
        self.log_text.append(msg)

    def toggle_blink(self):
        self.blink_state = not self.blink_state
        if self.blink_state:
            self.status_indicator.setStyleSheet("color: #10b981; padding: 10px;")
        else:
            self.status_indicator.setStyleSheet("color: #064e3b; padding: 10px;")

    def _refresh_btn_styles(self):
        for btn in (self.start_btn, self.stop_btn):
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    # ── Theme ─────────────────────────────────────────────────────────────
    def _apply_theme(self):
        self.setStyleSheet("""
            QMainWindow {
                background-color: #f1f5f9;
                color: #000000;
                font-family: 'Segoe UI', sans-serif;
            }
            QPushButton {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                padding: 8px 16px;
                color: #000000;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #e2e8f0;
                border-color: #cbd5e1;
            }
            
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
            
            /* Stop Button - Red */
            QPushButton#stopButton { 
                background-color: #dc2626; color: #ffffff; border: 1px solid #b91c1c;
            }
            QPushButton#stopButton[status="stopped"] { 
                background-color: #dc2626; color: #ffffff; border: 1px solid #b91c1c;
            }
            QPushButton#stopButton:hover { background-color: #b91c1c; }
            QPushButton#stopButton:disabled { 
                background-color: #cbd5e1; color: #94a3b8; border: 1px solid #cbd5e1; 
            }
            
            /* Reset Button */
            QPushButton#resetButton { 
                background-color: #ffffff; 
                color: #0f172a; 
                border: 1px solid #cbd5e1;
            }
            QPushButton#resetButton:hover { background-color: #f1f5f9; }
            QPushButton#resetButton:disabled { 
                background-color: #f8fafc; color: #94a3b8; border: 1px solid #e2e8f0; 
            }
            
            QProgressBar {
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                text-align: center;
                color: #000000;
                font-weight: bold;
                background-color: #e2e8f0;
            }
            QProgressBar::chunk {
                background-color: #10b981;
                border-radius: 4px;
            }
            QFrame#controlFrame { background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 6px; }
            QTextEdit { background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 4px; }
            #pageHeader {
                background-color: #ffffff;
                border: 2px solid #000080;
                border-radius: 0px;
            }
            QMessageBox {
                background-color: #ffffff;
                color: #000000;
            }
            QMessageBox QLabel {
                color: #000000;
            }
            QMessageBox QPushButton {
                background-color: #e0e0e0;
                color: #000000;
                border: 1px solid #808080;
                border-radius: 0px;
                padding: 6px 15px;
            }
            QMessageBox QPushButton:hover {
                background-color: #cccccc;
            }
            QGroupBox {
                border: 2px solid #808080;
                border-radius: 0px;
                margin-top: 10px;
                padding: 12px 10px 10px 10px;
                font-weight: bold;
                color: #000080;
                background-color: #ffffff;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 5px;
                left: 10px;
            }
            QPushButton {
                background-color: #e0e0e0;
                border: 1px solid #808080;
                border-radius: 0px;
                padding: 6px 12px;
                color: #000000;
            }
            QPushButton:hover { background-color: #cccccc; border-color: #000000; }
            /* Start Button - Blue */
            QPushButton#start_btn { 
                background-color: #1d4ed8; color: #ffffff; border: 1px solid #1e40af;
            }
            QPushButton#start_btn:hover { background-color: #1e40af; }
            QPushButton#start_btn:disabled { 
                background-color: #cbd5e1; color: #94a3b8; border: 1px solid #cbd5e1; 
            }
            
            /* Stop Button - Red */
            QPushButton#stop_btn { 
                background-color: #dc2626; color: #ffffff; border: 1px solid #b91c1c;
            }
            QPushButton#stop_btn[status="stopped"] { 
                background-color: #dc2626; color: #ffffff; border: 1px solid #b91c1c;
            }
            QPushButton#stop_btn:hover { background-color: #b91c1c; }
            QPushButton#stop_btn:disabled { 
                background-color: #cbd5e1; color: #94a3b8; border: 1px solid #cbd5e1; 
            }
            QProgressBar { border: 1px solid #808080; border-radius: 0px; text-align: center; color: #000000; font-weight: bold; background-color: #e0e0e0; }
            QProgressBar::chunk { background-color: #00A859; border-radius: 0px; }
            QSpinBox, QDoubleSpinBox, QLineEdit {
                background-color: #ffffff; border: 1px solid #808080; border-radius: 0px; padding: 4px; color: #000000;
            }
            QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus { border: 1px solid #000080; }
            QTabWidget::pane { border: 2px solid #000080; border-radius: 0px; background-color: #ffffff; }
            QTabBar::tab {
                background: #e0e0e0; color: #000000; border: 1px solid #808080;
                padding: 15px 25px; border-radius: 0px; margin-bottom: 2px;
            }
            QTabBar::tab:selected { background: #ffffff; color: #000080; border: 2px solid #000080; border-right: none; font-weight: bold; }
            QToolTip { background-color: #ffffff; color: #000000; border: 1px solid #000000; padding: 5px; font-size: 11px; }
        """)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = FineTuneUI()
    w.show()
    sys.exit(app.exec_())
