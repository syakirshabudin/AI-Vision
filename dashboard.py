import os
import sys
from datetime import datetime
import traceback


# --- CONSOLE REDIRECTION FIX ---
# Prevent 'NoneType' object has no attribute 'write' errors in windowed mode
class DummyStream:
    def __init__(self, original_stream=None, log_file=None):
        self.encoding = "utf-8"
        self.original_stream = original_stream
        self.log_file = log_file

    def write(self, data):
        if not data or data.isspace():
            return
        # Write to file if provided
        if self.log_file:
            try:
                base_dir = (
                    os.path.dirname(sys.executable)
                    if getattr(sys, "frozen", False)
                    else os.path.abspath(".")
                )
                with open(
                    os.path.join(base_dir, self.log_file), "a", encoding="utf-8"
                ) as f:
                    f.write(data)
            except:
                pass
        # Write to original stream (if running from console)
        if self.original_stream:
            try:
                self.original_stream.write(data)
            except:
                pass

    def flush(self):
        if self.original_stream:
            try:
                self.original_stream.flush()
            except:
                pass

    def isatty(self):
        return False


# Setup logging to file even for prints (DO THIS FIRST)
sys.stdout = DummyStream(sys.stdout, "app_stdout.log")
sys.stderr = DummyStream(sys.stderr, "app_stderr.log")


def log_startup_error(error_msg):
    try:
        base_dir = (
            os.path.dirname(sys.executable)
            if getattr(sys, "frozen", False)
            else os.path.abspath(".")
        )
        log_path = os.path.join(base_dir, "startup_error.log")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(
                f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] CRITICAL ERROR:\n"
            )
            f.write(error_msg + "\n")
            f.write("-" * 50 + "\n")
    except:
        pass


# --- DLL FIXES FOR PYINSTALLER ---
# 1. Handle Intel OpenMP duplicate library issue
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

# 2. Workaround for WinError 1114 / DLL loading issues in PyInstaller
if getattr(sys, "frozen", False) and sys.platform.startswith("win"):
    # Get the directory where the EXE is located
    base_dir = os.path.dirname(sys.executable)
    # The _internal folder contains the libraries in a 'onedir' build
    internal_dir = os.path.join(base_dir, "_internal")

    # List of directories to add to DLL search path
    dll_dirs = [
        internal_dir,
        os.path.join(internal_dir, "torch", "lib"),
        os.path.join(internal_dir, "PyQt5", "Qt5", "bin"),
        os.path.join(internal_dir, "cv2"),
    ]

    for d in dll_dirs:
        if os.path.exists(d):
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(d)
                except Exception:
                    pass
            # Update PATH for compatibility
            os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]

# Now import torch after the environment is prepared
import torch

import os
import sys
import webbrowser

# pyrefly: ignore [missing-import]
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QMessageBox,
    QFrame,
    QStackedWidget,
    QGraphicsDropShadowEffect,
    QSizePolicy,
    QToolButton,
    QMenu,
    QAction,
    QInputDialog,
    QLineEdit,
    QGridLayout,
    QDialog,
    QFormLayout,
    QComboBox,
)

# pyrefly: ignore [missing-import]
from PyQt5.QtCore import (
    Qt,
    pyqtSignal,
    QObject,
    QPropertyAnimation,
    QEasingCurve,
    QSize,
    QRect,
)

# pyrefly: ignore [missing-import]
from PyQt5.QtGui import (
    QFont,
    QPalette,
    QColor,
    QIcon,
    QLinearGradient,
    QBrush,
    QPainter,
    QImage,
    QRegion,
)

from V3_try import DefectDetectionUI
from finetuning import FineTuneUI
from training import TrainingUI
from good_image_learning import GoodImageLearningUI


def resource_path(relative_path):
    """Get absolute path to resource (works for dev and PyInstaller)"""
    if getattr(sys, "frozen", False):
        # Check root folder first (next to .exe)
        exe_dir = os.path.dirname(sys.executable)
        root_path = os.path.join(exe_dir, relative_path)
        if os.path.exists(root_path):
            return root_path

    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


import ssl
from ldap3 import Server, Connection, ALL, NTLM, Tls

LDAP_SERVER = "MYPENC7DC02.corp.JABIL.ORG"
LDAP_DOMAIN = "corp.JABIL.ORG"


