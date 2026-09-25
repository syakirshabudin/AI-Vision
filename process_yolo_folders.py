import argparse
import logging
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Attempt to import the Ultralytics YOLO implementation (YOLOv8).  If it's not
# available, the script will exit with a helpful message.
# ---------------------------------------------------------------------------
try:
    from ultralytics import YOLO
except ImportError as exc:  # pragma: no cover
    sys.stderr.write(
        "Ultralytics YOLO package is not installed. Install it with `pip install ultralytics` and retry.\n"
    )
    raise exc

# ---------------------------------------------------------------------------
# Configuration constants
# ---------------------------------------------------------------------------
# Name of the class that signifies a PASS image.  Change if your model uses a
# different label (e.g., "OK", "good", etc.).
PASS_LABEL = "PASS"

# Regular expression that matches the folder naming pattern you described:
#   <machine_name>[@$@]YYYY-MM-DD-hh-mm-ss
FOLDER_PATTERN = re.compile(
    r"^(?P<machine>.+)\[@\$@\](?P<date>\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2})$"
)

# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------
def parse_board_name(txt_path: Path) -> Optional[str]:
    """Extract the board name from a ``3D_rep.txt`` file.

    Expected line format::
        Board : BYC58943-AC-3D-B

    Returns the board string or ``None`` if the line cannot be found.
    """
    board_regex = re.compile(r"Board\s*:\s*(?P<board>\S+)")
    try:
        with txt_path.open("r", encoding="utf-8") as f:
            for line in f:
                m = board_regex.search(line)
                if m:
                    return m.group("board")
    except Exception as e:  # pragma: no cover
        logging.error("Failed to read %s: %s", txt_path, e)
    return None


def load_yolo_model(models_dir: Path, board_name: str) -> YOLO:
    """Load the YOLO model matching *board_name*.

    The function searches for a ``.pt`` file named ``<board_name>.pt`` inside
    ``models_dir``.  A ``FileNotFoundError`` is raised if the file does not exist.
    """
    model_path = models_dir / f"{board_name}.pt"
    if not model_path.is_file():
        raise FileNotFoundError(
            f"YOLO model file not found for board '{board_name}': {model_path}"
        )
    logging.info("Loading YOLO model from %s", model_path)
    return YOLO(str(model_path))


def is_pass_image(model: YOLO, image_path: Path, conf_threshold: float = 0.3) -> bool:
    """Run inference on *image_path* and return ``True`` if a PASS label is detected.

    The image is considered a PASS when **any** detection has the class name equal
    to ``PASS_LABEL`` (case‑insensitive) and the confidence is above ``conf_threshold``.
    """
    try:
        results = model(str(image_path))
        pred = results[0]
        if not hasattr(pred, "boxes"):
            return False
        for box in pred.boxes:
            cls_idx = int(box.cls.item())
            conf = float(box.conf.item())
            class_name = model.names.get(cls_idx, "")
            if class_name.upper() == PASS_LABEL.upper() and conf >= conf_threshold:
                return True
    except Exception as e:  # pragma: no cover
        logging.warning("YOLO inference failed on %s: %s", image_path, e)
    return False


def delete_pass_images(model: YOLO, folder: Path) -> int:
    """Delete all PASS images inside *folder*.

    Returns the number of files removed.
    """
    image_exts = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}
    removed = 0
    for root, _, files in os.walk(folder):
        for fname in files:
            if Path(fname).suffix.lower() in image_exts:
                img_path = Path(root) / fname
                if is_pass_image(model, img_path):
                    try:
                        img_path.unlink()
                        removed += 1
                        logging.debug("Deleted PASS image: %s", img_path)
                    except Exception as e:  # pragma: no cover
                        logging.error("Failed to delete %s: %s", img_path, e)
    return removed

