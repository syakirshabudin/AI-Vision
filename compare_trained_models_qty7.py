"""
AOI Model Training Comparison Script (Board Qty >= 7 Filter)
============================================================
Compares:
  1. Network Trained Weights Repository:
     \\\\mypenm0vdspc01\\vdspc_image\\Test foldermachine\\weights (.pt files)
  2. AOI Training Readiness Excel Report:
     AOI_Training_Readiness_Report_20261111_015829.xlsx
  3. Board Image Quantity Data (Project Readiness / Good Template Learning):
     - C:\\Users\\4209121\\Downloads\\Project_Readiness_2026-11-11.csv (or latest)
     - \\\\mypenm0vdspc01\\vdspc_image\\Test foldermachine\\Good Template Learning\\project_dashboard_result.csv
     - Or Board Qty columns directly inside the Excel file if present.

Objective:
  Identify how many models with Board Quantity >= 7 are ALREADY TRAINED (.pt exists
  in the network weights directory) vs. UNTRAINED (ready for training).
  Also updates AOI_Training_Readiness_Report_20261111_015829.xlsx and generates a
  dedicated comparison Excel report.
"""

import os
import sys
import csv
import glob
import time
import shutil
import argparse
from datetime import datetime
from collections import defaultdict

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ── Default Paths ──────────────────────────────────────────────────────────
DEFAULT_WEIGHTS_DIR = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\weights"
DEFAULT_EXCEL_REPORT = "AOI_Training_Readiness_Report_20261111_015829.xlsx"
DEFAULT_NETWORK_PDR_CSV = (
    r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Good Template Learning\project_dashboard_result.csv"
)
DEFAULT_DOWNLOADS_DIR = os.path.expanduser(r"~\Downloads")
MIN_BOARD_QTY = 7


def load_trained_weights(weights_dir: str) -> dict:
    """
    Scans the network weights folder for .pt files.
    Returns dict: {UPPER_MODEL_NAME: {'filename': str, 'model_name': str, 'size_mb': float, 'date_modified': datetime}}
    """
    trained = {}
    if not os.path.exists(weights_dir):
        print(f"[!] Warning: Network weights path not reachable: {weights_dir}")
        return trained

    print(f"[*] Scanning network weights folder: {weights_dir} ...", flush=True)
    t0 = time.time()
    try:
        for entry in os.scandir(weights_dir):
            if entry.is_file() and entry.name.lower().endswith(".pt"):
                base_name = os.path.splitext(entry.name)[0].strip()
                norm_key = base_name.upper()
                try:
                    st = entry.stat()
                    size_mb = round(st.st_size / (1024.0 * 1024.0), 2)
                    mtime = datetime.fromtimestamp(st.st_mtime)
                except Exception:
                    size_mb = 0.0
                    mtime = None
                trained[norm_key] = {
                    "filename": entry.name,
                    "model_name": base_name,
                    "path": entry.path,
                    "size_mb": size_mb,
                    "date_modified": mtime,
                }
        print(
            f"  [+] Found {len(trained):,} trained .pt models in {time.time() - t0:.2f}s",
            flush=True,
        )
    except Exception as ex:
        print(f"[!] Error reading weights folder: {ex}")
    return trained


