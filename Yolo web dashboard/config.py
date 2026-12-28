import os
import socket


def _load_local_env():
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    if not os.path.isfile(env_path):
        return
    try:
        with open(env_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                key, value = line.split('=', 1)
                key = key.strip()
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                    value = value[1:-1]
                if key:
                    os.environ.setdefault(key, value)
    except OSError:
        pass


_load_local_env()

# Application Settings
APP_NAME = "YOLO Dashboard"
HOST = "0.0.0.0"
PORT = int(os.getenv("PORT", 5055))

try:
    HOSTNAME = socket.gethostname()
except Exception:
    HOSTNAME = os.getenv("COMPUTERNAME", "MYPENNBLS3691")

# Path to Summary INI files
INI_SUMMARY_DIR = os.getenv(
    'INI_SUMMARY_DIR',
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Summary"
)

# Path to ViTrox Operator Buy-Off XML Backup & Summary INIs
AOI_BACKUP_XML_DIR = os.getenv(
    'AOI_BACKUP_XML_DIR',
    r"\\mypenm0vdspc02\AOI_BackupXML"
)
AOI_XML_SUMMARY_DIR = os.getenv(
    'AOI_XML_SUMMARY_DIR',
    os.path.join(AOI_BACKUP_XML_DIR, "AOI XML Summary")
)

# Path to AOP Machine Summary INI files (fast live running model source per machine)
AOP_MACHINE_SUMMARY_DIR = os.getenv(
    'AOP_MACHINE_SUMMARY_DIR',
    r"\\mypenm0vdspc01\vdspc_image\AOP Machine Summary"
)

# Logo Folder Path
LOGO_DIR = os.getenv(
    'LOGO_DIR',
    r"C:\Users\4113895\.gemini\antigravity\scratch\logo"
)

# YOLO Model Weights Folder Path
WEIGHTS_DIR = os.getenv(
    'WEIGHTS_DIR',
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\weights"
)

# YOLO Training Metrics Folder Path
TRAINING_METRICS_DIR = os.getenv(
    'TRAINING_METRICS_DIR',
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Metrics"
)

# Good Template / Training Dataset Inventory Paths
GOOD_TEMPLATE_LEARNING_DIR = os.getenv(
    'GOOD_TEMPLATE_LEARNING_DIR',
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning"
)

LABELLING_CONFIG_INI = os.getenv(
    'LABELLING_CONFIG_INI',
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'YOLO_Image_Labelling_Automation_v2', 'Config.ini')
)

BOARD_READINESS_TARGET = int(os.getenv('BOARD_READINESS_TARGET', '10'))

GOOD_SAMPLE_DIR = os.getenv(
    'GOOD_SAMPLE_DIR',
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning\GOOD_SAMPLE"
)

TRAINING_DATA_DIR = os.getenv(
    'TRAINING_DATA_DIR',
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training data"
)

LOCAL_TRAINING_DATA_DIR = os.getenv(
    'LOCAL_TRAINING_DATA_DIR',
    r"C:\Users\4209121\OneDrive - Jabil\Documents\yolo\yolo\training_data"
)

AUTO_TRAIN_MIN_IMAGES = int(os.getenv('AUTO_TRAIN_MIN_IMAGES', '300'))

# Microsoft SQL Server Database Configuration
SQL_SERVER = os.getenv('TE_SBT_SQL_SERVER', r"MYPENM0LSQLV2D\INST3")
SQL_DATABASE = os.getenv('TE_SBT_SQL_DATABASE', "Arista")
SQL_USERNAME = os.getenv('TE_SBT_SQL_USERNAME', "Arista_DB")
SQL_PASSWORD = os.getenv('TE_SBT_SQL_PASSWORD', "")
SQL_DRIVER = os.getenv('TE_SBT_SQL_DRIVER', "SQL Server")
SQL_TIMEOUT = int(os.getenv('TE_SBT_SQL_TIMEOUT', '10'))


# Machines explicitly excluded from dashboard views & metrics (e.g. decommissioned Bay 14Bot & offline Bay 14Top)
EXCLUDED_MACHINES = {'MY13500075', 'MY13500074'}

# Exact 3D defect failure override list from V3_try.py (excluded from Gate 3 YOLO evaluation)
DEFECT_3D_OVERRIDE_LIST = {
    'BILLBOARD',
    'COPLANARITY',
    'LIFTED LEAD',
    'MISSING',
    'NON WETTING',
    'RAISED',
    'TOMBSTONED',
}