# ---------------------------------------------------------------------------
# Core processing function
# ---------------------------------------------------------------------------
def process_root(
    root_dir: Path,
    models_dir: Path,
    final_dest: Path,
    temp_work_dir: Path,
) -> None:
    """Iterate over machine folders inside *root_dir* and process them.

    Parameters
    ----------
    root_dir:
        Directory that contains the machine folders.
    models_dir:
        Directory that holds YOLO ``.pt`` files named ``<board>.pt``.
    final_dest:
        Destination where cleaned folders are placed.
    temp_work_dir:
        Temporary working directory used for the copy‑‑‑process‑‑‑‑move workflow.
    """
    if not root_dir.is_dir():
        raise NotADirectoryError(f"Root directory does not exist: {root_dir}")
    temp_work_dir.mkdir(parents=True, exist_ok=True)
    final_dest.mkdir(parents=True, exist_ok=True)

    for entry in root_dir.iterdir():
        if not entry.is_dir():
            continue
        if not FOLDER_PATTERN.match(entry.name):
            logging.info("Skipping folder that does not match pattern: %s", entry.name)
            continue
        logging.info("Processing folder: %s", entry.name)

        # 1️⃣ Copy the whole folder to the temporary working directory
        working_copy = temp_work_dir / entry.name
        if working_copy.exists():
            shutil.rmtree(working_copy)
        shutil.copytree(entry, working_copy)
        logging.debug("Copied %s → %s", entry, working_copy)

        # 2️⃣ Locate and read the board name from 3D_rep.txt
        txt_path = working_copy / "3D_rep.txt"
        if not txt_path.is_file():
            logging.warning("3D_rep.txt missing in %s – skipping", working_copy)
            shutil.rmtree(working_copy, ignore_errors=True)
            continue
        board_name = parse_board_name(txt_path)
        if not board_name:
            logging.warning("Board name not found in %s – skipping", txt_path)
            shutil.rmtree(working_copy, ignore_errors=True)
            continue
        logging.info("Detected board/model: %s", board_name)

        # 3️⃣ Load the matching YOLO model
        try:
            yolo_model = load_yolo_model(models_dir, board_name)
        except FileNotFoundError as e:
            logging.error(e)
            shutil.rmtree(working_copy, ignore_errors=True)
            continue

        # 4️⃣ Delete PASS images
        removed = delete_pass_images(yolo_model, working_copy)
        logging.info("Deleted %d PASS images from %s", removed, working_copy)

        # 5️⃣ Move the cleaned folder to the final destination
        dest_path = final_dest / entry.name
        if dest_path.exists():
            logging.warning("Destination already exists, removing: %s", dest_path)
            shutil.rmtree(dest_path, ignore_errors=True)
        shutil.move(str(working_copy), str(dest_path))
        logging.info("Folder moved to final destination: %s", dest_path)

    # Cleanup the temporary directory after all processing is done
    shutil.rmtree(temp_work_dir, ignore_errors=True)
    logging.info("All folders processed.")

# ---------------------------------------------------------------------------
# Command‑line interface
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Process YOLO result folders, delete PASS images, and copy to a target location.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--root",
        required=True,
        type=Path,
        help="Root directory that contains the machine folders.",
    )
    parser.add_argument(
        "--models-dir",
        required=True,
        type=Path,
        help="Directory containing YOLO .pt files named <board>.pt.",
    )
    parser.add_argument(
        "--dest",
        required=True,
        type=Path,
        help="Final destination directory for cleaned folders.",
    )
    parser.add_argument(
        "--temp",
        type=Path,
        default=None,
        help="Optional temporary working directory. If omitted, a transient directory under the system's temp folder is used.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging verbosity.",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper()),
        format="[%(asctime)s] %(levelname)s: %(message)s",
    )
    temp_dir = args.temp or Path(os.getenv("TMP", "/tmp")) / "yolo_processing_tmp"
    process_root(args.root, args.models_dir, args.dest, temp_dir)


if __name__ == "__main__":
    main()
