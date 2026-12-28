# AI Vision V3 — Defect Classification, Model Lifecycle & Analytics Suite

**AI Vision V3** is an industrial automated optical inspection (AOI) defect classification, model lifecycle management, and production intelligence suite powered by **YOLOv8**, **PyQt5**, and **Flask**. Engineered for high-reliability SMT / PCBA manufacturing environments, it connects four integrated layers:

1. **Desktop Suite (`AI Vision V3`)**: Live defect verification, ViTrox VVTS barcode auto-paste, local sync caching, automated model training & batch auto-train, an interactive Unknown inspection & fine-tuning studio, and role-based system settings.
2. **Executive Web Dashboard (`Yolo web dashboard/`)**: Multi-page Flask analytics portal featuring a 4-quadrant production & AI intelligence hub, SQL Server build plan, ViTrox operator buy-off comparison, 3-gate training metrics hub, and machine readiness completion tracking.
3. **Automated Image Labelling (`YOLO_Image_Labelling_Automation_v2/`)**: MES TIS-verified `PASS` component image collection and centralized readiness tracking feeding both model training and web analytics.
4. **CLI & Batch Automation Utilities**: Headless scripts for AOI `.plx` scanning, readiness reporting, and Excel/CSV-driven batch model training.

---

## 🏗️ System Architecture & Core Modules

### Desktop Application & Core Engines

| Module / Script | Component | Purpose & Description |
| :--- | :--- | :--- |
| [`dashboard.py`](dashboard.py) | **Main Desktop Launcher (AI Vision V3)** | Unified PyQt5 shell with corporate LDAP authentication, role-based access (Engineering vs. Operator), Light/Dark themes, sidebar navigation, and embedded links to `Images Labelling` (`:8070`) and `Overview Page` (`:8085`). |
| [`V3_try.py`](V3_try.py) | **Live Defect Verification Engine** | Monitors incoming AOI folders, executes YOLOv8 classification (`imgsz=224`, confidence threshold `0.98`), applies critical 3D defect overrides, runs post-classification cleanup (pruning `airesult.json`, zeroing `.rep` error codes, cleaning 3D `.info`/`.rep`, updating repair tickets), writes `yoloAI.json` & `summary_*.ini`, supports **Dry Run** mode and local sync caching, captures low-confidence samples into `Unknown_Collection`, and triggers ViTrox VVTS barcode auto-paste. |
| [`vitrox_automation.py`](vitrox_automation.py) | **ViTrox VVTS Barcode Automation** | Extracts panel and board barcodes (`extraBarcode.json` → `barcodes.txt` → `vvtsBarcodes.txt`), auto-detects active **Panel** vs. **Board** mode in *ViTrox Verification Tool Solution*, and pastes/submits via UIA/Win32/clipboard fallback with automatic alternate-barcode retry. |
| [`vitrox_dummy.py`](vitrox_dummy.py) | **ViTrox Simulator UI** | Standalone PyQt5 test tool replicating the *ViTrox Verification Tool Solution* window for local verification of automated barcode entry without a live line station. |
| [`training.py`](training.py) | **YOLO Training & Batch Auto-Train UI** | 4-phase training pipeline with multi-bay `GOOD_SAMPLE` discovery, strict 1:1 class balancing, 70/20/10 dataset splitting, local & network `.pt` deployment, metrics export (`results.xml`, `results.csv`, plots), zipped dataset archiving, and centralized Auto-Train batch queuing aligned with the Web Dashboard. |
| [`finetuning.py`](finetuning.py) | **Unknown Inspection & Fine-Tuning Studio** | 3-tab PyQt5 studio (`Inspect Images`, `Settings`, `Test & Evaluation`) for triaging `Unknown_Collection` images with `summary*.ini` defect correlation, zoomable viewer & keyboard triage, 5-phase fine-tuning with atomic `.pt` replacement across network/local/sync cache, and Before-vs-After unknown evaluation with **Escape Risk** detection. |
| [`good_image_learning.py`](good_image_learning.py) | **Good Image Learning Module** | Scans AOI folders against MES-TIS `PASS` validation, copies golden board component images into `Good Template Learning`, and tracks per-model completion status. |
| [`settings_page.py`](settings_page.py) | **System Settings Console** | 5-section configuration UI (`Production View`, `Model Training`, `Fine-Tuning`, `Access Control`, `Sync Settings`) with local cache management, server path diagnostics, and ViTrox auto-paste testing. |

