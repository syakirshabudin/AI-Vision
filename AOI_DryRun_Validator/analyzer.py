import os
import io
import re
import csv
import glob
import time
import threading
import datetime
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
import openpyxl

import config
import db

_catalog_lock = threading.Lock()
_base_cache = {
    "loaded": False,
    "loaded_at": "",
    "excel_path": "",
    "history_rows": [],
    "history_models": {},
    "history_machines": [],
    "history_workweeks": [],
    "weights_map": {},
    "metrics_map": {},
    "live_ini_map": {},
    "errors": [],
}

_discover_lock = threading.Lock()
_discover_state = {
    "running": False,
    "stop_event": None,
    "started_at": "",
    "finished_at": "",
    "phase": "idle",
    "total_tasks": 0,
    "completed_tasks": 0,
    "folders_found": 0,
    "folders_with_images": 0,
    "tier1_found": 0,
    "tier2_found": 0,
    "current_item": "",
    "error": None,
    "logs": deque(maxlen=300),
}


def _dlog(msg):
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    _discover_state["logs"].append(f"[{ts}] {msg}")


def _norm_model(name):
    s = str(name or "").strip()
    if s.lower().endswith(".pt"):
        s = s[:-3]
    return s.strip()


def _norm_model_key(name):
    return _norm_model(name).lower()


def _fmt_date(val):
    if val is None:
        return ""
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d")
    s = str(val).strip()
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", s)
    if m:
        return m.group(1)
    m2 = re.match(r"^(\d{2})/(\d{2})/(\d{4})", s)
    if m2:
        return f"{m2.group(3)}-{m2.group(2)}-{m2.group(1)}"
    return s[:10] if len(s) >= 10 else s


def _safe_int(val):
    try:
        if val is None or val == "":
            return 0
        return int(round(float(val)))
    except Exception:
        return 0


def _safe_float(val):
    try:
        if val is None or val == "":
            return 0.0
        return float(val)
    except Exception:
        return 0.0


_DEFECT_3D_OVERRIDE_NORM = {
    re.sub(r"[\s_\-]+", "", str(d)).upper()
    for d in getattr(
        config,
        "DEFECT_3D_OVERRIDE_LIST",
        {"BILLBOARD", "COPLANARITY", "LIFTED LEAD", "MISSING", "NON WETTING", "RAISED", "TOMBSTONED"},
    )
}


def _extract_ini_yolo_gate3_metrics(status, total_cnt, false_cnt, true_cnt, unk_cnt, defects_raw):
    """Separate forced 3D-override defects from YOLO-responsible Gate 3 metrics on a summary INI row."""
    st_u = str(status or "").upper()
    tot_i = max(0, int(total_cnt or 0))
    fc_i = max(0, int(false_cnt or 0))
    tc_i = max(0, int(true_cnt or 0))
    uk_i = max(0, int(unk_cnt or 0))

    raw_ov = 0
    if defects_raw:
        for tok in str(defects_raw).split("|"):
            m = re.search(r"_true\s*call(?:_(.*))?$", tok.strip(), re.IGNORECASE)
            if m:
                d_norm = re.sub(r"[\s_\-]+", "", str(m.group(1) or "")).upper()
                if d_norm in _DEFECT_3D_OVERRIDE_NORM:
                    raw_ov += 1

    ov_cnt = min(raw_ov, tc_i)
    yolo_tc = max(0, tc_i - ov_cnt)
    is_ov_only = tot_i > 0 and ov_cnt >= tot_i and fc_i == 0 and yolo_tc == 0 and uk_i == 0

    if is_ov_only:
        return ov_cnt, True, 0, 0, 0, 0
    if ov_cnt == 0:
        g3_pass = 1 if st_u == "PASS" else 0
    else:
        g3_pass = 1 if (yolo_tc == 0 and uk_i == 0) else 0
    return ov_cnt, False, 1, g3_pass, yolo_tc, fc_i


def evaluate_gates(best_top1_pct, has_weights, boards_tested, pass_count, true_calls, false_calls, gate3_boards=None):
    """
    Exact 3-gate formula from Yolo web dashboard/data_service.py:
      - Gate 1 (req_training_acc): best_top1_pct >= 99.0 if results.csv exists, else has_weights
      - Gate 2 (req_line_tested): boards_tested >= 1
      - Gate 3 (req_inspection_acc): ((yolo_pass + yolo_true) / (yolo_boards + yolo_true + false_calls) * 100) > 80.0
        (3D-override defects are excluded when separated YOLO-only counts are passed in.)
    """
    boards_tested = int(boards_tested or 0)
    pass_count = int(pass_count or 0)
    true_calls = int(true_calls or 0)
    false_calls = int(false_calls or 0)
    g3_boards = boards_tested if gate3_boards is None else int(gate3_boards or 0)

    if best_top1_pct is not None:
        req1 = float(best_top1_pct) >= 99.0
    else:
        req1 = bool(has_weights)

    req2 = boards_tested >= 1
    if g3_boards > 0:
        denom = g3_boards + true_calls + false_calls
        insp_pct = round(((pass_count + true_calls) / denom * 100.0), 1) if denom > 0 else 0.0
    else:
        insp_pct = None

    req3 = insp_pct is not None and insp_pct > 80.0
    is_gtg = req1 and req2 and req3

    if is_gtg:
        verdict = "GOOD TO GO"
    elif req1 and not req2:
        verdict = "PENDING LINE TEST"
    elif req1 or (best_top1_pct is not None and float(best_top1_pct) >= 95.0):
        verdict = "MONITOR"
    else:
        verdict = "NEEDS RETRAIN"

    return {
        "req_training_acc": req1,
        "req_line_tested": req2,
        "req_inspection_acc": req3,
        "inspection_correct_pct": insp_pct,
        "is_good_to_go": is_gtg,
        "verdict": verdict,
    }


