# -*- coding: utf-8 -*-
"""
ViTrox Verification Tool Solution (VVTS) - Barcode Automation Module
===================================================================
Automates reading barcode after YOLO defect classification completes and
pastes the barcode directly into the external ViTrox Verification Tool
Solution's 'Barcode :' input field.

Key Features:
1. Multi-source Barcode Extraction:
   - Reads 'vvtsBarcodes.txt' (Native ViTrox format: PanelBarcode & board barcodes)
   - Reads 'barcodes.txt'
   - Reads 'extraBarcode.json' (panel_barcode, board_barcode)
   - Falls back to YOLO processed serial number / manual entry.

2. Smart ViTrox UI Detection & Automation (via pywinauto / Windows API):
   - Locates window matching 'ViTrox Verification Tool Solution.*'
   - Auto-detects whether 'By: Panel' or 'By: Board' radio button is active in ViTrox
     and selects the matching barcode (Panel Barcode vs Board Barcode).
   - Locates the 'Barcode :' edit input field using UIA / Win32 hierarchy.
   - Clears existing text, applies space handling if configured, pastes the new barcode, and optionally sends {ENTER}.
   - Multi-tier fallback (UIA -> Win32 -> Clipboard + Key events) to ensure compatibility
     across various ViTrox versions (MFC, .NET WinForms, WPF).

3. Asynchronous & Safe:
   - Can run in background threads to avoid freezing the main inspection UI.
   - Robust error handling that will never crash the defect detection loop.
"""

import os
import re
import sys
import time
import json
import ctypes
from ctypes import wintypes
import logging
import threading

logger = logging.getLogger("ViTroxAutomation")

# Optional PyWinAuto / PyWin32 imports with graceful fallback
try:
    import pywinauto
    from pywinauto import Application, Desktop
    from pywinauto.keyboard import send_keys
    PYWINAUTO_AVAILABLE = True
except ImportError:
    PYWINAUTO_AVAILABLE = False
    pywinauto = None

try:
    import win32gui
    import win32con
    import win32clipboard
    WIN32_AVAILABLE = True
except ImportError:
    WIN32_AVAILABLE = False

try:
    import win32process
    WIN32PROCESS_AVAILABLE = True
except ImportError:
    WIN32PROCESS_AVAILABLE = False


# =====================================================================
# 1. Barcode Extraction Utilities
# =====================================================================

_PLACEHOLDER_BARCODE_RE = re.compile(
    r"^(?:0|na|n/a|none|null|unknown|barcode\d*(?:[-_]\d+)?)$",
    re.IGNORECASE,
)


def is_placeholder_barcode(value):
    """Return True if value is empty or a known placeholder such as Barcode0 / Barcode0-1."""
    if value is None:
        return True
    cleaned = str(value).strip()
    if not cleaned:
        return True
    return bool(_PLACEHOLDER_BARCODE_RE.match(cleaned))


