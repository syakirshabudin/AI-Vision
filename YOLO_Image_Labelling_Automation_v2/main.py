"""Entry point for YOLO Image Labelling Automation.

This package keeps the validated production dashboard engine in
legacy_dashboard.py and exposes clean module files for easier future
maintenance.
"""
from legacy_dashboard import app, GOOD_SAMPLE_ROOT, CONFIG_FILE, SOURCE_ROOT, SELECTED_MACHINE, SELECTED_YEAR, SELECTED_MONTH, SCAN_ROOTS, RESULT_CSV

if __name__ == "__main__":
    GOOD_SAMPLE_ROOT.mkdir(parents=True, exist_ok=True)
    print("YOLO IMAGE LABELLING AUTOMATION STARTED")
    print("Config file       :", CONFIG_FILE)
    print("Source root       :", SOURCE_ROOT)
    print("Selected machine  :", SELECTED_MACHINE or "AUTO SEARCH")
    print("Selected year     :", SELECTED_YEAR or "AUTO SEARCH")
    print("Selected month    :", SELECTED_MONTH or "AUTO LATEST MODIFIED MONTH")
    print("Scan root(s)      :")
    for p in SCAN_ROOTS:
        print("  -", p)
    print("Good sample root  :", GOOD_SAMPLE_ROOT)
    print("Result CSV        :", RESULT_CSV)
    print("Open              : http://localhost:8070")
    app.run(host="0.0.0.0", port=8070, debug=False, threaded=True, use_reloader=False)
