"""Resume / recovery helpers.

Resume Project and Resume All Projects are exposed through Flask routes in
legacy_dashboard.py:
  - /api/resume_all_projects
  - /api/resume_project

This module imports the shared app so new code can attach or test resume routes.
"""
from legacy_dashboard import app, update_progress, get_progress_copy, read_detail_rows, save_detail_rows

__all__ = ["app", "update_progress", "get_progress_copy", "read_detail_rows", "save_detail_rows"]
