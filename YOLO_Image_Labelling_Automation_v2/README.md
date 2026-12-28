# YOLO Image Labelling Automation

Objective: automatically collect MES TIS verified PASS AOI component images for YOLO image learning.

## Main purpose
1. If a project is incomplete, the scan can continue searching until the target board count is complete.
2. If the dashboard stops or MES TIS result appears later, operators can use Resume Project / Resume All Projects to continue without starting from zero.
3. Images are copied only after MES TIS PASS validation.
4. Source month/year is preserved for traceability, for example `July-2026`.

## How to run
1. Install Python 3.10 or newer.
2. Install dependencies:
   ```bat
   pip install -r requirements.txt
   ```
3. Edit `Config.ini` if needed.
4. Double-click `Run_Dashboard.bat` or run:
   ```bat
   python main.py
   ```
5. Open:
   ```text
   http://localhost:8070
   ```
   or from another PC:
   ```text
   http://mypenm0tetky05:8070
   ```

## Important files
- `main.py` - package entry point.
- `legacy_dashboard.py` - validated production dashboard engine.
- `scanner.py` - scanner helper exports.
- `tis.py` - MES TIS helper exports including Keysight and K_CTEC serial formatting.
- `csv_store.py` - CSV/cache helper exports.
- `dashboard.py` - Flask app export.
- `project_summary.py` - summary helper exports.
- `resume.py` - resume helper exports.

## Current architecture note
The working production dashboard remains in `legacy_dashboard.py` to avoid breaking your tested scan/resume/TIS logic. The new module files expose the same functions so future changes can be moved module-by-module safely.

## Normal workflow
- Use **Run Scan** to discover new folders and collect images.
- Use **Resume Project** for one incomplete project.
- Use **Resume All Projects** to recheck all recoverable failed CSV rows.
- Use **Clear Cache** only when you want a full fresh scan.

## K_CTEC serial rule
For K_CTEC, underscore serials are sent to MES TIS with spaces:

```text
E3648-66501_8_79_623_228114
->
E3648-66501 8 79 623 228114
```

## Update: No Empty Output Folders
This version creates output project folders only after valid component images are found and copied. Failed records such as INVALID_BARCODE, TIS_NOT_FOUND, TIS_NOT_PASS, and NO_COMPONENT_IMAGE_FOLDER are recorded in CSV/dashboard only and will not create empty project folders.
