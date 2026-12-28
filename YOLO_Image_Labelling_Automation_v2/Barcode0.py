from pathlib import Path
from datetime import datetime
import csv
import re
import xml.etree.ElementTree as ET

# =========================================================
# Barcode0.py
# Purpose:
#   Recover real serial number for AOI BarCode0 folders by matching:
#   REP first-line datetime  <->  XML testerTestStartTime
#
# Required Config.ini:
#   [Directory_Set]
#   XmlSource_Backup = \\mypenm0vdspc02\AOI_BackupXML
#
#   [Barcode0]
#   ENABLE = YES
#   FIND_SERIAL_ONLY = YES
#   TIME_TOLERANCE_SEC = 3
#   ALLOW_XML_STATUS = Passed,Reviewed Passed
#   REQUIRE_CONFIDENCE = 100
#   REQUIRE_TIME_DIFF_SEC = 0
# =========================================================

LOG_FILENAME = "Barcode0_Result.csv"

LOG_FIELDS = [
    "LogTime",
    "Mode",
    "AOIFolder",
    "AOIFolderPath",
    "Machine",
    "Project",
    "Customer",
    "Found",
    "Serial",
    "PanelBarcode",
    "XMLStatus",
    "REPTime",
    "XMLTime",
    "XMLEndTime",
    "RepairStartTime",
    "RepairEndTime",
    "Stage",
    "TesterName",
    "RepairStatus",
    "TimeDiffSec",
    "Confidence",
    "AllowMES",
    "AllowMESReason",
    "XMLPath",
    "REPPath",
    "Message",
]


def _bool_from_config(value, default=False):
    if value is None:
        return default
    v = str(value).strip().upper()
    if v in ["YES", "Y", "TRUE", "ON", "1", "ENABLE", "ENABLED"]:
        return True
    if v in ["NO", "N", "FALSE", "OFF", "0", "DISABLE", "DISABLED"]:
        return False
    return default


def _int_from_config(value, default=0):
    try:
        return int(float(str(value).strip()))
    except Exception:
        return default


def _csv_list_from_config(value, default_items=None):
    if default_items is None:
        default_items = []
    raw = str(value or "").strip()
    if not raw:
        return list(default_items)
    return [x.strip() for x in re.split(r"[,;|]", raw) if x.strip()]


def get_barcode0_settings(config):
    """Read [Barcode0] settings from Config.ini.

    Required rule before recovered Barcode0 serial is allowed to call MES:
      - XMLStatus is in ALLOW_XML_STATUS, default Passed,Reviewed Passed
      - Confidence equals REQUIRE_CONFIDENCE, default 100
      - TimeDiffSec equals REQUIRE_TIME_DIFF_SEC, default 0
    """
    try:
        enable = _bool_from_config(config.get("Barcode0", "ENABLE", fallback="NO"), False)
        find_serial_only = _bool_from_config(config.get("Barcode0", "FIND_SERIAL_ONLY", fallback="YES"), True)
        tolerance = _int_from_config(config.get("Barcode0", "TIME_TOLERANCE_SEC", fallback="3"), 3)
        allow_xml_status = _csv_list_from_config(
            config.get("Barcode0", "ALLOW_XML_STATUS", fallback="Passed,Reviewed Passed"),
            ["Passed", "Reviewed Passed"]
        )
        require_confidence = _int_from_config(config.get("Barcode0", "REQUIRE_CONFIDENCE", fallback="100"), 100)
        require_time_diff_sec = _int_from_config(config.get("Barcode0", "REQUIRE_TIME_DIFF_SEC", fallback="0"), 0)
        return {
            "enable": enable,
            "find_serial_only": find_serial_only,
            "time_tolerance_sec": tolerance,
            "allow_xml_status": allow_xml_status,
            "require_confidence": require_confidence,
            "require_time_diff_sec": require_time_diff_sec,
        }
    except Exception:
        return {
            "enable": False,
            "find_serial_only": True,
            "time_tolerance_sec": 3,
            "allow_xml_status": ["Passed", "Reviewed Passed"],
            "require_confidence": 100,
            "require_time_diff_sec": 0,
        }