def load_board_quantities(custom_csv: str = None) -> tuple[dict, list, str]:
    """
    Loads board image quantities per model from:
      1. Custom CSV if specified
      2. Latest Project_Readiness_*.csv in Downloads or workspace
      3. Network Good Template Learning/project_dashboard_result.csv
    Returns:
      - unique_models_qty: dict {UPPER_MODEL: {model_name, max_boards_qty, total_boards_qty, target_boards, remaining_boards, readiness_status, machines, customer, last_scan_date, total_images}}
      - raw_entries: list of per-(model, machine) dicts
      - source_label: string describing where board quantities were loaded from
    """
    csv_candidates = []
    if custom_csv and os.path.exists(custom_csv):
        csv_candidates.append(custom_csv)

    # Check workspace and Downloads for Project_Readiness_*.csv
    for search_dir in [os.getcwd(), DEFAULT_DOWNLOADS_DIR]:
        if os.path.isdir(search_dir):
            found = glob.glob(os.path.join(search_dir, "Project_Readiness_*.csv"))
            found.sort(key=os.path.getmtime, reverse=True)
            csv_candidates.extend(found)

    unique_models = {}
    raw_entries = []
    source_used = ""

    # First load network project_dashboard_result.csv to get copied image counts if available
    net_images_map = defaultdict(int)
    net_pass_boards_map = {}
    if os.path.exists(DEFAULT_NETWORK_PDR_CSV):
        try:
            with open(DEFAULT_NETWORK_PDR_CSV, "r", encoding="utf-8-sig", errors="ignore") as f:
                for row in csv.DictReader(f):
                    proj = (row.get("Project") or "").strip()
                    if not proj:
                        continue
                    k = proj.upper()
                    try:
                        copied = int(row.get("CopiedImages") or 0)
                    except (ValueError, TypeError):
                        copied = 0
                    net_images_map[k] += copied

                    try:
                        p_boards = int(row.get("ProjectPassBoards") or 0)
                    except (ValueError, TypeError):
                        p_boards = 0
                    mach = (row.get("Machine") or "").strip()
                    cust = (row.get("CustomerName") or "").strip()
                    target = int(row.get("ProjectBoardTarget") or 10)
                    st = (row.get("ProjectStatus") or "").strip()
                    scan_dt = (row.get("ScanTime") or "")[:10]

                    pair_key = (k, mach.upper())
                    if pair_key not in net_pass_boards_map or p_boards > net_pass_boards_map[pair_key]["boards_qty"]:
                        net_pass_boards_map[pair_key] = {
                            "model_name": proj,
                            "boards_qty": p_boards,
                            "target_boards": target,
                            "remaining_boards": max(0, target - p_boards),
                            "readiness_status": st,
                            "machine": mach,
                            "customer": cust,
                            "last_scan_date": scan_dt,
                        }
        except Exception as ex:
            print(f"[!] Note: Could not parse network project_dashboard_result.csv: {ex}")

    if csv_candidates:
        chosen_csv = csv_candidates[0]
        source_used = chosen_csv
        print(f"[*] Loading Board Image Quantities from: {chosen_csv}", flush=True)
        with open(chosen_csv, "r", encoding="utf-8-sig", errors="ignore") as f:
            reader = csv.DictReader(f)
            for row in reader:
                m_name = (
                    row.get("Project / Model")
                    or row.get("Project")
                    or row.get("Model Name")
                    or ""
                ).strip()
                if not m_name:
                    continue
                try:
                    b_qty = int(float(row.get("Boards (QTY)") or row.get("ProjectPassBoards") or 0))
                except (ValueError, TypeError):
                    b_qty = 0
                try:
                    t_boards = int(float(row.get("Target Boards") or row.get("ProjectBoardTarget") or 10))
                except (ValueError, TypeError):
                    t_boards = 10
                try:
                    rem_boards = int(float(row.get("Remaining Boards") or max(0, t_boards - b_qty)))
                except (ValueError, TypeError):
                    rem_boards = max(0, t_boards - b_qty)

                r_status = (row.get("Readiness Status") or row.get("ProjectStatus") or "").strip()
                mach = (row.get("Machine") or "").strip()
                cust = (row.get("Customer") or row.get("CustomerName") or "").strip()
                scan_dt = (row.get("Last Scan Date") or row.get("ScanTime") or "")[:10].strip()

                norm_k = m_name.upper()
                entry = {
                    "model_name": m_name,
                    "norm_key": norm_k,
                    "boards_qty": b_qty,
                    "target_boards": t_boards,
                    "remaining_boards": rem_boards,
                    "readiness_status": r_status,
                    "machine": mach,
                    "customer": cust,
                    "last_scan_date": scan_dt,
                    "total_images": net_images_map.get(norm_k, 0),
                }
                raw_entries.append(entry)

                if norm_k not in unique_models:
                    unique_models[norm_k] = {
                        "model_name": m_name,
                        "boards_qty": b_qty,
                        "total_boards_across_machines": b_qty,
                        "target_boards": t_boards,
                        "remaining_boards": rem_boards,
                        "readiness_status": r_status,
                        "machines": [mach] if mach else [],
                        "machine_qty_detail": [f"{mach} ({b_qty})" if mach else f"{b_qty}"],
                        "customer": cust,
                        "last_scan_date": scan_dt,
                        "total_images": net_images_map.get(norm_k, 0),
                    }
                else:
                    u = unique_models[norm_k]
                    u["total_boards_across_machines"] += b_qty
                    if mach and mach not in u["machines"]:
                        u["machines"].append(mach)
                    u["machine_qty_detail"].append(f"{mach} ({b_qty})" if mach else f"{b_qty}")
                    if b_qty > u["boards_qty"]:
                        u["boards_qty"] = b_qty
                        u["target_boards"] = t_boards
                        u["remaining_boards"] = rem_boards
                        u["readiness_status"] = r_status
                    if scan_dt and scan_dt > u["last_scan_date"]:
                        u["last_scan_date"] = scan_dt

    elif net_pass_boards_map:
        source_used = DEFAULT_NETWORK_PDR_CSV
        print(f"[*] Loading Board Image Quantities from network: {DEFAULT_NETWORK_PDR_CSV}", flush=True)
        for (norm_k, _), item in net_pass_boards_map.items():
            entry = {
                **item,
                "norm_key": norm_k,
                "total_images": net_images_map.get(norm_k, 0),
            }
            raw_entries.append(entry)
            b_qty = item["boards_qty"]
            mach = item["machine"]
            if norm_k not in unique_models:
                unique_models[norm_k] = {
                    "model_name": item["model_name"],
                    "boards_qty": b_qty,
                    "total_boards_across_machines": b_qty,
                    "target_boards": item["target_boards"],
                    "remaining_boards": item["remaining_boards"],
                    "readiness_status": item["readiness_status"],
                    "machines": [mach] if mach else [],
                    "machine_qty_detail": [f"{mach} ({b_qty})" if mach else f"{b_qty}"],
                    "customer": item["customer"],
                    "last_scan_date": item["last_scan_date"],
                    "total_images": net_images_map.get(norm_k, 0),
                }
            else:
                u = unique_models[norm_k]
                u["total_boards_across_machines"] += b_qty
                if mach and mach not in u["machines"]:
                    u["machines"].append(mach)
                u["machine_qty_detail"].append(f"{mach} ({b_qty})" if mach else f"{b_qty}")
                if b_qty > u["boards_qty"]:
                    u["boards_qty"] = b_qty
                    u["remaining_boards"] = item["remaining_boards"]
                    u["readiness_status"] = item["readiness_status"]

    print(
        f"  [+] Loaded {len(raw_entries):,} model-machine rows ({len(unique_models):,} unique models) from readiness source",
        flush=True,
    )
    return unique_models, raw_entries, source_used


