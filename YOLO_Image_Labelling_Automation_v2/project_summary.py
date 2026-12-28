"""Project summary and dashboard KPI calculations."""
from legacy_dashboard import (
    BOARD_TARGET,
    COMPLETE_STATUS_LABEL,
    build_project_summary,
    build_tis_process_rows,
    get_source_label_from_folder,
)

__all__ = [name for name in globals() if not name.startswith("_")]