def barcode0_allowed_for_mes(recovery, settings=None):
    """Return (allowed, reason) for whether recovered Barcode0 serial may call MES.

    Default strict rule:
      XMLStatus must be Passed or Reviewed Passed, Confidence must be 100, TimeDiffSec must be 0.
    """
    recovery = recovery or {}
    settings = settings or {}

    allowed_statuses = settings.get("allow_xml_status") or ["Passed", "Reviewed Passed"]
    allowed_statuses_norm = {str(x).strip().upper() for x in allowed_statuses if str(x).strip()}

    xml_status = str(recovery.get("test_status", "") or "").strip()
    xml_status_norm = xml_status.upper()

    confidence = _int_from_config(recovery.get("confidence", 0), 0)
    time_diff = _int_from_config(recovery.get("time_diff_sec", 999999), 999999)

    req_confidence = _int_from_config(settings.get("require_confidence", 100), 100)
    req_diff = _int_from_config(settings.get("require_time_diff_sec", 0), 0)

    if not recovery.get("found"):
        return False, "Barcode0 recovery not found"
    if xml_status_norm not in allowed_statuses_norm:
        return False, f"XMLStatus not allowed: {xml_status or '-'}"
    if confidence != req_confidence:
        return False, f"Confidence {confidence} != required {req_confidence}"
    if time_diff != req_diff:
        return False, f"TimeDiffSec {time_diff} != required {req_diff}"
    return True, "Allowed for MES"


def _parse_aoi_folder_datetime(folder_name):
    """Parse AOI report folder datetime from YYYYMMDDHHMM_Repxxxx_BarCode0."""
    m = re.match(r"^(20\d{2})(\d{2})(\d{2})(\d{2})(\d{2})", str(folder_name or ""))
    if not m:
        return None
    y, mo, d, h, mi = map(int, m.groups())
    return datetime(y, mo, d, h, mi, 0)


def _parse_rep_first_line_datetime(line):
    """Parse datetime from REP first line, example: 09-Jul-2026 13:46:28."""
    s = str(line or "")
    m = re.search(r"(\d{1,2}-[A-Za-z]{3,9}-20\d{2}\s+\d{1,2}:\d{2}:\d{2})", s)
    if not m:
        return None
    raw = m.group(1)
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%B-%Y %H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt)
        except Exception:
            pass
    return None


def _parse_iso_datetime(value):
    """Parse XML ISO datetime and remove timezone for local plant-time comparison."""
    v = str(value or "").strip()
    if not v:
        return None
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.replace(tzinfo=None)
        return dt
    except Exception:
        pass
    m = re.search(r"(20\d{2})-(\d{2})-(\d{2})[T\s](\d{2}):(\d{2}):(\d{2})", v)
    if m:
        y, mo, d, h, mi, sec = map(int, m.groups())
        return datetime(y, mo, d, h, mi, sec)
    return None


def _fmt_dt_plain(dt):
    if isinstance(dt, datetime):
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    return str(dt or "")


def _excel_text(value):
    """Force Excel to keep value as text, preventing scientific notation and hidden seconds."""
    s = str(value or "").strip()
    if not s:
        return ""
    # Escape embedded quotes for Excel formula string.
    s = s.replace('"', '""')
    return f'="{s}"'


