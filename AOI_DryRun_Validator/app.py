import os
import sys
import socket
import datetime
import traceback
from werkzeug.utils import secure_filename
from flask import Flask, render_template, request, jsonify, send_file

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
os.chdir(BASE_DIR)

import config
import db
import analyzer
import dry_run_engine

db.init_db()

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MB Excel upload

try:
    HOSTNAME = socket.gethostname()
except Exception:
    HOSTNAME = "LOCALHOST"


@app.route("/")
def index():
    settings = config.load_settings()
    return render_template(
        "index.html",
        hostname=HOSTNAME,
        port=config.PORT,
        settings=settings,
        archive_roots=config.get_all_archive_roots(settings),
    )


# =============================================================================
# CATALOG, OVERVIEW & DISCOVERY APIs
# =============================================================================

@app.route("/api/overview")
def api_overview():
    try:
        data = analyzer.get_overview_summary()
        data["discovery"] = analyzer.get_discovery_status()
        dr = dry_run_engine.runner.get_status()
        data["dryrun_running"] = dr["running"]
        data["dryrun_status"] = dr["status"]
        return jsonify({"status": "ok", **data})
    except Exception as e:
        traceback.print_exc()
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/api/models")
def api_models():
    try:
        catalog = analyzer.build_unified_model_catalog()
        q = (request.args.get("q") or "").strip().lower()
        machine = (request.args.get("machine") or "").strip().upper()
        trained = (request.args.get("trained") or "all").strip().lower()
        verdict = (request.args.get("verdict") or "all").strip().upper()
        has_disc = (request.args.get("discovered") or "all").strip().lower()
        has_dry = (request.args.get("dry_tested") or "all").strip().lower()
        fb_status = (request.args.get("fb_status") or "all").strip().lower()

        filtered = []
        for m in catalog:
            if q and q not in m["model"].lower() and not any(q in mx.lower() for mx in m["machines"]):
                continue
            if machine and machine != "ALL" and machine not in [mx.upper() for mx in m["machines"]]:
                continue
            if trained == "yes" and not m["has_weights"]:
                continue
            if trained == "no" and m["has_weights"]:
                continue
            if verdict != "ALL" and m["comb_verdict"].upper() != verdict:
                continue
            if has_disc == "yes" and m["discovered_folders"] == 0:
                continue
            if has_disc == "no" and m["discovered_folders"] > 0:
                continue
            if has_dry == "yes" and m["dry_boards"] == 0:
                continue
            if has_dry == "no" and m["dry_boards"] > 0:
                continue
            if fb_status != "all":
                if fb_status == "unreviewed" and m["fb_status"]:
                    continue
                if fb_status != "unreviewed" and m["fb_status"].lower() != fb_status:
                    continue
            filtered.append(m)

        return jsonify({"status": "ok", "total": len(catalog), "count": len(filtered), "models": filtered})
    except Exception as e:
        traceback.print_exc()
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/api/reload_excel", methods=["POST"])
def api_reload_excel():
    try:
        target_excel = None
        if "file" in request.files and request.files["file"].filename:
            f = request.files["file"]
            fname = secure_filename(f.filename)
            if not fname.lower().endswith((".xlsx", ".xlsm")):
                return jsonify({"status": "error", "error": "Only .xlsx or .xlsm files are supported"}), 400
            save_path = os.path.join(config.UPLOADS_DIR, fname)
            f.save(save_path)
            config.save_settings({"aoi_history_excel": save_path})
            target_excel = save_path
        res = analyzer.reload_base_data(target_excel)
        return jsonify({"status": "ok", **res})
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/api/discover", methods=["POST"])
def api_discover():
    data = request.get_json(silent=True) or {}
    models = data.get("models") or None
    machines = data.get("machines") or None
    use_tier1 = bool(data.get("use_tier1", True))
    use_tier2 = bool(data.get("use_tier2", False))
    max_per_model = max(1, min(100, int(data.get("max_per_model", 20))))
    ok, msg = analyzer.start_discovery_job(
        model_names=models,
        machines_filter=machines,
        use_tier1=use_tier1,
        use_tier2=use_tier2,
        max_per_model=max_per_model,
    )
    return jsonify({"status": "ok" if ok else "busy", "message": msg}), (200 if ok else 409)


@app.route("/api/discover/stop", methods=["POST"])
def api_discover_stop():
    stopped = analyzer.stop_discovery_job()
    return jsonify({"status": "ok", "stopped": stopped})