def load_aoi_excel_models(excel_path: str) -> dict:
    """
    Reads AOI_Training_Readiness_Report_20261111_015829.xlsx to extract:
      - All active AOI models in Model_Mapping_Matrix / All_Models_Master
      - Any Board Qty column if already present in the Excel workbook
    Returns dict: {UPPER_MODEL_NAME: {model_name, machines, latest_date_used, excel_board_qty, ...}}
    """
    aoi_models = {}
    if not os.path.exists(excel_path):
        print(f"[!] Warning: Excel report not found at: {excel_path}")
        return aoi_models

    print(f"[*] Reading AOI Excel report: {excel_path} ...", flush=True)
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    try:
        if "Model_Mapping_Matrix" in wb.sheetnames:
            ws = wb["Model_Mapping_Matrix"]
            rows = ws.iter_rows(values_only=True)
            headers = next(rows, None)
            if headers:
                headers_str = [str(h or "").strip() for h in headers]
                # Check if a Board Qty column already exists in Model_Mapping_Matrix
                qty_col_idx = None
                for idx, h in enumerate(headers_str):
                    if "board" in h.lower() or "qty" in h.lower() or "image" in h.lower():
                        qty_col_idx = idx
                        break

                machine_cols = []
                for idx, h in enumerate(headers_str):
                    if "(Date Used)" in h:
                        m_name = h.replace("(Date Used)", "").strip()
                        machine_cols.append((idx, m_name))

                latest_col_idx = len(headers_str) - 1

                for r in rows:
                    if not r or not r[0]:
                        continue
                    m_name = str(r[0]).strip()
                    norm_k = m_name.upper()
                    used_machines = []
                    for c_idx, m_label in machine_cols:
                        if c_idx < len(r) and r[c_idx] and str(r[c_idx]).strip() != "-":
                            used_machines.append(m_label)

                    excel_qty = None
                    if qty_col_idx is not None and qty_col_idx < len(r) and r[qty_col_idx] is not None:
                        try:
                            excel_qty = int(float(r[qty_col_idx]))
                        except (ValueError, TypeError):
                            excel_qty = None

                    latest_dt = str(r[latest_col_idx]) if latest_col_idx < len(r) and r[latest_col_idx] else "-"

                    aoi_models[norm_k] = {
                        "model_name": m_name,
                        "machines": used_machines,
                        "total_machines": len(used_machines),
                        "latest_date_used": latest_dt,
                        "excel_board_qty": excel_qty,
                    }
    finally:
        wb.close()

    print(f"  [+] Loaded {len(aoi_models):,} active AOI models from {os.path.basename(excel_path)}", flush=True)
    return aoi_models