def _read_rep_info(aoi_report_folder, project):
    """Return REP first-line datetime and board name. Searches inside the AOI report folder."""
    folder = Path(aoi_report_folder)
    try:
        rep_files = list(folder.rglob("*.rep"))
    except Exception:
        rep_files = []

    rep_no = ""
    m = re.search(r"_Rep(\d+)_", folder.name, flags=re.IGNORECASE)
    if m:
        rep_no = m.group(1)
        rep_files = sorted(rep_files, key=lambda p: (rep_no not in p.name, len(str(p))))
    else:
        rep_files = sorted(rep_files, key=lambda p: len(str(p)))

    for rep in rep_files:
        try:
            with open(rep, "r", encoding="utf-8", errors="ignore") as f:
                first_line = f.readline().strip()
            board = ""
            m_board = re.search(r"Board:\s*([^,]+)", first_line, flags=re.IGNORECASE)
            if m_board:
                board = m_board.group(1).strip()
            rep_dt = _parse_rep_first_line_datetime(first_line)
            if rep_dt:
                return {
                    "rep_path": str(rep),
                    "rep_first_line": first_line,
                    "rep_datetime": rep_dt,
                    "rep_board": board or project,
                }
        except Exception:
            continue

    # Fallback to AOI folder name minute if REP cannot be read.
    folder_dt = _parse_aoi_folder_datetime(folder.name)
    return {
        "rep_path": "",
        "rep_first_line": "",
        "rep_datetime": folder_dt,
        "rep_board": project,
    }


def _customer_folder_candidates(customer_name):
    c = str(customer_name or "").strip()
    if not c:
        return []
    return list(dict.fromkeys([
        c,
        c.upper(),
        c.title(),
        c.replace(" ", ""),
        c.replace("_", ""),
    ]))


def _resolve_existing_dir(path):
    """Case-insensitive directory resolver for Windows share folders."""
    p = Path(path)
    if p.exists():
        return p
    parent = p.parent
    try:
        if parent.exists():
            wanted = p.name.upper()
            for child in parent.iterdir():
                if child.is_dir() and child.name.upper() == wanted:
                    return child
    except Exception:
        pass
    return p


def _build_xml_customer_dir(xml_root, rep_dt, machine, project, customer_name):
    month_folder = rep_dt.strftime("%b-%Y") if rep_dt else "UNKNOWN"
    project_u = str(project or "").strip().upper()
    side = "T" if project_u.endswith("-T") else ("B" if project_u.endswith("-B") else "")
    xml_machine = str(machine or "").strip() + side
    base = _resolve_existing_dir(Path(xml_root) / month_folder / xml_machine)

    for cust in _customer_folder_candidates(customer_name):
        cand = _resolve_existing_dir(base / cust)
        if cand.exists():
            return cand
    return base / str(customer_name or "UNKNOWN").strip()


def _parse_xml_file(xml_path):
    try:
        root = ET.parse(xml_path).getroot()
        attrs = dict(root.attrib)
        info = {
            "testerTestStartTime": attrs.get("testerTestStartTime", "") or attrs.get("testTime", ""),
            "testerTestEndTime": attrs.get("testerTestEndTime", ""),
            "testStatus": attrs.get("testStatus", ""),
            "panelBarcode": attrs.get("panelBarcode", ""),
            "repairStatus": attrs.get("repairStatus", ""),
            "repairStartTime": "",
            "repairEndTime": "",
            "testerName": "",
            "serialNumber": "",
            "boardType": "",
            "assemblyRevision": "",
            "stage": "",
        }
        for elem in root.iter():
            tag = elem.tag.split("}")[-1]
            if tag == "BoardXML":
                info["serialNumber"] = elem.attrib.get("serialNumber", "") or info["serialNumber"]
                info["boardType"] = elem.attrib.get("boardType", "") or info["boardType"]
                info["assemblyRevision"] = elem.attrib.get("assemblyRevision", "") or info["assemblyRevision"]
            elif tag == "StationXML":
                info["testerName"] = elem.attrib.get("testerName", "") or info["testerName"]
                info["stage"] = elem.attrib.get("stage", "") or info["stage"]
            elif tag == "RepairEventXML":
                info["repairStartTime"] = elem.attrib.get("repairStartTime", "") or info["repairStartTime"]
                info["repairEndTime"] = elem.attrib.get("repairEndTime", "") or info["repairEndTime"]
        info["xml_start_dt"] = _parse_iso_datetime(info["testerTestStartTime"])
        info["xml_end_dt"] = _parse_iso_datetime(info["testerTestEndTime"])
        info["repair_start_dt"] = _parse_iso_datetime(info["repairStartTime"])
        info["repair_end_dt"] = _parse_iso_datetime(info["repairEndTime"])
        return info
    except Exception as e:
        return {"_parse_error": str(e)}