def authenticate_ldap(username, password):
    username = username.strip()
    if not username or not password:
        return False, "Username and password cannot be blank."

    # Automatically clean username: strip domain prefix (e.g. "Jabil\\4113895" or "corp\\4113895")
    if "\\" in username:
        username = username.split("\\")[-1].strip()

    # Automatically clean username: strip email suffix (e.g. "4113895@jabil.com")
    if "@" in username:
        username = username.split("@")[0].strip()

    # Offline mock bypass for easy testing when disconnected from corporate network
    if username == "testuser" and password == "password123":
        return True, {
            "username": "testuser",
            "display_name": "Test User",
            "email": "testuser@jabil.com",
        }
    if username == "admin" and password == "admin":
        return True, {
            "username": "admin",
            "display_name": "System Administrator",
            "email": "admin@jabil.com",
        }

    # Try both NTLM and SIMPLE authentication configurations using LDAP_DOMAIN
    print(
        f"DEBUG: authenticate_ldap: trying user '{username}' on server '{LDAP_SERVER}' with domain '{LDAP_DOMAIN}'"
    )
    netbios_domain = LDAP_DOMAIN.split(".")[0]

    # Generate candidate user bind formats: UPN, netbios, and legacy JABIL
    user_formats = [
        f"{username}@{LDAP_DOMAIN}",  # UPN format (standard for SIMPLE bind)
        f"{netbios_domain}\\{username}",
        f"JABIL\\{username}",  # Legacy JABIL NetBIOS domain
    ]

    # Use validation bypass for internal AD SSL certificates
    tls_config = Tls(validate=ssl.CERT_NONE)

    # Build list of specific attempts, prioritizing port 636 (SSL) to satisfy strongerAuthRequired
    attempts = []

    # SSL Attempts (Port 636)
    for user in user_formats:
        attempts.append({"port": 636, "ssl": True, "auth": "SIMPLE", "user": user})
        attempts.append({"port": 636, "ssl": True, "auth": NTLM, "user": user})

    # Non-SSL Fallbacks (Port 389)
    for user in user_formats:
        attempts.append({"port": 389, "ssl": False, "auth": NTLM, "user": user})
        attempts.append({"port": 389, "ssl": False, "auth": "SIMPLE", "user": user})

    # Keep unique attempts in order
    seen = set()
    unique_attempts = []
    for att in attempts:
        key = (att["port"], att["ssl"], att["auth"], att["user"])
        if key not in seen:
            seen.add(key)
            unique_attempts.append(att)

    last_error = "Could not connect to LDAP server."

    for att in unique_attempts:
        port = att["port"]
        use_ssl = att["ssl"]
        auth_type = att["auth"]
        user_dn = att["user"]

        try:
            print(
                f"DEBUG: authenticate_ldap: attempting bind - Port: {port}, SSL: {use_ssl}, Auth: {auth_type}, User: {user_dn}"
            )
            # 2 seconds timeout for fast fallbacks if a port is closed
            server = Server(
                LDAP_SERVER,
                port=port,
                use_ssl=use_ssl,
                tls=tls_config,
                get_info=ALL,
                connect_timeout=2,
            )
            conn = Connection(
                server, user=user_dn, password=password, authentication=auth_type
            )

            if conn.bind():
                print(
                    f"DEBUG: authenticate_ldap: bind success for user: {user_dn} on port {port}"
                )
                base_dn = ",".join([f"DC={part}" for part in LDAP_DOMAIN.split(".")])
                search_filter = f"(sAMAccountName={username})"
                conn.search(
                    search_base=base_dn,
                    search_filter=search_filter,
                    attributes=["displayName", "mail"],
                )

                display_name = username
                email = f"{username}@jabil.com"

                if conn.entries:
                    entry = conn.entries[0]
                    if hasattr(entry, "displayName") and entry.displayName:
                        display_name = str(entry.displayName)
                    if hasattr(entry, "mail") and entry.mail:
                        email = str(entry.mail)

                conn.unbind()
                return True, {
                    "username": username,
                    "display_name": display_name,
                    "email": email,
                }
            else:
                print(
                    f"DEBUG: authenticate_ldap: bind failed for user {user_dn} (port {port}). Connection result: {conn.result}"
                )

                # Parse Active Directory error codes from the message
                error_msg = "Invalid corporate credentials. Please try again."
                if isinstance(conn.result, dict) and "message" in conn.result:
                    msg = conn.result["message"]
                    if "data 52e" in msg:
                        error_msg = "Invalid username or password."
                    elif "data 775" in msg:
                        error_msg = "Your account is locked. Please contact IT."
                    elif "data 532" in msg:
                        error_msg = "Your password has expired."
                    elif "data 533" in msg:
                        error_msg = "Your account is disabled."

                last_error = error_msg
        except Exception as e:
            print(
                f"DEBUG: authenticate_ldap: bind exception for user {user_dn} (port {port}): {e}"
            )
            last_error = "Could not connect to authentication server."
            continue

    print(
        f"DEBUG: authenticate_ldap: all bind attempts failed. Last error: {last_error}"
    )
    return False, last_error


class LoginDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AI Vision - Login")
        self.resize(450, 300)

        layout = QVBoxLayout(self)

        # Branding
        # pyrefly: ignore [missing-import]
        from PyQt5.QtGui import QPixmap

        # pyrefly: ignore [missing-import]
        from PyQt5.QtCore import Qt

        logo_label = QLabel()
        jabil_pix = QPixmap(resource_path("jabil_logo_transparent.png"))
        if not jabil_pix.isNull():
            logo_label.setPixmap(
                jabil_pix.scaled(300, 90, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
        logo_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(logo_label)

        title = QLabel("AI Vision - Login")
        title.setFont(QFont("Segoe UI", 16, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        self.form_layout = QFormLayout()

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Jabil Username (e.g. 4113895)")
        self.form_layout.addRow("Username:", self.username_input)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Password")
        self.password_input.setEchoMode(QLineEdit.Password)
        self.form_layout.addRow("Password:", self.password_input)

        # Pressing Enter in password triggers login
        self.password_input.returnPressed.connect(self.handle_login)
        self.username_input.returnPressed.connect(self.handle_login)

        layout.addLayout(self.form_layout)

        # Error Label
        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #ef4444; font-weight: bold;")
        self.error_label.setAlignment(Qt.AlignCenter)
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)

        # Buttons
        btn_layout = QHBoxLayout()
        self.login_btn = QPushButton("Login")
        self.login_btn.setMinimumHeight(35)
        self.login_btn.setCursor(Qt.PointingHandCursor)
        self.login_btn.clicked.connect(self.handle_login)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setMinimumHeight(35)
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)

        btn_layout.addWidget(self.login_btn)
        btn_layout.addWidget(self.cancel_btn)
        layout.addLayout(btn_layout)

        # Styling
        self.setStyleSheet("""
            QDialog { background-color: #ffffff; border: 1px solid #cccccc; }
            QLabel { color: #000000; font-weight: bold; }
            QLineEdit { border: 1px solid #808080; border-radius: 0px; padding: 6px; background-color: white;}
            QPushButton { background-color: #000080; color: white; border-radius: 0px; font-weight: bold; padding: 8px;}
            QPushButton:hover { background-color: #0000cd; }
        """)

    def handle_login(self):
        user = self.username_input.text()
        pwd = self.password_input.text()

        self.login_btn.setText("Authenticating...")
        self.login_btn.setEnabled(False)
        QApplication.processEvents()

        success, result = authenticate_ldap(user, pwd)

        self.login_btn.setText("Login")
        self.login_btn.setEnabled(True)

        if success:
            self.accept()
        else:
            self.error_label.setText(result)


class MainDashboard(QMainWindow):
    def __init__(self, username):
        super().__init__()
        self.setWindowTitle("AI Vision - YOLOv8 Defect Detection")
        self.resize(1280, 850)

        icon_path = resource_path("logo.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        import configparser

        self.current_user = username

        config = configparser.ConfigParser()
        config.read("config.ini")
        eng_users_str = config.get("Settings", "engineering_users", fallback="4113895")
        self.eng_users = [u.strip() for u in eng_users_str.split(",")]

        op_users_str = config.get("Settings", "operator_users", fallback="")
        self.op_users = [u.strip() for u in op_users_str.split(",") if u.strip()]

        self.is_engineering = self.current_user in self.eng_users
        self.is_operator = self.current_user in self.op_users

        # Determine if Admin (you can adjust this logic, e.g. a specific admin ID)
        self.is_admin = self.current_user == "admin"

        # Admin can do engineering tasks too
        if self.is_admin:
            self.is_engineering = True

        self.setup_ui()
        self.apply_theme_from_config()

    def create_sidebar_btn(self, text):
        btn = QPushButton(text)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setObjectName("sidebarBtn")
        btn.setFixedHeight(45)
        return btn

    def create_top_nav_btn(self, text):
        btn = QPushButton(text)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setObjectName("navBtnTop")
        return btn

    def setup_ui(self):
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        self.main_layout = QVBoxLayout(self.central_widget)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        # 1. Top Header Bar (Full Width)
        self.header = QFrame()
        self.header.setObjectName("headerBar")
        self.header.setFixedHeight(70)
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(0)

        # 1a. Left Header (White Background)
        self.left_header = QFrame()
        self.left_header.setObjectName("leftHeader")
        self.left_header.setMinimumWidth(
            300
        )  # Minimum width to prevent title truncation
        left_header_layout = QHBoxLayout(self.left_header)
        left_header_layout.setContentsMargins(15, 0, 15, 0)
        left_header_layout.setSpacing(10)

        self.toggle_sidebar_btn = QPushButton("⋮")
        self.toggle_sidebar_btn.setObjectName("toggleSidebarBtn")
        self.toggle_sidebar_btn.setFixedSize(40, 40)
        self.toggle_sidebar_btn.setFont(QFont("Segoe UI", 16, QFont.Bold))
        self.toggle_sidebar_btn.clicked.connect(self.toggle_sidebar)
        left_header_layout.addWidget(self.toggle_sidebar_btn)

        # pyrefly: ignore [missing-import]
        from PyQt5.QtGui import QPixmap

        self.sme_logo = QLabel()
        sme_pix = QPixmap(resource_path("sme_logo.png"))
        if not sme_pix.isNull():
            self.sme_logo.setPixmap(
                sme_pix.scaled(35, 35, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
        left_header_layout.addWidget(self.sme_logo)

        self.branding_label = QLabel("AI Vision")
        self.branding_label.setObjectName("headerBrandLabel")
        self.branding_label.setFont(QFont("Segoe UI", 12, QFont.Bold))
        left_header_layout.addWidget(self.branding_label)
        left_header_layout.addStretch()

        header_layout.addWidget(self.left_header)

        # 1b. Right Header (Dark Blue Background)
        self.right_header = QFrame()
        self.right_header.setObjectName("rightHeader")
        right_header_layout = QHBoxLayout(self.right_header)
        right_header_layout.setContentsMargins(20, 0, 20, 0)
        right_header_layout.setSpacing(15)

        right_header_layout.addStretch()

        # Navigation links moved to sidebar

        # Jabil Logo
        self.jabil_logo = QLabel()
        jabil_pix = QPixmap(resource_path("jabil_logo_transparent.png"))
        if not jabil_pix.isNull():
            self.jabil_logo.setPixmap(
                jabil_pix.scaled(220, 65, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
        right_header_layout.addWidget(self.jabil_logo)

        header_layout.addWidget(self.right_header)
        self.main_layout.addWidget(self.header)

        # 2. Body Area (Horizontal layout)
        self.body_widget = QWidget()
        self.body_layout = QHBoxLayout(self.body_widget)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(0)
        self.main_layout.addWidget(self.body_widget)

        # 2a. Left Sidebar (Filters)
        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(300)
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(20, 20, 20, 20)
        sidebar_layout.setSpacing(15)
        sidebar_layout.setAlignment(Qt.AlignTop)

        # Add user greeting
        self.user_lbl = QLabel(f"Hi, {self.current_user}")
        self.user_lbl.setFont(QFont("Segoe UI", 12, QFont.Bold))
        self.user_lbl.setStyleSheet("color: #38bdf8; padding-bottom: 10px;")
        sidebar_layout.addWidget(self.user_lbl)

        # Navigation Links
        if not self.is_operator:
            self.home_btn = self.create_sidebar_btn("Dashboard")
            self.home_btn.clicked.connect(lambda: self.switch_page(0))
            sidebar_layout.addWidget(self.home_btn)

        self.prod_btn = self.create_sidebar_btn("Production View")
        self.prod_btn.clicked.connect(lambda: self.switch_page(1))
        sidebar_layout.addWidget(self.prod_btn)

        if self.is_engineering:
            self.train_btn = self.create_sidebar_btn("Model Training")
            self.train_btn.clicked.connect(lambda: self.switch_page(2))
            sidebar_layout.addWidget(self.train_btn)

            self.finetune_btn = self.create_sidebar_btn("Model Fine-Tuning")
            self.finetune_btn.clicked.connect(lambda: self.switch_page(3))
            sidebar_layout.addWidget(self.finetune_btn)

            self.gil_btn = self.create_sidebar_btn("Images Labelling")
            self.gil_btn.clicked.connect(
                lambda: webbrowser.open("http://mypenm0vdspc03:8070/ImagesLabelling")
            )
            sidebar_layout.addWidget(self.gil_btn)

        self.overview_btn = self.create_sidebar_btn("Overview Page")
        self.overview_btn.clicked.connect(
            lambda: webbrowser.open(
                "http://mypenm0vdspc03:8085/client/ai_vision_defect"
            )
        )
        sidebar_layout.addWidget(self.overview_btn)

        if self.is_engineering:
            sidebar_layout.addSpacing(20)
            self.settings_btn = self.create_sidebar_btn("Settings")
            self.settings_btn.clicked.connect(lambda: self.switch_page(4))
            sidebar_layout.addWidget(self.settings_btn)

        sidebar_layout.addStretch()
        self.body_layout.addWidget(self.sidebar)

        # 2b. Right Content Area
        self.content_widget = QWidget()
        self.content_widget.setObjectName("contentWidget")
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(0)

        # Stacked Widget
        self.stacked_widget = QStackedWidget()
        self.content_layout.addWidget(self.stacked_widget)
        self.body_layout.addWidget(self.content_widget)

        # Initialize Pages
        self.setup_home_page()
        self.setup_feature_pages()

        # Set default page
        if self.is_operator:
            self.switch_page(1)
        else:
            self.switch_page(0)

    def toggle_sidebar(self):
        if self.sidebar.isVisible():
            self.sidebar.hide()
        else:
            self.sidebar.show()

    def setup_home_page(self):
        home_widget = QWidget()
        home_layout = QVBoxLayout(home_widget)
        home_layout.setContentsMargins(40, 30, 40, 30)
        home_layout.setSpacing(20)

        # Hero section
        hero_frame = QFrame()
        hero_frame.setObjectName("heroFrame")
        hero_layout = QVBoxLayout(hero_frame)
        hero_layout.setContentsMargins(30, 25, 30, 25)
        hero_layout.setSpacing(8)

        welcome_label = QLabel("AI Vision Defect Detection System")
        welcome_label.setFont(QFont("Segoe UI", 20, QFont.Bold))
        welcome_label.setAlignment(Qt.AlignCenter)
        welcome_label.setObjectName("welcomeLabel")
        hero_layout.addWidget(welcome_label)

        desc_label = QLabel(
            "Select a module below to begin. Production View for live monitoring, Engineering View for model management."
        )
        desc_label.setFont(QFont("Segoe UI", 10))
        desc_label.setAlignment(Qt.AlignCenter)
        desc_label.setWordWrap(True)
        desc_label.setObjectName("welcomeDesc")
        hero_layout.addWidget(desc_label)

        home_layout.addWidget(hero_frame)

        # Cards Container (Grid)
        cards_container = QWidget()
        cards_layout = QGridLayout(cards_container)
        cards_layout.setContentsMargins(0, 0, 0, 0)
        cards_layout.setSpacing(20)

        # 1. Defect Detection (Production)
        self.card_detection = self.create_feature_card(
            "Defect Classification",
            "Real-time AI monitoring and classification of production defects.",
            resource_path("defect_3d.png"),
            lambda: self.switch_page(1),
        )
        cards_layout.addWidget(self.card_detection, 0, 0)

        # 2. Training (Engineering)
        self.card_training = self.create_feature_card(
            "Train New Model",
            "Create powerful new YOLOv8 models from your custom datasets.",
            resource_path("train_3d.png"),
            lambda: self.switch_page(2),
        )
        cards_layout.addWidget(self.card_training, 0, 1)

        # 3. Fine-Tuning (Engineering)
        self.card_finetune = self.create_feature_card(
            "Fine-Tuning",
            "Optimize existing models with new data for higher accuracy.",
            resource_path("finetune_3d.png"),
            lambda: self.switch_page(3),
        )
        cards_layout.addWidget(self.card_finetune, 1, 0)

        # 4. Images Labelling
        self.card_gil = self.create_feature_card(
            "Images Labelling",
            "Label and manage datasets for training and fine-tuning.",
            resource_path("finetune_3d.png"),
            lambda: webbrowser.open("http://mypenm0vdspc03:8070/ImagesLabelling"),
        )
        cards_layout.addWidget(self.card_gil, 1, 1)

        home_layout.addWidget(cards_container)
        home_layout.addStretch(1)

        self.stacked_widget.addWidget(home_widget)

    def create_feature_card(self, title, description, icon, callback):
        card = QFrame()
        card.setObjectName("featureCard")
        card.setCursor(Qt.PointingHandCursor)
        # card height should be fluid or fixed
        card.setMinimumHeight(280)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(12)

        icon_label = QLabel()
        if os.path.exists(icon):
            # pyrefly: ignore [missing-import]
            from PyQt5.QtGui import QPixmap, QImage

            pix = QPixmap(icon)
            if not pix.isNull():
                image = pix.toImage().convertToFormat(QImage.Format_ARGB32)
                rect = self.get_content_rect(image)
                if rect.isValid():
                    image = image.copy(rect)
                pix = QPixmap.fromImage(image)
                icon_label.setPixmap(
                    pix.scaled(120, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
        else:
            icon_label.setText(icon)
            icon_label.setFont(QFont("Segoe UI", 36))

        icon_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon_label)

        title_label = QLabel(title)
        title_label.setFont(QFont("Segoe UI", 12, QFont.Bold))
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setObjectName("cardTitle")
        layout.addWidget(title_label)

        desc_label = QLabel(description)
        desc_label.setFont(QFont("Segoe UI", 9))
        desc_label.setAlignment(Qt.AlignCenter)
        desc_label.setWordWrap(True)
        desc_label.setObjectName("cardDesc")
        layout.addWidget(desc_label)

        layout.addStretch()

        btn = QPushButton("Select Module")
        btn.setObjectName("cardBtn")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(38)
        btn.setStyleSheet("""
            QPushButton { background-color: #e0e0e0; border: 1px solid #808080; border-radius: 0px;
                           font-weight: bold; font-size: 10pt; color: #000000; }
            QPushButton:hover { background-color: #00FFFF; color: black; border-color: #000000; }
        """)
        btn.clicked.connect(callback)
        layout.addWidget(btn)

        return card

    def get_content_rect(self, image):
        """Find the bounding box of non-transparent pixels to crop blank space"""
        if not image.hasAlphaChannel():
            return QRect(0, 0, image.width(), image.height())

        left, top, right, bottom = image.width(), image.height(), 0, 0
        found = False

        # We sample pixels to find the boundaries of the actual icon content
        for y in range(image.height()):
            for x in range(image.width()):
                # Check alpha channel for non-transparent pixels
                if image.pixelColor(x, y).alpha() > 10:
                    left = min(left, x)
                    top = min(top, y)
                    right = max(right, x)
                    bottom = max(bottom, y)
                    found = True

        if not found:
            return QRect()

        return QRect(left, top, right - left + 1, bottom - top + 1)

    def setup_feature_pages(self):
        try:
            # 0. Defect Detection (Production View)
            self.detection_ui = DefectDetectionUI(self)
            self.stacked_widget.addWidget(self.detection_ui.centralWidget())

            # 1. Training
            from training import TrainingUI

            self.training_ui = TrainingUI(self)
            train_widget = self.training_ui.centralWidget()
            if train_widget:
                self.stacked_widget.addWidget(train_widget)

            # 2. Fine-Tuning
            from finetuning import FineTuneUI

            self.finetune_ui = FineTuneUI(self)
            fine_widget = self.finetune_ui.centralWidget()
            if fine_widget:
                self.stacked_widget.addWidget(fine_widget)

            # 3. Settings Page
            from settings_page import SettingsPage

            self.settings_page = SettingsPage(self)
            self.stacked_widget.addWidget(self.settings_page)

        except Exception as e:
            import traceback

            error_msg = f"Error initializing feature pages:\n{traceback.format_exc()}"
            print(error_msg)
            from PyQt5.QtWidgets import QMessageBox  # pyrefly: ignore [missing-import]

            QMessageBox.critical(self, "Initialization Error", error_msg)

    def update_branding_text(self, title):
        html = f"""
        <div style='line-height: 1.1;'>
            <div style='font-family: Segoe UI; font-size: 13pt; font-weight: 800; 
                        color: #1e293b;'>
                {title}
            </div>
            <div style='font-family: Segoe UI; font-size: 7pt; font-weight: 900; 
                        color: #0369a1; letter-spacing: 0.5px; text-transform: uppercase;'>
                TEST ENGINEERING SME
            </div>
        </div>
        """
        self.branding_label.setText(html)

    def prompt_settings(self):
        pwd, ok = QInputDialog.getText(
            self, "Admin Access", "Enter Admin Password:", QLineEdit.Password
        )
        if ok and pwd == "JabilTest12345":
            self.switch_page(4)
        elif ok:
            QMessageBox.warning(self, "Access Denied", "Incorrect password.")

    def check_eng_password(self, page_index):
        # Password protection removed - direct access to engineering modules
        self.switch_page(page_index)

    def switch_page(self, index):
        if index >= self.stacked_widget.count():
            from PyQt5.QtWidgets import QMessageBox  # pyrefly: ignore [missing-import]

            QMessageBox.warning(
                self,
                "Navigation Error",
                f"Cannot switch to page {index}. Only {self.stacked_widget.count()} pages are loaded.\n\nCheck for initialization errors on startup.",
            )
            return
        self.stacked_widget.setCurrentIndex(index)

        # Update button highlighting
        if hasattr(self, "home_btn"):
            self.home_btn.setObjectName("sidebarBtn")
        self.prod_btn.setObjectName("sidebarBtn")
        if hasattr(self, "train_btn"):
            self.train_btn.setObjectName("sidebarBtn")
        if hasattr(self, "finetune_btn"):
            self.finetune_btn.setObjectName("sidebarBtn")
        if hasattr(self, "gil_btn"):
            self.gil_btn.setObjectName("sidebarBtn")
        if hasattr(self, "overview_btn"):
            self.overview_btn.setObjectName("sidebarBtn")
        if hasattr(self, "settings_btn"):
            self.settings_btn.setObjectName("sidebarBtn")

        if index == 0 and hasattr(self, "home_btn"):
            self.home_btn.setObjectName("sidebarBtnActive")
        elif index == 1:
            self.prod_btn.setObjectName("sidebarBtnActive")
        elif index == 2 and hasattr(self, "train_btn"):
            self.train_btn.setObjectName("sidebarBtnActive")
        elif index == 3 and hasattr(self, "finetune_btn"):
            self.finetune_btn.setObjectName("sidebarBtnActive")
        elif index == 4 and hasattr(self, "settings_btn"):
            self.settings_btn.setObjectName("sidebarBtnActive")

        # Refresh styles
        if hasattr(self, "home_btn"):
            self.home_btn.setStyle(self.home_btn.style())
        self.prod_btn.setStyle(self.prod_btn.style())
        if hasattr(self, "train_btn"):
            self.train_btn.setStyle(self.train_btn.style())
        if hasattr(self, "finetune_btn"):
            self.finetune_btn.setStyle(self.finetune_btn.style())
        if hasattr(self, "gil_btn"):
            self.gil_btn.setStyle(self.gil_btn.style())
        if hasattr(self, "overview_btn"):
            self.overview_btn.setStyle(self.overview_btn.style())
        if hasattr(self, "settings_btn"):
            self.settings_btn.setStyle(self.settings_btn.style())

        # Update title based on page
        titles = [
            "AOI AI Yolo Vision",
            "Defect Classification",
            "Model Training",
            "Model Fine-Tuning",
            "Settings",
        ]
        if index < len(titles):
            self.update_branding_text(titles[index])

    def apply_industrial_theme(self):
        # High contrast, flat, blocky testing software look
        bg_color = "#f1f5f9"  # Light blue-grey background matching production
        card_bg = "#ffffff"  # White content cards
        text_color = "#000000"  # Black text
        border_color = "#808080"  # Standard grey borders
        input_bg = "#ffffff"
        sidebar_bg = "#000080"  # Dark Blue sidebar
        sidebar_text = "#ffffff"  # White text on sidebar
        header_bg = "#ffffff"  # White header
        accent_color = "#00FFFF"  # Cyan action color

        self.setStyleSheet(f"""
            QMainWindow {{
                background-color: {bg_color};
            }}
            #contentWidget {{
                background-color: {bg_color};
            }}
            
            QWidget {{
                color: {text_color};
                font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif;
            }}
            
            /* Sidebar Styling */
            #sidebar {{
                background-color: {sidebar_bg};
            }}
            #sidebarBrandLabel {{
                color: #ffffff;
                font-weight: bold;
                font-size: 14pt;
            }}
            #sidebarSearch {{
                background-color: #ffffff;
                border: 1px solid #000000;
                border-radius: 0px;
                padding: 8px;
                color: #000000;
            }}
            #sidebarBtn {{
                text-align: left;
                padding-left: 20px;
                color: {sidebar_text};
                background: transparent;
                border: none;
                font-size: 11pt;
                font-weight: bold;
            }}
            #sidebarBtn:hover {{
                background-color: #0000cd;
            }}
            #sidebarBtnActive {{
                text-align: left;
                padding-left: 20px;
                color: #ffffff;
                background-color: #0000cd;
                border: none;
                border-left: 4px solid #00FFFF;
                font-size: 11pt;
                font-weight: bold;
            }}

            /* Header Styling */
            #headerBar {{
                background-color: {header_bg};
                border-bottom: 2px solid #000000;
            }}
            #headerText {{
                color: #ffffff;
                font-weight: bold;
                font-size: 11pt;
            }}
            
            #heroFrame {{
                background-color: transparent;
                border: none;
            }}

            #featureCard {{
                background-color: {card_bg};
                border: 1px solid {border_color};
                border-radius: 6px;
            }}
            #featureCard:hover {{
                border-color: #000000;
            }}
            
            #cardBtn {{
                background-color: {accent_color};
                color: #000000;
                border: 1px solid #000000;
                border-radius: 4px;
                font-weight: bold;
                font-size: 10pt;
                padding: 10px;
            }}

            /* Control Frame */
            QFrame#controlFrame {{
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
            }}

            /* Standard Widgets */
            QLabel {{
                color: {text_color};
            }}
            
            /* Action Buttons */
            QPushButton {{
                font-weight: bold;
                border-radius: 4px;
            }}

            QPushButton#startButton {{
                background-color: #1d4ed8; color: #ffffff; border: 1px solid #1e40af;
            }}
            QPushButton#startButton:hover {{ background-color: #1e40af; }}
            QPushButton#startButton:disabled {{
                background-color: #cbd5e1; color: #94a3b8; border: 1px solid #cbd5e1;
            }}
            
            QPushButton#stopButton {{
                background-color: #dc2626; color: #ffffff; border: 1px solid #b91c1c;
            }}
            QPushButton#stopButton:hover {{ background-color: #b91c1c; }}
            QPushButton#stopButton:disabled {{
                background-color: #cbd5e1; color: #94a3b8; border: 1px solid #cbd5e1;
            }}
            
            QPushButton#resetButton {{
                background-color: #f1f5f9; color: #475569; border: 1px solid #cbd5e1;
            }}
            QPushButton#resetButton:hover {{ background-color: #e2e8f0; color: #0f172a; }}

            #welcomeLabel {{
                color: #000080;
                margin-bottom: 10px;
                font-weight: bold;
            }}
            #welcomeDesc {{
                color: #000000;
            }}
            #cardTitle {{
                color: #000080;
                font-weight: bold;
            }}
            #cardDesc {{
                color: #000000;
            }}

            QGroupBox {{
                font-weight: bold;
                color: #1e3a8a;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                margin-top: 1.2em;
                padding-top: 12px;
                background-color: #ffffff;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 5px;
                left: 10px;
            }}

            QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
                background-color: {input_bg};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 0px;
                padding: 5px;
                selection-background-color: #000080;
            }}
            QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
                border: 1px solid #000080;
            }}

            QPushButton {{
                background-color: #e0e0e0;
                color: {text_color};
                border: 1px solid #808080;
                border-radius: 0px;
                padding: 8px 15px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: #00FFFF;
                border-color: #000000;
            }}
            QPushButton:pressed {{
                background-color: #000080;
                color: white;
            }}

            QTableWidget, QTreeView, QListView {{
                background-color: {card_bg};
                color: {text_color};
                gridline-color: #808080;
                border: 1px solid #000000;
                border-radius: 0px;
            }}
            QHeaderView::section {{
                background-color: #000080;
                color: #ffffff;
                padding: 8px;
                border: 1px solid #ffffff;
                font-weight: bold;
            }}

            QTabWidget::pane {{
                border: 1px solid #000000;
                border-radius: 0px;
                background-color: {bg_color};
            }}
            QTabBar::tab {{
                background-color: #e0e0e0;
                color: {text_color};
                padding: 8px 15px;
                border: 1px solid #808080;
                border-radius: 0px;
                margin-right: 2px;
            }}
            QTabBar::tab:selected {{
                background-color: {card_bg};
                border: 1px solid #000000;
                border-bottom-color: {card_bg};
                font-weight: bold;
            }}

            QProgressBar {{
                background-color: #e0e0e0;
                border: 1px solid #808080;
                border-radius: 0px;
                text-align: center;
                color: #000000;
                font-weight: bold;
            }}
            QProgressBar::chunk {{
                background-color: #00A859; /* Bright green chunk */
                border-radius: 0px;
            }}

            QCheckBox, QRadioButton {{
                color: {text_color};
                spacing: 8px;
            }}
            QCheckBox::indicator, QRadioButton::indicator {{
                width: 18px;
                height: 18px;
                border: 1px solid #808080;
                border-radius: 0px;
                background-color: {input_bg};
            }}
            QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
                background-color: #000080;
                border-color: #000080;
            }}
            QDialog QLabel, QMessageBox QLabel {{
                color: {text_color};
            }}
            QDialog QPushButton, QMessageBox QPushButton {{
                min-width: 80px;
            }}

            /* Module Specifics */
            #leftHeader {{
                background-color: #ffffff;
            }}
            #rightHeader {{
                background-color: #ffffff; /* White background */
            }}
            #sidebar {{
                background-color: #000080; /* Dark Blue background */
            }}
            #navBtnTop {{
                background-color: transparent;
                color: #ffffff;
                border: none;
                padding: 10px 15px;
                font-size: 14px;
                font-weight: bold;
            }}
            #navBtnTop:hover {{
                background-color: #2563eb;
                border-radius: 5px;
            }}
            #headerBrandLabel {{
                color: #000000;
            }}
            #headerText {{
                color: #ffffff;
                font-weight: bold;
            }}
            #largeStatusCard {{
                background-color: {input_bg};
                border: 2px solid #000080;
                border-radius: 0px;
            }}
            #statCard {{
                background-color: {input_bg};
                border: 1px solid #808080;
                border-radius: 0px;
            }}
            /* Button styles have been moved to child widgets */

            #statusPanel {{
                background-color: {input_bg};
                border: 2px solid #000080;
                border-radius: 0px;
            }}

            /* Scrollbar */
            QScrollBar:vertical {{
                background: {bg_color};
                width: 16px;
            }}
            QScrollBar::handle:vertical {{
                background: #808080;
                border-radius: 0px;
            }}

            QMenu#navMenu {{
                background-color: #ffffff;
                color: #000000;
                border: 1px solid #000000;
                border-radius: 0px;
                padding: 5px;
            }}
            QMenu#navMenu::item {{
                padding: 10px 20px;
            }}
            QMenu#navMenu::item:selected {{
                background-color: #000080;
                color: #ffffff;
            }}
        """)

        # Notify children if they have a theme method
        for i in range(self.stacked_widget.count()):
            child = self.stacked_widget.widget(i)
            if hasattr(child, "apply_theme_from_config"):
                child.apply_theme_from_config()
            elif child.parent() and hasattr(child.parent(), "apply_theme_from_config"):
                child.parent().apply_theme_from_config()
            elif hasattr(child, "update_theme"):
                child.update_theme(False)
            elif hasattr(child, "toggle_theme"):
                if hasattr(child, "is_dark_theme"):
                    child.is_dark_theme = False
                if hasattr(child, "apply_light_theme"):
                    child.apply_light_theme()

    def apply_dark_theme(self):
        # High contrast, clean, modern corporate dark/night mode
        bg_color = "#0b0f19"  # Midnight blue background
        card_bg = "#0f172a"  # Dark blue cards
        text_color = "#f8fafc"  # Near-white text
        border_color = "#1e293b"  # Dark border
        input_bg = "#070a13"
        sidebar_bg = "#0f172a"  # Sidebar matching card bg or darker
        sidebar_text = "#94a3b8"  # Grey sidebar text
        header_bg = (
            "#ffffff"  # Keeping header white per user request for logo visibility
        )
        accent_color = "#38bdf8"  # Cyber-blue cyan action color

        self.setStyleSheet(f"""
            QMainWindow {{
                background-color: {bg_color};
            }}
            #contentWidget {{
                background-color: {bg_color};
            }}
            
            QWidget {{
                color: {text_color};
                font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif;
            }}
            
            /* Sidebar Styling */
            #sidebar {{
                background-color: {sidebar_bg};
                border-right: 1px solid {border_color};
            }}
            #sidebarBrandLabel {{
                color: #ffffff;
                font-weight: bold;
                font-size: 14pt;
            }}
            #sidebarBtn {{
                text-align: left;
                padding-left: 20px;
                color: {sidebar_text};
                background: transparent;
                border: none;
                font-size: 11pt;
                font-weight: bold;
            }}
            #sidebarBtn:hover {{
                color: #ffffff;
                background-color: #1e293b;
            }}
            #sidebarBtnActive {{
                text-align: left;
                padding-left: 20px;
                color: #ffffff;
                background-color: #1e293b;
                border: none;
                border-left: 4px solid {accent_color};
                font-size: 11pt;
                font-weight: bold;
            }}

            /* Header Styling */
            #headerBar {{
                background-color: {header_bg};
                border-bottom: 1px solid {border_color};
            }}
            #headerBrandLabel {{
                color: #0f172a;
            }}
            #toggleSidebarBtn {{
                color: #0f172a;
                background: transparent;
                border: none;
            }}
            #toggleSidebarBtn:hover {{
                background-color: #e2e8f0;
            }}
            
            #heroFrame {{
                background-color: transparent;
                border: none;
            }}

            #featureCard {{
                background-color: {card_bg};
                border: 1px solid {border_color};
                border-radius: 6px;
            }}
            #featureCard:hover {{
                border-color: {accent_color};
            }}
            #cardTitle {{
                color: #ffffff;
                font-weight: bold;
            }}
            #cardDesc {{
                color: #94a3b8;
            }}
            
            #cardBtn {{
                background-color: #1e293b;
                color: #ffffff;
                border: 1px solid {border_color};
                border-radius: 4px;
                font-weight: bold;
                font-size: 10pt;
                padding: 10px;
            }}
            #cardBtn:hover {{
                background-color: {accent_color};
                color: #0b0f19;
            }}

            /* Control Frame */
            QFrame#controlFrame {{
                background-color: #0f172a;
                border: 1px solid #1e293b;
                border-radius: 6px;
            }}

            /* Standard Widgets */
            QLabel {{
                color: {text_color};
            }}
            
            QDialog, QMessageBox, QInputDialog {{
                background-color: {card_bg};
                color: {text_color};
            }}
            QDialog QLabel, QMessageBox QLabel {{
                color: {text_color};
            }}
            QDialog QPushButton, QMessageBox QPushButton {{
                background-color: {input_bg};
                color: {text_color};
                border: 1px solid {border_color};
                min-width: 80px;
                padding: 6px;
            }}
            QDialog QPushButton:hover, QMessageBox QPushButton:hover {{
                background-color: {border_color};
            }}
            
            /* Action Buttons */
            QPushButton {{
                font-weight: bold;
                border-radius: 4px;
            }}
            
            QPushButton#startButton {{
                background-color: #1d4ed8; color: #ffffff; border: 1px solid #1e40af;
            }}
            QPushButton#startButton:hover {{ background-color: #1e40af; }}
            QPushButton#startButton:disabled {{
                background-color: #1e293b; color: #64748b; border: 1px solid #1e293b;
            }}
            
            QPushButton#stopButton {{
                background-color: #dc2626; color: #ffffff; border: 1px solid #b91c1c;
            }}
            QPushButton#stopButton:hover {{ background-color: #b91c1c; }}
            QPushButton#stopButton:disabled {{
                background-color: #1e293b; color: #64748b; border: 1px solid #1e293b;
            }}
            
            QPushButton#resetButton {{
                background-color: #1e293b; color: #94a3b8; border: 1px solid #334155;
            }}
            QPushButton#resetButton:hover {{ background-color: #334155; color: #ffffff; }}

            
            #welcomeLabel {{
                color: #ffffff;
                margin-bottom: 10px;
                font-weight: bold;
            }}
            #welcomeDesc {{
                color: #94a3b8;
            }}

            QGroupBox {{
                font-weight: bold;
                color: #38bdf8;
                border: 1px solid {border_color};
                border-radius: 6px;
                margin-top: 1.2em;
                padding-top: 12px;
                background-color: #0f172a;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 5px;
                left: 10px;
            }}

            QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
                background-color: {input_bg};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 4px;
                padding: 5px;
                selection-background-color: #1e3a8a;
            }}
            
            QListWidget {{
                background-color: {input_bg};
                color: {text_color};
                border: 1px solid {border_color};
            }}
        """)

        # Notify children if they have a theme method
        for i in range(self.stacked_widget.count()):
            child = self.stacked_widget.widget(i)
            if hasattr(child, "apply_theme_from_config"):
                child.apply_theme_from_config()
            elif child.parent() and hasattr(child.parent(), "apply_theme_from_config"):
                child.parent().apply_theme_from_config()
            elif hasattr(child, "update_theme"):
                child.update_theme(True)
            elif hasattr(child, "toggle_theme"):
                if hasattr(child, "is_dark_theme"):
                    child.is_dark_theme = True
                if hasattr(child, "apply_dark_theme"):
                    child.apply_dark_theme()

    def apply_theme_from_config(self):
        import configparser

        config = configparser.ConfigParser()
        config.read("config.ini")
        theme = config.get("Settings", "theme", fallback="Light Mode")

        if theme == "Night Mode":
            self.apply_dark_theme()
        else:
            self.apply_industrial_theme()

    def closeEvent(self, event):
        pwd, ok = QInputDialog.getText(
            self,
            "Confirm Exit",
            "Enter password to close the application:",
            QLineEdit.Password,
        )
        if not ok or pwd != "JabilTest12345":
            if ok:
                QMessageBox.warning(self, "Access Denied", "Incorrect password.")
            event.ignore()
            return

        # Clean up and close
        if hasattr(self, "detection_ui") and hasattr(self.detection_ui, "stop_process"):
            self.detection_ui.stop_process()
        event.accept()


def main():
    try:
        print("Starting Application...")
        if sys.platform.startswith("win"):
            import ctypes

            myappid = "com.yolov8.aivision.pro"
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)

        # High DPI scaling for 150% displays
        if hasattr(Qt, "AA_EnableHighDpiScaling"):
            QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
        if hasattr(Qt, "AA_UseHighDpiPixmaps"):
            QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

        app = QApplication(sys.argv)
        app.setStyle("Fusion")
        app.setFont(QFont("Segoe UI", 10))

        icon_path = resource_path("logo.ico")
        if os.path.exists(icon_path):
            app_icon = QIcon(icon_path)
            app.setWindowIcon(app_icon)

        login_dialog = LoginDialog()
        if login_dialog.exec_() == QDialog.Accepted:
            dashboard = MainDashboard(username=login_dialog.username_input.text())
            dashboard.show()
            sys.exit(app.exec_())
        else:
            sys.exit(0)
    except Exception:
        import traceback

        log_startup_error(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    main()
