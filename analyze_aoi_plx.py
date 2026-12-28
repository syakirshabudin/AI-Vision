"""
AOI Machine PLX Model Analysis & Training Comparison Script
------------------------------------------------------------
Analyzes multiple AOI machines using the template UNC path:
    \\\\<hostname>\\cpi\\cad

Compares all active models against the central YOLO weights repository:
    \\\\mypenm0vdspc01\\vdspc_image\\Test foldermachine\\weights

Filters models used between 11/2025 and 11/2026 to identify:
  - Which models are ALREADY TRAINED (.pt file exists in weights directory)
  - Which models are UNTRAINED (priority queue for training)
  - Training readiness % per machine

Generates an Excel workbook with:
  1. Training_Summary: Executive KPI cards and per-machine training progress
  2. Model_Mapping_Matrix: Cross-machine matrix with Training Status tag
  3. Untrained_Models_Queue: Action list of untrained models sorted by latest date used
  4. Trained_Models_List: Inventory of all deployed models that already have .pt weights
  5. Side_by_Side_Models: Columns per machine with model names and status
  6. All_Models_Master: Full master relational table
  7. Machine Tabs: Dedicated sheet per machine
"""

import os
import sys
import time
import socket
import argparse
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# Default 6 AOI Machines
DEFAULT_MACHINES = [
    "MY13500527A",
    "MY16420094",
    "MY16420044",
    "MY16420010",
    "MY13500075",
    "MY13500066",
]

TEMPLATE_PATH = r"\\{hostname}\cpi\cad"
DEFAULT_WEIGHTS_DIR = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\weights"

# Default Date Range Filter: 11/2025 - 11/2026
DEFAULT_START_DATE = datetime(2025, 11, 1, 0, 0, 0)
DEFAULT_END_DATE = datetime(2026, 11, 30, 23, 59, 59)