def recover_barcode0_serial(aoi_report_folder, machine, project, xml_root, customer_name, time_tolerance_sec=3):
    """
    Recover real serial number for AOI folders named BarCode0 by matching REP first-line datetime
    to XML testerTestStartTime under:
        XmlSource_Backup/<Mon-YYYY>/<Machine+T/B>/<Customer>/*.xml
    """
    result = {
        "found": False,
        "serial": "",
        "panel_barcode": "",
        "test_status": "",
        "xml_path": "",
        "rep_path": "",
        "rep_datetime": "",
        "xml_datetime": "",
        "xml_end_datetime": "",
        "repair_start_datetime": "",
        "repair_end_datetime": "",
        "stage": "",
        "tester_name": "",
        "repair_status": "",
        "time_diff_sec": "",
        "confidence": 0,
        "message": "",
    }

    if not xml_root:
        result["message"] = "XmlSource_Backup is not configured"
        return result

    rep_info = _read_rep_info(aoi_report_folder, project)
    rep_dt = rep_info.get("rep_datetime")
    result["rep_path"] = rep_info.get("rep_path", "")
    result["rep_datetime"] = _fmt_dt_plain(rep_dt)

    if not rep_dt:
        result["message"] = "Unable to read REP datetime and AOI folder datetime"
        return result

    xml_dir = _build_xml_customer_dir(xml_root, rep_dt, machine, project, customer_name)
    if not xml_dir.exists():
        result["message"] = f"XML folder not found: {xml_dir}"
        return result

    project_u = str(project or "").strip().upper()
    machine_u = str(machine or "").strip().upper()
    best = None

    try:
        candidates = list(xml_dir.glob(f"*#{project}#*.xml"))
        if not candidates:
            candidates = list(xml_dir.glob("*.xml"))
    except Exception as e:
        result["message"] = f"Unable to list XML folder: {e}"
        return result

    for xml_file in candidates:
        info = _parse_xml_file(xml_file)
        if info.get("_parse_error"):
            continue

        xml_project = (info.get("boardType") or info.get("assemblyRevision") or "").strip().upper()
        xml_machine = str(info.get("testerName") or "").strip().upper()
        xml_dt = info.get("xml_start_dt")
        if not xml_dt:
            continue

        diff = abs(int((xml_dt - rep_dt).total_seconds()))
        score = 0
        if xml_machine == machine_u:
            score += 40
        if xml_project == project_u:
            score += 40
        if diff <= int(time_tolerance_sec):
            score += 20
        elif diff <= 10:
            score += 10

        if score >= 80 and (best is None or score > best[0] or (score == best[0] and diff < best[1])):
            best = (score, diff, xml_file, info)

    if not best:
        result["message"] = f"No matching XML found in {xml_dir}"
        return result

    score, diff, xml_file, info = best
    serial = (info.get("serialNumber") or info.get("panelBarcode") or "").strip()
    if not serial:
        result["message"] = f"XML matched but serialNumber/panelBarcode is blank: {xml_file}"
        return result

    result.update({
        "found": True,
        "serial": serial,
        "panel_barcode": (info.get("panelBarcode") or "").strip(),
        "test_status": (info.get("testStatus") or "").strip(),
        "xml_path": str(xml_file),
        "xml_datetime": _fmt_dt_plain(info.get("xml_start_dt")),
        "xml_end_datetime": _fmt_dt_plain(info.get("xml_end_dt")),
        "repair_start_datetime": _fmt_dt_plain(info.get("repair_start_dt")),
        "repair_end_datetime": _fmt_dt_plain(info.get("repair_end_dt")),
        "stage": (info.get("stage") or "").strip(),
        "tester_name": (info.get("testerName") or "").strip(),
        "repair_status": (info.get("repairStatus") or "").strip(),
        "time_diff_sec": str(diff),
        "confidence": score,
        "message": "Barcode0 serial recovered from XML",
    })
    return result


