import sqlite3
import threading
import datetime
import os
import config

_write_lock = threading.Lock()


def _connect():
    conn = sqlite3.connect(config.DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def init_db():
    """Create all SQLite tables and indexes if they do not exist."""
    os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
    with _write_lock:
        conn = _connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS discovered_folders (
                    folder_path TEXT PRIMARY KEY,
                    folder_name TEXT,
                    archive_root TEXT,
                    machine TEXT,
                    run_date TEXT,
                    model TEXT,
                    e_img_count INTEGER DEFAULT 0,
                    has_3d_rep INTEGER DEFAULT 0,
                    source TEXT,
                    discovered_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_df_model ON discovered_folders(lower(model));
                CREATE INDEX IF NOT EXISTS idx_df_machine_date ON discovered_folders(upper(machine), run_date);

                CREATE TABLE IF NOT EXISTS dryrun_jobs (
                    job_id TEXT PRIMARY KEY,
                    created_at TEXT,
                    started_at TEXT,
                    finished_at TEXT,
                    status TEXT,
                    total_models INTEGER DEFAULT 0,
                    completed_models INTEGER DEFAULT 0,
                    total_boards INTEGER DEFAULT 0,
                    completed_boards INTEGER DEFAULT 0,
                    confidence_threshold REAL DEFAULT 0.98,
                    max_boards_per_model INTEGER DEFAULT 5,
                    notes TEXT
                );

                CREATE TABLE IF NOT EXISTS board_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT,
                    model TEXT,
                    machine TEXT,
                    bay TEXT,
                    folder_name TEXT,
                    folder_path TEXT,
                    run_date TEXT,
                    serial_number TEXT,
                    final_result TEXT,
                    total_images INTEGER DEFAULT 0,
                    falsecall_count INTEGER DEFAULT 0,
                    truecall_count INTEGER DEFAULT 0,
                    unknown_count INTEGER DEFAULT 0,
                    duration_sec REAL DEFAULT 0.0,
                    avg_conf REAL DEFAULT 0.0,
                    defects_summary TEXT,
                    yolo_json_path TEXT,
                    created_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_br_model ON board_results(lower(model));
                CREATE INDEX IF NOT EXISTS idx_br_job ON board_results(job_id);
                CREATE INDEX IF NOT EXISTS idx_br_folder ON board_results(folder_path);

                CREATE TABLE IF NOT EXISTS image_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    board_result_id INTEGER,
                    job_id TEXT,
                    model TEXT,
                    folder_name TEXT,
                    image_name TEXT,
                    image_path TEXT,
                    refdes TEXT,
                    predicted_class TEXT,
                    confidence REAL DEFAULT 0.0,
                    result_status TEXT,
                    rep_defect TEXT,
                    is_3d_override INTEGER DEFAULT 0,
                    duration_sec REAL DEFAULT 0.0,
                    human_label TEXT,
                    human_note TEXT,
                    reviewed_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_ir_board ON image_results(board_result_id);
                CREATE INDEX IF NOT EXISTS idx_ir_model ON image_results(lower(model));

                CREATE TABLE IF NOT EXISTS model_feedback (
                    model TEXT PRIMARY KEY,
                    status TEXT,
                    engineer TEXT,
                    notes TEXT,
                    gate_override TEXT,
                    updated_at TEXT
                );
                """
            )
            conn.commit()
        finally:
            conn.close()


def _now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# -----------------------------------------------------------------------------
# DISCOVERED FOLDERS
# -----------------------------------------------------------------------------

def upsert_discovered_folders(rows):
    """Batch upsert discovered network board folders."""
    if not rows:
        return 0
    now = _now_str()
    payload = [
        (
            r["folder_path"],
            r.get("folder_name") or os.path.basename(r["folder_path"]),
            r.get("archive_root", ""),
            r.get("machine", ""),
            r.get("run_date", ""),
            r.get("model", ""),
            int(r.get("e_img_count", 0) or 0),
            1 if r.get("has_3d_rep", True) else 0,
            r.get("source", "scan"),
            r.get("discovered_at") or now,
        )
        for r in rows
        if r.get("folder_path")
    ]
    if not payload:
        return 0
    with _write_lock:
        conn = _connect()
        try:
            conn.executemany(
                """
                INSERT INTO discovered_folders (
                    folder_path, folder_name, archive_root, machine, run_date,
                    model, e_img_count, has_3d_rep, source, discovered_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(folder_path) DO UPDATE SET
                    model = CASE WHEN excluded.model != '' THEN excluded.model ELSE discovered_folders.model END,
                    e_img_count = MAX(discovered_folders.e_img_count, excluded.e_img_count),
                    has_3d_rep = MAX(discovered_folders.has_3d_rep, excluded.has_3d_rep),
                    archive_root = CASE WHEN excluded.archive_root != '' THEN excluded.archive_root ELSE discovered_folders.archive_root END,
                    source = excluded.source,
                    discovered_at = excluded.discovered_at
                """,
                payload,
            )
            conn.commit()
        finally:
            conn.close()
    return len(payload)


def get_discovered_folder_counts_by_model():
    """Return {model_lower: {'count': N, 'with_imgs': M, 'machines': ..., 'min_date': ..., 'max_date': ...}}."""
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT
                lower(model) AS mkey,
                COUNT(*) AS cnt,
                SUM(CASE WHEN e_img_count > 0 THEN 1 ELSE 0 END) AS with_imgs,
                MIN(run_date) AS min_date,
                MAX(run_date) AS max_date
            FROM discovered_folders
            WHERE model IS NOT NULL AND model != ''
            GROUP BY lower(model)
            """
        ).fetchall()
        out = {}
        for r in rows:
            out[r["mkey"]] = {
                "count": int(r["cnt"] or 0),
                "with_imgs": int(r["with_imgs"] or 0),
                "min_date": r["min_date"] or "",
                "max_date": r["max_date"] or "",
            }
        return out
    finally:
        conn.close()


def get_discovered_folders_for_model(model_name, limit=500):
    """Return discovered folders for a model (preferring folders with E* images, newest first)."""
    mkey = str(model_name or "").replace(".pt", "").replace(".PT", "").strip().lower()
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT * FROM discovered_folders
            WHERE lower(model) = ?
            ORDER BY CASE WHEN e_img_count > 0 THEN 0 ELSE 1 END, run_date DESC, folder_name DESC
            LIMIT ?
            """,
            (mkey, int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_total_discovered_folders():
    conn = _connect()
    try:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM discovered_folders").fetchone()
        return int(row["cnt"] or 0) if row else 0
    finally:
        conn.close()


def get_scanned_machine_dates():
    """Return set of (MACHINE_UPPER, YYYY-MM-DD) already present in discovered_folders."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT DISTINCT upper(machine) AS mach, run_date FROM discovered_folders WHERE run_date != ''"
        ).fetchall()
        return {(r["mach"], r["run_date"]) for r in rows}
    finally:
        conn.close()


# -----------------------------------------------------------------------------
# DRY-RUN JOBS
# -----------------------------------------------------------------------------

def create_job(job_id, total_models, total_boards, confidence_threshold, max_boards_per_model, notes=""):
    now = _now_str()
    with _write_lock:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO dryrun_jobs (
                    job_id, created_at, started_at, status, total_models,
                    completed_models, total_boards, completed_boards,
                    confidence_threshold, max_boards_per_model, notes
                ) VALUES (?, ?, ?, 'running', ?, 0, ?, 0, ?, ?, ?)
                """,
                (
                    job_id,
                    now,
                    now,
                    int(total_models),
                    int(total_boards),
                    float(confidence_threshold),
                    int(max_boards_per_model),
                    notes or "",
                ),
            )
            conn.commit()
        finally:
            conn.close()


def update_job(job_id, **fields):
    if not fields:
        return
    allowed = {
        "status",
        "finished_at",
        "total_models",
        "completed_models",
        "total_boards",
        "completed_boards",
        "notes",
    }
    updates = [(k, v) for k, v in fields.items() if k in allowed]
    if not updates:
        return
    set_clause = ", ".join(f"{k} = ?" for k, _ in updates)
    vals = [v for _, v in updates] + [job_id]
    with _write_lock:
        conn = _connect()
        try:
            conn.execute(f"UPDATE dryrun_jobs SET {set_clause} WHERE job_id = ?", vals)
            conn.commit()
        finally:
            conn.close()


def list_jobs(limit=50):
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM dryrun_jobs ORDER BY created_at DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# -----------------------------------------------------------------------------
# BOARD & IMAGE RESULTS
# -----------------------------------------------------------------------------

def record_board_result(board_dict, image_rows):
    """Insert a board result and all associated image classification rows atomically."""
    now = _now_str()
    with _write_lock:
        conn = _connect()
        try:
            cur = conn.execute(
                """
                INSERT INTO board_results (
                    job_id, model, machine, bay, folder_name, folder_path, run_date,
                    serial_number, final_result, total_images, falsecall_count,
                    truecall_count, unknown_count, duration_sec, avg_conf,
                    defects_summary, yolo_json_path, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    board_dict.get("job_id", ""),
                    board_dict.get("model", ""),
                    board_dict.get("machine", ""),
                    board_dict.get("bay", ""),
                    board_dict.get("folder_name", ""),
                    board_dict.get("folder_path", ""),
                    board_dict.get("run_date", ""),
                    board_dict.get("serial_number", "UNKNOWN"),
                    board_dict.get("final_result", "FAIL"),
                    int(board_dict.get("total_images", 0) or 0),
                    int(board_dict.get("falsecall_count", 0) or 0),
                    int(board_dict.get("truecall_count", 0) or 0),
                    int(board_dict.get("unknown_count", 0) or 0),
                    float(board_dict.get("duration_sec", 0.0) or 0.0),
                    float(board_dict.get("avg_conf", 0.0) or 0.0),
                    board_dict.get("defects_summary", ""),
                    board_dict.get("yolo_json_path", ""),
                    now,
                ),
            )
            board_id = cur.lastrowid
            if image_rows:
                img_payload = [
                    (
                        board_id,
                        board_dict.get("job_id", ""),
                        board_dict.get("model", ""),
                        board_dict.get("folder_name", ""),
                        ir.get("image_name", ""),
                        ir.get("image_path", ""),
                        ir.get("refdes", ""),
                        ir.get("predicted_class", ""),
                        float(ir.get("confidence", 0.0) or 0.0),
                        ir.get("result_status", ""),
                        ir.get("rep_defect", ""),
                        1 if ir.get("is_3d_override") else 0,
                        float(ir.get("duration_sec", 0.0) or 0.0),
                    )
                    for ir in image_rows
                ]
                conn.executemany(
                    """
                    INSERT INTO image_results (
                        board_result_id, job_id, model, folder_name, image_name,
                        image_path, refdes, predicted_class, confidence,
                        result_status, rep_defect, is_3d_override, duration_sec
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    img_payload,
                )
            conn.commit()
            return board_id
        finally:
            conn.close()


def get_tested_folder_paths():
    """Return set of folder paths that already have a dry-run board_results entry."""
    conn = _connect()
    try:
        rows = conn.execute("SELECT DISTINCT folder_path FROM board_results").fetchall()
        return {r["folder_path"] for r in rows if r["folder_path"]}
    finally:
        conn.close()


def get_dryrun_aggregates_by_model():
    """Aggregate dry-run Gate 2 & Gate 3 counts (excluding 3D-override defects from Gate 3) per normalized model name."""
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT
                lower(b.model) AS mkey,
                b.final_result,
                b.total_images,
                b.falsecall_count,
                b.truecall_count,
                b.unknown_count,
                b.avg_conf,
                b.created_at,
                COALESCE(ir.ov_cnt, 0) AS ov_cnt
            FROM board_results b
            LEFT JOIN (
                SELECT
                    board_result_id,
                    SUM(CASE WHEN is_3d_override = 1 THEN 1 ELSE 0 END) AS ov_cnt
                FROM image_results
                GROUP BY board_result_id
            ) ir ON ir.board_result_id = b.id
            """
        ).fetchall()
        out = {}
        conf_acc = {}
        for r in rows:
            mkey = r["mkey"]
            agg = out.get(mkey)
            if agg is None:
                agg = {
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
                }
                out[mkey] = agg
                conf_acc[mkey] = [0.0, 0]

            st_u = str(r["final_result"] or "").upper()
            tot_i = max(0, int(r["total_images"] or 0))
            fc_i = max(0, int(r["falsecall_count"] or 0))
            tc_i = max(0, int(r["truecall_count"] or 0))
            uk_i = max(0, int(r["unknown_count"] or 0))
            raw_ov = max(0, int(r["ov_cnt"] or 0))
            ov_cnt = min(raw_ov, tc_i)
            yolo_tc = max(0, tc_i - ov_cnt)

            agg["boards_tested"] += 1
            if st_u == "PASS":
                agg["pass_count"] += 1
            else:
                agg["fail_count"] += 1
            agg["total_images"] += tot_i
            agg["false_calls"] += fc_i
            agg["true_calls"] += tc_i
            agg["unknown_calls"] += uk_i
            agg["override_3d_images"] += ov_cnt

            is_ov_only = (tot_i > 0 and ov_cnt >= tot_i and fc_i == 0 and yolo_tc == 0 and uk_i == 0)
            if is_ov_only:
                agg["override_3d_only_boards"] += 1
            else:
                agg["yolo_boards_tested"] += 1
                if ov_cnt == 0:
                    agg["yolo_pass_count"] += 1 if st_u == "PASS" else 0
                else:
                    agg["yolo_pass_count"] += 1 if (yolo_tc == 0 and uk_i == 0) else 0
                agg["yolo_true_calls"] += yolo_tc
                agg["yolo_false_calls"] += fc_i

            c_val = float(r["avg_conf"] or 0.0)
            if c_val > 0:
                conf_acc[mkey][0] += c_val
                conf_acc[mkey][1] += 1
            created = r["created_at"] or ""
            if created > agg["last_tested_at"]:
                agg["last_tested_at"] = created

        for mkey, (c_sum, c_cnt) in conf_acc.items():
            if c_cnt > 0:
                out[mkey]["avg_conf"] = round(c_sum / c_cnt, 4)

        # Also attach human review counts per model
        rev_rows = conn.execute(
            """
            SELECT
                lower(model) AS mkey,
                COUNT(*) AS reviewed_images,
                SUM(CASE WHEN human_label = 'correct' THEN 1 ELSE 0 END) AS label_correct,
                SUM(CASE WHEN human_label = 'false_positive' THEN 1 ELSE 0 END) AS label_fp,
                SUM(CASE WHEN human_label = 'false_negative' THEN 1 ELSE 0 END) AS label_fn,
                SUM(CASE WHEN human_label = 'unclear' THEN 1 ELSE 0 END) AS label_unclear
            FROM image_results
            WHERE human_label IS NOT NULL AND human_label != ''
            GROUP BY lower(model)
            """
        ).fetchall()
        for rr in rev_rows:
            if rr["mkey"] in out:
                out[rr["mkey"]]["reviewed_images"] = int(rr["reviewed_images"] or 0)
                out[rr["mkey"]]["label_correct"] = int(rr["label_correct"] or 0)
                out[rr["mkey"]]["label_fp"] = int(rr["label_fp"] or 0)
                out[rr["mkey"]]["label_fn"] = int(rr["label_fn"] or 0)
                out[rr["mkey"]]["label_unclear"] = int(rr["label_unclear"] or 0)
        return out
    finally:
        conn.close()