### Web Portals & Labelling Services

| Module / Directory | Component | Purpose & Description |
| :--- | :--- | :--- |
| [`Yolo web dashboard/app.py`](Yolo%20web%20dashboard/app.py) | **YOLO Web Dashboard (Port `5055`)** | Flask analytics platform backed by [`data_service.py`](Yolo%20web%20dashboard/data_service.py) and [`auth_service.py`](Yolo%20web%20dashboard/auth_service.py) with corporate LDAP login, live INI telemetry, SQL Server build plan, ViTrox XML operator buy-off correlation, 3-gate training metrics, and machine readiness views. |
| [`YOLO_Image_Labelling_Automation_v2/main.py`](YOLO_Image_Labelling_Automation_v2/main.py) | **Image Labelling Automation v2 (Port `8070`)** | Automated MES TIS `PASS` image collector and `project_dashboard_result.csv` generator. See [`YOLO_Image_Labelling_Automation_v2/README.md`](YOLO_Image_Labelling_Automation_v2/README.md) for full details. |

---

## 🔄 Core Processes & Pipelines

### 1. Live Defect Detection & Verification Pipeline ([`V3_try.py`](V3_try.py) + [`vitrox_automation.py`](vitrox_automation.py))

```mermaid
flowchart TD
    A["Incoming AOI Run Folder"] --> B["Sync/Load .pt Weights via Local Cache"]
    B --> C["Read Images, RefDes, .rep & Barcode JSON"]
    C --> D{"Critical 3D Defect in .rep?"}
    D -->|"Yes: Billboard, Coplanarity, Missing, Tombstoned, etc."| E["Force FAIL / True Call"]
    D -->|"No"| F["YOLOv8 Inference (imgsz=224)"]
    F --> G{"Top-1 Confidence >= 0.98?"}
    G -->|"No"| H["Class = unknown -> Save to Unknown_Collection & FAIL"]
    G -->|"Yes"| I{"Predicted Class"}
    I -->|"False Call"| J["PASS: Prune airesult.json, Zero .rep, Clean Files"]
    I -->|"True Call"| K["FAIL: Flag Defect for Verification"]
    E --> K
    H --> K
    J --> L["Write yoloAI.json & summary_*.ini (or Dry Run Copy)"]
    K --> L
    L --> M["Push Sync Cache to Server & Trigger ViTrox VVTS Auto-Paste"]
```

1. **Local Sync Cache & Weight Resolution**: When `[Sync]` caching is enabled, model weights (`.pt`) are synced into `cache/weights/` before inference, and summaries/unknown images can be buffered locally (`cache/summary/`, `cache/unknown_collection/`) and pushed to network storage (`push_data_to_server`, `push_summary`, `push_unknown`).
2. **Critical 3D Defect Override**: Parses component repair (`.rep`) files and `errorCode.txt` mappings. If a component matches a critical 3D defect (`BILLBOARD`, `COPLANARITY`, `LIFTED LEAD`, `MISSING`, `NON WETTING`, `RAISED`, `TOMBSTONED`), AI inference is overridden to `truecall` (**FAIL**).
3. **High-Confidence Inference & Fail-Safe Disposition**:
   * Runs `YOLOv8` classification (`imgsz=224`) against `confidence_threshold` (**default: `0.98`**).
   * **`False Call` (`>= 0.98`)**: Dispositioned as **PASS**. Post-classification cleanup removes passed component images, prunes `airesult.json`, zeroes `.rep` error codes, cleans 3D `.info`/`.rep` records, and updates repair tickets.
   * **`True Call` (`>= 0.98`) or `unknown` (`< 0.98`)**: Dispositioned as **FAIL**. Retained for human buy-off; `unknown` component crops are saved under `Unknown_Collection/<model>/` for closed-loop fine-tuning.
4. **Dry Run Mode**: Simulates full inference and cleanup into a safe verification copy without modifying live production source files.
5. **ViTrox VVTS Auto-Paste**: Extracts barcodes in priority order (`extraBarcode.json` → `barcodes.txt` → `vvtsBarcodes.txt`, filtering placeholders such as `Barcode0`), detects whether ViTrox is in **Panel** or **Board** mode, pastes into the `Barcode :` field, submits `{ENTER}`, and retries with the alternate barcode if ViTrox reports a not-found error.

---

### 2. End-to-End Model Training & Centralized Auto-Train ([`training.py`](training.py))

