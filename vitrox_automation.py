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
   - Clears existing text, pastes the new barcode, and optionally sends {ENTER} or clicks 'Ok'.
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


# =====================================================================
# 1. Barcode Extraction Utilities
# =====================================================================

def extract_folder_barcodes(folder_path):
    """
    Extracts all available barcodes from an inspection folder.
    Checks vvtsBarcodes.txt, barcodes.txt, and extraBarcode.json.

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

    # 1. Try vvtsBarcodes.txt (Standard ViTrox Verification Tool Barcode File)
    vvts_path = os.path.join(folder_path, "vvtsBarcodes.txt")
    if os.path.isfile(vvts_path):
        try:
            with open(vvts_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    if line.lower().startswith("panelbarcode:"):
                        val = line.split(":", 1)[1].strip()
                        if val and not result["panel_barcode"]:
                            result["panel_barcode"] = val
                    elif ":" in line:
                        parts = line.split(":", 1)
                        if parts[0].strip().isdigit():
                            val = parts[1].strip()
                            if val and val not in result["board_barcodes"]:
                                result["board_barcodes"].append(val)
            result["sources_found"].append("vvtsBarcodes.txt")
        except Exception as e:
            logger.warning(f"Error reading {vvts_path}: {e}")

    # 2. Try barcodes.txt
    barcodes_path = os.path.join(folder_path, "barcodes.txt")
    if os.path.isfile(barcodes_path):
        try:
            with open(barcodes_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    if line.lower().startswith("panel barcode:"):
                        val = line.split(":", 1)[1].strip()
                        if val and not result["panel_barcode"]:
                            result["panel_barcode"] = val
                    elif "board barcode" in line.lower() and ":" in line:
                        val = line.split(":", 1)[1].strip()
                        if val and val not in result["board_barcodes"]:
                            result["board_barcodes"].append(val)
            result["sources_found"].append("barcodes.txt")
        except Exception as e:
            logger.warning(f"Error reading {barcodes_path}: {e}")

    # 3. Try extraBarcode.json
    json_path = os.path.join(folder_path, "extraBarcode.json")
    if os.path.isfile(json_path):
        try:
            with open(json_path, "r", encoding="utf-8", errors="ignore") as f:
                data = json.load(f)
            if not result["panel_barcode"]:
                p_bc = (data.get("panel_barcode") or data.get("machine_panel_barcode") or "").strip()
                if p_bc:
                    result["panel_barcode"] = p_bc

            for b in data.get("board", []):
                bc = (b.get("board_barcode") or b.get("machine_board_barcode") or "").strip()
                if bc and bc not in result["board_barcodes"]:
                    result["board_barcodes"].append(bc)
            result["sources_found"].append("extraBarcode.json")
        except Exception as e:
            logger.warning(f"Error reading {json_path}: {e}")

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
        click_ok=False,
        bring_to_front=True,
        log_callback=None
    ):
        self.window_title = window_title
        self.barcode_mode = barcode_mode
        self.press_enter = press_enter
        self.click_ok = click_ok
        self.bring_to_front = bring_to_front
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

    def detect_active_mode(self, win_info):
        """
        Detects whether 'Panel' or 'Board' is currently selected under 'Board Details' in ViTrox.
        Returns 'Panel' or 'Board' (defaults to 'Panel' if undetermined).
        """
        if not PYWINAUTO_AVAILABLE or win_info["backend"] not in ("uia", "win32"):
            return "Panel"

        win = win_info["window"]
        try:
            # Check for RadioButtons
            panel_rb = win.child_window(title="Panel", control_type="RadioButton")
            board_rb = win.child_window(title="Board", control_type="RadioButton")

            if board_rb.exists(timeout=0.5) and board_rb.is_checked():
                return "Board"
            if panel_rb.exists(timeout=0.5) and panel_rb.is_checked():
                return "Panel"
        except Exception:
            pass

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
    # Main Paste Execution
    # -----------------------------------------------------------------

    def paste_barcode(self, barcode_data):
        """
        Executes the automation:
        1. Finds ViTrox window.
        2. Brings to front if configured.
        3. Detects Panel/Board active mode.
        4. Selects appropriate barcode.
        5. Locates the Barcode input box.
        6. Enters the barcode.
        7. Sends Enter / clicks Ok if configured.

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

        # Focus / restore window if needed
        if self.bring_to_front:
            try:
                hwnd = win_info["hwnd"]
                if WIN32_AVAILABLE:
                    if win32gui.IsIconic(hwnd):
                        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                    win32gui.SetForegroundWindow(hwnd)
                elif hasattr(win_info["window"], "set_focus"):
                    win_info["window"].set_focus()
                time.sleep(0.2)
            except Exception as e:
                logger.debug(f"Could not bring window to foreground: {e}")

        # Detect active mode (Panel vs Board)
        active_mode = self.detect_active_mode(win_info)
        self._log(f"ViTrox verification mode detected: {active_mode}")

        # Select barcode
        barcode_to_paste = self.select_barcode_to_paste(barcode_data, active_mode)
        if not barcode_to_paste:
            msg = "No barcode available to paste."
            self._log(msg)
            return False, msg

        self._log(f"Preparing to paste barcode: '{barcode_to_paste}'")

        # Locate Barcode Edit control
        edit_ctrl = self.find_barcode_edit_control(win_info)

        pasted = False

        # Attempt 1: Direct control interaction via pywinauto
        if edit_ctrl is not None and not isinstance(edit_ctrl, int) and hasattr(edit_ctrl, "set_edit_text"):
            try:
                edit_ctrl.set_edit_text(barcode_to_paste)
                pasted = True
                self._log("Barcode set via direct control text setting.")
            except Exception as e:
                logger.debug(f"Direct set_edit_text failed: {e}")

        # Attempt 2: Click control + Select All + Clipboard Paste
        if not pasted and edit_ctrl is not None:
            try:
                if hasattr(edit_ctrl, "click_input"):
                    edit_ctrl.click_input()
                elif isinstance(edit_ctrl, int) and WIN32_AVAILABLE:
                    win32gui.SetFocus(edit_ctrl)

                time.sleep(0.1)

                # Set clipboard and paste
                if set_clipboard_text(barcode_to_paste):
                    if PYWINAUTO_AVAILABLE:
                        send_keys("^a{BACKSPACE}^v")
                    elif WIN32_AVAILABLE:
                        # Fallback WM_SETTEXT
                        win32gui.SendMessage(edit_ctrl, win32con.WM_SETTEXT, 0, barcode_to_paste)
                    pasted = True
                    self._log("Barcode pasted via clipboard & keyboard shortcut.")
                else:
                    if PYWINAUTO_AVAILABLE:
                        send_keys("^a{BACKSPACE}")
                        send_keys(barcode_to_paste, with_spaces=True)
                        pasted = True
                        self._log("Barcode typed into input control.")
            except Exception as e:
                logger.debug(f"Click & paste failed: {e}")

        # Attempt 3: Relative coordinate click fallback if control couldn't be resolved
        if not pasted:
            try:
                self._log("Using window-relative coordinate fallback to locate Barcode input...")
                if WIN32_AVAILABLE:
                    hwnd = win_info["hwnd"]
                    rect = win32gui.GetWindowRect(hwnd)
                    w = rect[2] - rect[0]
                    h = rect[3] - rect[1]
                    # Barcode box in VVTS is approximately at x=78%, y=32.5%
                    target_x = int(rect[0] + w * 0.78)
                    target_y = int(rect[1] + h * 0.325)

                    if PYWINAUTO_AVAILABLE:
                        pywinauto.mouse.click(coords=(target_x, target_y))
                        time.sleep(0.1)
                        set_clipboard_text(barcode_to_paste)
                        send_keys("^a{BACKSPACE}^v")
                        pasted = True
                        self._log(f"Barcode pasted via coordinate click at ({target_x}, {target_y}).")
            except Exception as e:
                logger.debug(f"Coordinate fallback failed: {e}")

        if not pasted:
            msg = f"Failed to input barcode into '{win_info['title']}'."
            self._log(msg)
            return False, msg

        time.sleep(0.15)

        # Send Enter key if configured
        if self.press_enter:
            try:
                if PYWINAUTO_AVAILABLE:
                    send_keys("{ENTER}")
                    self._log("Sent {ENTER} key.")
                elif WIN32_AVAILABLE:
                    hwnd = win_info["hwnd"]
                    win32gui.SendMessage(hwnd, win32con.WM_KEYDOWN, win32con.VK_RETURN, 0)
                    win32gui.SendMessage(hwnd, win32con.WM_KEYUP, win32con.VK_RETURN, 0)
            except Exception as e:
                logger.debug(f"Failed to send Enter: {e}")

        # Click 'Ok' button if configured
        if self.click_ok:
            try:
                win = win_info["window"]
                if hasattr(win, "child_window"):
                    btn_ok = win.child_window(title="Ok", control_type="Button")
                    if btn_ok.exists(timeout=1.0):
                        btn_ok.click_input()
                        self._log("Clicked 'Ok' button.")
            except Exception as e:
                logger.debug(f"Failed to click Ok: {e}")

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
        "--click-ok",
        action="store_true",
        help="Click 'Ok' button after pasting"
    )

    args = parser.parse_args()

    automation = ViTroxAutomation(
        window_title=args.title,
        press_enter=not args.no_enter,
        click_ok=args.click_ok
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
