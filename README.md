# AI Vision - Defect Classification & Model Management System

AI Vision is an industrial defect classification and automated optical inspection (AOI) management system powered by YOLOv8 and PyQt5. It streamlines the entire deep learning lifecycle—from live defect verification to automated dataset preparation, training, fine-tuning, and deployment.

---

## 🏗️ System Architecture & Core Modules

The application is structured into modular components coordinated through the central **Dashboard**:

| Script | Purpose |
| :--- | :--- |
| [`dashboard.py`](dashboard.py) | **Main Application Coordinator**: Serves as the launcher and dashboard uniting live detection, training, fine-tuning, and system settings. |
| [`V3_try.py`](V3_try.py) | **Live Defect Detection & Verification**: Evaluates inspection images against trained YOLO weights to distinguish True Calls from False Calls. |
| [`training.py`](training.py) | **Model Training UI & Pipeline**: Manages end-to-end model creation: dataset importing, auto-balancing class distribution, train/val/test splitting, and YOLOv8 training. |
| [`finetuning.py`](finetuning.py) | **Model Fine-Tuning UI**: Adapts existing models to new failure modes or drift by fine-tuning with targeted defect datasets. |
| [`good_image_learning.py`](good_image_learning.py) | **Golden Board / Good Image Learning**: Processes reference images to establish baseline defect tolerances. |
| [`process_ai.py`](process_ai.py) | **Batch & Watch-Mode Inference**: Automated background processing engine with file monitoring, machine classification, and MES integration. |
| [`process_yolo_folders.py`](process_yolo_folders.py) | **Dataset Structuring**: Organizes and formats folder hierarchies into standard YOLO dataset conventions. |
| [`settings_page.py`](settings_page.py) | **System Configuration UI**: Graphical interface to manage network paths, detection thresholds, user permissions, and camera settings. |

---

## 📁 Repository Structure

```text
├── AI Vision.spec           # PyInstaller build specification
├── dashboard.py             # Main GUI dashboard
├── V3_try.py                # Live defect detection GUI
├── training.py              # YOLO training pipeline GUI
├── finetuning.py            # Model fine-tuning GUI
├── good_image_learning.py   # Baseline learning module
├── process_ai.py            # Background inference & watch-mode engine
├── process_yolo_folders.py  # YOLO dataset preparation script
├── settings_page.py         # System settings UI
├── config.ini               # Main application configuration
├── confcustomer.ini         # Customer / client code mapping
├── Pconfig.ini              # Process AI path and processing settings
├── defect_dataset.yaml      # YOLO dataset classes specification
├── errorCode.txt            # Error and defect code definitions
├── requirement.txt          # Python dependencies
├── system_documentation.txt # Technical system documentation
└── assets/                  # Icons and UI graphic assets
```

---

## ⚙️ Prerequisites & Installation

### 1. Clone the Repository
```bash
git clone https://github.com/syakirshabudin/AI-Vision.git
cd AI-Vision
```

### 2. Create a Virtual Environment
```bash
python -m venv yolo_env
# On Windows:
.\yolo_env\Scripts\activate
```

### 3. Install Dependencies
```bash
pip install -r requirement.txt
```

---

## 🚀 Running the Application

### Launch Dashboard GUI
```bash
python dashboard.py
```

### Run Automated Watch-Mode Inference
```bash
python process_ai.py --watch
```

---

## 🔒 Configuration & Deployment Notes

- **Weights Directory**: Pre-trained model weights (`.pt`) and run outputs are managed locally or across designated network shares and are excluded from Git version control.
- **Model Checkpoints**: Place the base classification weights (e.g. `yolov8n-cls.pt`) in the root or configured network storage before starting training jobs.
- **Paths**: Update [config.ini](config.ini) and [Pconfig.ini](Pconfig.ini) to reflect your environment paths and network directories.