```mermaid
flowchart LR
    P1["Phase 1: Multi-Bay Import"] --> P2["Phase 2: 1:1 Class Balance"]
    P2 --> P3["Phase 3: 70/20/10 Split"]
    P3 --> P4["Phase 4: Train, Deploy & Archive"]

    subgraph P1_Details["Phase 1 Details"]
        S1["Scan Project Learning & GOOD_SAMPLE / BAY* Roots"] --> S2["Concurrent Thread-Pool Copy"]
    end
    subgraph P2_Details["Phase 2 Details"]
        B1["Sample External True Call Templates"] --> B2["Enforce Strict 1:1 FC/TC Cap"]
    end
    subgraph P3_Details["Phase 3 Details"]
        SP1["Train: 70% | Val: 20% | Test: 10%"]
    end
    subgraph P4_Details["Phase 4 Details"]
        TR1["YOLOv8 Train (imgsz=224, workers=0)"] --> TR2["Deploy best.pt to Local & Network weights/"]
        TR2 --> TR3["Export Metrics + results.xml & Archive Dataset .zip"]
    end
```

* **Multi-Bay Dataset Discovery**: Discovers model folders across `Project Learning` shares and `Good Template Learning` (`GOOD_SAMPLE`, `GOOD_SAMPLE\MY*`, and `BAY*\GOOD_SAMPLE\MY*`, guided by `YOLO_Image_Labelling_Automation_v2/Config.ini`).
* **Strict 1:1 Class Balancing**: Augments minority `True Call` samples from the external `truecall template` pool and applies `_enforce_class_cap` so `falsecall` and `truecall` counts match 1:1 before splitting.
* **Automated Deployment & Archiving**: Deploys `best.pt` to both local `weights/` and network `weights_dir`, exports plots, `results.csv`, `args.yaml`, and auto-generated `results.xml` to `training_metrics_dir`, and optionally zips the training dataset to `training_archive_dir`.
* **Centralized Auto-Train Batch Pipeline**: `scan_good_sample_models` aligns 1-to-1 with the Web Dashboard `completion.html` logic—merging live `project_dashboard_result.csv` readiness data with the latest `AOI_Model_Mapping_Report_*.xlsx`, filtering active models missing `.pt` weights that meet `auto_train_min_images` (default `300`), and sequentially batch-training them.

---

### 3. Closed-Loop Fine-Tuning & Evaluation Studio ([`finetuning.py`](finetuning.py))

```mermaid
flowchart LR
    T1["Tab 1: Inspect Images"] --> T2["Tab 2: 5-Phase Fine-Tuning"]
    T2 --> T3["Tab 3: Test & Evaluation"]

    subgraph T1_Details["Unknown Triage"]
        I1["Scan Unknown_Collection + summary*.ini"] --> I2["Zoom & Shortcut Triage (1/F, 2/T, 3/S, 0/R)"]
        I2 --> I3["Stage to Active Learning/<model>"]
    end
    subgraph T2_Details["Fine-Tune Pipeline"]
        F1["Baseline Eval -> Stage -> Balance (AL + GT + PL)"] --> F2["80/20 Split -> YOLOv8 Fine-Tune (freeze=5, lr0=0.001)"]
        F2 --> F3["Atomic .pt Replace (Network, Local, Cache) + Metrics"]
    end
    subgraph T3_Details["Before vs After"]
        E1["Re-Eval @ conf >= 0.98"] --> E2["Unknown Reduction %, Escape Risk Check & CSV Export"]
    end
```

* **Inspect Images Tab**: Scans server and local `Unknown_Collection` folders, correlates image filenames with `summary*.ini` to show AOI defect tags, RefDes (`CRD`), serials, machines, and dates, and lets engineers label unknowns via a zoomable viewer and keyboard shortcuts (`1`/`F` False Call, `2`/`T` True Call, `3`/`S` Skip, `0`/`R` Pending).
* **5-Phase Fine-Tuning (`Settings` Tab)**:
  1. Stages newly inspected samples into `Active Learning/<model>/` (with optional local mirror to `training_data/` and cleanup from `Unknown_Collection`).
  2. Builds and balances the retraining dataset (combining `Active Learning` with optional historical `GOOD_SAMPLE` and `Project Learning` pools).
  3. Splits `80% train / 20% val`.
  4. Fine-tunes the existing production `<model>.pt` (`epochs=50`, `lr0=0.001`, `freeze=5`, `imgsz=224`).
  5. Atomically replaces `<model>.pt` in network `weights_dir`, local `weights/`, and `cache/weights/`, and exports updated metrics + `results.xml`.