# Machine Metadata Mapping (Station, Workcell, Bay, Machine Name, Server, Plant)
MACHINE_METADATA_MAP = {
    'MY16420010': {'station': 'AOP', 'workcell': 'AOP', 'bay': '5A', 'server': 'MYPENM0VDSPC01', 'plant': 'Plant 1'},
    'MY16420044': {'station': 'AOP', 'workcell': 'AOP', 'bay': '5B', 'server': 'MYPENM0VDSPC01', 'plant': 'Plant 1'},
    'MY16420094': {'station': 'AOP', 'workcell': 'AOP', 'bay': '6', 'server': 'MYPENM0VDSPC01', 'plant': 'Plant 1'},
    'MY16420102': {'station': 'AOP', 'workcell': 'Arista', 'bay': '211Bot', 'server': 'MYPENM13VDSPC01', 'plant': 'JPE'},
    'MY16420098': {'station': 'AOP', 'workcell': 'Arista', 'bay': '211Top', 'server': 'MYPENM13VDSPC01', 'plant': 'JPE'},
    'MY16420034': {'station': 'AOP', 'workcell': 'Arista', 'bay': '212Bot', 'server': 'MYPENM13VDSPC01', 'plant': 'JPE'},
    'MY16420099': {'station': 'AOP', 'workcell': 'Arista', 'bay': '212Top', 'server': 'MYPENM13VDSPC01', 'plant': 'JPE'},
    'MY16420114': {'station': 'AOP', 'workcell': 'Arista', 'bay': '213Bot', 'server': 'MYPENM13VDSPC01', 'plant': 'JPE'},
    'MY16420185': {'station': 'AOP', 'workcell': 'Arista', 'bay': '213Top', 'server': 'MYPENM13VDSPC01', 'plant': 'JPE'},
    'MY16420013': {'station': 'AOP', 'workcell': 'Arista', 'bay': '215Bot', 'server': 'MYPENM13VDSPC01', 'plant': 'JPE'},
    'MY16420081': {'station': 'AOP', 'workcell': 'Arista', 'bay': '215Top', 'server': 'MYPENM13VDSPC01', 'plant': 'JPE'},
    'MY16420076': {'station': 'AOP', 'workcell': 'iMED', 'bay': '4Top', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY16420040': {'station': 'AOP', 'workcell': 'iMED', 'bay': '4Bot', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY16420075': {'station': 'AOP', 'workcell': 'iMED', 'bay': '11Bot', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY13500527A': {'station': 'AOP', 'workcell': 'KEYSIGHT', 'bay': '15', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY13500522': {'station': 'AOP', 'workcell': 'KEYSIGHT', 'bay': '16A', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY13500524A': {'station': 'AOP', 'workcell': 'KEYSIGHT', 'bay': '16B', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY13500066': {'station': 'AOP', 'workcell': 'KEYSIGHT', 'bay': '18', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY13500190': {'station': 'AOP', 'workcell': 'Medtronic', 'bay': '8Bot', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY0929P202': {'station': 'AOP', 'workcell': 'Medtronic', 'bay': '8Top', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY16420115': {'station': 'AOP', 'workcell': 'ResMed', 'bay': '7Bot', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY16420126': {'station': 'AOP', 'workcell': 'ResMed', 'bay': '7Top', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
}

# Core 7 Focused Bays (AOP Plant 1 Bays 5A, 5B, 6 & KEYSIGHT Plant 1 Bays 15, 16A, 16B, 18)
FOCUSED_BAY_MACHINES = (
    'MY16420010',   # Bay 5A  (AOP)
    'MY16420044',   # Bay 5B  (AOP)
    'MY16420094',   # Bay 6   (AOP)
    'MY13500527A',  # Bay 15  (KEYSIGHT)
    'MY13500522',   # Bay 16A (KEYSIGHT)
    'MY13500524A',  # Bay 16B (KEYSIGHT)
    'MY13500066',   # Bay 18  (KEYSIGHT)
)

# Dedicated Medical Bays Mapping (9 Medical Bays for /medical)
MEDICAL_MACHINES = {
    'MY16420076': {'station': 'AOP', 'workcell': 'iMED', 'bay': '4Top', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY16420040': {'station': 'AOP', 'workcell': 'iMED', 'bay': '4Bot', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY16420115': {'station': 'AOP', 'workcell': 'ResMed', 'bay': '7Bot', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY16420126': {'station': 'AOP', 'workcell': 'ResMed', 'bay': '7Top', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY13500190': {'station': 'AOP', 'workcell': 'Medtronic', 'bay': '8Bot', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY0929P202': {'station': 'AOP', 'workcell': 'Medtronic', 'bay': '8Top', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY16420075': {'station': 'AOP', 'workcell': 'iMED', 'bay': '11Bot', 'server': 'PENNYPRO03', 'plant': 'Plant 1'},
    'MY13500075': {'station': 'AOP', 'workcell': 'AOP', 'bay': '14Bot', 'server': 'MYPENM0VDSPC01', 'plant': 'Plant 1'},
    'MY13500074': {'station': 'AOP', 'workcell': 'AOP', 'bay': '14Top', 'server': 'MYPENM0VDSPC01', 'plant': 'Plant 1'},
}

def get_sql_connection_string():
    """Generates the ODBC connection string for the Arista SQL Server."""
    return (
        f"DRIVER={{{SQL_DRIVER}}};"
        f"SERVER={SQL_SERVER};"
        f"DATABASE={SQL_DATABASE};"
        f"UID={SQL_USERNAME};"
        f"PWD={SQL_PASSWORD};"
        f"TrustServerCertificate=yes;"
    )

