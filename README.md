# AI Vision - Defect Classification & Model Management System

AI Vision is an industrial defect classification and automated optical inspection (AOI) management system powered by **YOLOv8** and **PyQt5**. Engineered for high-reliability manufacturing environments (SMT / PCBA inspection), it automates the full computer vision lifecycle: live defect verification, automated dataset preparation and balancing, initial model training, iterative fine-tuning, and automated background inference.

---

## 🏗️ System Architecture & Core Modules

The application is structured into modular components accessible via the central **Dashboard**:

| Module / Script | Component | Purpose & Description |
| :--- | :--- | :--- |
| [`dashboard.py`](dashboard.py) | **Main Dashboard & Launcher** | Coordinates the entire suite. Provides role-based access (Engineering vs. Operator), module launching, and unified UI styling. |
| [`V3_try.py`](V3_try.py) | **Live Defect Verification Engine** | Evaluates inspection images against trained YOLO weights. Automatically dispositions boards, overrides critical 3D defects, packages TAR bundles, and logs to MES. |
| [`training.py`](training.py) | **YOLO Training Pipeline & UI** | Automates end-to-end model training: network dataset importing, class auto-balancing, train/val/test splitting, YOLOv8 training, and network weight deployment. Includes batch auto-training for missing models. |
| [`finetuning.py`](finetuning.py) | **Fine-Tuning Pipeline & UI** | Adapts deployed model weights (`.pt`) to new defect signatures and line drift using targeted Active Learning and Project Learning samples. |
| [`good_image_learning.py`](good_image_learning.py) | **Good Image Learning** | Analyzes golden board / good sample images across machine directories to establish baseline references. |
| [`process_ai.py`](process_ai.py) | **Headless Watch-Mode Engine** | Automated continuous monitoring daemon that watches machine output folders, applies AI inference, and generates standardized JSON/MES output. |
| [`process_yolo_folders.py`](process_yolo_folders.py) | **Dataset Structuring Utility** | Helper utility to organize raw inspection folders into standard YOLO classification hierarchies. |
| [`settings_page.py`](settings_page.py) | **System Settings UI** | Role-secured management interface for network paths, confidence thresholds, machine prefixes, and user permissions. |

---

## 🔄 Core Processes & Pipelines

### 1. Live Defect Detection & Verification Pipeline ([`V3_try.py`](V3_try.py))

```mermaid
flowchart TD
    A[Incoming Machine Image] --> B[Parse Barcode, RefDes & REP File]
    B --> C{Critical 3D Defect in REP?}
    C -->|Yes: Tombstone, Coplanarity, etc.| D[Force FAIL / True Call]
    C -->|No| E[YOLOv8 Inference: yolov8n-cls.pt]
    E --> F{Top-1 Confidence >= 0.98?}
    F -->|No| G[Class = 'unknown' -> Trigger FAIL & Human Review]
    F -->|Yes| H{Predicted Class}
    H -->|False Call| I[PASS: Auto-Clear Files & Disposition]
    H -->|True Call| J[FAIL: Flag Defect]
    D --> J
    G --> J
    J --> K[Generate TAR Package, Log Defect & Update MES]
```

1. **Image Ingestion & Association**: Matches machine images with board serial numbers, component Reference Designators (RefDes), and machine repair (`.rep`) files.
2. **Critical 3D Defect Override**: Checks if the REP file notes critical solder/placement defects (`BILLBOARD`, `COPLANARITY`, `LIFTED LEAD`, `MISSING`, `NON WETTING`, `RAISED`, `TOMBSTONED`). If matched, the system overrides AI predictions and forces a **FAIL**.
3. **High-Confidence Inference**:
   * Runs `yolov8n-cls.pt` classification (`imgsz=224`).
   * Evaluates top-1 confidence against `confidence_threshold` (**default: `0.98`**).
   * Predictions `< 0.98` are marked as **`unknown`**.
4. **Safety-Biased Disposition**:
   * **`False Call` (Confidence ≥ 0.98)**: Marked as **PASS**. Inspection images and companion files are automatically cleared/deleted to save disk space.
   * **`True Call` or `unknown`**: Marked as **FAIL**. Flagged for human review, appended to detected defect logs, packaged into a `.tar` bundle, and registered in MES.

---

### 2. End-to-End Model Training Pipeline ([`training.py`](training.py))

```mermaid
flowchart LR
    P1[Phase 1: Import] --> P2[Phase 2: Balance]
    P2 --> P3[Phase 3: Split]
    P3 --> P4[Phase 4: Train & Deploy]

    subgraph P1 Details
        S1[Scan Project Learning & Good Images] --> S2[15-Thread Concurrent Copy]
    end
    subgraph P2 Details
        B1[Compare FC vs TC count] --> B2[Sample External True Call Templates]
    end
    subgraph P3 Details
        SP1[Train: 70%]
        SP2[Val: 20%]
        SP3[Test: 10%]
    end
    subgraph P4 Details
        TR1[YOLOv8n-cls Train] --> TR2[Find best.pt]
        TR2 --> TR3[Deploy to Local & Network weights/]
    end
```

The training pipeline consists of 4 automated phases:

* **Phase 1: Concurrent Import**:
  * Fuzzy matches model names across network shares (`Project Learning`, `Good Images`).
  * Concurrently copies images using a 15-worker thread pool into `training_data/<model_name>/`.