* **Test & Evaluation Tab**: Compares Before-vs-After predictions at production `confidence_threshold` (`0.98`), tracking unknown reduction percentage, average confidence delta, inspected agreement, and flagging any **Escape Risk** (`True Call` predicted as `False Call`), with CSV export (`unknown_eval_report.csv`).

---

### 4. YOLO Web Dashboard ([`Yolo web dashboard/`](Yolo%20web%20dashboard/))

A multi-page Flask executive & engineering portal (default port **`5055`**) secured by corporate Active Directory / LDAP authentication ([`auth_service.py`](Yolo%20web%20dashboard/auth_service.py)):

* **Pages**:
  * **Home (`/`, `/home`)**: 4-Quadrant Executive Intelligence Hub with global filters (Plant, Workcell, Bay, Machine, Model, Server) covering:
    1. *SMT Assembly Plan & AI Machine Readiness* (including live running models from `AOP Machine Summary`)
    2. *YOLO Defect Analytics & AI Precision*
    3. *AI Vision vs. ViTrox Operator Buy-Off* (1-to-1 matched against `AOI XML Summary` and raw backup XMLs)
    4. *YOLO Model Training Intelligence & Pipeline*
  * **Overview (`/overview`)**: Daily inspection trends (Pass vs. Fail) and top defect/call categories from `summary*.ini`.
  * **Build Plan (`/plan`)**: Live manufacturing build orders queried from Microsoft SQL Server with status, plant, and customer demand charts.
  * **Training (`/training`)**: Training metrics hub evaluating models against **3 Gates ("Good to Go")**:
    * **Gate 1**: Training Accuracy `>= 99%`
    * **Gate 2**: Tested in Line (`>= 1` Board)
    * **Gate 3**: Inspection Result `> 80%` Correct
  * **Completion (`/completion`)**: Machine-by-machine AI readiness and running-model coverage across covered AOI bays.
* **Key REST API Endpoints**:
  * `/api/login`, `/api/logout`, `/api/user_info` (LDAP authentication)
  * `/api/home/data`, `/api/refresh_db` (full cache preload & synchronous refresh)
  * `/api/overview/records`, `/api/overview/stats`, `/api/overview/refresh`
  * `/api/plan/records`, `/api/plan/refresh`
  * `/api/training/data`, `/api/training/model/<model_name>`, `/api/training/refresh`, `/training/artifact/<model_name>/<filename>`, `/training/download/<model_name>/<filename>`
  * `/api/completion/data`

---

### 5. Image Labelling Automation v2 ([`YOLO_Image_Labelling_Automation_v2/`](YOLO_Image_Labelling_Automation_v2/))

A companion Flask service (default port **`8070`**) that continuously validates AOI board serials against MES TIS (`PASS` verification, including `K_CTEC` space-formatted serials), copies verified component images to `GOOD_SAMPLE` without creating empty project folders on failed lookups, and emits `project_dashboard_result.csv` consumed by both [`training.py`](training.py) and the Web Dashboard. See [`YOLO_Image_Labelling_Automation_v2/README.md`](YOLO_Image_Labelling_Automation_v2/README.md).

---

## 🛠️ CLI & Batch Analytics Utilities

| Script | Launcher | Purpose |
| :--- | :--- | :--- |
| [`analyze_aoi_plx.py`](analyze_aoi_plx.py) | [`run_analyze_aoi.bat`](run_analyze_aoi.bat) | Scans AOI machine `\\<hostname>\cpi\cad` `.plx` recipes, checks SMB reachability, and generates an Excel mapping & training comparison report against network `.pt` weights. |
| [`compare_trained_models_qty7.py`](compare_trained_models_qty7.py) | [`run_compare_qty7.bat`](run_compare_qty7.bat) | Compares network `.pt` weights against `AOI_Training_Readiness_Report_*.xlsx` and `Project_Readiness_*.csv` for models with Board Qty `>= 7`. |
| [`train_models_from_excel.py`](train_models_from_excel.py) | [`run_train_from_excel.bat`](run_train_from_excel.bat) | Headless batch trainer using `TrainingWorker` from [`training.py`](training.py) to train eligible models listed in an AOI Training Readiness Excel workbook. |
| [`train_ready_models.py`](train_ready_models.py) | — | Reads the latest `Project_Readiness_*.csv` (aligned with Web Dashboard rules) and batch-trains all complete (`10/10` boards) models missing `.pt` weights. |
| [`check_zero_image_models.py`](check_zero_image_models.py) | — | Cross-checks 0-image incomplete projects in `YOLO_Incomplete_Projects_*.csv` against network `Project Learning` folders. |
| [`train_zero_image_models.py`](train_zero_image_models.py) | — | Trains 0-image models with `> 300` network images using per-CRD image capping before balancing and splitting. |
| [`extract_training_metrics.py`](extract_training_metrics.py) | — | Extracts metrics (`results.csv`, `args.yaml`, plots) from archived dataset `.zip` files and converts `results.csv` to `results.xml`. |