@app.route("/api/discover/status")
def api_discover_status():
    return jsonify({"status": "ok", **analyzer.get_discovery_status()})


@app.route("/api/browse_network")
def api_browse_network():
    try:
        settings = config.load_settings()
        archive_root = request.args.get("archive_root") or settings["primary_archive_root"]
        date_str = request.args.get("date") or datetime.date.today().strftime("%Y-%m-%d")
        machine = request.args.get("machine") or ""
        limit = max(10, min(500, int(request.args.get("limit", 120))))
        res = analyzer.browse_network_date(archive_root, date_str, machine_filter=machine, limit=limit)
        return jsonify({"status": "ok", **res})
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 400


# =============================================================================
# DRY-RUN JOB APIs
# =============================================================================

@app.route("/api/dryrun/start", methods=["POST"])
def api_dryrun_start():
    data = request.get_json(silent=True) or {}
    models = data.get("models") or None
    custom_folders = data.get("custom_folders") or None
    max_boards = data.get("max_boards_per_model")
    conf_th = data.get("confidence_threshold")
    skip_tested = bool(data.get("skip_already_tested", True))
    notes = str(data.get("notes") or "")

    ok, msg, job_id = dry_run_engine.runner.start_job(
        models_list=models,
        max_boards_per_model=max_boards,
        confidence_threshold=conf_th,
        skip_already_tested=skip_tested,
        custom_folders=custom_folders,
        notes=notes,
        run_async=True,
    )
    return jsonify({"status": "ok" if ok else "error", "message": msg, "job_id": job_id}), (200 if ok else 400)


@app.route("/api/dryrun/pause", methods=["POST"])
def api_dryrun_pause():
    return jsonify({"status": "ok", "paused": dry_run_engine.runner.pause()})


@app.route("/api/dryrun/resume", methods=["POST"])
def api_dryrun_resume():
    return jsonify({"status": "ok", "resumed": dry_run_engine.runner.resume()})


@app.route("/api/dryrun/stop", methods=["POST"])
def api_dryrun_stop():
    return jsonify({"status": "ok", "stopping": dry_run_engine.runner.stop()})


@app.route("/api/dryrun/status")
def api_dryrun_status():
    return jsonify({"status": "ok", **dry_run_engine.runner.get_status()})


@app.route("/api/dryrun/jobs")
def api_dryrun_jobs():
    return jsonify({"status": "ok", "jobs": db.list_jobs(limit=50)})


# =============================================================================
# MODEL DRILL-DOWN, IMAGE PREVIEW & FEEDBACK APIs
# =============================================================================

@app.route("/api/model/<path:model_name>")
def api_model_detail(model_name):
    entry = analyzer.get_model_entry(model_name)
    if not entry:
        return jsonify({"status": "not_found", "error": f"Model not found in AOI history: {model_name}"}), 404
    discovered = db.get_discovered_folders_for_model(model_name, limit=200)
    boards = db.get_board_results_for_model(model_name, limit=200)
    images = db.get_image_results_for_model(model_name, limit=500)
    feedback = db.get_model_feedback(model_name) or {}
    return jsonify(
        {
            "status": "ok",
            "model": entry,
            "discovered_folders": discovered,
            "board_results": boards,
            "image_results": images,
            "feedback": feedback,
        }
    )


def _is_safe_archive_image(img_path):
    """Ensure image path resides strictly inside a configured archive root and is a valid image."""
    if not img_path:
        return False
    ext = os.path.splitext(img_path)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png"):
        return False
    norm_target = os.path.normcase(os.path.normpath(img_path))
    if ".." in norm_target.split(os.sep):
        return False
    allowed_roots = config.get_all_archive_roots()
    for root in allowed_roots:
        norm_root = os.path.normcase(os.path.normpath(root)).rstrip("\\/") + os.sep
        if norm_target.startswith(norm_root):
            return os.path.isfile(img_path)
    return False


@app.route("/api/image")
def api_image():
    img_path = request.args.get("path", "").strip()
    if not _is_safe_archive_image(img_path):
        return jsonify({"status": "error", "error": "Image path invalid, forbidden, or not found"}), 403
    ext = os.path.splitext(img_path)[1].lower()
    mime = "image/png" if ext == ".png" else "image/jpeg"
    return send_file(img_path, mimetype=mime)