def _read_file_bytes_shared(path):
    """Read a file using Win32 shared-read flags so Excel/OneDrive locks do not block reads."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        GENERIC_READ = 0x80000000
        FILE_SHARE_READ = 0x1
        FILE_SHARE_WRITE = 0x2
        FILE_SHARE_DELETE = 0x4
        OPEN_EXISTING = 3
        FILE_ATTRIBUTE_NORMAL = 0x80
        INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = wintypes.HANDLE
        handle = k32.CreateFileW(
            path,
            GENERIC_READ,
            FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
            None,
            OPEN_EXISTING,
            FILE_ATTRIBUTE_NORMAL,
            None,
        )
        if handle == INVALID_HANDLE_VALUE:
            err = ctypes.get_last_error()
            raise OSError(err, f"CreateFileW failed for {path} (winerror={err})")
        try:
            buf = ctypes.create_string_buffer(65536)
            bytes_read = wintypes.DWORD(0)
            chunks = bytearray()
            while k32.ReadFile(handle, buf, len(buf), ctypes.byref(bytes_read), None) and bytes_read.value > 0:
                chunks.extend(buf.raw[: bytes_read.value])
            return bytes(chunks)
        finally:
            k32.CloseHandle(handle)

    with open(path, "rb") as f:
        return f.read()


def load_aoi_history(excel_path):
    """Parse AOI history Excel workbook into row-level and per-model aggregates."""
    if not excel_path or not os.path.isfile(excel_path):
        raise FileNotFoundError(f"AOI history Excel not found: {excel_path}")

    try:
        wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    except PermissionError:
        raw_bytes = _read_file_bytes_shared(excel_path)
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)

    try:
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        header_row = next(rows_iter, None)
        if not header_row:
            return [], {}, [], []

        # Map normalized header names -> column index
        hdr_map = {}
        for idx, h in enumerate(header_row):
            key = re.sub(r"[^a-z0-9]+", "_", str(h or "").strip().lower()).strip("_")
            if key:
                hdr_map[key] = idx

        def _col(row, *candidates):
            for c in candidates:
                idx = hdr_map.get(c)
                if idx is not None and idx < len(row):
                    return row[idx]
            return None

        rows_data = list(rows_iter)
    finally:
        wb.close()

    history_rows = []
    models_agg = {}
    all_machines = set()
    all_workweeks = set()

    for r in rows_data:
        if not r:
            continue
        machine = str(_col(r, "machine") or "").strip()
        model_raw = str(_col(r, "model") or "").strip()
        if not model_raw:
            continue
        model_clean = _norm_model(model_raw)
        mkey = model_clean.lower()

        sd = _fmt_date(_col(r, "start_date"))
        ed = _fmt_date(_col(r, "end_date")) or sd
        year = _safe_int(_col(r, "year"))
        week_num = _safe_int(_col(r, "week_number", "ww", "workweek"))
        ww_label = f"{year}WW{week_num:02d}" if year and week_num else ""

        falsecall_comp = _safe_int(_col(r, "falsecall_comp"))
        fc_board_cnt = _safe_int(_col(r, "falsecallboardcount"))
        total_comp = _safe_int(_col(r, "total_comp"))
        total_board = _safe_int(_col(r, "total_board"))
        pass_board = _safe_int(_col(r, "pass_board"))
        fail_board = _safe_int(_col(r, "fail_board"))
        ai_good = _safe_int(_col(r, "ai_good_call"))
        ai_fc = _safe_int(_col(r, "ai_falsecall"))
        pct_fc = _safe_float(_col(r, "percentage_falsecall"))

        meta = config.get_machine_meta(machine)
        bay = meta.get("bay", "-")
        workcell = meta.get("workcell", "-")

        if machine:
            all_machines.add(machine)
        if ww_label:
            all_workweeks.add(ww_label)

        history_rows.append(
            {
                "machine": machine,
                "bay": bay,
                "workcell": workcell,
                "model": model_clean,
                "falsecall_comp": falsecall_comp,
                "falsecall_board_count": fc_board_cnt,
                "total_comp": total_comp,
                "total_board": total_board,
                "pass_board": pass_board,
                "fail_board": fail_board,
                "ai_good_call": ai_good,
                "ai_falsecall": ai_fc,
                "percentage_falsecall": pct_fc,
                "year": year,
                "week_number": week_num,
                "workweek": ww_label,
                "start_date": sd,
                "end_date": ed,
            }
        )

        agg = models_agg.get(mkey)
        if agg is None:
            agg = {
                "model": model_clean,
                "machines": set(),
                "bays": set(),
                "workcells": set(),
                "workweeks": set(),
                "date_windows": set(),
                "min_date": sd,
                "max_date": ed,
                "row_count": 0,
                "total_boards_hist": 0,
                "pass_boards_hist": 0,
                "fail_boards_hist": 0,
                "falsecall_comp_hist": 0,
                "total_comp_hist": 0,
                "ai_good_call_hist": 0,
                "ai_falsecall_hist": 0,
                "pct_fc_sum": 0.0,
            }
            models_agg[mkey] = agg

        if machine:
            agg["machines"].add(machine)
        if bay and bay != "-":
            agg["bays"].add(bay)
        if workcell and workcell != "-":
            agg["workcells"].add(workcell)
        if ww_label:
            agg["workweeks"].add(ww_label)
        if sd:
            agg["date_windows"].add((sd, ed or sd))
            if not agg["min_date"] or sd < agg["min_date"]:
                agg["min_date"] = sd
        if ed and (not agg["max_date"] or ed > agg["max_date"]):
            agg["max_date"] = ed

        agg["row_count"] += 1
        agg["total_boards_hist"] += total_board
        agg["pass_boards_hist"] += pass_board
        agg["fail_boards_hist"] += fail_board
        agg["falsecall_comp_hist"] += falsecall_comp
        agg["total_comp_hist"] += total_comp
        agg["ai_good_call_hist"] += ai_good
        agg["ai_falsecall_hist"] += ai_fc
        agg["pct_fc_sum"] += pct_fc

    # Convert sets to sorted lists
    for mkey, agg in models_agg.items():
        agg["machines"] = sorted(agg["machines"])
        agg["bays"] = sorted(agg["bays"])
        agg["workcells"] = sorted(agg["workcells"])
        agg["workweeks"] = sorted(agg["workweeks"], reverse=True)
        agg["date_windows"] = sorted(list(agg["date_windows"]))
        rc = agg["row_count"]
        agg["avg_falsecall_pct"] = round(agg["pct_fc_sum"] / rc, 2) if rc > 0 else 0.0
        agg.pop("pct_fc_sum", None)

    return history_rows, models_agg, sorted(all_machines), sorted(all_workweeks, reverse=True)


def load_baseline_gates(weights_dir, metrics_dir, ini_summary_dir):
    """Load .pt weights inventory, Training Metrics (Gate 1), and Live Summary INI stats (Gate 2 & 3)."""
    weights_map = {}
    metrics_map = {}
    live_ini_map = {}
    errors = []

    # 1. Weights directory
    if weights_dir and os.path.isdir(weights_dir):
        try:
            with os.scandir(weights_dir) as it:
                for entry in it:
                    if entry.is_file() and entry.name.lower().endswith(".pt"):
                        base = os.path.splitext(entry.name)[0].strip()
                        try:
                            st = entry.stat()
                            mtime_str = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d")
                            size_mb = round(st.st_size / (1024.0 * 1024.0), 2)
                        except Exception:
                            mtime_str = ""
                            size_mb = 0.0
                        weights_map[base.lower()] = {
                            "filename": entry.name,
                            "model_name": base,
                            "path": entry.path,
                            "mtime": mtime_str,
                            "size_mb": size_mb,
                        }
        except Exception as e:
            errors.append(f"Weights scan error ({weights_dir}): {e}")
    else:
        errors.append(f"Weights dir not accessible: {weights_dir}")

    # 2. Training Metrics (Gate 1)
    if metrics_dir and os.path.isdir(metrics_dir):
        try:
            dirs = [d for d in os.scandir(metrics_dir) if d.is_dir()]

            def _read_one_metric(entry):
                csv_path = os.path.join(entry.path, "results.csv")
                if not os.path.isfile(csv_path):
                    return None
                best_top1 = 0.0
                epochs = 0
                try:
                    with open(csv_path, "r", encoding="utf-8", errors="ignore") as f:
                        reader = csv.DictReader(f)
                        if not reader.fieldnames:
                            return None
                        reader.fieldnames = [c.strip() for c in reader.fieldnames]
                        for row in reader:
                            try:
                                val = float(row.get("metrics/accuracy_top1", 0.0) or 0.0)
                                if val > best_top1:
                                    best_top1 = val
                                epochs += 1
                            except Exception:
                                continue
                    if epochs > 0:
                        return entry.name.strip().lower(), {
                            "best_top1_pct": round(best_top1 * 100.0, 2),
                            "epochs": epochs,
                        }
                except Exception:
                    return None
                return None

            with ThreadPoolExecutor(max_workers=12) as pool:
                for res in pool.map(_read_one_metric, dirs):
                    if res:
                        metrics_map[res[0]] = res[1]
        except Exception as e:
            errors.append(f"Training metrics error ({metrics_dir}): {e}")
    else:
        errors.append(f"Training metrics dir not accessible: {metrics_dir}")

    # 3. Live Summary INIs (Baseline Gate 2 & 3)
    if ini_summary_dir and os.path.isdir(ini_summary_dir):
        try:
            files = [f for f in glob.glob(os.path.join(ini_summary_dir, "summary*.ini")) if f.lower().endswith(".ini")]
            for fpath in files:
                try:
                    with open(fpath, "r", encoding="utf-8", errors="ignore") as fp:
                        for line in fp:
                            line = line.replace("\x00", "").strip()
                            if not line or line.startswith("[") or "=" not in line:
                                continue
                            _, v = line.split("=", 1)
                            parts = [p.strip() for p in v.split(",")]
                            if len(parts) < 4:
                                continue
                            status = parts[2].upper()
                            if status not in ("PASS", "FAIL"):
                                continue
                            model_pt = parts[3]
                            if not model_pt:
                                continue
                            mkey = _norm_model_key(model_pt)
                            try:
                                total_cnt = int(parts[4]) if len(parts) > 4 else 0
                            except Exception:
                                total_cnt = 0
                            try:
                                false_cnt = int(parts[5]) if len(parts) > 5 else 0
                            except Exception:
                                false_cnt = 0
                            try:
                                true_cnt = int(parts[6]) if len(parts) > 6 else 0
                            except Exception:
                                true_cnt = 0
                            try:
                                unk_cnt = int(parts[7]) if len(parts) > 7 else 0
                            except Exception:
                                unk_cnt = 0
                            defects_raw = parts[9] if len(parts) > 9 else ""
                            ov_cnt, is_ov_only, g3_b, g3_p, g3_t, g3_f = _extract_ini_yolo_gate3_metrics(
                                status, total_cnt, false_cnt, true_cnt, unk_cnt, defects_raw
                            )

                            rec = live_ini_map.get(mkey)
                            if rec is None:
                                rec = {
                                    "boards_tested": 0,
                                    "pass_count": 0,
                                    "fail_count": 0,
                                    "true_calls": 0,
                                    "false_calls": 0,
                                    "unknown_calls": 0,
                                    "yolo_boards_tested": 0,
                                    "yolo_pass_count": 0,
                                    "yolo_true_calls": 0,
                                    "yolo_false_calls": 0,
                                    "override_3d_images": 0,
                                    "override_3d_only_boards": 0,
                                }
                                live_ini_map[mkey] = rec
                            rec["boards_tested"] += 1
                            if status == "PASS":
                                rec["pass_count"] += 1
                            else:
                                rec["fail_count"] += 1
                            rec["true_calls"] += true_cnt
                            rec["false_calls"] += false_cnt
                            rec["unknown_calls"] += unk_cnt
                            rec["override_3d_images"] += ov_cnt
                            if is_ov_only:
                                rec["override_3d_only_boards"] += 1
                            rec["yolo_boards_tested"] += g3_b
                            rec["yolo_pass_count"] += g3_p
                            rec["yolo_true_calls"] += g3_t
                            rec["yolo_false_calls"] += g3_f
                except Exception:
                    continue
        except Exception as e:
            errors.append(f"Summary INI scan error ({ini_summary_dir}): {e}")
    else:
        errors.append(f"Summary INI dir not accessible: {ini_summary_dir}")

    return weights_map, metrics_map, live_ini_map, errors


def reload_base_data(excel_path=None):
    """Reload AOI history Excel + weights + Gate 1 metrics + live INI baseline."""
    settings = config.load_settings()
    target_excel = excel_path or settings["aoi_history_excel"]
    t0 = time.time()
    errors = []

    history_rows, history_models, history_machines, history_workweeks = load_aoi_history(target_excel)
    weights_map, metrics_map, live_ini_map, base_errs = load_baseline_gates(
        settings["weights_dir"],
        settings["training_metrics_dir"],
        settings["ini_summary_dir"],
    )
    errors.extend(base_errs)

    with _catalog_lock:
        _base_cache["loaded"] = True
        _base_cache["loaded_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _base_cache["excel_path"] = target_excel
        _base_cache["history_rows"] = history_rows
        _base_cache["history_models"] = history_models
        _base_cache["history_machines"] = history_machines
        _base_cache["history_workweeks"] = history_workweeks
        _base_cache["weights_map"] = weights_map
        _base_cache["metrics_map"] = metrics_map
        _base_cache["live_ini_map"] = live_ini_map
        _base_cache["errors"] = errors

    elapsed = time.time() - t0
    print(
        f"[Analyzer] Reloaded in {elapsed:.2f}s: {len(history_rows)} rows, "
        f"{len(history_models)} models, {len(weights_map)} weights, "
        f"{len(metrics_map)} metrics, {len(live_ini_map)} live INI models"
    )
    return {
        "rows": len(history_rows),
        "models": len(history_models),
        "weights": len(weights_map),
        "metrics": len(metrics_map),
        "live_ini_models": len(live_ini_map),
        "errors": errors,
        "elapsed_sec": round(elapsed, 2),
    }


def ensure_base_loaded():
    if not _base_cache["loaded"]:
        reload_base_data()


def get_weight_info(model_name):
    ensure_base_loaded()
    return _base_cache["weights_map"].get(_norm_model_key(model_name))


def get_base_meta():
    ensure_base_loaded()
    with _catalog_lock:
        return {
            "loaded_at": _base_cache["loaded_at"],
            "excel_path": _base_cache["excel_path"],
            "row_count": len(_base_cache["history_rows"]),
            "model_count": len(_base_cache["history_models"]),
            "weights_count": len(_base_cache["weights_map"]),
            "machines": list(_base_cache["history_machines"]),
            "workweeks": list(_base_cache["history_workweeks"]),
            "errors": list(_base_cache["errors"]),
        }


def build_unified_model_catalog():
    """Merge AOI history + Gate 1/2/3 live + discovered folders + dry-run results + feedback."""
    ensure_base_loaded()
    with _catalog_lock:
        history_models = _base_cache["history_models"]
        weights_map = _base_cache["weights_map"]
        metrics_map = _base_cache["metrics_map"]
        live_ini_map = _base_cache["live_ini_map"]

    disc_map = db.get_discovered_folder_counts_by_model()
    dry_map = db.get_dryrun_aggregates_by_model()
    fb_map = db.get_all_model_feedback()

    catalog = []
    for mkey, agg in history_models.items():
        w = weights_map.get(mkey)
        has_weights = w is not None
        met = metrics_map.get(mkey)
        best_top1_pct = met["best_top1_pct"] if met else None
        epochs = met["epochs"] if met else 0

        # Live baseline gates
        live = live_ini_map.get(mkey) or {
            "boards_tested": 0,
            "pass_count": 0,
            "fail_count": 0,
            "true_calls": 0,
            "false_calls": 0,
            "unknown_calls": 0,
            "yolo_boards_tested": 0,
            "yolo_pass_count": 0,
            "yolo_true_calls": 0,
            "yolo_false_calls": 0,
            "override_3d_images": 0,
            "override_3d_only_boards": 0,
        }
        live_gates = evaluate_gates(
            best_top1_pct,
            has_weights,
            live["boards_tested"],
            live["yolo_pass_count"],
            live["yolo_true_calls"],
            live["yolo_false_calls"],
            gate3_boards=live["yolo_boards_tested"],
        )

        # Dry-run gates
        dry = dry_map.get(mkey) or {
            "boards_tested": 0,
            "pass_count": 0,
            "fail_count": 0,
            "total_images": 0,
            "false_calls": 0,
            "true_calls": 0,
            "unknown_calls": 0,
            "yolo_boards_tested": 0,
            "yolo_pass_count": 0,
            "yolo_true_calls": 0,
            "yolo_false_calls": 0,
            "override_3d_images": 0,
            "override_3d_only_boards": 0,
            "avg_conf": 0.0,
            "last_tested_at": "",
            "reviewed_images": 0,
            "label_correct": 0,
            "label_fp": 0,
            "label_fn": 0,
            "label_unclear": 0,
        }
        dry_gates = evaluate_gates(
            best_top1_pct,
            has_weights,
            dry["boards_tested"],
            dry["yolo_pass_count"],
            dry["yolo_true_calls"],
            dry["yolo_false_calls"],
            gate3_boards=dry["yolo_boards_tested"],
        )

        # Combined (Live + Dry-Run) gates
        comb_boards = live["boards_tested"] + dry["boards_tested"]
        comb_pass = live["pass_count"] + dry["pass_count"]
        comb_true = live["true_calls"] + dry["true_calls"]
        comb_false = live["false_calls"] + dry["false_calls"]
        comb_yolo_boards = live["yolo_boards_tested"] + dry["yolo_boards_tested"]
        comb_yolo_pass = live["yolo_pass_count"] + dry["yolo_pass_count"]
        comb_yolo_true = live["yolo_true_calls"] + dry["yolo_true_calls"]
        comb_yolo_false = live["yolo_false_calls"] + dry["yolo_false_calls"]
        comb_override_3d = live["override_3d_images"] + dry["override_3d_images"]
        comb_gates = evaluate_gates(
            best_top1_pct,
            has_weights,
            comb_boards,
            comb_yolo_pass,
            comb_yolo_true,
            comb_yolo_false,
            gate3_boards=comb_yolo_boards,
        )

        disc = disc_map.get(mkey) or {"count": 0, "with_imgs": 0, "min_date": "", "max_date": ""}
        fb = fb_map.get(mkey) or {"status": "", "engineer": "", "notes": "", "gate_override": "", "updated_at": ""}

        catalog.append(
            {
                "model": agg["model"],
                "machines": agg["machines"],
                "bays": agg["bays"],
                "workcells": agg["workcells"],
                "workweeks": agg["workweeks"],
                "min_date": agg["min_date"],
                "max_date": agg["max_date"],
                "date_windows": [[s, e] for s, e in agg["date_windows"]],
                "hist_rows": agg["row_count"],
                "hist_total_boards": agg["total_boards_hist"],
                "hist_pass_boards": agg["pass_boards_hist"],
                "hist_fail_boards": agg["fail_boards_hist"],
                "hist_falsecall_comp": agg["falsecall_comp_hist"],
                "hist_total_comp": agg["total_comp_hist"],
                "hist_avg_fc_pct": agg["avg_falsecall_pct"],
                "has_weights": has_weights,
                "weight_file": w["filename"] if w else "",
                "weight_mtime": w["mtime"] if w else "",
                "weight_size_mb": w["size_mb"] if w else 0.0,
                "best_top1_pct": best_top1_pct,
                "epochs": epochs,
                # Discovered folders
                "discovered_folders": disc["count"],
                "discovered_with_imgs": disc["with_imgs"],
                # Live baseline
                "live_boards": live["boards_tested"],
                "live_pass": live["pass_count"],
                "live_fail": live["fail_count"],
                "live_true_calls": live["true_calls"],
                "live_false_calls": live["false_calls"],
                "live_override_3d_images": live["override_3d_images"],
                "live_insp_pct": live_gates["inspection_correct_pct"],
                "live_gate1": live_gates["req_training_acc"],
                "live_gate2": live_gates["req_line_tested"],
                "live_gate3": live_gates["req_inspection_acc"],
                "live_verdict": live_gates["verdict"],
                # Dry-run results
                "dry_boards": dry["boards_tested"],
                "dry_pass": dry["pass_count"],
                "dry_fail": dry["fail_count"],
                "dry_images": dry["total_images"],
                "dry_true_calls": dry["true_calls"],
                "dry_false_calls": dry["false_calls"],
                "dry_override_3d_images": dry["override_3d_images"],
                "dry_unknown_calls": dry["unknown_calls"],
                "dry_avg_conf": dry["avg_conf"],
                "dry_last_tested": dry["last_tested_at"],
                "dry_reviewed_imgs": dry.get("reviewed_images", 0),
                "dry_label_correct": dry.get("label_correct", 0),
                "dry_label_fp": dry.get("label_fp", 0),
                "dry_label_fn": dry.get("label_fn", 0),
                "dry_insp_pct": dry_gates["inspection_correct_pct"],
                "dry_gate1": dry_gates["req_training_acc"],
                "dry_gate2": dry_gates["req_line_tested"],
                "dry_gate3": dry_gates["req_inspection_acc"],
                "dry_verdict": dry_gates["verdict"],
                # Combined (Live + Dry-Run)
                "comb_boards": comb_boards,
                "comb_pass": comb_pass,
                "comb_true_calls": comb_true,
                "comb_false_calls": comb_false,
                "comb_override_3d_images": comb_override_3d,
                "comb_insp_pct": comb_gates["inspection_correct_pct"],
                "comb_gate1": comb_gates["req_training_acc"],
                "comb_gate2": comb_gates["req_line_tested"],
                "comb_gate3": comb_gates["req_inspection_acc"],
                "comb_is_gtg": comb_gates["is_good_to_go"],
                "comb_verdict": comb_gates["verdict"],
                # Feedback
                "fb_status": fb.get("status", ""),
                "fb_engineer": fb.get("engineer", ""),
                "fb_notes": fb.get("notes", ""),
                "fb_gate_override": fb.get("gate_override", ""),
                "fb_updated_at": fb.get("updated_at", ""),
            }
        )

    # Sort: trained models with discovered folders first, then trained by hist_total_boards desc
    catalog.sort(
        key=lambda x: (
            0 if x["has_weights"] else 1,
            0 if x["dry_boards"] > 0 else (1 if x["discovered_folders"] > 0 else 2),
            -x["hist_total_boards"],
            x["model"],
        )
    )
    return catalog


def get_model_entry(model_name):
    mkey = _norm_model_key(model_name)
    for m in build_unified_model_catalog():
        if _norm_model_key(m["model"]) == mkey:
            return m
    return None


def get_overview_summary():
    """Aggregate KPIs and chart datasets across the unified model catalog."""
    catalog = build_unified_model_catalog()
    meta = get_base_meta()
    total = len(catalog)
    trained = sum(1 for m in catalog if m["has_weights"])
    untrained = total - trained
    discovered_models = sum(1 for m in catalog if m["discovered_folders"] > 0)
    discovered_folders_total = db.get_total_discovered_folders()

    # Live baseline gates (among AOI history models)
    live_g1 = sum(1 for m in catalog if m["live_gate1"])
    live_g2 = sum(1 for m in catalog if m["live_gate2"])
    live_g3 = sum(1 for m in catalog if m["live_gate3"])
    live_gtg = sum(1 for m in catalog if m["live_verdict"] == "GOOD TO GO")

    # Dry-run gates
    dry_g2 = sum(1 for m in catalog if m["dry_gate2"])
    dry_g3 = sum(1 for m in catalog if m["dry_gate3"])
    dry_gtg = sum(1 for m in catalog if m["dry_verdict"] == "GOOD TO GO")
    dry_boards_total = sum(m["dry_boards"] for m in catalog)
    dry_images_total = sum(m["dry_images"] for m in catalog)

    # Combined gates
    comb_g1 = sum(1 for m in catalog if m["comb_gate1"])
    comb_g2 = sum(1 for m in catalog if m["comb_gate2"])
    comb_g3 = sum(1 for m in catalog if m["comb_gate3"])
    comb_gtg = sum(1 for m in catalog if m["comb_is_gtg"])

    pending_line_test = sum(1 for m in catalog if m["has_weights"] and not m["comb_gate2"])
    reviewed_models = sum(1 for m in catalog if m["fb_status"])

    # Gate 2 KPIs scoped across ALL learned (.pt) models in WEIGHTS_DIR (1,596+)
    with _catalog_lock:
        weights_map = _base_cache["weights_map"]
        history_models = _base_cache["history_models"]
        live_ini_map = _base_cache["live_ini_map"]
    disc_map = db.get_discovered_folder_counts_by_model()
    dry_map = db.get_dryrun_aggregates_by_model()

    all_learned_total = len(weights_map)
    learned_in_excel = trained
    learned_outside_excel = max(0, all_learned_total - trained)
    learned_pct = round(trained / total * 100.0, 1) if total > 0 else 0.0

    learned_gate2_passed = 0
    learned_gate2_pending = 0
    learned_live_g2 = 0
    learned_dry_g2 = 0
    learned_g2_live_only = 0
    learned_g2_dry_only = 0
    learned_g2_both = 0
    learned_discovered_models = 0
    pending_in_excel = 0
    pending_outside_excel = 0
    pending_with_folders = 0
    pending_no_folders = 0

    for mkey in weights_map:
        has_live = (live_ini_map.get(mkey, {}).get("boards_tested", 0) >= 1)
        has_dry = (dry_map.get(mkey, {}).get("boards_tested", 0) >= 1)
        in_excel = mkey in history_models
        has_disc = (disc_map.get(mkey, {}).get("count", 0) > 0)

        if has_disc:
            learned_discovered_models += 1
        if has_live:
            learned_live_g2 += 1
        if has_dry:
            learned_dry_g2 += 1

        if has_live or has_dry:
            learned_gate2_passed += 1
            if has_live and has_dry:
                learned_g2_both += 1
            elif has_live:
                learned_g2_live_only += 1
            else:
                learned_g2_dry_only += 1
        else:
            learned_gate2_pending += 1
            if in_excel:
                pending_in_excel += 1
            else:
                pending_outside_excel += 1
            if has_disc:
                pending_with_folders += 1
            else:
                pending_no_folders += 1

    learned_gate2_passed_pct = (
        round(learned_gate2_passed / all_learned_total * 100.0, 1) if all_learned_total > 0 else 0.0
    )
    learned_gate2_pending_pct = (
        round(learned_gate2_pending / all_learned_total * 100.0, 1) if all_learned_total > 0 else 0.0
    )
    all_dry_boards_total = sum(int(d.get("boards_tested", 0) or 0) for d in dry_map.values())
    all_dry_images_total = sum(int(d.get("total_images", 0) or 0) for d in dry_map.values())

    gate2_breakdown = {
        "passed_live_only": learned_g2_live_only,
        "passed_both": learned_g2_both,
        "passed_dry_only": learned_g2_dry_only,
        "pending_in_excel": pending_in_excel,
        "pending_outside_excel": pending_outside_excel,
    }

    # Per-machine breakdown
    mach_agg = defaultdict(
        lambda: {
            "machine": "",
            "bay": "-",
            "total_models": 0,
            "trained_models": 0,
            "discovered_models": 0,
            "dry_tested_models": 0,
            "live_gtg": 0,
            "comb_gtg": 0,
            "gate2_passed": 0,
            "gate2_pending": 0,
            "gate2_pct": 0.0,
            "pending_with_folders": 0,
            "live_g2_models": 0,
            "dry_g2_models": 0,
            "archive_root": "",
        }
    )
    for m in catalog:
        for mach in m["machines"]:
            ma = mach_agg[mach]
            ma["machine"] = mach
            mm = config.get_machine_meta(mach)
            ma["bay"] = mm.get("bay", "-")
            roots = config.get_preferred_archive_roots_for_machine(mach)
            ma["archive_root"] = roots[0] if roots else ""
            ma["total_models"] += 1
            if m["has_weights"]:
                ma["trained_models"] += 1
                if m["comb_gate2"]:
                    ma["gate2_passed"] += 1
                else:
                    ma["gate2_pending"] += 1
                    if m["discovered_folders"] > 0:
                        ma["pending_with_folders"] += 1
                if m["live_gate2"]:
                    ma["live_g2_models"] += 1
                if m["dry_gate2"]:
                    ma["dry_g2_models"] += 1
            if m["discovered_folders"] > 0:
                ma["discovered_models"] += 1
            if m["dry_boards"] > 0:
                ma["dry_tested_models"] += 1
            if m["live_verdict"] == "GOOD TO GO":
                ma["live_gtg"] += 1
            if m["comb_is_gtg"]:
                ma["comb_gtg"] += 1

    for ma in mach_agg.values():
        ma["gate2_pct"] = (
            round(ma["gate2_passed"] / ma["trained_models"] * 100.0, 1)
            if ma["trained_models"] > 0
            else 0.0
        )

    verdict_counts = Counter(m["comb_verdict"] for m in catalog)
    dry_verdict_counts = Counter(m["dry_verdict"] for m in catalog if m["dry_boards"] > 0)

    return {
        "meta": meta,
        "kpis": {
            "total_models": total,
            "trained_models": trained,
            "untrained_models": untrained,
            "learned_models": all_learned_total,
            "learned_in_excel": learned_in_excel,
            "learned_outside_excel": learned_outside_excel,
            "learned_pct": learned_pct,
            "learned_gate2_passed": learned_gate2_passed,
            "learned_gate2_passed_pct": learned_gate2_passed_pct,
            "learned_gate2_pending": learned_gate2_pending,
            "learned_gate2_pending_pct": learned_gate2_pending_pct,
            "learned_live_g2": learned_live_g2,
            "learned_dry_g2": learned_dry_g2,
            "learned_g2_live_only": learned_g2_live_only,
            "learned_g2_dry_only": learned_g2_dry_only,
            "learned_g2_both": learned_g2_both,
            "learned_discovered_models": learned_discovered_models,
            "pending_in_excel": pending_in_excel,
            "pending_outside_excel": pending_outside_excel,
            "pending_with_folders": pending_with_folders,
            "pending_no_folders": pending_no_folders,
            "all_dry_boards_total": all_dry_boards_total,
            "all_dry_images_total": all_dry_images_total,
            "discovered_models": discovered_models,
            "discovered_folders_total": discovered_folders_total,
            "live_g1": live_g1,
            "live_g2": live_g2,
            "live_g3": live_g3,
            "live_gtg": live_gtg,
            "dry_g2": dry_g2,
            "dry_g3": dry_g3,
            "dry_gtg": dry_gtg,
            "dry_boards_total": dry_boards_total,
            "dry_images_total": dry_images_total,
            "comb_g1": comb_g1,
            "comb_g2": comb_g2,
            "comb_g3": comb_g3,
            "comb_gtg": comb_gtg,
            "pending_line_test": pending_line_test,
            "reviewed_models": reviewed_models,
        },
        "gate2_breakdown": gate2_breakdown,
        "machine_breakdown": [mach_agg[k] for k in sorted(mach_agg.keys())],
        "verdict_distribution": dict(verdict_counts),
        "dry_verdict_distribution": dict(dry_verdict_counts),
    }


# =============================================================================
# NETWORK FOLDER DISCOVERY (TIER 1 AOP SUMMARY INDEX + TIER 2 DIRECT SCAN)
# =============================================================================

_AOP_ROW_RE = re.compile(
    r"^[^,]+,\s*[^,]+,\s*(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2}),\s*[^,]*,\s*([^,]+)"
)


def _count_e_images(folder_path):
    cnt = 0
    has_rep = False
    try:
        with os.scandir(folder_path) as it:
            for e in it:
                name_l = e.name.lower()
                if name_l == "3d_rep.txt":
                    has_rep = True
                elif name_l.startswith("e") and name_l.endswith((".jpg", ".jpeg", ".png")):
                    cnt += 1
    except Exception:
        pass
    return cnt, has_rep


def _read_board_model_fast(folder_path):
    rep_path = os.path.join(folder_path, "3D_rep.txt")
    if not os.path.isfile(rep_path):
        return ""
    try:
        with open(rep_path, "r", encoding="utf-8", errors="ignore") as f:
            for _ in range(5):
                line = f.readline()
                if not line:
                    break
                if line.startswith("Board:"):
                    return _norm_model(line.split("Board:", 1)[1].split(",", 1)[0])
    except Exception:
        pass
    return ""


def _parse_folder_date(folder_name):
    """Extract YYYY-MM-DD from '<MACHINE>[@$@]<YYYY-MM-DD-HH-MM-SS>'."""
    if "[@$@]" in folder_name:
        tail = folder_name.split("[@$@]", 1)[1]
        m = re.match(r"^(\d{4}-\d{2}-\d{2})", tail)
        if m:
            return m.group(1)
    return ""


def _expand_dates(date_windows, padding_days=1):
    """Expand [(start_date, end_date), ...] to sorted unique YYYY-MM-DD list."""
    out = set()
    for sd, ed in date_windows:
        if not sd:
            continue
        try:
            d1 = datetime.datetime.strptime(sd[:10], "%Y-%m-%d").date() - datetime.timedelta(days=padding_days)
            d2 = datetime.datetime.strptime((ed or sd)[:10], "%Y-%m-%d").date() + datetime.timedelta(days=padding_days)
            if d2 < d1:
                d1, d2 = d2, d1
            cur = d1
            # Safety cap: max 21 days per window
            span = (d2 - d1).days
            if span > 21:
                d2 = d1 + datetime.timedelta(days=21)
            while cur <= d2:
                out.add(cur.strftime("%Y-%m-%d"))
                cur += datetime.timedelta(days=1)
        except Exception:
            continue
    return sorted(out)


def _resolve_folder_path(machine, folder_name, run_date, settings):
    """Resolve existing UNC path for a folder across preferred and fallback archive roots."""
    if not run_date or len(run_date) < 10:
        return None, ""
    mm = run_date[5:7]
    dd = run_date[8:10]
    roots = config.get_preferred_archive_roots_for_machine(machine, settings)
    for root in roots:
        cand = os.path.join(root, mm, dd, folder_name)
        if os.path.isdir(cand):
            return cand, root
    return None, ""


def discover_folders_sync(
    model_names=None,
    machines_filter=None,
    use_tier1=True,
    use_tier2=False,
    max_per_model=25,
    progress_cb=None,
    stop_event=None,
):
    """
    Synchronous folder discovery for selected models.
    - Tier 1: Fast lookup via AOP Machine Summary/<MACHINE>.ini (covers Nov-Dec instantly).
    - Tier 2: Direct scan of archive <MM>/<DD> folders matching machine & AOI date windows.
    """
    ensure_base_loaded()
    settings = config.load_settings()
    padding_days = settings.get("date_padding_days", 1)
    max_workers = settings.get("scan_max_workers", 16)
    aop_dir = settings.get("aop_machine_summary_dir", "")

    catalog = build_unified_model_catalog()
    if model_names:
        wanted = {_norm_model_key(m) for m in model_names if m}
        targets = [m for m in catalog if _norm_model_key(m["model"]) in wanted]
    else:
        targets = [m for m in catalog if m["has_weights"]]

    if machines_filter:
        mset = {str(x).upper().strip() for x in machines_filter if x}
        targets = [m for m in targets if any(mx.upper() in mset for mx in m["machines"])]

    target_keys = {_norm_model_key(m["model"]): m for m in targets}
    target_machines = sorted({mx for m in targets for mx in m["machines"]})

    total_found = 0
    total_with_imgs = 0
    tier1_found = 0
    tier2_found = 0

    def _emit(phase, current, done, total):
        if progress_cb:
            progress_cb(
                {
                    "phase": phase,
                    "current_item": current,
                    "completed_tasks": done,
                    "total_tasks": total,
                    "folders_found": total_found,
                    "folders_with_images": total_with_imgs,
                    "tier1_found": tier1_found,
                    "tier2_found": tier2_found,
                }
            )

    if not targets:
        _dlog("No target models matched filter.")
        return {"folders_found": 0, "tier1_found": 0, "tier2_found": 0, "models_checked": 0}

    _dlog(f"Starting discovery for {len(targets)} model(s) across machines: {', '.join(target_machines)}")

    # ------------------------------------------------------------------
    # TIER 1: AOP Machine Summary INI Index (ultra-fast)
    # ------------------------------------------------------------------
    per_model_counts = Counter()
    if use_tier1 and aop_dir and os.path.isdir(aop_dir):
        _emit("tier1_index", "Reading AOP Machine Summary INIs", 0, len(target_machines))
        candidates = []  # (machine, folder_name, run_date, model_norm)
        seen_fnames = set()

        for idx, mach in enumerate(target_machines):
            if stop_event and stop_event.is_set():
                break
            ini_path = os.path.join(aop_dir, f"{mach}.ini")
            _emit("tier1_index", f"Indexing {mach}.ini", idx, len(target_machines))
            if not os.path.isfile(ini_path):
                _dlog(f"  Tier 1: {mach}.ini not found, skipping.")
                continue
            matched_in_ini = 0
            try:
                with open(ini_path, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        if "[@$@]" not in line or "|" not in line:
                            continue
                        left, right = line.split("=", 1) if "=" in line else ("", "")
                        if not right:
                            continue
                        # Handle 'FolderName|Board Barcode 0: ...=Fields...' by finding last '=' split before workcell
                        idx_pipe = line.find("|")
                        folder_name = line[:idx_pipe].strip()
                        if folder_name in seen_fnames:
                            continue
                        # Extract CSV segment after '=Workcell,Tester,DateTime,Bay,Model,...'
                        eq_parts = line[idx_pipe + 1 :].split("=")
                        csv_tail = eq_parts[-1].strip() if eq_parts else ""
                        m = _AOP_ROW_RE.match(csv_tail)
                        if not m:
                            continue
                        mod_raw = m.group(2).strip()
                        mkey = _norm_model_key(mod_raw)
                        if mkey not in target_keys:
                            continue
                        if per_model_counts[mkey] >= max_per_model * 3:
                            continue
                        run_date = _parse_folder_date(folder_name)
                        if not run_date:
                            dt_s = m.group(1)
                            run_date = _fmt_date(dt_s)
                        seen_fnames.add(folder_name)
                        candidates.append((mach, folder_name, run_date, target_keys[mkey]["model"]))
                        per_model_counts[mkey] += 1
                        matched_in_ini += 1
                _dlog(f"  Tier 1: {mach}.ini matched {matched_in_ini} board folder entries.")
            except Exception as e:
                _dlog(f"  Tier 1 error reading {mach}.ini: {e}")

        # Verify candidates exist on network share and count E* images
        if candidates and not (stop_event and stop_event.is_set()):
            _dlog(f"  Tier 1: Verifying {len(candidates)} candidate folder(s) on network shares...")
            batch_rows = []
            # Cap verification per model so huge models stay snappy
            model_kept = Counter()
            trimmed = []
            # Prioritize newest first
            candidates.sort(key=lambda x: (x[2], x[1]), reverse=True)
            for c in candidates:
                mk = _norm_model_key(c[3])
                if model_kept[mk] < max_per_model:
                    trimmed.append(c)
                    model_kept[mk] += 1

            def _verify_cand(item):
                mach, fname, rdate, model_name = item
                fpath, root = _resolve_folder_path(mach, fname, rdate, settings)
                if not fpath:
                    return None
                e_cnt, has_rep = _count_e_images(fpath)
                return {
                    "folder_path": fpath,
                    "folder_name": fname,
                    "archive_root": root,
                    "machine": mach,
                    "run_date": rdate,
                    "model": model_name,
                    "e_img_count": e_cnt,
                    "has_3d_rep": has_rep,
                    "source": "aop_summary_ini",
                }

            done = 0
            total_c = len(trimmed)
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futs = [pool.submit(_verify_cand, c) for c in trimmed]
                for fut in as_completed(futs):
                    if stop_event and stop_event.is_set():
                        break
                    done += 1
                    res = fut.result()
                    if res:
                        batch_rows.append(res)
                        tier1_found += 1
                        total_found += 1
                        if res["e_img_count"] > 0:
                            total_with_imgs += 1
                    if done % 25 == 0 or done == total_c:
                        _emit("tier1_verify", f"Verified {done}/{total_c}", done, total_c)

            if batch_rows:
                db.upsert_discovered_folders(batch_rows)
                _dlog(f"  Tier 1 complete: saved {len(batch_rows)} verified folder(s).")
    elif use_tier1:
        _dlog("  Tier 1 skipped: AOP Machine Summary dir not reachable.")

    # ------------------------------------------------------------------
    # TIER 2: Direct Network Date-Folder Scan
    # ------------------------------------------------------------------
    if use_tier2 and not (stop_event and stop_event.is_set()):
        # Collect unique (machine, date) pairs from targets missing folders
        needed_pairs = set()
        for m in targets:
            mkey = _norm_model_key(m["model"])
            # Always scan if model had 0 Tier 1 matches or explicitly requested
            existing = db.get_discovered_folders_for_model(m["model"], limit=max_per_model)
            if len(existing) >= max_per_model and use_tier1:
                continue
            dates = _expand_dates([(s, e) for s, e in m["date_windows"]], padding_days=padding_days)
            for mach in m["machines"]:
                for d in dates:
                    needed_pairs.add((mach, d))

        scanned_pairs = db.get_scanned_machine_dates()
        pair_list = sorted(p for p in needed_pairs if p not in scanned_pairs)
        _dlog(f"  Tier 2: {len(pair_list)} (machine, date) folder(s) queued to scan (skipping {len(needed_pairs) - len(pair_list)} already cached).")

        # Group by date so we list each network MM/DD directory only once
        by_date = defaultdict(set)
        for mach, d in pair_list:
            by_date[d].add(mach.upper())

        total_dates = len(by_date)
        done_dates = 0
        for run_date, mach_set in sorted(by_date.items()):
            if stop_event and stop_event.is_set():
                break
            done_dates += 1
            mm = run_date[5:7]
            dd = run_date[8:10]
            _emit("tier2_scan", f"Scanning {run_date} ({', '.join(sorted(mach_set))})", done_dates, total_dates)

            # Determine archive roots needed for these machines
            roots_to_check = []
            for mach in mach_set:
                for r in config.get_preferred_archive_roots_for_machine(mach, settings):
                    if r.lower() not in {x.lower() for x in roots_to_check}:
                        roots_to_check.append(r)

            day_entries = []
            for root in roots_to_check:
                day_dir = os.path.join(root, mm, dd)
                if not os.path.isdir(day_dir):
                    continue
                try:
                    with os.scandir(day_dir) as it:
                        for entry in it:
                            if not entry.is_dir():
                                continue
                            fname = entry.name
                            if "[@$@]" not in fname:
                                continue
                            mach_prefix = fname.split("[@$@]", 1)[0].strip().upper()
                            if mach_prefix in mach_set:
                                day_entries.append((root, mach_prefix, fname, entry.path))
                except Exception as e:
                    _dlog(f"  Tier 2 error listing {day_dir}: {e}")

            if not day_entries:
                continue

            # Sample evenly if a single day has thousands of folders so scan stays responsive
            # Still preserves coverage across shifts/models
            if len(day_entries) > 400:
                step = max(1, len(day_entries) // 400)
                day_entries = day_entries[::step]

            def _inspect_entry(item):
                root, mach_u, fname, fpath = item
                mod = _read_board_model_fast(fpath)
                if not mod:
                    return None
                e_cnt, has_rep = _count_e_images(fpath)
                return {
                    "folder_path": fpath,
                    "folder_name": fname,
                    "archive_root": root,
                    "machine": mach_u,
                    "run_date": run_date,
                    "model": mod,
                    "e_img_count": e_cnt,
                    "has_3d_rep": has_rep,
                    "source": "network_date_scan",
                }

            day_rows = []
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                for res in pool.map(_inspect_entry, day_entries):
                    if res:
                        day_rows.append(res)
            if day_rows:
                db.upsert_discovered_folders(day_rows)
                tier2_found += len(day_rows)
                total_found += len(day_rows)
                total_with_imgs += sum(1 for r in day_rows if r["e_img_count"] > 0)
                _dlog(f"  Tier 2: {run_date} indexed {len(day_rows)} board folder(s).")

    _dlog(
        f"Discovery finished: {total_found} folder(s) saved "
        f"(Tier 1: {tier1_found}, Tier 2: {tier2_found}, With E-images: {total_with_imgs})."
    )
    return {
        "models_checked": len(targets),
        "folders_found": total_found,
        "folders_with_images": total_with_imgs,
        "tier1_found": tier1_found,
        "tier2_found": tier2_found,
    }


def start_discovery_job(model_names=None, machines_filter=None, use_tier1=True, use_tier2=False, max_per_model=25):
    with _discover_lock:
        if _discover_state["running"]:
            return False, "A folder discovery job is already running."
        stop_ev = threading.Event()
        _discover_state.update(
            {
                "running": True,
                "stop_event": stop_ev,
                "started_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "finished_at": "",
                "phase": "starting",
                "total_tasks": 0,
                "completed_tasks": 0,
                "folders_found": 0,
                "folders_with_images": 0,
                "tier1_found": 0,
                "tier2_found": 0,
                "current_item": "Initializing...",
                "error": None,
            }
        )
        _discover_state["logs"].clear()

    def _worker():
        def _cb(info):
            with _discover_lock:
                _discover_state.update(info)

        try:
            discover_folders_sync(
                model_names=model_names,
                machines_filter=machines_filter,
                use_tier1=use_tier1,
                use_tier2=use_tier2,
                max_per_model=max_per_model,
                progress_cb=_cb,
                stop_event=stop_ev,
            )
            with _discover_lock:
                _discover_state["phase"] = "stopped" if stop_ev.is_set() else "completed"
        except Exception as e:
            _dlog(f"Discovery failed: {e}")
            with _discover_lock:
                _discover_state["phase"] = "error"
                _discover_state["error"] = str(e)
        finally:
            with _discover_lock:
                _discover_state["running"] = False
                _discover_state["finished_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    threading.Thread(target=_worker, daemon=True).start()
    return True, "Discovery started."


def stop_discovery_job():
    with _discover_lock:
        ev = _discover_state.get("stop_event")
        if ev:
            ev.set()
            return True
    return False


def get_discovery_status():
    with _discover_lock:
        return {
            "running": _discover_state["running"],
            "started_at": _discover_state["started_at"],
            "finished_at": _discover_state["finished_at"],
            "phase": _discover_state["phase"],
            "total_tasks": _discover_state["total_tasks"],
            "completed_tasks": _discover_state["completed_tasks"],
            "folders_found": _discover_state["folders_found"],
            "folders_with_images": _discover_state["folders_with_images"],
            "tier1_found": _discover_state["tier1_found"],
            "tier2_found": _discover_state["tier2_found"],
            "current_item": _discover_state["current_item"],
            "error": _discover_state["error"],
            "logs": list(_discover_state["logs"]),
        }


# =============================================================================
# DIRECT NETWORK DATE EXPLORER
# =============================================================================

def browse_network_date(archive_root, date_str, machine_filter=None, limit=120):
    """Direct read-only browse of a specific date folder in a network archive."""
    ensure_base_loaded()
    settings = config.load_settings()
    allowed_roots = config.get_all_archive_roots(settings)
    root_clean = str(archive_root or settings["primary_archive_root"]).strip().rstrip("\\/")
    if root_clean.lower() not in {r.lower() for r in allowed_roots}:
        raise ValueError(f"Archive root not in configured roots: {root_clean}")

    d_fmt = _fmt_date(date_str)
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", d_fmt):
        raise ValueError(f"Invalid date format (expected YYYY-MM-DD): {date_str}")

    mm, dd = d_fmt[5:7], d_fmt[8:10]
    day_dir = os.path.join(root_clean, mm, dd)
    if not os.path.isdir(day_dir):
        return {
            "archive_root": root_clean,
            "date": d_fmt,
            "day_dir": day_dir,
            "exists": False,
            "machines": [],
            "total_folders": 0,
            "folders": [],
        }

    mach_filter_u = str(machine_filter or "").strip().upper()
    machines_counter = Counter()
    matching = []
    total_folders = 0

    with os.scandir(day_dir) as it:
        for entry in it:
            if not entry.is_dir():
                continue
            total_folders += 1
            fname = entry.name
            mach = fname.split("[@$@]", 1)[0].strip().upper() if "[@$@]" in fname else "OTHER"
            machines_counter[mach] += 1
            if mach_filter_u and mach != mach_filter_u:
                continue
            if len(matching) < int(limit):
                matching.append((mach, fname, entry.path))

    with _catalog_lock:
        weights_map = _base_cache["weights_map"]
        hist_models = _base_cache["history_models"]

    def _probe(item):
        mach, fname, fpath = item
        mod = _read_board_model_fast(fpath)
        e_cnt, has_rep = _count_e_images(fpath)
        mk = _norm_model_key(mod)
        return {
            "machine": mach,
            "folder_name": fname,
            "folder_path": fpath,
            "run_date": d_fmt,
            "archive_root": root_clean,
            "model": mod,
            "e_img_count": e_cnt,
            "has_3d_rep": has_rep,
            "has_weights": mk in weights_map if mk else False,
            "in_aoi_history": mk in hist_models if mk else False,
        }

    folders = []
    with ThreadPoolExecutor(max_workers=settings.get("scan_max_workers", 16)) as pool:
        for res in pool.map(_probe, matching):
            folders.append(res)

    return {
        "archive_root": root_clean,
        "date": d_fmt,
        "day_dir": day_dir,
        "exists": True,
        "machines": [{"machine": k, "count": v} for k, v in sorted(machines_counter.items())],
        "total_folders": total_folders,
        "returned": len(folders),
        "folders": folders,
    }