def build_comparison_sheets(
    wb: openpyxl.Workbook,
    trained_weights: dict,
    board_qty_models: dict,
    raw_entries: list,
    aoi_models: dict,
    min_qty: int,
    qty_source: str,
):
    """
    Adds/updates comparison sheets in the workbook for models with Board Qty >= min_qty.
    """
    navy_dark = "1F4E78"
    navy_accent = "2F5597"
    green_dark = "0F5132"
    burgundy_dark = "842029"

    header_fill = PatternFill(start_color=navy_dark, end_color=navy_dark, fill_type="solid")
    green_header_fill = PatternFill(start_color=green_dark, end_color=green_dark, fill_type="solid")
    red_header_fill = PatternFill(start_color=burgundy_dark, end_color=burgundy_dark, fill_type="solid")
    kpi_title_fill = PatternFill(start_color=navy_accent, end_color=navy_accent, fill_type="solid")
    kpi_bg_fill = PatternFill(start_color="F2F4F8", end_color="F2F4F8", fill_type="solid")
    zebra_fill = PatternFill(start_color="F9FAFB", end_color="F9FAFB", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")

    trained_fill = PatternFill(start_color="D1E7DD", end_color="D1E7DD", fill_type="solid")
    untrained_fill = PatternFill(start_color="F8D7DA", end_color="F8D7DA", fill_type="solid")
    warn_fill = PatternFill(start_color="FFF3CD", end_color="FFF3CD", fill_type="solid")

    trained_font = Font(name="Calibri", size=10, bold=True, color="0F5132")
    untrained_font = Font(name="Calibri", size=10, bold=True, color="842029")
    warn_font = Font(name="Calibri", size=10, bold=True, color="664D03")

    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    kpi_title_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    kpi_val_font = Font(name="Calibri", size=13, bold=True, color="1F4E78")
    title_font = Font(name="Calibri", size=15, bold=True, color="1F4E78")
    subtitle_font = Font(name="Calibri", size=10, italic=True, color="595959")
    section_font = Font(name="Calibri", size=12, bold=True, color="1F4E78")
    regular_font = Font(name="Calibri", size=10)
    bold_font = Font(name="Calibri", size=10, bold=True)

    thin_side = Side(border_style="thin", color="D3D3D3")
    thin_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # Filter models with Board Qty >= min_qty
    eligible_unique = []
    for norm_k, info in board_qty_models.items():
        b_qty = info["boards_qty"]
        if b_qty >= min_qty:
            w_info = trained_weights.get(norm_k)
            is_trained = w_info is not None
            in_aoi = norm_k in aoi_models
            aoi_info = aoi_models.get(norm_k, {})

            eligible_unique.append({
                "norm_key": norm_k,
                "model_name": info["model_name"],
                "boards_qty": b_qty,
                "total_boards_across_machines": info["total_boards_across_machines"],
                "target_boards": info["target_boards"],
                "remaining_boards": info["remaining_boards"],
                "readiness_status": info["readiness_status"],
                "total_images": info.get("total_images", 0),
                "is_trained": is_trained,
                "training_status": "Trained" if is_trained else "Untrained",
                "weights_file": w_info["filename"] if is_trained else "-",
                "weights_size_mb": w_info["size_mb"] if is_trained else 0.0,
                "weights_date": w_info["date_modified"].strftime("%Y-%m-%d %H:%M") if (is_trained and w_info.get("date_modified")) else "-",
                "customer": info.get("customer", "-"),
                "readiness_machines": ", ".join(info.get("machines", [])),
                "machine_qty_detail": ", ".join(info.get("machine_qty_detail", [])),
                "last_scan_date": info.get("last_scan_date", "-"),
                "in_aoi_report": "Yes" if in_aoi else "No",
                "aoi_machines": ", ".join(aoi_info.get("machines", [])) if in_aoi else "-",
                "aoi_latest_used": aoi_info.get("latest_date_used", "-") if in_aoi else "-",
            })

    # Sort: Trained first or by boards_qty desc, model_name asc
    eligible_unique.sort(key=lambda x: (-x["boards_qty"], x["model_name"]))

    # Also filter raw_entries (per machine-project row) with boards_qty >= min_qty
    eligible_raw = []
    for r in raw_entries:
        if r["boards_qty"] >= min_qty:
            norm_k = r["norm_key"]
            w_info = trained_weights.get(norm_k)
            is_trained = w_info is not None
            in_aoi = norm_k in aoi_models
            eligible_raw.append({
                **r,
                "is_trained": is_trained,
                "training_status": "Trained" if is_trained else "Untrained",
                "weights_file": w_info["filename"] if is_trained else "-",
                "weights_date": w_info["date_modified"].strftime("%Y-%m-%d %H:%M") if (is_trained and w_info.get("date_modified")) else "-",
                "in_aoi_report": "Yes" if in_aoi else "No",
            })
    eligible_raw.sort(key=lambda x: (-x["boards_qty"], x["model_name"], x["machine"]))

    # Remove existing sheets if re-running
    for s_name in [
        "BoardQty7+_Summary",
        "BoardQty7+_All_Models",
        "BoardQty7+_Trained",
        "BoardQty7+_Untrained",
    ]:
        if s_name in wb.sheetnames:
            del wb[s_name]

    # Metrics calculation
    tot_unique_ge7 = len(eligible_unique)
    trn_unique_ge7 = sum(1 for x in eligible_unique if x["is_trained"])
    untrn_unique_ge7 = tot_unique_ge7 - trn_unique_ge7
    pct_unique_ge7 = (trn_unique_ge7 / tot_unique_ge7 * 100.0) if tot_unique_ge7 else 0.0

    tot_raw_ge7 = len(eligible_raw)
    trn_raw_ge7 = sum(1 for x in eligible_raw if x["is_trained"])
    untrn_raw_ge7 = tot_raw_ge7 - trn_raw_ge7
    pct_raw_ge7 = (trn_raw_ge7 / tot_raw_ge7 * 100.0) if tot_raw_ge7 else 0.0

    aoi_overlap_ge7 = [x for x in eligible_unique if x["in_aoi_report"] == "Yes"]
    tot_aoi_ge7 = len(aoi_overlap_ge7)
    trn_aoi_ge7 = sum(1 for x in aoi_overlap_ge7 if x["is_trained"])
    untrn_aoi_ge7 = tot_aoi_ge7 - trn_aoi_ge7
    pct_aoi_ge7 = (trn_aoi_ge7 / tot_aoi_ge7 * 100.0) if tot_aoi_ge7 else 0.0

    # =========================================================================
    # SHEET 1: BoardQty7+_Summary (Placed as First Tab)
    # =========================================================================
    ws_sum = wb.create_sheet(title="BoardQty7+_Summary", index=0)
    ws_sum.views.sheetView[0].showGridLines = True

    ws_sum["A1"] = f"YOLO Model Training Comparison Report (Board Quantity >= {min_qty} Only)"
    ws_sum["A1"].font = title_font

    ws_sum["A2"] = (
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  |  "
        f"Weights Path: {DEFAULT_WEIGHTS_DIR} ({len(trained_weights):,} .pt files)  |  "
        f"Board Qty Source: {os.path.basename(qty_source)}"
    )
    ws_sum["A2"].font = subtitle_font

    # KPI Cards
    kpis = [
        (f"Unique Models (Qty >= {min_qty})", f"{tot_unique_ge7:,}", "B4:C4", "B5:C5"),
        ("Already Trained (.pt)", f"{trn_unique_ge7:,} ({pct_unique_ge7:.1f}%)", "D4:E4", "D5:E5"),
        ("Untrained (Ready Queue)", f"{untrn_unique_ge7:,} ({100 - pct_unique_ge7:.1f}%)", "F4:G4", "F5:G5"),
        ("Total Network Weights", f"{len(trained_weights):,} .pt files", "H4:I4", "H5:I5"),
    ]
    for title, val, t_rng, v_rng in kpis:
        ws_sum.merge_cells(t_rng)
        ws_sum.merge_cells(v_rng)
        tl_t = ws_sum[t_rng.split(":")[0]]
        tl_v = ws_sum[v_rng.split(":")[0]]
        tl_t.value = title
        tl_t.font = kpi_title_font
        tl_t.fill = kpi_title_fill
        tl_t.alignment = Alignment(horizontal="center", vertical="center")
        tl_v.value = val
        tl_v.font = kpi_val_font
        tl_v.fill = kpi_bg_fill
        tl_v.alignment = Alignment(horizontal="center", vertical="center")

    # Section A: Comparison Scope Breakdown Table
    ws_sum["A7"] = f"1. Executive Comparison Summary (Models with Board Quantity >= {min_qty})"
    ws_sum["A7"].font = section_font

    scope_headers = [
        "Comparison Scope",
        f"Total Models (Qty >= {min_qty})",
        "Already Trained (.pt Exists)",
        "Untrained (Missing .pt)",
        "Trained %",
        "Description",
    ]
    for c_idx, h in enumerate(scope_headers, start=1):
        cell = ws_sum.cell(row=8, column=c_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center" if c_idx in [2, 3, 4, 5] else "left", vertical="center")
        cell.border = thin_border

    scope_rows = [
        (
            "Unique Models (Deduplicated by Model Name)",
            tot_unique_ge7,
            trn_unique_ge7,
            untrn_unique_ge7,
            f"{pct_unique_ge7:.1f}%",
            f"All unique models having >= {min_qty} PASS boards in Good Template Learning / Project Readiness",
        ),
        (
            "Active in AOI_Training_Readiness_Report.xlsx (Qty >= 7)",
            tot_aoi_ge7,
            trn_aoi_ge7,
            untrn_aoi_ge7,
            f"{pct_aoi_ge7:.1f}%",
            f"Models present in AOI_Training_Readiness_Report_20261111_015829.xlsx that also have >= {min_qty} boards",
        ),
        (
            "All Machine-Model Rows (Including Multi-Machine)",
            tot_raw_ge7,
            trn_raw_ge7,
            untrn_raw_ge7,
            f"{pct_raw_ge7:.1f}%",
            f"All rows in Project_Readiness where Boards (QTY) >= {min_qty} before deduplicating across machines",
        ),
    ]
    for r_offset, s_row in enumerate(scope_rows, start=9):
        for c_idx, val in enumerate(s_row, start=1):
            cell = ws_sum.cell(row=r_offset, column=c_idx, value=val)
            cell.font = bold_font if c_idx in [1, 3, 5] else regular_font
            cell.fill = zebra_fill if r_offset % 2 == 0 else white_fill
            cell.border = thin_border
            if c_idx == 3:
                cell.fill = trained_fill
                cell.font = trained_font
            elif c_idx == 4:
                cell.fill = untrained_fill
                cell.font = untrained_font
            cell.alignment = Alignment(horizontal="center" if c_idx in [2, 3, 4, 5] else "left", vertical="center")

    # Section B: Breakdown by Exact Board Quantity (7, 8, 9, 10+)
    ws_sum["A14"] = "2. Breakdown by Board Quantity (7, 8, 9, 10 Boards)"
    ws_sum["A14"].font = section_font

    qty_headers = ["Board Quantity", "Readiness Tier", "Total Unique Models", "Already Trained", "Untrained", "Trained %"]
    for c_idx, h in enumerate(qty_headers, start=1):
        cell = ws_sum.cell(row=15, column=c_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border

    qty_buckets = defaultdict(lambda: {"total": 0, "trained": 0, "untrained": 0})
    for item in eligible_unique:
        q = item["boards_qty"]
        qty_buckets[q]["total"] += 1
        if item["is_trained"]:
            qty_buckets[q]["trained"] += 1
        else:
            qty_buckets[q]["untrained"] += 1

    curr_r = 16
    for q in sorted(qty_buckets.keys(), reverse=True):
        b = qty_buckets[q]
        pct = (b["trained"] / b["total"] * 100.0) if b["total"] else 0.0
        tier = "Complete (Target Reached)" if q >= 10 else "Near Ready (7-9 Boards)"
        vals = [f"{q} Boards", tier, b["total"], b["trained"], b["untrained"], f"{pct:.1f}%"]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws_sum.cell(row=curr_r, column=c_idx, value=val)
            cell.font = bold_font if c_idx in [1, 6] else regular_font
            cell.fill = zebra_fill if curr_r % 2 == 0 else white_fill
            cell.border = thin_border
            if c_idx == 4:
                cell.fill = trained_fill
                cell.font = trained_font
            elif c_idx == 5:
                cell.fill = untrained_fill
                cell.font = untrained_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
        curr_r += 1

    # Totals row for Board Qty table
    tot_vals = ["TOTAL (>= 7 Boards)", "All Eligible", tot_unique_ge7, trn_unique_ge7, untrn_unique_ge7, f"{pct_unique_ge7:.1f}%"]
    for c_idx, val in enumerate(tot_vals, start=1):
        cell = ws_sum.cell(row=curr_r, column=c_idx, value=val)
        cell.font = bold_font
        cell.fill = kpi_bg_fill
        cell.border = thin_border
        cell.alignment = Alignment(horizontal="center", vertical="center")
    curr_r += 2

    # Section C: Breakdown by Machine (for models with Board Qty >= 7)
    ws_sum.cell(row=curr_r, column=1, value=f"3. Breakdown by Machine (Models with Board Quantity >= {min_qty})").font = section_font
    curr_r += 1

    mach_headers = ["No.", "Machine Hostname", f"Models (Qty >= {min_qty})", "Already Trained", "Untrained", "Trained %"]
    for c_idx, h in enumerate(mach_headers, start=1):
        cell = ws_sum.cell(row=curr_r, column=c_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border
    curr_r += 1

    mach_stats = defaultdict(lambda: {"total": 0, "trained": 0, "untrained": 0})
    for r in eligible_raw:
        m = r["machine"] or "UNKNOWN"
        mach_stats[m]["total"] += 1
        if r["is_trained"]:
            mach_stats[m]["trained"] += 1
        else:
            mach_stats[m]["untrained"] += 1

    for idx, (m_name, st) in enumerate(sorted(mach_stats.items(), key=lambda x: -x[1]["total"]), start=1):
        pct = (st["trained"] / st["total"] * 100.0) if st["total"] else 0.0
        vals = [idx, m_name, st["total"], st["trained"], st["untrained"], f"{pct:.1f}%"]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws_sum.cell(row=curr_r, column=c_idx, value=val)
            cell.font = bold_font if c_idx in [2, 6] else regular_font
            cell.fill = zebra_fill if idx % 2 == 0 else white_fill
            cell.border = thin_border
            if c_idx == 4:
                cell.fill = trained_fill
                cell.font = trained_font
            elif c_idx == 5:
                cell.fill = untrained_fill
                cell.font = untrained_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
        curr_r += 1

    for col_idx in range(1, 10):
        ws_sum.column_dimensions[get_column_letter(col_idx)].width = 24

    # =========================================================================
    # SHEET 2: BoardQty7+_All_Models (Full Comparison Table for Qty >= 7)
    # =========================================================================
    ws_all = wb.create_sheet(title="BoardQty7+_All_Models", index=1)
    ws_all.views.sheetView[0].showGridLines = True
    ws_all.freeze_panes = "A2"

    all_headers = [
        "No.",
        "Model Name",
        "Training Status",
        "Weights File (.pt)",
        "Weights Last Modified",
        "Weights Size (MB)",
        "Boards (QTY)",
        "Target Boards",
        "Remaining Boards",
        "Readiness Status",
        "Copied Images",
        "Customer",
        "Machine(s) in Readiness",
        "Last Scan Date",
        "In AOI PLX Report?",
        "AOI Machines Used",
        "AOI Latest Date Used",
    ]
    for c_idx, h in enumerate(all_headers, start=1):
        cell = ws_all.cell(row=1, column=c_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border

    for idx, item in enumerate(eligible_unique, start=1):
        r_num = idx + 1
        row_fill = zebra_fill if r_num % 2 == 0 else white_fill
        vals = [
            idx,
            item["model_name"],
            item["training_status"],
            item["weights_file"],
            item["weights_date"],
            item["weights_size_mb"] if item["is_trained"] else "-",
            item["boards_qty"],
            item["target_boards"],
            item["remaining_boards"],
            item["readiness_status"],
            item["total_images"],
            item["customer"],
            item["machine_qty_detail"],
            item["last_scan_date"],
            item["in_aoi_report"],
            item["aoi_machines"],
            item["aoi_latest_used"],
        ]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws_all.cell(row=r_num, column=c_idx, value=val)
            cell.font = bold_font if c_idx in [2, 7] else regular_font
            cell.fill = row_fill
            cell.border = thin_border
            if c_idx == 3:
                cell.fill = trained_fill if val == "Trained" else untrained_fill
                cell.font = trained_font if val == "Trained" else untrained_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx == 10:
                if str(val).lower() == "complete":
                    cell.fill = trained_fill
                    cell.font = trained_font
                else:
                    cell.fill = warn_fill
                    cell.font = warn_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx in [1, 5, 6, 7, 8, 9, 11, 14, 15, 17]:
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    ws_all.auto_filter.ref = f"A1:{get_column_letter(len(all_headers))}{max(len(eligible_unique) + 1, 1)}"
    for c_idx in range(1, len(all_headers) + 1):
        ws_all.column_dimensions[get_column_letter(c_idx)].width = 22

    # =========================================================================
    # SHEET 3: BoardQty7+_Trained (Models with Qty >= 7 Already Trained)
    # =========================================================================
    ws_trn = wb.create_sheet(title="BoardQty7+_Trained", index=2)
    ws_trn.views.sheetView[0].showGridLines = True
    ws_trn.freeze_panes = "A2"

    for c_idx, h in enumerate(all_headers, start=1):
        cell = ws_trn.cell(row=1, column=c_idx, value=h)
        cell.font = header_font
        cell.fill = green_header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border

    trained_list = [x for x in eligible_unique if x["is_trained"]]
    for idx, item in enumerate(trained_list, start=1):
        r_num = idx + 1
        row_fill = zebra_fill if r_num % 2 == 0 else white_fill
        vals = [
            idx,
            item["model_name"],
            item["training_status"],
            item["weights_file"],
            item["weights_date"],
            item["weights_size_mb"],
            item["boards_qty"],
            item["target_boards"],
            item["remaining_boards"],
            item["readiness_status"],
            item["total_images"],
            item["customer"],
            item["machine_qty_detail"],
            item["last_scan_date"],
            item["in_aoi_report"],
            item["aoi_machines"],
            item["aoi_latest_used"],
        ]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws_trn.cell(row=r_num, column=c_idx, value=val)
            cell.font = bold_font if c_idx in [2, 7] else regular_font
            cell.fill = trained_fill if c_idx == 3 else row_fill
            if c_idx == 3:
                cell.font = trained_font
            cell.border = thin_border
            cell.alignment = Alignment(
                horizontal="center" if c_idx in [1, 3, 5, 6, 7, 8, 9, 10, 11, 14, 15, 17] else "left",
                vertical="center",
            )

    ws_trn.auto_filter.ref = f"A1:{get_column_letter(len(all_headers))}{max(len(trained_list) + 1, 1)}"
    for c_idx in range(1, len(all_headers) + 1):
        ws_trn.column_dimensions[get_column_letter(c_idx)].width = 22

    # =========================================================================
    # SHEET 4: BoardQty7+_Untrained (Models with Qty >= 7 Pending Training)
    # =========================================================================
    ws_untrn = wb.create_sheet(title="BoardQty7+_Untrained", index=3)
    ws_untrn.views.sheetView[0].showGridLines = True
    ws_untrn.freeze_panes = "A2"

    for c_idx, h in enumerate(all_headers, start=1):
        cell = ws_untrn.cell(row=1, column=c_idx, value=h)
        cell.font = header_font
        cell.fill = red_header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border

    untrained_list = [x for x in eligible_unique if not x["is_trained"]]
    for idx, item in enumerate(untrained_list, start=1):
        r_num = idx + 1
        row_fill = zebra_fill if r_num % 2 == 0 else white_fill
        vals = [
            idx,
            item["model_name"],
            item["training_status"],
            item["weights_file"],
            item["weights_date"],
            "-",
            item["boards_qty"],
            item["target_boards"],
            item["remaining_boards"],
            item["readiness_status"],
            item["total_images"],
            item["customer"],
            item["machine_qty_detail"],
            item["last_scan_date"],
            item["in_aoi_report"],
            item["aoi_machines"],
            item["aoi_latest_used"],
        ]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws_untrn.cell(row=r_num, column=c_idx, value=val)
            cell.font = bold_font if c_idx in [2, 7] else regular_font
            cell.fill = untrained_fill if c_idx == 3 else row_fill
            if c_idx == 3:
                cell.font = untrained_font
            cell.border = thin_border
            cell.alignment = Alignment(
                horizontal="center" if c_idx in [1, 3, 5, 6, 7, 8, 9, 10, 11, 14, 15, 17] else "left",
                vertical="center",
            )

    ws_untrn.auto_filter.ref = f"A1:{get_column_letter(len(all_headers))}{max(len(untrained_list) + 1, 1)}"
    for c_idx in range(1, len(all_headers) + 1):
        ws_untrn.column_dimensions[get_column_letter(c_idx)].width = 22

    # Also enrich Model_Mapping_Matrix in AOI_Training_Readiness_Report if present
    if "Model_Mapping_Matrix" in wb.sheetnames:
        ws_mat = wb["Model_Mapping_Matrix"]
        max_col = ws_mat.max_column
        # Check if Boards (QTY) column already exists
        existing_headers = [str(ws_mat.cell(row=1, column=c).value or "").strip() for c in range(1, max_col + 1)]
        if "Boards (QTY)" not in existing_headers:
            b_col = max_col + 1
            r_col = max_col + 2
        else:
            b_col = existing_headers.index("Boards (QTY)") + 1
            r_col = (
                existing_headers.index("Readiness Status") + 1
                if "Readiness Status" in existing_headers
                else max_col + 1
            )

        for col_i, h_text in [(b_col, "Boards (QTY)"), (r_col, "Readiness Status")]:
            h_cell = ws_mat.cell(row=1, column=col_i, value=h_text)
            h_cell.font = header_font
            h_cell.fill = header_fill
            h_cell.alignment = Alignment(horizontal="center", vertical="center")
            h_cell.border = thin_border
            ws_mat.column_dimensions[get_column_letter(col_i)].width = 18

        for r_idx in range(2, ws_mat.max_row + 1):
            m_val = ws_mat.cell(row=r_idx, column=1).value
            if not m_val:
                continue
            norm_k = str(m_val).strip().upper()
            # Also update Training Status if weights changed
            is_tr = norm_k in trained_weights
            st_cell = ws_mat.cell(row=r_idx, column=2, value="Trained" if is_tr else "Untrained")
            st_cell.fill = trained_fill if is_tr else untrained_fill
            st_cell.font = trained_font if is_tr else untrained_font
            if is_tr:
                ws_mat.cell(row=r_idx, column=3, value=trained_weights[norm_k]["filename"])

            b_info = board_qty_models.get(norm_k)
            b_qty = b_info["boards_qty"] if b_info else 0
            r_st = b_info["readiness_status"] if b_info else "Not in Readiness Scan"

            c_b = ws_mat.cell(row=r_idx, column=b_col, value=b_qty)
            c_b.font = bold_font if b_qty >= min_qty else regular_font
            c_b.alignment = Alignment(horizontal="center", vertical="center")
            c_b.border = thin_border

            c_r = ws_mat.cell(row=r_idx, column=r_col, value=r_st)
            c_r.font = regular_font
            c_r.alignment = Alignment(horizontal="center", vertical="center")
            c_r.border = thin_border

    return {
        "tot_unique_ge7": tot_unique_ge7,
        "trn_unique_ge7": trn_unique_ge7,
        "untrn_unique_ge7": untrn_unique_ge7,
        "pct_unique_ge7": pct_unique_ge7,
        "tot_aoi_ge7": tot_aoi_ge7,
        "trn_aoi_ge7": trn_aoi_ge7,
        "untrn_aoi_ge7": untrn_aoi_ge7,
        "pct_aoi_ge7": pct_aoi_ge7,
        "tot_raw_ge7": tot_raw_ge7,
        "trn_raw_ge7": trn_raw_ge7,
        "untrn_raw_ge7": untrn_raw_ge7,
        "pct_raw_ge7": pct_raw_ge7,
        "qty_buckets": qty_buckets,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Compare network weights (.pt) with AOI_Training_Readiness_Report and Board Qty >= 7."
    )
    parser.add_argument(
        "--weights-dir",
        "-w",
        default=DEFAULT_WEIGHTS_DIR,
        help="Network path to weights folder (.pt files)",
    )
    parser.add_argument(
        "--excel",
        "-e",
        default=DEFAULT_EXCEL_REPORT,
        help="Path to AOI_Training_Readiness_Report_20261111_015829.xlsx",
    )
    parser.add_argument(
        "--readiness-csv",
        "-c",
        default=None,
        help="Optional path to Project_Readiness CSV containing Boards (QTY)",
    )
    parser.add_argument(
        "--min-boards",
        "-m",
        type=int,
        default=MIN_BOARD_QTY,
        help="Minimum board quantity filter (default: 7)",
    )
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="Optional output Excel path (default: updates input Excel & saves standalone report)",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open the generated Excel report when finished",
    )
    args = parser.parse_args()

    print("=" * 78)
    print(f"  YOLO MODEL TRAINING COMPARISON (BOARD QUANTITY >= {args.min_boards} ONLY)")
    print("=" * 78)

    # 1. Load trained weights from network
    trained_weights = load_trained_weights(args.weights_dir)

    # 2. Load board image quantities
    board_qty_models, raw_entries, qty_source = load_board_quantities(args.readiness_csv)

    # 3. Load AOI Excel report
    excel_path = args.excel
    if not os.path.exists(excel_path):
        alt_path = os.path.join("yolo", excel_path)
        if os.path.exists(alt_path):
            excel_path = alt_path

    aoi_models = load_aoi_excel_models(excel_path)

    # If the user manually added board quantities into the Excel file itself, merge them
    for norm_k, a_info in aoi_models.items():
        if a_info.get("excel_board_qty") is not None:
            eq = a_info["excel_board_qty"]
            if norm_k not in board_qty_models or eq > board_qty_models[norm_k]["boards_qty"]:
                board_qty_models[norm_k] = {
                    "model_name": a_info["model_name"],
                    "boards_qty": eq,
                    "total_boards_across_machines": eq,
                    "target_boards": 10,
                    "remaining_boards": max(0, 10 - eq),
                    "readiness_status": "Complete" if eq >= 10 else "Near Ready",
                    "machines": a_info["machines"],
                    "machine_qty_detail": [f"{m} ({eq})" for m in a_info["machines"]],
                    "customer": "-",
                    "last_scan_date": a_info["latest_date_used"][:10],
                    "total_images": 0,
                }

    # 4. Build / Update Workbook
    if os.path.exists(excel_path):
        print(f"[*] Updating workbook: {excel_path} ...", flush=True)
        wb = openpyxl.load_workbook(excel_path)
    else:
        wb = openpyxl.Workbook()
        # remove default sheet later if needed

    stats = build_comparison_sheets(
        wb=wb,
        trained_weights=trained_weights,
        board_qty_models=board_qty_models,
        raw_entries=raw_entries,
        aoi_models=aoi_models,
        min_qty=args.min_boards,
        qty_source=qty_source,
    )

    wb.active = 0

    # Save back to AOI_Training_Readiness_Report_20261111_015829.xlsx (and yolo/ copy if exists)
    saved_paths = []
    try:
        wb.save(excel_path)
        saved_paths.append(os.path.abspath(excel_path))
    except PermissionError:
        fallback_path = os.path.splitext(excel_path)[0] + "_BoardQty7Plus.xlsx"
        wb.save(fallback_path)
        saved_paths.append(os.path.abspath(fallback_path))
        print(f"[!] Note: {excel_path} was open in Excel; saved to {fallback_path}")

    # Also save dedicated standalone comparison report
    out_standalone = args.output or "AOI_BoardQty7Plus_Training_Comparison_Report.xlsx"
    try:
        wb.save(out_standalone)
        if os.path.abspath(out_standalone) not in saved_paths:
            saved_paths.append(os.path.abspath(out_standalone))
    except PermissionError:
        pass

    # Console Summary Output
    print("\n" + "=" * 78)
    print(f"  COMPARISON RESULTS SUMMARY (FILTER: BOARD QTY >= {args.min_boards})")
    print("=" * 78)
    print(f"  Total .pt Weights on Network Server : {len(trained_weights):,}")
    print("-" * 78)
    print(f"  [A] UNIQUE MODELS WITH BOARD QTY >= {args.min_boards}:")
    print(f"      - Total Eligible Models (Qty >= {args.min_boards}) : {stats['tot_unique_ge7']:,}")
    print(f"      - Already Trained (.pt exists)      : {stats['trn_unique_ge7']:,}  ({stats['pct_unique_ge7']:.1f}%)")
    print(f"      - Untrained (Pending Training)      : {stats['untrn_unique_ge7']:,}  ({100 - stats['pct_unique_ge7']:.1f}%)")
    print("-" * 78)
    print(f"  [B] BREAKDOWN BY BOARD QUANTITY (UNIQUE MODELS):")
    for q in sorted(stats["qty_buckets"].keys(), reverse=True):
        b = stats["qty_buckets"][q]
        p = (b["trained"] / b["total"] * 100.0) if b["total"] else 0.0
        print(
            f"      - {q:2d} Boards : {b['total']:4d} models  |  Trained: {b['trained']:4d} ({p:5.1f}%)  |  Untrained: {b['untrained']:4d}"
        )
    print("-" * 78)
    print(f"  [C] ACTIVE IN AOI_Training_Readiness_Report.xlsx WITH BOARD QTY >= {args.min_boards}:")
    print(f"      - Total Active AOI Models (Qty >= {args.min_boards}): {stats['tot_aoi_ge7']:,}")
    print(f"      - Already Trained (.pt exists)      : {stats['trn_aoi_ge7']:,}  ({stats['pct_aoi_ge7']:.1f}%)")
    print(f"      - Untrained (Pending Training)      : {stats['untrn_aoi_ge7']:,}  ({100 - stats['pct_aoi_ge7']:.1f}%)")
    print("-" * 78)
    print(f"  [D] ALL MACHINE-MODEL ROWS (INCLUDING MULTI-MACHINE DEPLOYMENTS, QTY >= {args.min_boards}):")
    print(f"      - Total Machine-Model Rows          : {stats['tot_raw_ge7']:,}")
    print(f"      - Already Trained (.pt exists)      : {stats['trn_raw_ge7']:,}  ({stats['pct_raw_ge7']:.1f}%)")
    print(f"      - Untrained (Pending Training)      : {stats['untrn_raw_ge7']:,}  ({100 - stats['pct_raw_ge7']:.1f}%)")
    print("=" * 78)
    print("  Saved Excel Report(s):")
    for p in saved_paths:
        print(f"    -> {p}")
    print("=" * 78)

    if args.open and saved_paths:
        try:
            os.startfile(saved_paths[0])
        except Exception:
            pass


if __name__ == "__main__":
    main()