@app.route("/api/feedback/model", methods=["POST"])
def api_feedback_model():
    data = request.get_json(silent=True) or {}
    model = (data.get("model") or "").strip()
    if not model:
        return jsonify({"status": "error", "error": "model is required"}), 400
    saved = db.save_model_feedback(
        model_name=model,
        status=data.get("status", ""),
        engineer=data.get("engineer", ""),
        notes=data.get("notes", ""),
        gate_override=data.get("gate_override", ""),
    )
    return jsonify({"status": "ok", "feedback": saved})


@app.route("/api/feedback/image", methods=["POST"])
def api_feedback_image():
    data = request.get_json(silent=True) or {}
    image_id = data.get("image_id")
    if image_id is None:
        return jsonify({"status": "error", "error": "image_id is required"}), 400
    saved = db.save_image_feedback(
        image_id=image_id,
        human_label=data.get("human_label", ""),
        human_note=data.get("human_note", ""),
    )
    if not saved:
        return jsonify({"status": "error", "error": "Image record not found"}), 404
    return jsonify({"status": "ok", "image": saved})


# =============================================================================
# EXPORT & SETTINGS APIs
# =============================================================================

@app.route("/api/export/excel")
def api_export_excel():
    try:
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(config.DRY_RUN_OUTPUTS_DIR, f"AOI_DryRun_Gate_Report_{ts}.xlsx")
        dry_run_engine.export_gate_report_excel(out_path)
        return send_file(out_path, as_attachment=True, download_name=os.path.basename(out_path))
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/api/export/ini")
def api_export_ini():
    try:
        job_id = request.args.get("job_id") or None
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        fname = f"summary_dryrun_{job_id or ts}.ini"
        out_path = os.path.join(config.DRY_RUN_OUTPUTS_DIR, fname)
        dry_run_engine.export_summary_ini(out_path, job_id=job_id)
        return send_file(out_path, as_attachment=True, download_name=fname)
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        saved = config.save_settings(data)
        return jsonify({"status": "ok", "settings": saved, "archive_roots": config.get_all_archive_roots(saved)})
    settings = config.load_settings()
    return jsonify({"status": "ok", "settings": settings, "archive_roots": config.get_all_archive_roots(settings)})


@app.route("/api/settings/test_paths", methods=["POST"])
def api_test_paths():
    settings = config.load_settings()
    checks = {
        "aoi_history_excel": os.path.isfile(settings["aoi_history_excel"]),
        "primary_archive_root": os.path.isdir(settings["primary_archive_root"]),
        "aop_machine_summary_dir": os.path.isdir(settings["aop_machine_summary_dir"]),
        "weights_dir": os.path.isdir(settings["weights_dir"]),
        "training_metrics_dir": os.path.isdir(settings["training_metrics_dir"]),
        "ini_summary_dir": os.path.isdir(settings["ini_summary_dir"]),
        "error_code_file": os.path.isfile(settings["error_code_file"]),
    }
    sec = {}
    for r in settings.get("secondary_archive_roots", []):
        sec[r] = os.path.isdir(r)
    return jsonify({"status": "ok", "checks": checks, "secondary_archive_roots": sec})


if __name__ == "__main__":
    print("[*] Initializing AOI Dry-Run Validator & Gate 2/3 Tracker...")
    try:
        analyzer.reload_base_data()
    except Exception as e:
        print(f"[!] Initial load warning: {e}")

    if os.getenv("OPEN_BROWSER", "") == "1":
        import threading
        import time
        import webbrowser

        def _open_when_ready():
            deadline = time.time() + 30.0
            while time.time() < deadline:
                try:
                    with socket.create_connection(("127.0.0.1", config.PORT), timeout=0.5):
                        webbrowser.open(f"http://127.0.0.1:{config.PORT}")
                        return
                except OSError:
                    time.sleep(0.25)

        threading.Thread(target=_open_when_ready, daemon=True).start()

    print("=================================================================")
    print(f"  AOI DRY-RUN VALIDATOR STARTED (STRICTLY READ-ONLY ON NETWORK)")
    print(f"  Local URL:  http://127.0.0.1:{config.PORT}")
    print(f"  Shared URL: http://{HOSTNAME}:{config.PORT}")
    print("=================================================================")
    app.run(host=config.HOST, port=config.PORT, debug=False, threaded=True)
