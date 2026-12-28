import os
import re
import gc
import json
import time
import shutil
import threading
import datetime
from collections import deque, defaultdict
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment

import config
import db
import analyzer


# =============================================================================
# PURE READ-ONLY HELPERS PORTED FROM V3_try.py
# =============================================================================

def load_error_code_map(file_path):
    """Load standardized error code mapping from errorCode.txt."""
    mapping = {}
    if not file_path or not os.path.isfile(file_path):
        return mapping
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = [p.strip() for p in line.split(";") if p.strip()]
                if len(parts) >= 3:
                    mapping[parts[1].lower()] = parts[2]
    except Exception:
        pass
    return mapping


def get_standardized_comment(raw_comment, error_map):
    if raw_comment and error_map:
        rc_low = raw_comment.lower()
        if rc_low in error_map:
            return error_map[rc_low]
        for key, value in error_map.items():
            if key in rc_low:
                return value
    return raw_comment or ""


def extract_board_model(txt_path):
    """Extract Board model name from 3D_rep.txt (exact V3_try.py logic)."""
    if not txt_path or not os.path.isfile(txt_path):
        return None
    try:
        with open(txt_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("Board:"):
                    return line.split("Board:", 1)[1].split(",", 1)[0].strip()
    except Exception:
        pass
    return None


def extract_barcode_nonblocking(folder):
    """
    Non-blocking barcode extraction replicating V3_try.py priority order:
      extraBarcode.json -> vvtsBarcodes.txt -> barcodes.txt -> 3D_rep.txt BC: -> UNKNOWN
    """
    barcode_map = {}

    # 1. extraBarcode.json
    json_path = os.path.join(folder, "extraBarcode.json")
    if os.path.isfile(json_path):
        try:
            with open(json_path, "r", encoding="utf-8", errors="ignore") as f:
                data = json.load(f)
            for b in data.get("board", []):
                b_num = str(b.get("board_number", "")).strip()
                b_bc = str(b.get("board_barcode", "")).strip()
                if b_num and b_bc:
                    barcode_map[b_num] = {"barcode": b_bc, "board_number": b_num}
            if barcode_map:
                return barcode_map
        except Exception:
            pass

    # 2. vvtsBarcodes.txt
    vvts_path = os.path.join(folder, "vvtsBarcodes.txt")
    if os.path.isfile(vvts_path):
        try:
            with open(vvts_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if ":" in line and not line.lower().startswith("panelbarcode:"):
                        b_num, b_bc = line.split(":", 1)
                        b_num, b_bc = b_num.strip(), b_bc.strip()
                        if b_bc:
                            barcode_map[b_num] = {"barcode": b_bc, "board_number": b_num}
            if barcode_map:
                return barcode_map
        except Exception:
            pass

    # 3. barcodes.txt
    bc_path = os.path.join(folder, "barcodes.txt")
    if os.path.isfile(bc_path):
        try:
            with open(bc_path, "r", encoding="utf-8", errors="ignore") as f:
                idx = 0
                for line in f:
                    line = line.strip()
                    if "board barcode" in line.lower() and ":" in line:
                        b_bc = line.split(":", 1)[1].strip()
                        if b_bc:
                            barcode_map[str(idx)] = {"barcode": b_bc, "board_number": str(idx)}
                            idx += 1
            if barcode_map:
                return barcode_map
        except Exception:
            pass

    # 4. 3D_rep.txt header BC:
    rep_path = os.path.join(folder, "3D_rep.txt")
    if os.path.isfile(rep_path):
        try:
            with open(rep_path, "r", encoding="utf-8", errors="ignore") as f:
                head = f.readline()
            m = re.search(r"BC:\s*([^\s,]+)", head)
            if m and m.group(1).strip():
                bc = m.group(1).strip()
                return {"0": {"barcode": bc, "board_number": "0"}}
        except Exception:
            pass

    return {"0": {"barcode": "UNKNOWN", "board_number": "0"}}


def extract_refdes_from_filename(filename):
    """Exact refdes extraction from V3_try.py."""
    if not filename:
        return None
    stem = os.path.splitext(os.path.basename(filename))[0]
    stem_cleaned = re.sub(
        r"_(?:falsecall|truecall|unknown|pass|fail|crop).*$",
        "",
        stem,
        flags=re.IGNORECASE,
    )
    tokens = [t for t in re.split(r"[_\-]", stem_cleaned) if t]
    for token in reversed(tokens):
        if re.match(r"^[a-zA-Z]+\d+[a-zA-Z0-9]*$", token):
            return token.lower()
    m = re.search(r"(?:^|[_\-])([a-zA-Z]+\d+[a-zA-Z0-9]*)", stem_cleaned)
    if m:
        return m.group(1).lower()
    m = re.search(r"([a-zA-Z]+\d+)", stem_cleaned)
    return m.group(1).lower() if m else None


def read_rep_file(folder, error_map):
    """Read and parse cpi*.rep file (exact V3_try.py logic, read-only)."""
    rep_dict = {}
    try:
        rep_files = [
            f for f in os.listdir(folder)
            if f.lower().startswith("cpi") and f.lower().endswith(".rep")
        ]
        if not rep_files:
            return {}
        rep_path = os.path.join(folder, rep_files[0])
        with open(rep_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()

        data_start_idx = 0
        for idx, line in enumerate(lines):
            if "RefDes" in line and "Feeder" in line:
                data_start_idx = idx + 1
                break

        for line in lines[data_start_idx:]:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) < 9:
                continue
            refdes_raw = parts[0]
            refdes = refdes_raw.split(":")[-1].lower() if ":" in refdes_raw else refdes_raw.lower()
            err_code = parts[8]
            if err_code != "0":
                raw_comment = " ".join(parts[9:]).strip() if len(parts) > 9 else "Unknown Defect"
                rep_dict[refdes] = get_standardized_comment(raw_comment, error_map)
    except Exception:
        pass
    return rep_dict


def _lookup_rep_defect(refdes, rep_dict):
    if not refdes or not rep_dict:
        return ""
    comment = rep_dict.get(refdes, "")
    if comment:
        return comment
    for k, v in rep_dict.items():
        if (
            k == refdes
            or k.startswith(f"{refdes}-")
            or k.startswith(f"{refdes}_")
            or refdes.startswith(f"{k}-")
            or refdes.startswith(f"{k}_")
        ):
            return v
    return ""


def _resolve_local_model_path(weight_path, cache_locally=True):
    """Optionally copy .pt weight from SMB to local cache/weights for fast, reliable CPU loading."""
    if not cache_locally:
        return weight_path
    os.makedirs(config.CACHE_WEIGHTS_DIR, exist_ok=True)
    local_path = os.path.join(config.CACHE_WEIGHTS_DIR, os.path.basename(weight_path))
    try:
        src_stat = os.stat(weight_path)
        if os.path.isfile(local_path):
            dst_stat = os.stat(local_path)
            if dst_stat.st_size == src_stat.st_size and abs(dst_stat.st_mtime - src_stat.st_mtime) < 2.0:
                return local_path
        shutil.copy2(weight_path, local_path)
        return local_path
    except Exception:
        return weight_path


def _write_local_yolo_json(out_dir, board_code, model_filename, serial_number, final_result,
                           start_dt, end_dt, total_images, falsecall_count, truecall_count,
                           total_unknown, image_details):
    """Write yoloAI.json strictly inside local dry_run_outputs/<job_id>/<folder_name>/."""
    os.makedirs(out_dir, exist_ok=True)
    json_path = os.path.join(out_dir, "yoloAI.json")
    payload = {
        "mode": "dry_run",
        "board_code": board_code,
        "model": model_filename,
        "serial_number": serial_number,
        "final_result": final_result,
        "start_time": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "end_time": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "duration_sec": round((end_dt - start_dt).total_seconds(), 3),
        "total_images": total_images,
        "falsecall_count": falsecall_count,
        "truecall_count": truecall_count,
        "unknown_count": total_unknown,
        "images": image_details,
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return json_path


def _append_local_summary_ini(ini_path, folder_name, serial_number, start_dt, end_dt,
                              final_result, model_filename, total_images, falsecall_count,
                              truecall_count, total_unknown, defects_summary, output_subdir):
    """Append a line in exact V3_try.py / Yolo web dashboard summary.ini format."""
    os.makedirs(os.path.dirname(ini_path), exist_ok=True)
    time_taken = (end_dt - start_dt).total_seconds()
    summary_line = (
        f"{start_dt.strftime('%Y-%m-%d %H:%M:%S')},"
        f"{end_dt.strftime('%Y-%m-%d %H:%M:%S')},"
        f"{final_result},{model_filename},{total_images},"
        f"{falsecall_count},{truecall_count},{total_unknown},"
        f"{time_taken:.2f},{defects_summary},{output_subdir}"
    )
    summary_key = f"{folder_name}|{serial_number}"
    need_header = not os.path.isfile(ini_path)
    with open(ini_path, "a", encoding="utf-8") as f:
        if need_header:
            f.write("[Data]\n")
        f.write(f"{summary_key} = {summary_line}\n")


# =============================================================================
# BACKGROUND DRY-RUN RUNNER SINGLETON
# =============================================================================

class DryRunRunner:
    def __init__(self):
        self._lock = threading.Lock()
        self._pause_event = threading.Event()
        self._pause_event.set()  # set = not paused
        self._stop_event = threading.Event()
        self._thread = None
        self.state = {
            "running": False,
            "paused": False,
            "status": "idle",
            "job_id": "",
            "started_at": "",
            "finished_at": "",
            "total_models": 0,
            "completed_models": 0,
            "total_boards": 0,
            "completed_boards": 0,
            "pass_boards": 0,
            "fail_boards": 0,
            "images_processed": 0,
            "current_model": "",
            "current_folder": "",
            "current_image": "",
            "last_result": "",
            "eta_sec": None,
            "confidence_threshold": 0.98,
            "error": None,
            "logs": deque(maxlen=500),
        }

    def _log(self, msg):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        with self._lock:
            self.state["logs"].append(f"[{ts}] {msg}")

    def get_status(self):
        with self._lock:
            st = dict(self.state)
            st["logs"] = list(self.state["logs"])
        st["recent_results"] = db.get_recent_board_results(limit=20)
        return st

    def pause(self):
        with self._lock:
            if not self.state["running"]:
                return False
            self.state["paused"] = True
            self.state["status"] = "paused"
            self._pause_event.clear()
        self._log("Job paused by user.")
        return True

    def resume(self):
        with self._lock:
            if not self.state["running"]:
                return False
            self.state["paused"] = False
            self.state["status"] = "running"
            self._pause_event.set()
        self._log("Job resumed by user.")
        return True

    def stop(self):
        with self._lock:
            if not self.state["running"]:
                return False
            self.state["status"] = "stopping"
            self._stop_event.set()
            self._pause_event.set()
        self._log("Stop requested — finishing current step safely...")
        return True

    def _build_queue(self, models_list, max_boards_per_model, skip_already_tested, custom_folders):
        """Return ordered dict {model_name: [folder_dict, ...]}."""
        tested_paths = db.get_tested_folder_paths() if skip_already_tested else set()
        queue = defaultdict(list)

        if custom_folders:
            for item in custom_folders:
                fpath = item.get("folder_path") if isinstance(item, dict) else str(item)
                if not fpath or not os.path.isdir(fpath):
                    continue
                if skip_already_tested and fpath in tested_paths:
                    continue
                fname = os.path.basename(fpath)
                mod = (item.get("model") if isinstance(item, dict) else "") or extract_board_model(
                    os.path.join(fpath, "3D_rep.txt")
                )
                if not mod:
                    continue
                mach = (item.get("machine") if isinstance(item, dict) else "") or (
                    fname.split("[@$@]", 1)[0] if "[@$@]" in fname else ""
                )
                rdate = (item.get("run_date") if isinstance(item, dict) else "") or analyzer._parse_folder_date(fname)
                queue[mod].append(
                    {
                        "folder_path": fpath,
                        "folder_name": fname,
                        "machine": mach,
                        "run_date": rdate,
                        "model": mod,
                    }
                )
            return dict(queue)

        for mod_name in (models_list or []):
            clean_mod = analyzer._norm_model(mod_name)
            if not clean_mod:
                continue
            w = analyzer.get_weight_info(clean_mod)
            if not w:
                continue
            discovered = db.get_discovered_folders_for_model(clean_mod, limit=max(50, max_boards_per_model * 5))
            picked = []
            for d in discovered:
                if skip_already_tested and d["folder_path"] in tested_paths:
                    continue
                picked.append(d)
                if len(picked) >= max_boards_per_model:
                    break
            if picked:
                queue[clean_mod] = picked

        return dict(queue)

    def start_job(
        self,
        models_list=None,
        max_boards_per_model=5,
        confidence_threshold=None,
        skip_already_tested=True,
        custom_folders=None,
        notes="",
        run_async=True,
    ):
        with self._lock:
            if self.state["running"]:
                return False, "A dry-run job is already running.", None

        settings = config.load_settings()
        conf_th = float(confidence_threshold if confidence_threshold is not None else settings["confidence_threshold"])
        max_b = max(1, int(max_boards_per_model or settings["default_max_boards_per_model"]))

        queue = self._build_queue(models_list, max_b, skip_already_tested, custom_folders)
        total_models = len(queue)
        total_boards = sum(len(v) for v in queue.values())
        if total_boards == 0:
            return False, "No untested folders with trained .pt weights found in selection. Run Folder Discovery first.", None

        job_id = datetime.datetime.now().strftime("DR_%Y%m%d_%H%M%S")
        db.create_job(job_id, total_models, total_boards, conf_th, max_b, notes=notes)

        self._stop_event.clear()
        self._pause_event.set()
        with self._lock:
            self.state.update(
                {
                    "running": True,
                    "paused": False,
                    "status": "running",
                    "job_id": job_id,
                    "started_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "finished_at": "",
                    "total_models": total_models,
                    "completed_models": 0,
                    "total_boards": total_boards,
                    "completed_boards": 0,
                    "pass_boards": 0,
                    "fail_boards": 0,
                    "images_processed": 0,
                    "current_model": "",
                    "current_folder": "",
                    "current_image": "",
                    "last_result": "",
                    "eta_sec": None,
                    "confidence_threshold": conf_th,
                    "error": None,
                }
            )
            self.state["logs"].clear()

        self._log(
            f"[JOB {job_id}] Started DRY-RUN (read-only): {total_models} model(s), "
            f"{total_boards} board(s), conf>={conf_th:.2f}"
        )

        if run_async:
            self._thread = threading.Thread(
                target=self._run_worker,
                args=(job_id, queue, conf_th, settings),
                daemon=True,
            )
            self._thread.start()
        else:
            self._run_worker(job_id, queue, conf_th, settings)

        return True, f"Dry-run job {job_id} started.", job_id

    def _run_worker(self, job_id, queue, conf_th, settings):
        job_dir = os.path.join(config.DRY_RUN_OUTPUTS_DIR, job_id)
        os.makedirs(job_dir, exist_ok=True)
        ini_path = os.path.join(job_dir, "summary_dryrun.ini")
        error_map = load_error_code_map(settings.get("error_code_file", ""))
        cache_weights = settings.get("cache_weights_locally", True)

        t_job_start = time.time()
        completed_models = 0
        completed_boards = 0

        try:
            from ultralytics import YOLO
        except Exception as e:
            err = f"Failed to import ultralytics: {e}"
            self._log(f"[ERROR] {err}")
            db.update_job(job_id, status="error", finished_at=db._now_str(), notes=err)
            with self._lock:
                self.state["running"] = False
                self.state["status"] = "error"
                self.state["error"] = err
            return

        try:
            for model_name, folders in queue.items():
                if self._stop_event.is_set():
                    break

                with self._lock:
                    self.state["current_model"] = model_name

                w_info = analyzer.get_weight_info(model_name)
                if not w_info or not os.path.isfile(w_info["path"]):
                    self._log(f"[WARN] Missing .pt weight for {model_name}, skipping {len(folders)} folder(s).")
                    completed_models += 1
                    completed_boards += len(folders)
                    db.update_job(job_id, completed_models=completed_models, completed_boards=completed_boards)
                    with self._lock:
                        self.state["completed_models"] = completed_models
                        self.state["completed_boards"] = completed_boards
                    continue

                model_filename = w_info["filename"]
                local_w_path = _resolve_local_model_path(w_info["path"], cache_locally=cache_weights)
                self._log(f"[MODEL] Loading {model_filename} ({len(folders)} board(s))...")
                try:
                    model = YOLO(local_w_path)
                except Exception as e:
                    self._log(f"[ERROR] Failed loading {model_filename}: {e}")
                    completed_models += 1
                    completed_boards += len(folders)
                    db.update_job(job_id, completed_models=completed_models, completed_boards=completed_boards)
                    with self._lock:
                        self.state["completed_models"] = completed_models
                        self.state["completed_boards"] = completed_boards
                    continue

                for finfo in folders:
                    self._pause_event.wait()
                    if self._stop_event.is_set():
                        break

                    fpath = finfo["folder_path"]
                    fname = finfo["folder_name"]
                    mach = finfo.get("machine") or (fname.split("[@$@]", 1)[0] if "[@$@]" in fname else "")
                    rdate = finfo.get("run_date") or analyzer._parse_folder_date(fname)
                    bay = config.get_machine_meta(mach).get("bay", "-")

                    with self._lock:
                        self.state["current_folder"] = fname
                        self.state["current_image"] = ""

                    if not os.path.isdir(fpath):
                        self._log(f"  [SKIP] Folder unreachable: {fname}")
                        completed_boards += 1
                        continue

                    start_dt = datetime.datetime.now()
                    board_code = extract_board_model(os.path.join(fpath, "3D_rep.txt")) or model_name
                    serial_map = extract_barcode_nonblocking(fpath)
                    serial_number = next(iter(serial_map.values())).get("barcode", "UNKNOWN") if serial_map else "UNKNOWN"

                    # Match E*.jpg/jpeg/png (exact V3_try.py filter)
                    try:
                        image_files = sorted(
                            f for f in os.listdir(fpath)
                            if f.lower().endswith((".png", ".jpg", ".jpeg")) and f.upper().startswith("E")
                        )
                    except Exception as e:
                        self._log(f"  [ERR] Cannot list {fname}: {e}")
                        completed_boards += 1
                        continue

                    falsecall_count = 0
                    truecall_count = 0
                    unknown_count = 0
                    confs = []
                    defect_tokens = []
                    image_rows = []
                    json_image_details = []

                    if not image_files:
                        final_result = "PASS"
                        self._log(f"  [PASS] {fname} | Model: {board_code} | 0 E-images (perfect board)")
                    else:
                        rep_dict = read_rep_file(fpath, error_map)
                        comp_statuses = []

                        for img_file in image_files:
                            self._pause_event.wait()
                            if self._stop_event.is_set():
                                break

                            img_path = os.path.join(fpath, img_file)
                            with self._lock:
                                self.state["current_image"] = img_file

                            t_img = time.time()
                            try:
                                results = model(img_path, verbose=False)
                                probs = results[0].probs
                                top1_conf = float(probs.top1conf.item())
                                class_idx = int(probs.top1)
                                raw_cls = str(results[0].names[class_idx])
                                class_name = raw_cls if top1_conf >= conf_th else "unknown"
                            except Exception as e:
                                self._log(f"    [ERR] Inference failed on {img_file}: {e}")
                                top1_conf = 0.0
                                class_name = "unknown"

                            refdes = extract_refdes_from_filename(img_file) or ""
                            rep_defect = _lookup_rep_defect(refdes, rep_dict)
                            is_3d_override = False
                            if rep_defect and rep_defect.upper() in config.DEFECT_3D_OVERRIDE_LIST:
                                class_name = "truecall"
                                is_3d_override = True

                            cls_low = class_name.lower()
                            if cls_low == "falsecall":
                                res_status = "PASS"
                                falsecall_count += 1
                            else:
                                res_status = "FAIL"
                                if cls_low == "truecall":
                                    truecall_count += 1
                                else:
                                    unknown_count += 1

                            comp_statuses.append(res_status)
                            confs.append(top1_conf)
                            img_dur = round(time.time() - t_img, 4)

                            base_img = os.path.splitext(img_file)[0]
                            if cls_low == "falsecall":
                                defect_tokens.append(f"{base_img}_falsecall")
                            elif rep_defect:
                                defect_tokens.append(f"{base_img}_{cls_low}_{rep_defect.replace(' ', '')}")
                            else:
                                defect_tokens.append(f"{base_img}_{cls_low}")

                            image_rows.append(
                                {
                                    "image_name": img_file,
                                    "image_path": img_path,
                                    "refdes": refdes,
                                    "predicted_class": class_name,
                                    "confidence": round(top1_conf, 5),
                                    "result_status": res_status,
                                    "rep_defect": rep_defect,
                                    "is_3d_override": is_3d_override,
                                    "duration_sec": img_dur,
                                }
                            )
                            json_image_details.append(
                                {
                                    "image": img_file,
                                    "refdes": refdes,
                                    "class": class_name,
                                    "confidence": round(top1_conf, 5),
                                    "result": res_status,
                                    "rep_defect": rep_defect,
                                    "is_3d_override": is_3d_override,
                                }
                            )
                            with self._lock:
                                self.state["images_processed"] += 1

                        if self._stop_event.is_set():
                            break
                        final_result = "PASS" if comp_statuses and all(s == "PASS" for s in comp_statuses) else "FAIL"

                    end_dt = datetime.datetime.now()
                    duration_sec = round((end_dt - start_dt).total_seconds(), 3)
                    avg_conf = round(sum(confs) / len(confs), 5) if confs else 0.0
                    defects_summary = "|".join(defect_tokens)
                    out_board_dir = os.path.join(job_dir, fname)

                    # Write local-only dry-run artifacts (NEVER touches network folder!)
                    json_path = _write_local_yolo_json(
                        out_board_dir,
                        board_code,
                        model_filename,
                        serial_number,
                        final_result,
                        start_dt,
                        end_dt,
                        len(image_rows),
                        falsecall_count,
                        truecall_count,
                        unknown_count,
                        json_image_details,
                    )
                    _append_local_summary_ini(
                        ini_path,
                        fname,
                        serial_number,
                        start_dt,
                        end_dt,
                        final_result,
                        model_filename,
                        len(image_rows),
                        falsecall_count,
                        truecall_count,
                        unknown_count,
                        defects_summary,
                        out_board_dir,
                    )

                    db.record_board_result(
                        {
                            "job_id": job_id,
                            "model": model_name,
                            "machine": mach,
                            "bay": bay,
                            "folder_name": fname,
                            "folder_path": fpath,
                            "run_date": rdate,
                            "serial_number": serial_number,
                            "final_result": final_result,
                            "total_images": len(image_rows),
                            "falsecall_count": falsecall_count,
                            "truecall_count": truecall_count,
                            "unknown_count": unknown_count,
                            "duration_sec": duration_sec,
                            "avg_conf": avg_conf,
                            "defects_summary": defects_summary,
                            "yolo_json_path": json_path,
                        },
                        image_rows,
                    )

                    completed_boards += 1
                    elapsed = time.time() - t_job_start
                    rem = max(0, self.state["total_boards"] - completed_boards)
                    eta = round((elapsed / completed_boards) * rem, 1) if completed_boards > 0 else None

                    db.update_job(job_id, completed_boards=completed_boards)
                    with self._lock:
                        self.state["completed_boards"] = completed_boards
                        self.state["last_result"] = f"{fname} -> {final_result}"
                        self.state["eta_sec"] = eta
                        if final_result == "PASS":
                            self.state["pass_boards"] += 1
                        else:
                            self.state["fail_boards"] += 1

                    self._log(
                        f"  [{final_result}] {fname} | {len(image_rows)} imgs "
                        f"(FC:{falsecall_count} TC:{truecall_count} UNK:{unknown_count}) | {duration_sec:.2f}s"
                    )

                # Release model memory before switching
                del model
                gc.collect()
                completed_models += 1
                db.update_job(job_id, completed_models=completed_models)
                with self._lock:
                    self.state["completed_models"] = completed_models

            final_status = "stopped" if self._stop_event.is_set() else "completed"
            db.update_job(job_id, status=final_status, finished_at=db._now_str())
            self._log(f"[JOB {job_id}] Finished with status: {final_status.upper()}")
            with self._lock:
                self.state["status"] = final_status
                self.state["current_image"] = ""
        except Exception as e:
            err = str(e)
            self._log(f"[ERROR] Unexpected job error: {err}")
            db.update_job(job_id, status="error", finished_at=db._now_str(), notes=err)
            with self._lock:
                self.state["status"] = "error"
                self.state["error"] = err
        finally:
            with self._lock:
                self.state["running"] = False
                self.state["paused"] = False
                self.state["finished_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


runner = DryRunRunner()


# =============================================================================
# EXPORT HELPERS
# =============================================================================

def export_gate_report_excel(output_path):
    """Export formatted Excel report with Gate 1/2/3 comparison, board results, and image feedback."""
    overview = analyzer.get_overview_summary()
    catalog = analyzer.build_unified_model_catalog()
    boards = db.get_all_board_results(limit=5000)
    images = db.get_all_image_results(limit=10000)

    wb = openpyxl.Workbook()
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    # Sheet 1: Summary KPIs
    ws1 = wb.active
    ws1.title = "Summary_KPIs"
    ws1.append(["Metric", "Value"])
    ws1["A1"].fill = header_fill
    ws1["B1"].fill = header_fill
    ws1["A1"].font = header_font
    ws1["B1"].font = header_font
    for k, v in overview["kpis"].items():
        ws1.append([k, v])
    ws1.column_dimensions["A"].width = 32
    ws1.column_dimensions["B"].width = 18

    # Sheet 2: Model Gate Readiness
    ws2 = wb.create_sheet("Model_Gate_Readiness")
    cols2 = [
        "Model", "Machines", "Bays", "Hist_Min_Date", "Hist_Max_Date", "Hist_Total_Boards",
        "Has_Weights", "Gate1_Best_Top1_Pct", "Discovered_Folders",
        "Live_Boards", "Live_Insp_Pct", "Live_Verdict",
        "DryRun_Boards", "DryRun_Pass", "DryRun_Fail", "DryRun_FC", "DryRun_TC", "DryRun_UNK",
        "DryRun_Insp_Pct", "DryRun_Verdict",
        "Combined_Boards", "Combined_Insp_Pct", "Combined_Verdict",
        "Feedback_Status", "Engineer", "Notes", "Gate_Override",
    ]
    ws2.append(cols2)
    for c_idx in range(1, len(cols2) + 1):
        cell = ws2.cell(row=1, column=c_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")
    for m in catalog:
        ws2.append([
            m["model"], ", ".join(m["machines"]), ", ".join(m["bays"]), m["min_date"], m["max_date"],
            m["hist_total_boards"], "YES" if m["has_weights"] else "NO", m["best_top1_pct"],
            m["discovered_folders"],
            m["live_boards"], m["live_insp_pct"], m["live_verdict"],
            m["dry_boards"], m["dry_pass"], m["dry_fail"], m["dry_false_calls"],
            m["dry_true_calls"], m["dry_unknown_calls"], m["dry_insp_pct"], m["dry_verdict"],
            m["comb_boards"], m["comb_insp_pct"], m["comb_verdict"],
            m["fb_status"], m["fb_engineer"], m["fb_notes"], m["fb_gate_override"],
        ])

    # Sheet 3: Dry-Run Board Results
    ws3 = wb.create_sheet("DryRun_Board_Results")
    cols3 = [
        "Job_ID", "Model", "Machine", "Bay", "Run_Date", "Folder_Name", "Serial_Number",
        "Final_Result", "Total_Images", "FalseCall", "TrueCall", "Unknown",
        "Avg_Conf", "Duration_Sec", "Created_At", "Defects_Summary",
    ]
    ws3.append(cols3)
    for c_idx in range(1, len(cols3) + 1):
        cell = ws3.cell(row=1, column=c_idx)
        cell.fill = header_fill
        cell.font = header_font
    for b in boards:
        ws3.append([
            b["job_id"], b["model"], b["machine"], b["bay"], b["run_date"], b["folder_name"],
            b["serial_number"], b["final_result"], b["total_images"], b["falsecall_count"],
            b["truecall_count"], b["unknown_count"], b["avg_conf"], b["duration_sec"],
            b["created_at"], b["defects_summary"],
        ])

    # Sheet 4: Image Details & Feedback
    ws4 = wb.create_sheet("Image_Details_Feedback")
    cols4 = [
        "Job_ID", "Model", "Folder_Name", "Image_Name", "RefDes",
        "Predicted_Class", "Confidence", "Result_Status", "Rep_Defect", "Is_3D_Override",
        "Duration_Sec", "Human_Label", "Human_Note", "Reviewed_At",
    ]
    ws4.append(cols4)
    for c_idx in range(1, len(cols4) + 1):
        cell = ws4.cell(row=1, column=c_idx)
        cell.fill = header_fill
        cell.font = header_font
    for ir in images:
        ws4.append([
            ir["job_id"], ir["model"], ir["folder_name"], ir["image_name"], ir["refdes"],
            ir["predicted_class"], ir["confidence"], ir["result_status"], ir["rep_defect"],
            "YES" if ir["is_3d_override"] else "NO", ir["duration_sec"],
            ir["human_label"] or "", ir["human_note"] or "", ir["reviewed_at"] or "",
        ])

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    wb.save(output_path)
    return output_path


def export_summary_ini(output_path, job_id=None):
    """Export all (or one job's) dry-run board results in exact summary.ini format."""
    boards = db.get_all_board_results(job_id=job_id, limit=50000)
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("[Data]\n")
        for b in reversed(boards):
            key = f"{b['folder_name']}|{b['serial_number']}"
            ts = b["created_at"] or ""
            line = (
                f"{ts},{ts},{b['final_result']},{b['model']}.pt,{b['total_images']},"
                f"{b['falsecall_count']},{b['truecall_count']},{b['unknown_count']},"
                f"{float(b['duration_sec'] or 0.0):.2f},{b['defects_summary'] or ''},"
                f"{os.path.dirname(b['yolo_json_path'] or '')}"
            )
            f.write(f"{key} = {line}\n")
    return output_path