def get_board_results_for_model(model_name, limit=200):
    mkey = str(model_name or "").replace(".pt", "").replace(".PT", "").strip().lower()
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT * FROM board_results
            WHERE lower(model) = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (mkey, int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_image_results_for_model(model_name, limit=500):
    mkey = str(model_name or "").replace(".pt", "").replace(".PT", "").strip().lower()
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT * FROM image_results
            WHERE lower(model) = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (mkey, int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_all_board_results(job_id=None, limit=5000):
    conn = _connect()
    try:
        if job_id:
            rows = conn.execute(
                "SELECT * FROM board_results WHERE job_id = ? ORDER BY id DESC LIMIT ?",
                (job_id, int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM board_results ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_all_image_results(limit=10000):
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM image_results ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_recent_board_results(limit=25):
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM board_results ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# -----------------------------------------------------------------------------
# FEEDBACK (MODEL & IMAGE LEVEL)
# -----------------------------------------------------------------------------

def save_image_feedback(image_id, human_label, human_note=""):
    now = _now_str()
    with _write_lock:
        conn = _connect()
        try:
            conn.execute(
                """
                UPDATE image_results
                SET human_label = ?, human_note = ?, reviewed_at = ?
                WHERE id = ?
                """,
                (str(human_label or "").strip(), str(human_note or "").strip(), now, int(image_id)),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM image_results WHERE id = ?", (int(image_id),)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def save_model_feedback(model_name, status, engineer="", notes="", gate_override=""):
    now = _now_str()
    clean_model = str(model_name or "").replace(".pt", "").replace(".PT", "").strip()
    with _write_lock:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO model_feedback (model, status, engineer, notes, gate_override, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(model) DO UPDATE SET
                    status = excluded.status,
                    engineer = excluded.engineer,
                    notes = excluded.notes,
                    gate_override = excluded.gate_override,
                    updated_at = excluded.updated_at
                """,
                (
                    clean_model,
                    str(status or "").strip(),
                    str(engineer or "").strip(),
                    str(notes or "").strip(),
                    str(gate_override or "").strip(),
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM model_feedback WHERE lower(model) = ?",
                (clean_model.lower(),),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def get_all_model_feedback():
    conn = _connect()
    try:
        rows = conn.execute("SELECT * FROM model_feedback").fetchall()
        return {r["model"].lower(): dict(r) for r in rows}
    finally:
        conn.close()


def get_model_feedback(model_name):
    mkey = str(model_name or "").replace(".pt", "").replace(".PT", "").strip().lower()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM model_feedback WHERE lower(model) = ?",
            (mkey,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()