def _safe_get(recovery, key, default=""):
    if isinstance(recovery, dict):
        return recovery.get(key, default)
    return default


def write_barcode0_log(good_sample_root, aoi_report_folder, machine, project, customer_name, recovery, mode="FIND_SERIAL_ONLY", settings=None):
    """
    Always create/update Barcode0_Result.csv.
    Logs both FOUND and NOT FOUND attempts so the user can see why a Barcode0 board did not recover.
    """
    root = Path(good_sample_root)
    root.mkdir(parents=True, exist_ok=True)
    log_path = root / LOG_FILENAME

    found = bool(_safe_get(recovery, "found", False))
    allow_mes, allow_mes_reason = barcode0_allowed_for_mes(recovery, settings or {}) if found else (False, "Barcode0 recovery not found")

    row = {
        "LogTime": _excel_text(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        "Mode": str(mode or ""),
        "AOIFolder": Path(aoi_report_folder).name,
        "AOIFolderPath": str(aoi_report_folder),
        "Machine": str(machine or ""),
        "Project": str(project or ""),
        "Customer": str(customer_name or ""),
        "Found": "YES" if found else "NO",
        "Serial": _excel_text(_safe_get(recovery, "serial", "")),
        "PanelBarcode": _excel_text(_safe_get(recovery, "panel_barcode", "")),
        "XMLStatus": str(_safe_get(recovery, "test_status", "")),
        "REPTime": _excel_text(_safe_get(recovery, "rep_datetime", "")),
        "XMLTime": _excel_text(_safe_get(recovery, "xml_datetime", "")),
        "XMLEndTime": _excel_text(_safe_get(recovery, "xml_end_datetime", "")),
        "RepairStartTime": _excel_text(_safe_get(recovery, "repair_start_datetime", "")),
        "RepairEndTime": _excel_text(_safe_get(recovery, "repair_end_datetime", "")),
        "Stage": str(_safe_get(recovery, "stage", "")),
        "TesterName": str(_safe_get(recovery, "tester_name", "")),
        "RepairStatus": str(_safe_get(recovery, "repair_status", "")),
        "TimeDiffSec": str(_safe_get(recovery, "time_diff_sec", "")),
        "Confidence": str(_safe_get(recovery, "confidence", "")),
        "AllowMES": "YES" if allow_mes else "NO",
        "AllowMESReason": str(allow_mes_reason),
        "XMLPath": str(_safe_get(recovery, "xml_path", "")),
        "REPPath": str(_safe_get(recovery, "rep_path", "")),
        "Message": str(_safe_get(recovery, "message", "")),
    }

    file_exists = log_path.exists() and log_path.stat().st_size > 0
    try:
        with open(log_path, "a", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=LOG_FIELDS, extrasaction="ignore")
            if not file_exists:
                writer.writeheader()
            writer.writerow(row)
            f.flush()
        print(f"BARCODE0 LOG WRITTEN: {log_path} | Found={'YES' if found else 'NO'} | Folder={Path(aoi_report_folder).name}", flush=True)
    except Exception as e:
        print(f"BARCODE0 LOG WRITE FAILED: {log_path} | Error={e}", flush=True)
        raise

    return str(log_path)


if __name__ == "__main__":
    print("Barcode0.py loaded. Import recover_barcode0_serial(), get_barcode0_settings(), barcode0_allowed_for_mes(), write_barcode0_log() from legacy_dashboard.py.")