---

## ⚙️ Configuration & Key Parameters ([`config.ini`](config.ini))

```ini
[Paths]
output_dir = C:\...\Dummy
weights_dir = \\mypenm0vdspc01\vdspc_image\Test foldermachine\weights
good_sample_dir = \\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning\GOOD_SAMPLE
summary_output_dir = \\mypenm0vdspc01\vdspc_image\Test foldermachine\Summary
output_storage = \\mypenm0vdspc01\vdspc_image\Test foldermachine\Temporary Test result
working_dir = \\mypenm0vdspc01\vdspc_image\Test foldermachine\Duplicate
error_code_file = C:\...\errorCode.txt
output_dir_mode = Direct Path
output_dir_machine_base = C:\...\Dummy
output_dir_machine_prefix =
training_archive_dir = \\mypenm0vdspc01\vdspc_image\Test foldermachine\Training data
training_metrics_dir = \\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Metrics

[Settings]
confidence_threshold = 0.98   # Ultra-high threshold to prevent defect escapes
model_missing_behavior = 1    # 0=Popup Error, 1=Skip Silently, 2=Skip & Log Only
summary_max_entries = 5000
enable_summary_ini = True
enable_json_read = True
theme = Light Mode
engineering_users = <authorized_ntids>
operator_users =
dry_run = False

[ModelTraining]
import_network = True
cache_images = True
auto_balance = True
early_stopping = True
enable_dataset_backup = True
base_model = yolov8n
epochs = 100
workers = 99                  # Overridden to 0 internally on Windows for PyInstaller stability
auto_train_min_images = 300
auto_train_good_sample_dir = \\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning\GOOD_SAMPLE

[FineTuning]
epochs = 50
learning_rate = 0.001
freeze_layers = 5

[Sync]
enable_sync_cache = True
local_cache_dir = cache
cache_weights = True
delete_model_after_process = True
cleanup_mode = Delete When Switching to Next Model (Recommended)
push_data_to_server = True
push_summary = True
push_unknown = True

[ViTroxAutomation]
enable_vitrox_paste = True
window_title = ViTrox Verification Tool Solution
barcode_mode = Auto           # Auto | Panel | Board
space_handling = none         # none | underscore
press_enter = True
```

> **Note:** Web dashboard endpoints, SQL Server connection settings, and machine/bay mappings are configured in [`Yolo web dashboard/config.py`](Yolo%20web%20dashboard/config.py) via environment variables or defaults.

### Why is `confidence_threshold = 0.98`?
* **Zero Defect Escape Policy**: A `False Call` verdict automatically passes the component without human inspection. In high-reliability electronics manufacturing, escaping a real defect is unacceptable.
* **Fail-Safe Fallback**: Any prediction below `0.98` drops to `unknown`, which is automatically treated as `FAIL`, routed to an operator for manual verification, and queued in `Unknown_Collection` for fine-tuning.

---

## 📁 Repository Structure