* **Phase 2: Class Balancing**:
  * Evaluates class distribution between `False Call` and `True Call`.
  * Automatically samples external True Call template images to balance class frequencies and prevent biased models.
* **Phase 3: Dataset Splitting**:
  * Shuffles and splits data into standard YOLO classification format: **70% Train**, **20% Validation**, and **10% Test**.
* **Phase 4: Training & Automated Deployment**:
  * Runs YOLOv8 classification training (`imgsz=224`, early stopping patience).
  * Hooks into epoch callbacks to update PyQt progress bars and allow safe cooperative stopping.
  * Discovers `best.pt` and auto-deploys to both local (`./weights/<model>.pt`) and network storage (`WEIGHTS_DIR/<model>.pt`).

#### ⚡ Auto-Train Batch Pipeline
* Scans network `GOOD_SAMPLE` directories for models lacking `.pt` weight files.
* Filters models meeting the image threshold (`> 300 images` by default).
* Sequentially queues and auto-trains all missing models with live logging and status updates.

---

### 3. Model Fine-Tuning Pipeline ([`finetuning.py`](finetuning.py))

Designed to handle product revisions and optical drift without retraining from scratch:
* Loads existing production weights (`<model_name>.pt`).
* Ingests newly collected `Active Learning` and `Project Learning` images.
* Applies targeted fine-tuning with adjusted learning rates to reinforce edge cases while preserving previous knowledge.
* Deploys updated weights back to production shares.

---

### 4. Background Watch-Mode Inference Engine ([`process_ai.py`](process_ai.py))

A standalone headless service for automated line processing:
* **Folder Monitoring**: Continuously scans incoming machine directories matching pattern `NA_<serial>[@$@]<timestamp>`.
* **Stability Verification**: Ensures files are fully written before reading to avoid race conditions.
* **Batch Classification**: Executes YOLO classification on all components and writes structured outputs (`yoloAI.json`, MES summaries, TAR bundles).

---

## ⚙️ Configuration & Key Parameters ([`config.ini`](config.ini))

```ini
[Paths]
weights_dir = \\mypenm0vdspc01\vdspc_image\Test foldermachine\weights
good_sample_dir = \\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning\GOOD_SAMPLE
summary_output_dir = \\mypenm0vdspc01\vdspc_image\Test foldermachine\Summary
output_storage = \\mypenm0vdspc01\vdspc_image\Test foldermachine\Temporary Test result
logmes_dir = \\mypenm0vdspc01\vdspc_image\Test foldermachine\MES data
working_dir = \\mypenm0vdspc01\vdspc_image\Test foldermachine\Duplicate
error_code_file = C:\...\errorCode.txt

[Settings]
confidence_threshold = 0.98   # Ultra-high threshold to eliminate defect escapes
enable_tar_creation = True
enable_summary_ini = True
theme = Light Mode
engineering_users = 4113895, 4126711, 4226685, 4434940, 4209121

[ModelTraining]
base_model = yolov8n
epochs = 100
workers = 0                   # 0 for Windows PyInstaller threading stability
auto_balance = True
early_stopping = True
auto_train_min_images = 300   # Minimum image count for batch training eligibility
```

### Why is `confidence_threshold = 0.98`?
* **Zero Defect Escape Policy**: A `False Call` verdict automatically passes the board without human inspection. In high-reliability electronics manufacturing, escaping a real defect is unacceptable.
* **Fail-Safe Fallback**: Any prediction below `0.98` drops to `unknown`, which is automatically treated as `FAIL` and routed to a human operator for manual verification.

---

## 📁 Repository Structure

```text
├── dashboard.py             # Main GUI launcher & dashboard
├── V3_try.py                # Live defect detection GUI & verification pipeline
├── training.py              # YOLO training pipeline & auto-train batch UI
├── finetuning.py            # Model fine-tuning pipeline GUI
├── good_image_learning.py   # Golden board template learning module
├── process_ai.py            # Background watch-mode engine & MES logging
├── process_yolo_folders.py  # Dataset directory restructuring utility
├── settings_page.py         # System configuration & permissions UI
├── config.ini               # Main application configuration
├── Pconfig.ini              # Process AI configuration
├── confcustomer.ini         # Customer / machine code mappings
├── defect_dataset.yaml      # YOLO dataset classes specification
├── errorCode.txt            # Defect & error code definitions
├── requirement.txt          # Python dependencies
├── AI Vision.spec           # PyInstaller build specification
├── training_data/           # Local temporary training cache
└── weights/                 # Local directory for trained .pt weights
```

---

## 🚀 Getting Started

### 1. Environment Setup
```bash
# Clone the repository
git clone https://github.com/syakirshabudin/AI-Vision.git
cd AI-Vision

# Create and activate virtual environment
python -m venv yolo_env
.\yolo_env\Scripts\activate   # Windows

# Install dependencies
pip install -r requirement.txt
```

### 2. Launching Applications

* **Full Graphical Suite (Recommended)**:
  ```bash
  python dashboard.py
  ```
* **Directly Run Model Training**:
  ```bash
  python training.py
  ```
* **Directly Run Live Defect Detection**:
  ```bash
  python V3_try.py
  ```
* **Headless Background Watch Engine**:
  ```bash
  python process_ai.py --watch
  ```