def is_host_reachable(host: str, port: int = 445, timeout: float = 1.5) -> bool:
    """Fast check whether machine is online on SMB port 445 to prevent network hang."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def load_trained_weights(weights_dir: str):
    """
    Reads the weights directory and returns a dictionary:
      {UPPERCASE_MODEL_NAME: {'filename': fname, 'path': full_path, 'size_mb': sz, 'mtime': dt}}
    """
    trained = {}
    if not os.path.exists(weights_dir):
        print(f"[!] Warning: Weights directory not accessible: {weights_dir}")
        return trained

    print(f"[*] Reading weights repository ({weights_dir})...", flush=True)
    t0 = time.time()
    try:
        for entry in os.scandir(weights_dir):
            if entry.is_file() and entry.name.lower().endswith(".pt"):
                model_base = os.path.splitext(entry.name)[0]
                norm_key = model_base.upper()
                try:
                    stat = entry.stat()
                    trained[norm_key] = {
                        "filename": entry.name,
                        "model_name": model_base,
                        "path": entry.path,
                        "size_mb": round(stat.st_size / (1024.0 * 1024.0), 2),
                        "date_modified": datetime.fromtimestamp(stat.st_mtime)
                    }
                except Exception:
                    trained[norm_key] = {
                        "filename": entry.name,
                        "model_name": model_base,
                        "path": entry.path,
                        "size_mb": 0.0,
                        "date_modified": None
                    }
        print(f"  [+] Loaded {len(trained):,} .pt trained weights in {time.time() - t0:.2f}s", flush=True)
    except Exception as ex:
        print(f"[!] Error reading weights directory: {ex}")
    return trained


def scan_machine_plx(hostname: str, start_date=None, end_date=None, timeout: float = 1.5):
    """
    Scans a single AOI machine's \\<hostname>\\cpi\\cad folder for .plx files.
    Filters files whose date_modified falls within [start_date, end_date].
    """
    folder_path = TEMPLATE_PATH.format(hostname=hostname)
    file_records = []
    total_unfiltered = 0
    
    print(f"[*] Scanning {hostname} ({folder_path})...", flush=True)
    t0 = time.time()
    
    if not is_host_reachable(hostname, timeout=timeout):
        print(f"  [!] {hostname}: Offline or SMB port 445 unreachable.", flush=True)
        return hostname, folder_path, "Offline / Unreachable", [], "Machine offline or port 445 unreachable", 0

    try:
        if not os.path.exists(folder_path):
            print(f"  [!] {hostname}: Path not found -> {folder_path}", flush=True)
            return hostname, folder_path, "Folder Not Found", [], f"Folder '{folder_path}' does not exist", 0
    except Exception as ex:
        print(f"  [!] {hostname}: Access error -> {ex}", flush=True)
        return hostname, folder_path, "Access Denied / Error", [], str(ex), 0

    try:
        for entry in os.scandir(folder_path):
            if entry.is_file() and entry.name.lower().endswith(".plx"):
                total_unfiltered += 1
                try:
                    stat = entry.stat()
                    mtime = datetime.fromtimestamp(stat.st_mtime)
                    
                    if start_date and mtime < start_date:
                        continue
                    if end_date and mtime > end_date:
                        continue

                    atime = datetime.fromtimestamp(stat.st_atime)
                    ctime = datetime.fromtimestamp(stat.st_ctime)
                    size_kb = round(stat.st_size / 1024.0, 2)
                    
                    file_name = entry.name
                    model_name = os.path.splitext(file_name)[0]

                    file_records.append({
                        "machine": hostname,
                        "model_name": model_name,
                        "file_name": file_name,
                        "date_modified": mtime,
                        "date_accessed": atime,
                        "date_created": ctime,
                        "size_kb": size_kb,
                        "unc_path": entry.path
                    })
                except Exception:
                    continue

        elapsed = time.time() - t0
        print(f"  [+] {hostname}: Found {len(file_records):,} active models (of {total_unfiltered:,} total) in {elapsed:.2f}s", flush=True)
        return hostname, folder_path, "Connected", file_records, "", total_unfiltered

    except Exception as ex:
        print(f"  [!] {hostname}: Error reading folder -> {ex}", flush=True)
        return hostname, folder_path, "Read Error", [], str(ex), total_unfiltered


def build_excel_report(scan_results: dict, trained_weights: dict, output_filepath: str, start_date=None, end_date=None):
    """
    Creates an Excel report with full training comparison against network weights.
    """
    wb = openpyxl.Workbook()
    
    # Theme Styles
    navy_dark = "1F4E78"
    navy_accent = "2F5597"
    header_fill = PatternFill(start_color=navy_dark, end_color=navy_dark, fill_type="solid")
    kpi_title_fill = PatternFill(start_color=navy_accent, end_color=navy_accent, fill_type="solid")
    kpi_bg_fill = PatternFill(start_color="F2F4F8", end_color="F2F4F8", fill_type="solid")
    zebra_fill = PatternFill(start_color="F9FAFB", end_color="F9FAFB", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    
    # Status Fills & Fonts
    trained_fill = PatternFill(start_color="D1E7DD", end_color="D1E7DD", fill_type="solid")  # soft green
    untrained_fill = PatternFill(start_color="F8D7DA", end_color="F8D7DA", fill_type="solid") # soft red
    shared_fill = PatternFill(start_color="E2F0D9", end_color="E2F0D9", fill_type="solid")   # light green
    
    trained_font = Font(name="Calibri", size=10, bold=True, color="0F5132")
    untrained_font = Font(name="Calibri", size=10, bold=True, color="842029")

    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    kpi_title_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    kpi_val_font = Font(name="Calibri", size=13, bold=True, color="1F4E78")
    title_font = Font(name="Calibri", size=15, bold=True, color="1F4E78")
    subtitle_font = Font(name="Calibri", size=10, italic=True, color="595959")
    regular_font = Font(name="Calibri", size=10)
    bold_font = Font(name="Calibri", size=10, bold=True)
    muted_font = Font(name="Calibri", size=10, color="888888")
    
    thin_border_side = Side(border_style="thin", color="D3D3D3")
    thin_border = Border(left=thin_border_side, right=thin_border_side, top=thin_border_side, bottom=thin_border_side)

    machines_list = list(scan_results.keys())

    # Build model index across all machines
    all_models_dict = {}
    for m_name, r in scan_results.items():
        for rec in r["files"]:
            p_name = rec["model_name"]
            is_tr = (p_name.upper() in trained_weights)
            rec["is_trained"] = is_tr
            rec["weights_file"] = trained_weights[p_name.upper()]["filename"] if is_tr else "-"

            if p_name not in all_models_dict:
                all_models_dict[p_name] = {
                    "machines": {},
                    "latest_date": rec["date_modified"],
                    "is_trained": is_tr,
                    "weights_file": rec["weights_file"]
                }
            all_models_dict[p_name]["machines"][m_name] = rec
            if rec["date_modified"] > all_models_dict[p_name]["latest_date"]:
                all_models_dict[p_name]["latest_date"] = rec["date_modified"]

    total_unique_models = len(all_models_dict)
    total_trained_models = sum(1 for m in all_models_dict.values() if m["is_trained"])
    total_untrained_models = total_unique_models - total_trained_models
    pct_trained = (total_trained_models / total_unique_models * 100) if total_unique_models else 0.0

    # =========================================================================
    # SHEET 1: Training_Summary (Executive Overview & Machine Breakdown)
    # =========================================================================
    ws_summary = wb.active
    ws_summary.title = "Training_Summary"
    ws_summary.views.sheetView[0].showGridLines = True
    
    ws_summary["A1"] = "AOI Model Training Readiness & Mapping Report"
    ws_summary["A1"].font = title_font
    
    date_filter_str = f"Date Filter: {start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}" if (start_date and end_date) else "All Dates"
    ws_summary["A2"] = f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  |  {date_filter_str}  |  Weights: {DEFAULT_WEIGHTS_DIR}"
    ws_summary["A2"].font = subtitle_font
    
    # 4 KPI Cards (Exactly 2-column merges)
    kpi_cards = [
        ("Total Active Models", f"{total_unique_models:,}", "B4:C4", "B5:C5"),
        ("Already Trained (.pt)", f"{total_trained_models:,} ({pct_trained:.1f}%)", "D4:E4", "D5:E5"),
        ("Untrained (Pending)", f"{total_untrained_models:,} ({100 - pct_trained:.1f}%)", "F4:G4", "F5:G5"),
        ("Weights in Server", f"{len(trained_weights):,} .pt files", "H4:I4", "H5:I5"),
    ]
    for title, val, title_range, val_range in kpi_cards:
        ws_summary.merge_cells(title_range)
        ws_summary.merge_cells(val_range)
        top_left_title = ws_summary[title_range.split(":")[0]]
        top_left_val = ws_summary[val_range.split(":")[0]]
        
        top_left_title.value = title
        top_left_title.font = kpi_title_font
        top_left_title.fill = kpi_title_fill
        top_left_title.alignment = Alignment(horizontal="center", vertical="center")
        
        top_left_val.value = val
        top_left_val.font = kpi_val_font
        top_left_val.fill = kpi_bg_fill
        top_left_val.alignment = Alignment(horizontal="center", vertical="center")
        
    summary_headers = [
        "No.", "Machine Hostname", "UNC Folder Path", "Status",
        "Active Models", "Trained Models", "Untrained Models", "Training %", "Latest Model Used", "Date Last Used"
    ]
    
    header_row = 7
    for col_idx, h in enumerate(summary_headers, start=1):
        cell = ws_summary.cell(row=header_row, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center" if col_idx in [1, 4, 5, 6, 7, 8, 10] else "left", vertical="center")
        cell.border = thin_border
    
    current_row = header_row + 1
    for idx, (m_name, r) in enumerate(scan_results.items(), start=1):
        files = r["files"]
        m_total = len(files)
        m_trained = sum(1 for f in files if f.get("is_trained", False))
        m_untrained = m_total - m_trained
        m_pct = (m_trained / m_total * 100) if m_total else 0.0
        
        if files:
            sorted_files = sorted(files, key=lambda x: x["date_modified"], reverse=True)
            latest_model = sorted_files[0]["model_name"]
            latest_date = sorted_files[0]["date_modified"].strftime("%Y-%m-%d %H:%M:%S")
        else:
            latest_model = "-"
            latest_date = "-"
            
        row_values = [
            idx,
            m_name,
            r["path"],
            r["status"],
            m_total,
            m_trained,
            m_untrained,
            f"{m_pct:.1f}%",
            latest_model,
            latest_date
        ]
        
        is_even = (idx % 2 == 0)
        row_fill = zebra_fill if is_even else white_fill
        
        for col_idx, val in enumerate(row_values, start=1):
            cell = ws_summary.cell(row=current_row, column=col_idx, value=val)
            cell.font = regular_font
            cell.border = thin_border
            
            if col_idx == 4:
                cell.fill = trained_fill if val == "Connected" else untrained_fill
                cell.font = bold_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in [1, 5, 6, 7, 8, 10]:
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
                if col_idx == 6:
                    cell.font = bold_font
                elif col_idx == 8:
                    cell.font = bold_font
            else:
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="left", vertical="center")
                
        current_row += 1

    # Totals Row
    ws_summary.cell(row=current_row, column=1, value="")
    ws_summary.cell(row=current_row, column=2, value="TOTAL / AVERAGE").font = bold_font
    ws_summary.cell(row=current_row, column=3, value="")
    ws_summary.cell(row=current_row, column=4, value="")
    ws_summary.cell(row=current_row, column=5, value=sum(len(r["files"]) for r in scan_results.values())).font = bold_font
    ws_summary.cell(row=current_row, column=6, value=sum(sum(1 for f in r["files"] if f.get("is_trained", False)) for r in scan_results.values())).font = bold_font
    ws_summary.cell(row=current_row, column=7, value=sum(sum(1 for f in r["files"] if not f.get("is_trained", False)) for r in scan_results.values())).font = bold_font
    ws_summary.cell(row=current_row, column=8, value=f"{pct_trained:.1f}%").font = bold_font
    ws_summary.cell(row=current_row, column=9, value="")
    ws_summary.cell(row=current_row, column=10, value="")
    for c in range(1, 11):
        cell = ws_summary.cell(row=current_row, column=c)
        cell.border = thin_border
        cell.fill = kpi_bg_fill
        if c in [5, 6, 7, 8]:
            cell.alignment = Alignment(horizontal="center", vertical="center")

    for col_idx in range(1, len(summary_headers) + 2):
        col_letter = get_column_letter(col_idx)
        ws_summary.column_dimensions[col_letter].width = 22

    # =========================================================================
    # SHEET 2: Model_Mapping_Matrix (Cross-Machine Comparison with Status)
    # =========================================================================
    ws_matrix = wb.create_sheet(title="Model_Mapping_Matrix")
    ws_matrix.views.sheetView[0].showGridLines = True
    ws_matrix.freeze_panes = "A2"

    matrix_headers = ["Model Name", "Training Status", "Weights File (.pt)", "Total Machines", "Shared Status"] + [
        f"{m} (Date Used)" for m in machines_list
    ] + ["Latest Date Used (All Machines)"]

    for col_idx, h in enumerate(matrix_headers, start=1):
        cell = ws_matrix.cell(row=1, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border

    sorted_models = sorted(all_models_dict.items(), key=lambda x: x[1]["latest_date"], reverse=True)

    m_row = 2
    for p_name, data in sorted_models:
        is_even = (m_row % 2 == 0)
        row_fill = zebra_fill if is_even else white_fill
        
        m_count = len(data["machines"])
        shared_status = f"Shared on {m_count} machines" if m_count > 1 else "Single machine"
        status_label = "Trained" if data["is_trained"] else "Untrained"
        
        row_vals = [
            p_name,
            status_label,
            data["weights_file"],
            m_count,
            shared_status
        ]
        
        for m in machines_list:
            if m in data["machines"]:
                row_vals.append(data["machines"][m]["date_modified"].strftime("%Y-%m-%d %H:%M:%S"))
            else:
                row_vals.append("-")
                
        row_vals.append(data["latest_date"].strftime("%Y-%m-%d %H:%M:%S"))
        
        for col_idx, val in enumerate(row_vals, start=1):
            cell = ws_matrix.cell(row=m_row, column=col_idx, value=val)
            cell.font = regular_font
            cell.border = thin_border
            
            if col_idx == 1:
                cell.font = bold_font
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="left", vertical="center")
            elif col_idx == 2:
                cell.fill = trained_fill if val == "Trained" else untrained_fill
                cell.font = trained_font if val == "Trained" else untrained_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in [3, 4, 5]:
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx <= 5 + len(machines_list):
                if val != "-":
                    cell.fill = shared_fill if m_count > 1 else row_fill
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    cell.fill = row_fill
                    cell.font = muted_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")

        m_row += 1

    ws_matrix.auto_filter.ref = f"A1:{get_column_letter(len(matrix_headers))}{max(m_row - 1, 1)}"
    
    sample_matrix = list(ws_matrix.iter_rows(min_row=1, max_row=min(m_row, 100), values_only=True))
    for col_idx, header in enumerate(matrix_headers, start=1):
        col_letter = get_column_letter(col_idx)
        max_len = len(header)
        for r in sample_matrix:
            if r and col_idx - 1 < len(r) and r[col_idx - 1] is not None:
                max_len = max(max_len, min(len(str(r[col_idx - 1])), 50))
        ws_matrix.column_dimensions[col_letter].width = max(max_len + 3, 14)

    # =========================================================================
    # SHEET 3: Untrained_Models_Queue (Priority Queue for Training)
    # =========================================================================
    ws_untrained = wb.create_sheet(title="Untrained_Models_Queue")
    ws_untrained.views.sheetView[0].showGridLines = True
    ws_untrained.freeze_panes = "A2"

    untrained_headers = [
        "Priority", "Model Name", "Status", "Total Machines", "Installed On Machines",
        "Date Last Used (Newest First)", "Suggested Action"
    ]
    for col_idx, h in enumerate(untrained_headers, start=1):
        cell = ws_untrained.cell(row=1, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = PatternFill(start_color="842029", end_color="842029", fill_type="solid") # dark burgundy header
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border

    u_models = [(p, d) for p, d in sorted_models if not d["is_trained"]]
    u_row = 2
    for priority, (p_name, data) in enumerate(u_models, start=1):
        is_even = (u_row % 2 == 0)
        row_fill = zebra_fill if is_even else white_fill
        
        machs = ", ".join(sorted(data["machines"].keys()))
        latest_d = data["latest_date"].strftime("%Y-%m-%d %H:%M:%S")
        action = "High Priority (Recent)" if priority <= 100 else "Standard Priority"
        
        vals = [priority, p_name, "Untrained", len(data["machines"]), machs, latest_d, action]
        for col_idx, val in enumerate(vals, start=1):
            cell = ws_untrained.cell(row=u_row, column=col_idx, value=val)
            cell.font = regular_font
            cell.border = thin_border
            
            if col_idx == 1:
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx == 2:
                cell.font = bold_font
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="left", vertical="center")
            elif col_idx == 3:
                cell.fill = untrained_fill
                cell.font = untrained_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in [4, 6]:
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx == 7:
                cell.fill = row_fill
                cell.font = bold_font if "High" in val else regular_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="left", vertical="center")

        u_row += 1

    ws_untrained.auto_filter.ref = f"A1:G{max(u_row - 1, 1)}"
    for col_idx in range(1, len(untrained_headers) + 1):
        ws_untrained.column_dimensions[get_column_letter(col_idx)].width = 24

    # =========================================================================
    # SHEET 4: Trained_Models_List (Already Deployed Models)
    # =========================================================================
    ws_trained = wb.create_sheet(title="Trained_Models_List")
    ws_trained.views.sheetView[0].showGridLines = True
    ws_trained.freeze_panes = "A2"

    trained_headers = [
        "No.", "Model Name", "Status", "Weights File (.pt)", "Weights Size (MB)",
        "Total Machines", "Installed On Machines", "Date Last Used"
    ]
    for col_idx, h in enumerate(trained_headers, start=1):
        cell = ws_trained.cell(row=1, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = PatternFill(start_color="0F5132", end_color="0F5132", fill_type="solid") # dark green header
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border

    t_models = [(p, d) for p, d in sorted_models if d["is_trained"]]
    t_row = 2
    for num, (p_name, data) in enumerate(t_models, start=1):
        is_even = (t_row % 2 == 0)
        row_fill = zebra_fill if is_even else white_fill
        
        machs = ", ".join(sorted(data["machines"].keys()))
        latest_d = data["latest_date"].strftime("%Y-%m-%d %H:%M:%S")
        w_info = trained_weights.get(p_name.upper(), {})
        w_sz = w_info.get("size_mb", 0.0)
        
        vals = [num, p_name, "Trained", data["weights_file"], w_sz, len(data["machines"]), machs, latest_d]
        for col_idx, val in enumerate(vals, start=1):
            cell = ws_trained.cell(row=t_row, column=col_idx, value=val)
            cell.font = regular_font
            cell.border = thin_border
            
            if col_idx == 1:
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx == 2:
                cell.font = bold_font
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="left", vertical="center")
            elif col_idx == 3:
                cell.fill = trained_fill
                cell.font = trained_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in [5, 6, 8]:
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="left", vertical="center")

        t_row += 1

    ws_trained.auto_filter.ref = f"A1:H{max(t_row - 1, 1)}"
    for col_idx in range(1, len(trained_headers) + 1):
        ws_trained.column_dimensions[get_column_letter(col_idx)].width = 24

    # =========================================================================
    # SHEET 5: Side_by_Side_Models (Machine columns side-by-side)
    # =========================================================================
    ws_side = wb.create_sheet(title="Side_by_Side_Models")
    ws_side.views.sheetView[0].showGridLines = True
    ws_side.freeze_panes = "A2"

    side_headers = []
    for m in machines_list:
        side_headers.append(f"{m} (Model Name)")
        side_headers.append(f"{m} (Status)")
        side_headers.append(f"{m} (Date Used)")

    for col_idx, h in enumerate(side_headers, start=1):
        cell = ws_side.cell(row=1, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border

    machine_sorted_files = {}
    max_machine_files = 0
    for m in machines_list:
        sorted_m = sorted(scan_results[m]["files"], key=lambda x: x["date_modified"], reverse=True)
        machine_sorted_files[m] = sorted_m
        if len(sorted_m) > max_machine_files:
            max_machine_files = len(sorted_m)

    for r_idx in range(max_machine_files):
        row_num = r_idx + 2
        is_even = (row_num % 2 == 0)
        row_fill = zebra_fill if is_even else white_fill
        col_pos = 1
        
        for m in machines_list:
            files_m = machine_sorted_files[m]
            if r_idx < len(files_m):
                m_rec = files_m[r_idx]
                mod_name = m_rec["model_name"]
                is_tr = m_rec.get("is_trained", False)
                st_label = "Trained" if is_tr else "Untrained"
                d_used = m_rec["date_modified"].strftime("%Y-%m-%d %H:%M:%S")
            else:
                mod_name = ""
                st_label = ""
                d_used = ""

            cell_name = ws_side.cell(row=row_num, column=col_pos, value=mod_name)
            cell_name.font = regular_font
            cell_name.fill = row_fill
            cell_name.border = thin_border
            cell_name.alignment = Alignment(horizontal="left", vertical="center")

            cell_st = ws_side.cell(row=row_num, column=col_pos + 1, value=st_label)
            cell_st.font = trained_font if st_label == "Trained" else (untrained_font if st_label == "Untrained" else regular_font)
            cell_st.fill = trained_fill if st_label == "Trained" else (untrained_fill if st_label == "Untrained" else row_fill)
            cell_st.border = thin_border
            cell_st.alignment = Alignment(horizontal="center", vertical="center")

            cell_date = ws_side.cell(row=row_num, column=col_pos + 2, value=d_used)
            cell_date.font = regular_font
            cell_date.fill = row_fill
            cell_date.border = thin_border
            cell_date.alignment = Alignment(horizontal="center", vertical="center")

            col_pos += 3

    for col_idx in range(1, len(side_headers) + 1):
        ws_side.column_dimensions[get_column_letter(col_idx)].width = 20

    # =========================================================================
    # SHEET 6: All_Models_Master (Master Flat Relational Table)
    # =========================================================================
    ws_all = wb.create_sheet(title="All_Models_Master")
    ws_all.views.sheetView[0].showGridLines = True
    ws_all.freeze_panes = "A2"

    all_headers = [
        "Model Name",
        "Training Status",
        "Weights File (.pt)",
        "Machine Hostname",
        "Date Last Used (Modified)",
        "Date Last Accessed",
        "Date Created",
        "PLX File Name",
        "File Size (KB)",
        "Full UNC Path"
    ]

    for col_idx, h in enumerate(all_headers, start=1):
        cell = ws_all.cell(row=1, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center" if col_idx in [2, 3, 4, 5, 6, 7, 9] else "left", vertical="center")
        cell.border = thin_border

    all_records = []
    for r in scan_results.values():
        all_records.extend(r["files"])
    all_records.sort(key=lambda x: x["date_modified"], reverse=True)

    row_num = 2
    for record in all_records:
        is_even = (row_num % 2 == 0)
        row_fill = zebra_fill if is_even else white_fill
        is_tr = record.get("is_trained", False)
        
        vals = [
            record["model_name"],
            "Trained" if is_tr else "Untrained",
            record.get("weights_file", "-"),
            record["machine"],
            record["date_modified"].strftime("%Y-%m-%d %H:%M:%S"),
            record["date_accessed"].strftime("%Y-%m-%d %H:%M:%S"),
            record["date_created"].strftime("%Y-%m-%d %H:%M:%S"),
            record["file_name"],
            record["size_kb"],
            record["unc_path"]
        ]
        
        for col_idx, val in enumerate(vals, start=1):
            cell = ws_all.cell(row=row_num, column=col_idx, value=val)
            cell.font = regular_font
            cell.border = thin_border
            
            if col_idx == 1:
                cell.font = bold_font
                cell.alignment = Alignment(horizontal="left", vertical="center")
            elif col_idx == 2:
                cell.fill = trained_fill if val == "Trained" else untrained_fill
                cell.font = trained_font if val == "Trained" else untrained_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in [3, 4, 5, 6, 7]:
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx == 9:
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

        row_num += 1

    ws_all.auto_filter.ref = f"A1:J{max(row_num - 1, 1)}"
    for col_idx in range(1, len(all_headers) + 1):
        ws_all.column_dimensions[get_column_letter(col_idx)].width = 20

    # =========================================================================
    # SHEETS 7+: Individual Machine Tabs (1 tab per machine)
    # =========================================================================
    machine_headers = [
        "Model Name",
        "Training Status",
        "Weights File (.pt)",
        "Date Last Used (Modified)",
        "Date Last Accessed",
        "Date Created",
        "PLX File Name",
        "File Size (KB)",
        "Full UNC Path"
    ]
    
    for m_name in machines_list:
        r = scan_results[m_name]
        sheet_title = m_name[:31]
        ws_m = wb.create_sheet(title=sheet_title)
        ws_m.views.sheetView[0].showGridLines = True
        ws_m.freeze_panes = "A2"
        
        for col_idx, h in enumerate(machine_headers, start=1):
            cell = ws_m.cell(row=1, column=col_idx, value=h)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center" if col_idx in [2, 3, 4, 5, 6, 8] else "left", vertical="center")
            cell.border = thin_border
            
        m_files = sorted(r["files"], key=lambda x: x["date_modified"], reverse=True)
        m_row = 2
        for rec in m_files:
            is_even = (m_row % 2 == 0)
            row_fill = zebra_fill if is_even else white_fill
            is_tr = rec.get("is_trained", False)
            
            vals = [
                rec["model_name"],
                "Trained" if is_tr else "Untrained",
                rec.get("weights_file", "-"),
                rec["date_modified"].strftime("%Y-%m-%d %H:%M:%S"),
                rec["date_accessed"].strftime("%Y-%m-%d %H:%M:%S"),
                rec["date_created"].strftime("%Y-%m-%d %H:%M:%S"),
                rec["file_name"],
                rec["size_kb"],
                rec["unc_path"]
            ]
            
            for col_idx, val in enumerate(vals, start=1):
                cell = ws_m.cell(row=m_row, column=col_idx, value=val)
                cell.font = regular_font
                cell.fill = row_fill
                cell.border = thin_border
                
                if col_idx == 1:
                    cell.font = bold_font
                    cell.alignment = Alignment(horizontal="left", vertical="center")
                elif col_idx == 2:
                    cell.fill = trained_fill if val == "Trained" else untrained_fill
                    cell.font = trained_font if val == "Trained" else untrained_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif col_idx in [3, 4, 5, 6]:
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif col_idx == 8:
                    cell.number_format = "#,##0.00"
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center")

            m_row += 1

        for col_idx in range(1, len(machine_headers) + 1):
            ws_m.column_dimensions[get_column_letter(col_idx)].width = 20

    # Summary is the active sheet
    wb.active = 0

    wb.save(output_filepath)
    print(f"\n[OK] Model Training Comparison Excel report successfully generated at:\n     {output_filepath}", flush=True)


def load_machines(args_machines, file_arg):
    """Resolve the list of 6 machines from CLI args, text file, or defaults."""
    if args_machines:
        return [m.strip().upper() for m in args_machines if m.strip()]
        
    if file_arg and os.path.exists(file_arg):
        with open(file_arg, "r") as f:
            lines = [line.strip().upper() for line in f if line.strip() and not line.strip().startswith("#")]
            if lines:
                return lines

    default_file = "machines.txt"
    if os.path.exists(default_file):
        with open(default_file, "r") as f:
            lines = [line.strip().upper() for line in f if line.strip() and not line.strip().startswith("#")]
            if lines:
                return lines

    return DEFAULT_MACHINES


def main():
    parser = argparse.ArgumentParser(
        description="Analyze AOI Machines & Compare with Weights Directory for Training Status."
    )
    parser.add_argument("machines", nargs="*", help="List of AOI machine hostnames to scan")
    parser.add_argument("--file", "-f", help="Path to text file containing machine hostnames (1 per line)")
    parser.add_argument("--weights-dir", "-w", default=DEFAULT_WEIGHTS_DIR, help="Path to weights repository (.pt files)")
    parser.add_argument("--output", "-o", help="Custom output Excel file path (.xlsx)")
    parser.add_argument("--start-date", default="2025-11-01", help="Filter models used on/after YYYY-MM-DD (default: 2025-11-01)")
    parser.add_argument("--end-date", default="2026-11-30", help="Filter models used on/before YYYY-MM-DD (default: 2026-11-30)")
    parser.add_argument("--no-filter", action="store_true", help="Disable date filtering and save all historical models")
    parser.add_argument("--timeout", "-t", type=float, default=1.5, help="Socket timeout for machine reachability check (default: 1.5s)")
    parser.add_argument("--open", action="store_true", help="Automatically open the Excel report when finished")
    
    args = parser.parse_args()
    
    machines = load_machines(args.machines, args.file)
    
    if args.no_filter:
        start_date = None
        end_date = None
        date_label = "ALL DATES"
    else:
        try:
            start_date = datetime.strptime(args.start_date, "%Y-%m-%d")
        except ValueError:
            start_date = DEFAULT_START_DATE
        try:
            end_date = datetime.strptime(args.end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
        except ValueError:
            end_date = DEFAULT_END_DATE
        date_label = f"{start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}"

    print("=" * 70)
    print(f"AOI MACHINE MODEL TRAINING STATUS ANALYZER")
    print(f"Template Path : \\\\<hostname>\\cpi\\cad")
    print(f"Weights Path  : {args.weights_dir}")
    print(f"Date Filter   : {date_label}")
    print(f"Target Machines ({len(machines)} total):")
    for i, m in enumerate(machines, 1):
        print(f"  {i}. {m} -> {TEMPLATE_PATH.format(hostname=m)}")
    print("=" * 70)

    # 1. Load weights repository
    trained_weights = load_trained_weights(args.weights_dir)

    # 2. Parallel scan maintaining machine order
    scan_results = {m: None for m in machines}
    start_time = time.time()
    
    with ThreadPoolExecutor(max_workers=min(len(machines), 10)) as executor:
        future_to_machine = {
            executor.submit(scan_machine_plx, m, start_date, end_date, args.timeout): m for m in machines
        }
        for future in as_completed(future_to_machine):
            m_name, path, status, file_records, error_msg, total_unfiltered = future.result()
            scan_results[m_name] = {
                "path": path,
                "status": status,
                "files": file_records,
                "error": error_msg,
                "total_unfiltered": total_unfiltered
            }
            
    total_time = time.time() - start_time
    total_files = sum(len(r["files"]) for r in scan_results.values())
    total_in_folders = sum(r["total_unfiltered"] for r in scan_results.values())
    print("-" * 70)
    print(f"Scan complete in {total_time:.2f}s!")
    print(f"Total files in folders : {total_in_folders:,}")
    print(f"Models in date range   : {total_files:,} active model deployments")
    print("-" * 70)

    # Prepare output Excel filename
    timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    if args.output:
        out_file = args.output
        if not out_file.lower().endswith(".xlsx"):
            out_file += ".xlsx"
    else:
        out_file = os.path.join(
            os.getcwd(),
            f"AOI_Training_Readiness_Report_{timestamp_str}.xlsx"
        )

    # Generate Excel Report
    build_excel_report(scan_results, trained_weights, out_file, start_date, end_date)
    
    if args.open:
        try:
            print("[*] Opening Excel report...")
            os.startfile(out_file)
        except Exception as ex:
            print(f"[!] Could not launch file automatically: {ex}")


if __name__ == "__main__":
    main()