```text
├── dashboard.py                             # Main PyQt5 AI Vision V3 launcher & shell
├── V3_try.py                                # Live defect verification engine & sync cache
├── training.py                              # 4-phase training & centralized batch auto-train UI
├── finetuning.py                            # 3-tab Unknown Inspection & Fine-Tuning Studio
├── good_image_learning.py                   # Golden board MES-TIS validation & readiness UI
├── settings_page.py                         # 5-section system settings & diagnostics console
├── vitrox_automation.py                     # ViTrox VVTS barcode extraction & UI auto-paste
├── vitrox_dummy.py                          # Standalone ViTrox VVTS simulator UI for testing
├── analyze_aoi_plx.py                       # Multi-machine AOI .plx scanner & Excel reporter
├── compare_trained_models_qty7.py           # Readiness vs. weights comparison (Board Qty >= 7)
├── train_models_from_excel.py               # Excel-driven headless batch trainer
├── train_ready_models.py                    # Readiness-CSV batch trainer for missing weights
├── check_zero_image_models.py               # 0-image project network folder audit
├── train_zero_image_models.py               # CRD-capped batch trainer for 0-image models
├── extract_training_metrics.py              # Archive metrics extractor & results.xml converter
├── config.ini                               # Main desktop application configuration
├── confcustomer.ini                         # Customer / machine code mappings
├── defect_dataset.yaml                      # YOLO dataset class specification
├── errorCode.txt                            # Defect & error code definitions
├── requirement.txt                          # Python dependencies
├── AI Vision V3.spec                        # PyInstaller spec for AI Vision V3 desktop suite
├── Vitrox verification tool solution.spec   # PyInstaller spec for ViTrox simulator executable
├── Yolo web dashboard/                      # Flask executive analytics web portal (Port 5055)
│   ├── app.py                               # Flask routes, REST APIs & startup preload
│   ├── data_service.py                      # Telemetry, XML buy-off, SQL, 3-Gate & completion logic
│   ├── auth_service.py                      # Corporate LDAP / AD authentication service
│   ├── config.py                            # Paths, SQL config & machine/bay metadata mappings
│   ├── run_server.bat                       # Background launcher (pythonw.exe on :5055)
│   ├── stop_server.bat                      # Stops listening server on :5055
│   ├── check_status.bat                     # Reports server status & shareable URLs
│   ├── static/                              # CSS, JS theme & logos
│   └── templates/                           # base, login, home, overview, plan, training, completion
├── YOLO_Image_Labelling_Automation_v2/      # MES TIS PASS image collector & web UI (Port 8070)
│   ├── main.py                              # Entry point
│   ├── legacy_dashboard.py                  # Core scan/resume/TIS engine
│   ├── Config.ini                           # Machine/bay & folder configuration
│   ├── Run_Dashboard.bat                    # Windows launcher
│   └── README.md                            # Module documentation
├── cache/                                   # Local sync cache (weights/, summary/, unknown_collection/)
├── weights/                                 # Local trained .pt weights
├── training_data/                           # Local training/mirror dataset workspace
└── finetune_runs/                           # Local fine-tuning outputs & metric exports
```

---

## 🚀 Getting Started

### 1. Environment Setup

```bash
# Create and activate virtual environment
python -m venv yolo_env
.\yolo_env\Scripts\activate   # Windows

# Install dependencies
pip install -r requirement.txt
```

### 2. Launching Applications

* **Full Desktop Suite (`AI Vision V3`)**:
  ```bash
  python dashboard.py
  ```
* **Standalone Desktop Modules**:
  ```bash
  python V3_try.py        # Live Defect Detection
  python training.py      # Model Training & Auto-Train
  python finetuning.py    # Unknown Inspection & Fine-Tuning Studio
  python vitrox_dummy.py  # Local ViTrox VVTS Simulator
  ```
* **YOLO Web Dashboard (Port `5055`)**:
  ```bat
  "Yolo web dashboard\run_server.bat"
  ```
  Or run directly in the foreground:
  ```bash
  python "Yolo web dashboard/app.py"
  ```
  Access at `http://localhost:5055/` (use `check_status.bat` / `stop_server.bat` to inspect or stop the background server).
* **Image Labelling Automation v2 (Port `8070`)**:
  ```bat
  "YOLO_Image_Labelling_Automation_v2\Run_Dashboard.bat"
  ```
  Access at `http://localhost:8070/`.

### 3. Building Standalone Executables (PyInstaller)

* **Build AI Vision V3 Desktop Suite**:
  ```bash
  pyinstaller "AI Vision V3.spec"
  ```
  Bundles `config.ini`, `confcustomer.ini`, `errorCode.txt`, `defect_dataset.yaml`, `vitrox_automation.py`, `vitrox_dummy.py`, `Vitrox verification tool solution.exe`, VC++ runtime DLLs, an initialized `cache/` hierarchy, and copies PyTorch packages into `dist/AI Vision V3/_internal/` during the post-build step.
* **Build ViTrox Simulator Executable**:
  ```bash
  pyinstaller "Vitrox verification tool solution.spec"
  ```