def extract_folder_barcodes(folder_path):
    """
    Extracts all available barcodes from an inspection folder.
    Prioritizes extraBarcode.json -> barcodes.txt -> vvtsBarcodes.txt and
    filters out placeholder values (e.g. Barcode0, Barcode0-1) whenever
    real serial numbers are available.

    Returns:
        dict: {
            'panel_barcode': str,
            'board_barcodes': list[str],
            'primary_barcode': str,
            'sources_found': list[str]
        }
    """
    result = {
        "panel_barcode": "",
        "board_barcodes": [],
        "primary_barcode": "",
        "sources_found": []
    }

    if not folder_path or not os.path.isdir(folder_path):
        return result

    fallback_panel = ""
    fallback_boards = []

    def _record_panel(val):
        nonlocal fallback_panel
        val = (val or "").strip()
        if not val:
            return
        if not is_placeholder_barcode(val):
            if not result["panel_barcode"]:
                result["panel_barcode"] = val
        elif not fallback_panel:
            fallback_panel = val

    def _record_board(val):
        val = (val or "").strip()
        if not val:
            return
        if not is_placeholder_barcode(val):
            if val not in result["board_barcodes"]:
                result["board_barcodes"].append(val)
        elif val not in fallback_boards:
            fallback_boards.append(val)

    # 1. Try extraBarcode.json first (contains real board/panel serials)
    json_path = os.path.join(folder_path, "extraBarcode.json")
    if os.path.isfile(json_path):
        try:
            with open(json_path, "r", encoding="utf-8", errors="ignore") as f:
                data = json.load(f)
            _record_panel(data.get("panel_barcode"))
            _record_panel(data.get("machine_panel_barcode"))

            boards = data.get("board", [])
            if isinstance(boards, list):
                def _board_sort_key(b):
                    bn = str((b or {}).get("board_number", "")).strip()
                    return (0, int(bn)) if bn.isdigit() else (1, bn)

                for b in sorted(boards, key=_board_sort_key):
                    if not isinstance(b, dict):
                        continue
                    _record_board(b.get("board_barcode"))
                    _record_board(b.get("machine_board_barcode"))
            result["sources_found"].append("extraBarcode.json")
        except Exception as e:
            logger.warning(f"Error reading {json_path}: {e}")

    # 2. Try barcodes.txt second
    barcodes_path = os.path.join(folder_path, "barcodes.txt")
    if os.path.isfile(barcodes_path):
        try:
            with open(barcodes_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    if line.lower().startswith("panel barcode:"):
                        _record_panel(line.split(":", 1)[1])
                    elif "board barcode" in line.lower() and ":" in line:
                        _record_board(line.split(":", 1)[1])
            result["sources_found"].append("barcodes.txt")
        except Exception as e:
            logger.warning(f"Error reading {barcodes_path}: {e}")

    # 3. Try vvtsBarcodes.txt third (often contains Barcode0 placeholders)
    vvts_path = os.path.join(folder_path, "vvtsBarcodes.txt")
    if os.path.isfile(vvts_path):
        try:
            with open(vvts_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    if line.lower().startswith("panelbarcode:"):
                        _record_panel(line.split(":", 1)[1])
                    elif ":" in line:
                        parts = line.split(":", 1)
                        if parts[0].strip().isdigit():
                            _record_board(parts[1])
            result["sources_found"].append("vvtsBarcodes.txt")
        except Exception as e:
            logger.warning(f"Error reading {vvts_path}: {e}")

    # Only fall back to placeholder values if NO real barcodes were found anywhere
    if not result["panel_barcode"] and not result["board_barcodes"]:
        if fallback_panel:
            result["panel_barcode"] = fallback_panel
        if fallback_boards:
            result["board_barcodes"] = fallback_boards

    # Set primary barcode: Panel Barcode takes precedence, else first Board Barcode
    if result["panel_barcode"]:
        result["primary_barcode"] = result["panel_barcode"]
    elif result["board_barcodes"]:
        result["primary_barcode"] = result["board_barcodes"][0]

    return result


def set_clipboard_text(text):
    """Sets the Windows clipboard text safely."""
    if not WIN32_AVAILABLE:
        return False
    try:
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
        win32clipboard.CloseClipboard()
        return True
    except Exception as e:
        logger.warning(f"Failed to set clipboard text: {e}")
        try:
            win32clipboard.CloseClipboard()
        except Exception:
            pass
        return False


# =====================================================================
# 1B. Hardware-Style Windows SendInput Keyboard Helpers
# =====================================================================

_ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

VK_BACK = 0x08
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_CAPITAL = 0x14
VK_SPACE = 0x20
VK_END = 0x23
VK_DELETE = 0x2E
VK_LSHIFT = 0xA0
VK_LCONTROL = 0xA2


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _anonymous_ = ("_union",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("_union", _INPUT_UNION),
    ]


def _get_user32():
    """Returns configured user32 library handle on Windows, else None."""
    if sys.platform != "win32" or not hasattr(ctypes, "windll"):
        return None
    u32 = ctypes.windll.user32
    u32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    u32.MapVirtualKeyW.restype = wintypes.UINT
    u32.VkKeyScanW.argtypes = [wintypes.WCHAR]
    u32.VkKeyScanW.restype = ctypes.c_short
    u32.GetKeyState.argtypes = [ctypes.c_int]
    u32.GetKeyState.restype = ctypes.c_short
    u32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    u32.SendInput.restype = wintypes.UINT
    return u32


def _build_vk_events(vk, down=True, up=True):
    """Builds Win32 KEYBDINPUT events for a virtual key with hardware scan code."""
    u32 = _get_user32()
    scan = u32.MapVirtualKeyW(vk, 0) if u32 is not None else 0
    base_flags = KEYEVENTF_EXTENDEDKEY if (0x21 <= vk <= 0x2E or 0x5B <= vk <= 0x5D) else 0
    events = []
    if down:
        inp = _INPUT()
        inp.type = INPUT_KEYBOARD
        inp.ki.wVk = vk
        inp.ki.wScan = scan
        inp.ki.dwFlags = base_flags
        events.append(inp)
    if up:
        inp = _INPUT()
        inp.type = INPUT_KEYBOARD
        inp.ki.wVk = vk
        inp.ki.wScan = scan
        inp.ki.dwFlags = base_flags | KEYEVENTF_KEYUP
        events.append(inp)
    return events


def _send_input_events(events):
    """Dispatches a list of _INPUT structs via Win32 SendInput."""
    if not events:
        return True
    u32 = _get_user32()
    if u32 is None:
        return False
    arr = (_INPUT * len(events))(*events)
    sent = u32.SendInput(len(events), arr, ctypes.sizeof(_INPUT))
    return sent == len(events)


def send_vk_key(vk):
    """Sends a single virtual key press and release via SendInput."""
    return _send_input_events(_build_vk_events(vk, down=True, up=True))


def send_ctrl_key(vk):
    """Sends Ctrl+<vk> (e.g., Ctrl+A, Ctrl+V) via SendInput."""
    events = []
    events.extend(_build_vk_events(VK_LCONTROL, down=True, up=False))
    events.extend(_build_vk_events(vk, down=True, up=True))
    events.extend(_build_vk_events(VK_LCONTROL, down=False, up=True))
    return _send_input_events(events)


def _map_char_to_vk(ch, caps_on=False):
    """Maps a character to (vk, need_shift) via VkKeyScanW, or (None, False) for Unicode fallback."""
    u32 = _get_user32()
    if u32 is None:
        return None, False
    vk_res = u32.VkKeyScanW(ch)
    if vk_res == -1:
        return None, False
    vk = vk_res & 0xFF
    shift_flags = (vk_res >> 8) & 0xFF
    if vk == 0xFF or (shift_flags & ~1) != 0:
        return None, False
    need_shift = bool(shift_flags & 1)
    if ch.isalpha() and caps_on:
        need_shift = not need_shift
    return vk, need_shift


def type_text_like_keyboard(text, char_delay=0.012):
    """
    Types text character-by-character using hardware-style SendInput events
    (VkKeyScanW + MapVirtualKeyW + Shift), matching manual/scanner input.
    """
    u32 = _get_user32()
    if u32 is None:
        return False
    caps_on = bool(u32.GetKeyState(VK_CAPITAL) & 1)
    all_ok = True
    for ch in text:
        vk, need_shift = _map_char_to_vk(ch, caps_on=caps_on)
        events = []
        if vk is not None:
            if need_shift:
                events.extend(_build_vk_events(VK_LSHIFT, down=True, up=False))
            events.extend(_build_vk_events(vk, down=True, up=True))
            if need_shift:
                events.extend(_build_vk_events(VK_LSHIFT, down=False, up=True))
        else:
            for flags in (KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP):
                inp = _INPUT()
                inp.type = INPUT_KEYBOARD
                inp.ki.wVk = 0
                inp.ki.wScan = ord(ch)
                inp.ki.dwFlags = flags
                events.append(inp)

        if not _send_input_events(events):
            all_ok = False
        if char_delay and char_delay > 0:
            time.sleep(char_delay)
    return all_ok


# =====================================================================
# 2. ViTrox Verification Tool Automation Engine
# =====================================================================

class ViTroxAutomation:
    """
    Automates barcode input into the ViTrox Verification Tool Solution window.
    """

    DEFAULT_WINDOW_TITLE = "ViTrox Verification Tool Solution"

    def __init__(
        self,
        window_title=DEFAULT_WINDOW_TITLE,
        barcode_mode="Auto",       # 'Auto', 'Panel', 'Board'
        press_enter=True,
        space_handling="none",     # 'none' (do nothing), 'underscore' (replace ' ' with '_')
        log_callback=None
    ):
        self.window_title = window_title
        self.barcode_mode = barcode_mode
        self.press_enter = press_enter
        self.space_handling = space_handling
        self.log_callback = log_callback or self._default_log

    def _log(self, message):
        logger.info(message)
        if self.log_callback:
            try:
                self.log_callback(f"[ViTrox Automation] {message}")
            except Exception:
                pass

    def _default_log(self, message):
        print(message)

    # -----------------------------------------------------------------
    # Window Finding
    # -----------------------------------------------------------------

    def find_vitrox_window(self):
        """
        Locates the ViTrox window using pywinauto or Win32 API.
        Returns:
            dict or None: {
                'window': pywinauto WindowSpecification or hwnd,
                'backend': 'uia' | 'win32' | 'raw_hwnd',
                'title': str,
                'hwnd': int
            }
        """
        # Strategy 1: PyWinAuto UIA Desktop Search
        if PYWINAUTO_AVAILABLE:
            try:
                desktop = Desktop(backend="uia")
                pattern = re.compile(f".*{re.escape(self.window_title)}.*", re.IGNORECASE)
                for w in desktop.windows():
                    try:
                        title = w.window_text()
                        if pattern.search(title):
                            return {
                                "window": w,
                                "backend": "uia",
                                "title": title,
                                "hwnd": w.handle
                            }
                    except Exception:
                        continue
            except Exception as e:
                logger.debug(f"UIA Desktop search error: {e}")

            # Strategy 2: PyWinAuto Win32 Backend Search
            try:
                desktop_win32 = Desktop(backend="win32")
                pattern = re.compile(f".*{re.escape(self.window_title)}.*", re.IGNORECASE)
                for w in desktop_win32.windows():
                    try:
                        title = w.window_text()
                        if pattern.search(title):
                            return {
                                "window": w,
                                "backend": "win32",
                                "title": title,
                                "hwnd": w.handle
                            }
                    except Exception:
                        continue
            except Exception as e:
                logger.debug(f"Win32 Desktop search error: {e}")

        # Strategy 3: Native Win32 EnumWindows
        if WIN32_AVAILABLE:
            found = []
            pattern = re.compile(f".*{re.escape(self.window_title)}.*", re.IGNORECASE)

            def enum_cb(hwnd, extra):
                if win32gui.IsWindowVisible(hwnd):
                    text = win32gui.GetWindowText(hwnd)
                    if text and pattern.search(text):
                        found.append((hwnd, text))

            try:
                win32gui.EnumWindows(enum_cb, None)
                if found:
                    hwnd, title = found[0]
                    # If pywinauto is available, wrap the hwnd
                    win_spec = None
                    if PYWINAUTO_AVAILABLE:
                        try:
                            app = Application(backend="uia").connect(handle=hwnd)
                            win_spec = app.window(handle=hwnd)
                        except Exception:
                            try:
                                app = Application(backend="win32").connect(handle=hwnd)
                                win_spec = app.window(handle=hwnd)
                            except Exception:
                                pass

                    return {
                        "window": win_spec or hwnd,
                        "backend": "uia" if win_spec else "raw_hwnd",
                        "title": title,
                        "hwnd": hwnd
                    }
            except Exception as e:
                logger.debug(f"Win32 EnumWindows error: {e}")

        return None

    # -----------------------------------------------------------------
    # ViTrox Active Mode Detection (Panel vs Board)
    # -----------------------------------------------------------------

    @staticmethod
    def _is_control_checked_or_selected(ctrl):
        """
        Checks whether a RadioButton or CheckBox is checked/selected across
        both UIA (is_selected / get_toggle_state / iface_selection_item / legacy_properties)
        and Win32 (is_checked / get_check_state).
        """
        if ctrl is None:
            return None

        saw_bool = False
        for attr in ("is_selected", "is_checked"):
            fn = getattr(ctrl, attr, None)
            if callable(fn):
                try:
                    if fn():
                        return True
                    saw_bool = True
                except Exception:
                    pass

        for attr in ("get_toggle_state", "get_check_state"):
            fn = getattr(ctrl, attr, None)
            if callable(fn):
                try:
                    if fn() == 1:
                        return True
                    saw_bool = True
                except Exception:
                    pass

        sel_iface = getattr(ctrl, "iface_selection_item", None)
        if sel_iface is not None:
            try:
                if bool(sel_iface.CurrentIsSelected):
                    return True
                saw_bool = True
            except Exception:
                pass

        legacy_fn = getattr(ctrl, "legacy_properties", None)
        if callable(legacy_fn):
            try:
                props = legacy_fn() or {}
                state = int(props.get("State", 0))
                if state & 0x10:  # STATE_SYSTEM_CHECKED
                    return True
                saw_bool = True
            except Exception:
                pass

        return False if saw_bool else None

    @staticmethod
    def _clean_control_title(ctrl):
        """Returns normalized text/name of a pywinauto control."""
        try:
            txt = ctrl.window_text() or ""
        except Exception:
            txt = ""
        if not txt:
            try:
                txt = getattr(ctrl.element_info, "name", "") or ""
            except Exception:
                txt = ""
        return txt.replace("&", "").strip()

    def detect_active_mode(self, win_info):
        """
        Detects whether 'Panel' or 'Board' is currently active in ViTrox,
        also accounting for 'Open Panel Using Board Barcode'.
        Returns 'Panel' or 'Board' (defaults to 'Panel' if undetermined).
        """
        backend = win_info.get("backend")
        if not PYWINAUTO_AVAILABLE or backend not in ("uia", "win32"):
            self._log("Mode detection unavailable for current backend; defaulting to 'Panel'.")
            return "Panel"

        win = win_info["window"]
        panel_rb = None
        board_rb = None
        open_board_chk = None

        try:
            if backend == "uia":
                for rb in win.descendants(control_type="RadioButton"):
                    title = self._clean_control_title(rb).lower()
                    if title == "board" and board_rb is None:
                        board_rb = rb
                    elif title == "panel" and panel_rb is None:
                        panel_rb = rb
                    elif "open panel" in title and "board barcode" in title and open_board_chk is None:
                        open_board_chk = rb

                if open_board_chk is None:
                    for chk in win.descendants(control_type="CheckBox"):
                        title = self._clean_control_title(chk).lower()
                        if "open panel" in title and "board barcode" in title:
                            open_board_chk = chk
                            break
            else:
                for btn in win.descendants(class_name="Button"):
                    title = self._clean_control_title(btn).lower()
                    if title == "board" and board_rb is None:
                        board_rb = btn
                    elif title == "panel" and panel_rb is None:
                        panel_rb = btn
                    elif "open panel" in title and "board barcode" in title and open_board_chk is None:
                        open_board_chk = btn
        except Exception as e:
            logger.debug(f"Descendants lookup failed during mode detection: {e}")

        # Fallback targeted child_window lookup if descendants didn't match
        if backend == "uia":
            if board_rb is None:
                try:
                    cand = win.child_window(title_re=r"^\s*&?Board\s*$", control_type="RadioButton")
                    if cand.exists(timeout=0.4):
                        board_rb = cand
                except Exception:
                    pass
            if panel_rb is None:
                try:
                    cand = win.child_window(title_re=r"^\s*&?Panel\s*$", control_type="RadioButton")
                    if cand.exists(timeout=0.4):
                        panel_rb = cand
                except Exception:
                    pass
            if open_board_chk is None:
                try:
                    cand = win.child_window(
                        title_re=r".*Open Panel.*Board Barcode.*",
                        control_type="RadioButton",
                    )
                    if cand.exists(timeout=0.4):
                        open_board_chk = cand
                except Exception:
                    pass

        open_board_state = self._is_control_checked_or_selected(open_board_chk)
        board_state = self._is_control_checked_or_selected(board_rb)
        panel_state = self._is_control_checked_or_selected(panel_rb)
        self._log(
            f"ViTrox control states | Panel={panel_state}, Board={board_state}, "
            f"OpenPanelByBoard={open_board_state}"
        )

        # If 'Open Panel Using Board Barcode' is selected, ViTrox expects a Board barcode
        if open_board_state is True:
            self._log("ViTrox 'Open Panel Using Board Barcode' is selected -> using Board barcode")
            return "Board"

        if board_state is True:
            self._log("ViTrox RadioButton 'Board' is selected.")
            return "Board"

        if panel_state is True:
            self._log("ViTrox RadioButton 'Panel' is selected.")
            return "Panel"

        self._log("Could not confirm Panel/Board radio state; defaulting to 'Panel'.")
        return "Panel"

    # -----------------------------------------------------------------
    # Barcode Selection based on mode
    # -----------------------------------------------------------------

    def select_barcode_to_paste(self, barcode_data, active_mode="Panel"):
        """
        Determines which barcode string to paste based on barcode_mode setting
        and the active UI mode.
        """
        if isinstance(barcode_data, str):
            return barcode_data.strip()

        if not isinstance(barcode_data, dict):
            return ""

        panel_bc = barcode_data.get("panel_barcode", "").strip()
        board_bcs = barcode_data.get("board_barcodes", [])
        first_board_bc = board_bcs[0].strip() if board_bcs else ""
        primary_bc = barcode_data.get("primary_barcode", "").strip()

        mode = (self.barcode_mode or "Auto").upper()

        if mode == "PANEL":
            return panel_bc or primary_bc or first_board_bc
        elif mode == "BOARD":
            return first_board_bc or primary_bc or panel_bc
        else:  # AUTO
            if active_mode.upper() == "BOARD" and first_board_bc:
                return first_board_bc
            return panel_bc or primary_bc or first_board_bc

    def format_barcode(self, barcode):
        """Applies configured space handling to a selected barcode before pasting."""
        cleaned = (barcode or "").strip()
        if not cleaned:
            return ""
        handling = (self.space_handling or "none").strip().lower()
        if handling in ("underscore", "replace_underscore", "replace_with_underscore", "_"):
            return cleaned.replace(" ", "_")
        return cleaned

    # -----------------------------------------------------------------
    # Barcode Input Control Locator
    # -----------------------------------------------------------------

    def find_barcode_edit_control(self, win_info):
        """
        Finds the 'Barcode :' Edit control in the ViTrox UI.
        Returns:
            pywinauto control specification or hwnd
        """
        win = win_info["window"]
        backend = win_info["backend"]

        if PYWINAUTO_AVAILABLE and backend in ("uia", "win32"):
            # 1. Search descendants by auto_id, name, or title matching 'barcode'
            try:
                for edit in win.descendants(control_type="Edit"):
                    try:
                        name = (getattr(edit.element_info, "name", "") or "").lower()
                        auto_id = (getattr(edit.element_info, "automation_id", "") or "").lower()
                        if "barcode" in name or "barcode" in auto_id:
                            return edit
                    except Exception:
                        continue
            except Exception:
                pass

            # 2. Search for the label 'Barcode :' anywhere in window, and find Edit control nearest to it
            try:
                label = win.child_window(title_re=r"Barcode\s*:", control_type="Text")
                if label.exists(timeout=0.8):
                    lbl_rect = label.rectangle()
                    all_edits = win.descendants(control_type="Edit")
                    best_edit = None
                    best_dist = 9999
                    for edit in all_edits:
                        try:
                            e_rect = edit.rectangle()
                            min_d = min(abs(e_rect.top - lbl_rect.top), abs(e_rect.top - lbl_rect.bottom))
                            if min_d < 60 and min_d < best_dist:
                                best_dist = min_d
                                best_edit = edit
                        except Exception:
                            continue
                    if best_edit is not None:
                        return best_edit
            except Exception:
                pass

            # 3. Look inside 'Board Details' container
            try:
                group = win.child_window(title_re=r".*Board Details.*")
                if group.exists(timeout=0.8):
                    edits = group.descendants(control_type="Edit")
                    if edits:
                        return edits[0]
            except Exception:
                pass

            # 4. If all else fails, look at all visible single-line Edit controls on the right half
            try:
                all_edits = win.descendants(control_type="Edit")
                visible_edits = [e for e in all_edits if e.is_visible()]
                if len(visible_edits) == 1:
                    return visible_edits[0]
                elif len(visible_edits) > 1:
                    w_rect = win.rectangle()
                    mid_x = w_rect.left + (w_rect.width() * 0.5)
                    right_edits = [
                        e for e in visible_edits 
                        if e.rectangle().left > mid_x and e.rectangle().height() < 80
                    ]
                    if right_edits:
                        return right_edits[0]
            except Exception:
                pass

        # Native Win32 child search fallback
        if WIN32_AVAILABLE:
            hwnd_parent = win_info["hwnd"]
            found_edits = []

            def enum_child_cb(hwnd_child, extra):
                if win32gui.IsWindowVisible(hwnd_child):
                    cls_name = win32gui.GetClassName(hwnd_child)
                    if cls_name.lower() in ("edit", "richedit", "richedit20w", "windowsforms10.edit"):
                        rect = win32gui.GetWindowRect(hwnd_child)
                        found_edits.append((hwnd_child, rect))

            try:
                win32gui.EnumChildWindows(hwnd_parent, enum_child_cb, None)
                if found_edits:
                    # Pick the edit in the right pane
                    p_rect = win32gui.GetWindowRect(hwnd_parent)
                    mid_x = p_rect[0] + (p_rect[2] - p_rect[0]) * 0.5
                    for h, r in found_edits:
                        if r[0] > mid_x:
                            return h
                    return found_edits[0][0]
            except Exception as e:
                logger.debug(f"Win32 child search error: {e}")

        return None

    # -----------------------------------------------------------------
    # Main Paste Execution, Verification & Error Recovery
    # -----------------------------------------------------------------

    _ERROR_PHRASES = (
        "panel/board not found",
        "board not found",
        "panel not found",
        "not found",
        "no record",
        "invalid barcode",
        "cannot find",
    )

    def _get_alternate_barcode(self, barcode_data, used_barcode):
        """
        In Auto mode, returns the other non-placeholder candidate (board <-> panel),
        or a space/underscore variant when space_handling is 'none', to retry if
        ViTrox rejects the first barcode with 'not found'.
        """
        used = (used_barcode or "").strip()

        if isinstance(barcode_data, dict):
            panel_bc = (barcode_data.get("panel_barcode") or "").strip()
            board_bcs = barcode_data.get("board_barcodes") or []
            first_board_bc = board_bcs[0].strip() if board_bcs else ""

            if used == panel_bc and first_board_bc and first_board_bc != used and not is_placeholder_barcode(first_board_bc):
                return first_board_bc
            if used == first_board_bc and panel_bc and panel_bc != used and not is_placeholder_barcode(panel_bc):
                return panel_bc

        if (self.space_handling or "none").strip().lower() == "none" and used:
            if " " in used:
                return used.replace(" ", "_")
            if "_" in used:
                return used.replace("_", " ")
        return ""

    @staticmethod
    def _focus_edit_control(edit_ctrl):
        """Brings keyboard focus directly to the Barcode edit control."""
        if edit_ctrl is None:
            return
        if isinstance(edit_ctrl, int):
            if WIN32_AVAILABLE:
                try:
                    win32gui.SetFocus(edit_ctrl)
                except Exception:
                    pass
            return
        for method_name in ("click_input", "set_focus"):
            fn = getattr(edit_ctrl, method_name, None)
            if callable(fn):
                try:
                    fn()
                    return
                except Exception:
                    continue

    @staticmethod
    def _read_edit_control_text(edit_ctrl):
        """Attempts to read back current text from the Barcode edit control."""
        if edit_ctrl is None:
            return None
        if isinstance(edit_ctrl, int):
            if WIN32_AVAILABLE:
                try:
                    return win32gui.GetWindowText(edit_ctrl)
                except Exception:
                    return None
            return None
        for method_name in ("get_value", "window_text"):
            fn = getattr(edit_ctrl, method_name, None)
            if callable(fn):
                try:
                    val = fn()
                    if val is not None:
                        return str(val)
                except Exception:
                    continue
        return None

    def _bring_window_to_foreground(self, win_info):
        """Restores (if minimized) and brings the ViTrox window to the foreground."""
        hwnd = win_info.get("hwnd")
        win = win_info.get("window")
        if WIN32_AVAILABLE and hwnd:
            try:
                if win32gui.IsIconic(hwnd):
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                    time.sleep(0.1)
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                pass
        if win is not None and not isinstance(win, int) and hasattr(win, "set_focus"):
            try:
                win.set_focus()
            except Exception:
                pass
        time.sleep(0.1)

    def _clear_focused_edit_box(self, edit_ctrl):
        """Clears the currently focused Barcode edit box using real keystrokes."""
        send_ctrl_key(ord("A"))
        time.sleep(0.03)
        send_vk_key(VK_BACK)
        send_vk_key(VK_DELETE)
        time.sleep(0.03)

        remaining = self._read_edit_control_text(edit_ctrl)
        if remaining:
            send_vk_key(VK_END)
            for _ in range(min(len(remaining) + 2, 66)):
                send_vk_key(VK_BACK)
                time.sleep(0.004)

    def _enter_and_submit_barcode(self, win_info, edit_ctrl, barcode_to_paste):
        """
        Brings ViTrox to the foreground, focuses the Barcode input box,
        enters barcode_to_paste via hardware-style keystrokes, verifies the text,
        and submits via {ENTER} if configured.
        """
        self._bring_window_to_foreground(win_info)
        pasted = False

        # Attempt 1 (Primary): Focus + Hardware-style keyboard typing (matches manual/scanner input)
        if edit_ctrl is not None:
            try:
                self._focus_edit_control(edit_ctrl)
                time.sleep(0.08)
                self._clear_focused_edit_box(edit_ctrl)
                time.sleep(0.05)

                if type_text_like_keyboard(barcode_to_paste, char_delay=0.012):
                    time.sleep(0.08)
                    current_val = self._read_edit_control_text(edit_ctrl)
                    if current_val is None or current_val.strip() == barcode_to_paste:
                        pasted = True
                        self._log(
                            f"Barcode typed via hardware keyboard simulation (verified='{barcode_to_paste}')."
                        )
                    else:
                        self._log(
                            f"Hardware typing verification mismatch: expected '{barcode_to_paste}', got '{current_val}'"
                        )
            except Exception as e:
                logger.debug(f"Hardware keyboard typing failed: {e}")

        # Attempt 2 (Fallback): Focused Clipboard Paste + Space/BackSpace keystroke nudge
        if not pasted and edit_ctrl is not None:
            try:
                self._focus_edit_control(edit_ctrl)
                time.sleep(0.08)
                self._clear_focused_edit_box(edit_ctrl)
                time.sleep(0.05)

                if set_clipboard_text(barcode_to_paste) and send_ctrl_key(ord("V")):
                    time.sleep(0.06)
                    send_vk_key(VK_SPACE)
                    send_vk_key(VK_BACK)
                    time.sleep(0.06)
                    current_val = self._read_edit_control_text(edit_ctrl)
                    if current_val is None or current_val.strip() == barcode_to_paste:
                        pasted = True
                        self._log("Barcode pasted via focused Ctrl+V + keystroke nudge.")
                    else:
                        logger.debug(
                            f"Clipboard paste verification mismatch: expected '{barcode_to_paste}', got '{current_val}'"
                        )
            except Exception as e:
                logger.debug(f"Focused clipboard paste failed: {e}")

        # Attempt 3 (Fallback): Direct set_edit_text / WM_SETTEXT + re-focus + Space/BackSpace nudge
        if not pasted and edit_ctrl is not None:
            try:
                if not isinstance(edit_ctrl, int) and hasattr(edit_ctrl, "set_edit_text"):
                    edit_ctrl.set_edit_text(barcode_to_paste)
                    self._focus_edit_control(edit_ctrl)
                    send_vk_key(VK_END)
                    send_vk_key(VK_SPACE)
                    send_vk_key(VK_BACK)
                    pasted = True
                    self._log("Barcode set via direct control text setting & nudged.")
                elif isinstance(edit_ctrl, int) and WIN32_AVAILABLE:
                    win32gui.SetFocus(edit_ctrl)
                    win32gui.SendMessage(edit_ctrl, win32con.WM_SETTEXT, 0, barcode_to_paste)
                    send_vk_key(VK_END)
                    send_vk_key(VK_SPACE)
                    send_vk_key(VK_BACK)
                    pasted = True
                    self._log("Barcode set via Win32 WM_SETTEXT & nudged.")
                elif PYWINAUTO_AVAILABLE:
                    self._focus_edit_control(edit_ctrl)
                    send_keys("^a{BACKSPACE}")
                    send_keys(barcode_to_paste, with_spaces=True)
                    pasted = True
                    self._log("Barcode typed into input control via pywinauto.")
            except Exception as e:
                logger.debug(f"Direct set_edit_text / WM_SETTEXT failed: {e}")

        # Attempt 4: Relative coordinate click fallback if control couldn't be resolved
        if not pasted:
            try:
                self._log("Using window-relative coordinate fallback to locate Barcode input...")
                if WIN32_AVAILABLE:
                    hwnd = win_info["hwnd"]
                    rect = win32gui.GetWindowRect(hwnd)
                    w = rect[2] - rect[0]
                    h = rect[3] - rect[1]
                    # Barcode box in VVTS is approximately at x=78%, y=59%
                    target_x = int(rect[0] + w * 0.78)
                    target_y = int(rect[1] + h * 0.59)

                    if PYWINAUTO_AVAILABLE:
                        pywinauto.mouse.click(coords=(target_x, target_y))
                        time.sleep(0.1)
                        send_ctrl_key(ord("A"))
                        time.sleep(0.03)
                        send_vk_key(VK_BACK)
                        send_vk_key(VK_DELETE)
                        time.sleep(0.05)
                        pasted = type_text_like_keyboard(barcode_to_paste, char_delay=0.012)
                        if pasted:
                            self._log(
                                f"Barcode typed via coordinate click at ({target_x}, {target_y})."
                            )
            except Exception as e:
                logger.debug(f"Coordinate fallback failed: {e}")

        if not pasted:
            return False

        time.sleep(0.12)

        # Send Enter key if configured (prefer real hardware VK_RETURN)
        if self.press_enter:
            try:
                if send_vk_key(VK_RETURN):
                    self._log("Sent hardware {ENTER} key to Barcode input.")
                elif edit_ctrl is not None and not isinstance(edit_ctrl, int) and hasattr(edit_ctrl, "type_keys"):
                    edit_ctrl.type_keys("{ENTER}")
                    self._log("Sent {ENTER} key to Barcode input.")
                elif PYWINAUTO_AVAILABLE:
                    send_keys("{ENTER}")
                    self._log("Sent {ENTER} key.")
                elif WIN32_AVAILABLE:
                    target_hwnd = edit_ctrl if isinstance(edit_ctrl, int) else win_info["hwnd"]
                    win32gui.SendMessage(target_hwnd, win32con.WM_KEYDOWN, win32con.VK_RETURN, 0)
                    win32gui.SendMessage(target_hwnd, win32con.WM_KEYUP, win32con.VK_RETURN, 0)
            except Exception as e:
                logger.debug(f"Failed to send Enter: {e}")

        return True

    def _collect_dialog_text(self, dlg_spec_or_hwnd):
        """Extracts visible title and child label text from a popup dialog."""
        texts = []
        if isinstance(dlg_spec_or_hwnd, int):
            if not WIN32_AVAILABLE:
                return ""
            try:
                t = win32gui.GetWindowText(dlg_spec_or_hwnd)
                if t:
                    texts.append(t.strip())
                def _child_cb(h_child, _):
                    if win32gui.IsWindowVisible(h_child):
                        ct = win32gui.GetWindowText(h_child)
                        if ct:
                            texts.append(ct.strip())
                win32gui.EnumChildWindows(dlg_spec_or_hwnd, _child_cb, None)
            except Exception:
                pass
            return " | ".join(dict.fromkeys(t for t in texts if t))

        try:
            t = dlg_spec_or_hwnd.window_text()
            if t:
                texts.append(t.strip())
        except Exception:
            pass
        try:
            for ctrl in dlg_spec_or_hwnd.descendants():
                try:
                    ct = ctrl.window_text()
                    if not ct:
                        ct = getattr(ctrl.element_info, "name", "") or ""
                    ct = str(ct).strip()
                    if ct:
                        texts.append(ct)
                except Exception:
                    continue
        except Exception:
            pass
        return " | ".join(dict.fromkeys(t for t in texts if t))

    def _detect_vitrox_error_dialog(self, win_info, timeout=0.8):
        """
        Polls briefly after submitting a barcode to detect ViTrox modal/popup
        error dialogs such as 'Panel/Board not found'.
        Returns:
            tuple: (found_error: bool, dlg_info: dict or None, matched_text: str)
        """
        main_hwnd = win_info.get("hwnd")
        target_pid = None
        if WIN32_AVAILABLE and WIN32PROCESS_AVAILABLE and main_hwnd:
            try:
                _, target_pid = win32process.GetWindowThreadProcessId(main_hwnd)
            except Exception:
                target_pid = None

        deadline = time.time() + max(0.0, timeout)
        while True:
            candidates = []

            # 1. Check Win32 visible top-level dialogs belonging to the same PID
            if WIN32_AVAILABLE and WIN32PROCESS_AVAILABLE and target_pid:
                def _enum_top(hwnd, _):
                    if hwnd == main_hwnd or not win32gui.IsWindowVisible(hwnd):
                        return
                    try:
                        _, pid = win32process.GetWindowThreadProcessId(hwnd)
                        if pid == target_pid:
                            candidates.append(("hwnd", hwnd))
                    except Exception:
                        pass
                try:
                    win32gui.EnumWindows(_enum_top, None)
                except Exception:
                    pass

            # 2. Also check child popup windows inside the main pywinauto window
            win = win_info.get("window")
            if PYWINAUTO_AVAILABLE and win is not None and not isinstance(win, int):
                try:
                    for sub in win.descendants(control_type="Window"):
                        try:
                            sh = getattr(sub, "handle", None)
                            if sh and sh != main_hwnd:
                                candidates.append(("uia", sub))
                        except Exception:
                            continue
                except Exception:
                    pass

            for kind, target in candidates:
                text = self._collect_dialog_text(target)
                low = text.lower()
                if any(phrase in low for phrase in self._ERROR_PHRASES):
                    dlg_info = {
                        "kind": kind,
                        "target": target,
                        "hwnd": target if kind == "hwnd" else getattr(target, "handle", None),
                    }
                    return True, dlg_info, text

            if time.time() >= deadline:
                break
            time.sleep(0.15)

        return False, None, ""

    def _dismiss_dialog(self, dlg_info):
        """Dismisses a ViTrox popup dialog by clicking OK/Close or sending Enter/Escape."""
        if not dlg_info:
            return
        target = dlg_info.get("target")
        hwnd = dlg_info.get("hwnd")

        if PYWINAUTO_AVAILABLE and hwnd:
            try:
                app = Application(backend="uia").connect(handle=hwnd)
                dlg_win = app.window(handle=hwnd)
                for btn_re in (r"^\s*&?OK\s*$", r"^\s*&?Ok\s*$", r"^\s*&?Close\s*$"):
                    try:
                        btn = dlg_win.child_window(title_re=btn_re, control_type="Button")
                        if btn.exists(timeout=0.3):
                            btn.click_input()
                            return
                    except Exception:
                        continue
            except Exception:
                pass

        if WIN32_AVAILABLE and hwnd:
            try:
                win32gui.SetForegroundWindow(hwnd)
                time.sleep(0.05)
                if PYWINAUTO_AVAILABLE:
                    send_keys("{ENTER}")
                else:
                    win32gui.SendMessage(hwnd, win32con.WM_KEYDOWN, win32con.VK_RETURN, 0)
                    win32gui.SendMessage(hwnd, win32con.WM_KEYUP, win32con.VK_RETURN, 0)
                return
            except Exception:
                pass

        if target is not None and hasattr(target, "type_keys"):
            try:
                target.type_keys("{ENTER}")
            except Exception:
                pass

    def paste_barcode(self, barcode_data):
        """
        Executes the automation:
        1. Finds ViTrox window.
        2. Detects Panel/Board active mode.
        3. Selects appropriate barcode and applies space handling.
        4. Locates the Barcode input box.
        5. Enters the barcode and submits.
        6. Checks for ViTrox 'not found' error popups and retries with alternate barcode in Auto mode.

        Args:
            barcode_data (str or dict): Single barcode or dict from extract_folder_barcodes()

        Returns:
            tuple: (success: bool, message: str)
        """
        self._log(f"Searching for '{self.window_title}' window...")
        win_info = self.find_vitrox_window()

        if not win_info:
            msg = f"ViTrox window matching '{self.window_title}' not found. Make sure ViTrox Verification Tool is open."
            self._log(msg)
            return False, msg

        self._log(f"Connected to ViTrox window: '{win_info['title']}'")

        # Detect active mode (Panel vs Board)
        active_mode = self.detect_active_mode(win_info)
        self._log(f"ViTrox verification mode detected: {active_mode}")

        if isinstance(barcode_data, dict):
            p_bc = (barcode_data.get("panel_barcode") or "").strip()
            b_bcs = barcode_data.get("board_barcodes") or []
            first_b = b_bcs[0].strip() if b_bcs else ""
            self._log(
                f"Barcode candidates | panel='{p_bc}', first_board='{first_b}', "
                f"setting_mode='{self.barcode_mode}'"
            )
            if active_mode.upper() == "PANEL" and not p_bc and first_b:
                self._log(
                    f"Panel barcode was missing/placeholder (e.g. Barcode0); falling back to board barcode '{first_b}'."
                )

        # Select barcode and apply space handling
        raw_barcode = self.select_barcode_to_paste(barcode_data, active_mode)
        if not raw_barcode:
            msg = "No barcode available to paste."
            self._log(msg)
            return False, msg

        barcode_to_paste = self.format_barcode(raw_barcode)
        if barcode_to_paste != raw_barcode:
            self._log(
                f"Applied space handling ({self.space_handling}): '{raw_barcode}' -> '{barcode_to_paste}'"
            )

        self._log(f"Preparing to paste barcode: '{barcode_to_paste}'")

        # Locate Barcode Edit control & submit
        edit_ctrl = self.find_barcode_edit_control(win_info)
        if not self._enter_and_submit_barcode(win_info, edit_ctrl, barcode_to_paste):
            msg = f"Failed to input barcode into '{win_info['title']}'."
            self._log(msg)
            return False, msg

        # Verify ViTrox did not reject the barcode with a 'not found' popup
        has_err, dlg_info, err_text = self._detect_vitrox_error_dialog(win_info, timeout=1.2)
        if has_err:
            self._log(f"[WARN] ViTrox reported error for '{barcode_to_paste}': {err_text}")

            if (self.barcode_mode or "Auto").upper() == "AUTO":
                alt_raw = self._get_alternate_barcode(barcode_data, raw_barcode)
                alt_barcode = self.format_barcode(alt_raw) if alt_raw else ""
                if alt_barcode and alt_barcode != barcode_to_paste:
                    self._log(f"Dismissing error popup and retrying with alternate barcode: '{alt_barcode}'")
                    self._dismiss_dialog(dlg_info)
                    time.sleep(0.2)

                    edit_ctrl_retry = self.find_barcode_edit_control(win_info) or edit_ctrl
                    if self._enter_and_submit_barcode(win_info, edit_ctrl_retry, alt_barcode):
                        has_err2, _, err_text2 = self._detect_vitrox_error_dialog(win_info, timeout=1.2)
                        if not has_err2:
                            success_msg = (
                                f"Successfully pasted alternate barcode '{alt_barcode}' "
                                f"into ViTrox Verification Tool."
                            )
                            self._log(f"[OK] {success_msg}")
                            return True, success_msg
                        err_msg = (
                            f"ViTrox rejected both '{barcode_to_paste}' and alternate '{alt_barcode}': "
                            f"{err_text2}. Check Panel/Board mode and Location (Remote/Local/Archive) in ViTrox."
                        )
                        self._log(f"[ERROR] {err_msg}")
                        return False, err_msg

            err_msg = (
                f"ViTrox rejected barcode '{barcode_to_paste}': {err_text}. "
                f"Check Panel/Board mode and Location (Remote/Local/Archive) in ViTrox."
            )
            self._log(f"[ERROR] {err_msg}")
            return False, err_msg

        success_msg = f"Successfully pasted barcode '{barcode_to_paste}' into ViTrox Verification Tool."
        self._log(f"[OK] {success_msg}")
        return True, success_msg

    def paste_barcode_async(self, barcode_data, callback=None):
        """
        Runs paste_barcode in a background daemon thread so it never blocks the GUI.
        """
        def _worker():
            success, message = self.paste_barcode(barcode_data)
            if callback:
                try:
                    callback(success, message)
                except Exception:
                    pass

        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        return t

    # -----------------------------------------------------------------
    # Diagnostic / Inspection Helper
    # -----------------------------------------------------------------

    def inspect_window(self):
        """
        Dumps details of the ViTrox window and its controls for debugging.
        """
        win_info = self.find_vitrox_window()
        if not win_info:
            print(f"[!] No window found matching '{self.window_title}'")
            return

        print("=" * 60)
        print(f"Window Title: {win_info['title']}")
        print(f"HWND: {win_info['hwnd']}")
        print(f"Backend: {win_info['backend']}")
        print("=" * 60)

        if PYWINAUTO_AVAILABLE and win_info["backend"] in ("uia", "win32"):
            win = win_info["window"]
            try:
                print("\n[Controls Dump]:")
                win.print_control_identifiers(depth=3)
            except Exception as e:
                print(f"Could not dump control identifiers: {e}")
        elif WIN32_AVAILABLE:
            print("\n[Win32 Child Controls]:")
            def _dump_cb(h, _):
                txt = win32gui.GetWindowText(h)
                cls = win32gui.GetClassName(h)
                rect = win32gui.GetWindowRect(h)
                print(f"  - HWND: {h} | Class: {cls:<25} | Text: '{txt}' | Rect: {rect}")
            win32gui.EnumChildWindows(win_info["hwnd"], _dump_cb, None)


# =====================================================================
# 3. CLI Entry Point
# =====================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="ViTrox Verification Tool Barcode Automation"
    )
    parser.add_argument(
        "--paste",
        type=str,
        help="Barcode string to paste directly into ViTrox"
    )
    parser.add_argument(
        "--folder",
        type=str,
        help="Folder path to read barcode from and paste into ViTrox"
    )
    parser.add_argument(
        "--inspect",
        action="store_true",
        help="Inspect and print ViTrox window hierarchy and controls"
    )
    parser.add_argument(
        "--title",
        type=str,
        default=ViTroxAutomation.DEFAULT_WINDOW_TITLE,
        help="ViTrox window title pattern"
    )
    parser.add_argument(
        "--no-enter",
        action="store_true",
        help="Do not send {ENTER} after pasting"
    )
    parser.add_argument(
        "--space-handling",
        choices=["none", "underscore"],
        default="none",
        help="How to handle spaces in barcodes: 'none' (do nothing) or 'underscore' (replace with '_')"
    )

    args = parser.parse_args()

    automation = ViTroxAutomation(
        window_title=args.title,
        press_enter=not args.no_enter,
        space_handling=args.space_handling
    )

    if args.inspect:
        automation.inspect_window()
        return

    if args.folder:
        barcodes = extract_folder_barcodes(args.folder)
        print(f"Extracted barcodes from folder: {barcodes}")
        success, msg = automation.paste_barcode(barcodes)
        print(f"Result: {msg}")
        return

    if args.paste:
        success, msg = automation.paste_barcode(args.paste)
        print(f"Result: {msg}")
        return

    parser.print_help()


if __name__ == "__main__":
    main()
