"""Common utility functions."""
from legacy_dashboard import (
    get_between,
    clean_xml_text,
    safe_windows_name,
    clean_project_name,
    get_project_base_name,
    project_matches_filter,
    get_project_prefix,
    extract_folder_datetime,
    normalize_datetime_yyyymmddhhmm,
    get_result_stop_datetime,
    get_result_failure_label,
    compact_report_folder_name,
    format_elapsed,
    get_elapsed_info,
)

__all__ = [name for name in globals() if not name.startswith("_")]
