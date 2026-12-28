import os
import sys
import re
import csv
import zipfile
import shutil
import argparse
import datetime
import xml.etree.ElementTree as ET

# Ensure UTF-8 output encoding if possible
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

DEFAULT_SOURCE_DIR = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training data"
DEFAULT_DEST_DIR = r"\\mypenm0vdspc01\vdspc_image\Test foldermachine\Training Metrics"
LOCAL_RUNS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs")


def convert_results_csv_to_xml(csv_path: str, xml_path: str, model_name: str = "") -> bool:
    """Parses YOLO training results.csv and writes a formatted XML report."""
    if not os.path.exists(csv_path):
        return False

    try:
        root = ET.Element("training_report")

        # Metadata
        meta = ET.SubElement(root, "metadata")
        ET.SubElement(meta, "model_name").text = str(model_name)
        ET.SubElement(meta, "generated_at").text = datetime.datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        ET.SubElement(meta, "source_file").text = os.path.basename(csv_path)

        rows = []
        with open(csv_path, mode="r", encoding="utf-8") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if not header:
                return False
            clean_headers = [h.strip() for h in header]
            for r in reader:
                if not r or not any(x.strip() for x in r):
                    continue
                row_dict = {
                    clean_headers[i]: r[i].strip()
                    for i in range(min(len(clean_headers), len(r)))
                }
                rows.append(row_dict)

        if not rows:
            return False

        # Summary calculation
        summary = ET.SubElement(root, "summary")
        ET.SubElement(summary, "total_epochs").text = str(len(rows))

        best_acc = -1.0
        best_epoch = None
        for r in rows:
            for k in ["metrics/accuracy_top1", "accuracy_top1", "metrics/accuracy"]:
                if k in r:
                    try:
                        acc_val = float(r[k])
                        if acc_val > best_acc:
                            best_acc = acc_val
                            best_epoch = r.get("epoch", "")
                    except ValueError:
                        pass

        if best_epoch is not None:
            ET.SubElement(summary, "best_epoch").text = str(best_epoch)
            ET.SubElement(summary, "best_accuracy_top1").text = f"{best_acc:.5f}"

        last_row = rows[-1]
        for key in [
            "train/loss",
            "val/loss",
            "metrics/accuracy_top1",
            "metrics/accuracy_top5",
        ]:
            if key in last_row:
                clean_tag = "final_" + key.replace("/", "_").replace(".", "_")
                ET.SubElement(summary, clean_tag).text = str(last_row[key])

        # Per-epoch data
        epochs_elem = ET.SubElement(root, "epochs")
        for r in rows:
            ep_elem = ET.SubElement(epochs_elem, "epoch")
            for k, v in r.items():
                safe_tag = k.replace("/", "_").replace(".", "_").replace(" ", "_")
                ET.SubElement(ep_elem, safe_tag).text = str(v)

        # Pretty-print
        xml_str = ET.tostring(root, encoding="utf-8")
        from xml.dom import minidom
        pretty_xml = minidom.parseString(xml_str).toprettyxml(indent="  ", encoding="utf-8")

        with open(xml_path, "wb") as f:
            f.write(pretty_xml)
        return True

    except Exception as e:
        print(f"[WARN] XML generation warning for {model_name}: {e}")
        return False


def extract_metrics_for_all(source_dir: str, dest_dir: str, local_fallback: str = LOCAL_RUNS_DIR):
    """
    Scans all zip files in source_dir, selectively extracts only metrics files into
    dest_dir/<model_name>/, and automatically generates results.xml if results.csv is present.
    """
    print("=" * 70)
    print("Training Metrics Extraction Tool")
    print(f"Source:      {source_dir}")
    print(f"Destination: {dest_dir}")
    print("=" * 70)

    if not os.path.exists(source_dir):
        print(f"[ERROR] Source directory does not exist: {source_dir}")
        return

    os.makedirs(dest_dir, exist_ok=True)

    zip_files = sorted([f for f in os.listdir(source_dir) if f.lower().endswith(".zip")])
    if not zip_files:
        print("[WARN] No .zip files found in source directory.")
        return

    print(f"Found {len(zip_files)} archive file(s) in source directory.\n")

    success_count = 0
    fallback_count = 0
    failed_models = []

    for idx, zip_filename in enumerate(zip_files, 1):
        zip_path = os.path.join(source_dir, zip_filename)

        # Parse model name: <model_name>_dataset_YYYYMMDD_HHMMSS.zip
        match = re.match(r"^(.*?)_dataset_\d{8}_\d{6}\.zip$", zip_filename, re.IGNORECASE)
        if match:
            model_name = match.group(1)
        else:
            model_name = os.path.splitext(zip_filename)[0]

        target_model_dir = os.path.join(dest_dir, model_name)
        os.makedirs(target_model_dir, exist_ok=True)

        extracted_files = []
        is_fallback = False

        # Attempt 1: Extract directly from network zip file
        try:
            with zipfile.ZipFile(zip_path, "r") as z:
                for member in z.infolist():
                    # Look for files inside metrics/ folder
                    if member.filename.lower().startswith("metrics/") and not member.is_dir():
                        filename = os.path.basename(member.filename)
                        if not filename:
                            continue
                        dest_file_path = os.path.join(target_model_dir, filename)
                        with z.open(member) as src, open(dest_file_path, "wb") as dst:
                            shutil.copyfileobj(src, dst)
                        extracted_files.append(filename)

        except (zipfile.BadZipFile, EOFError, OSError) as net_err:
            # Attempt 2: Fallback to local archive or local train run if network zip is corrupted/truncated
            local_zip = os.path.join(local_fallback, "archives", zip_filename)
            local_train = os.path.join(local_fallback, "train", model_name)

            if os.path.exists(local_zip):
                try:
                    with zipfile.ZipFile(local_zip, "r") as z:
                        for member in z.infolist():
                            if member.filename.lower().startswith("metrics/") and not member.is_dir():
                                filename = os.path.basename(member.filename)
                                if not filename:
                                    continue
                                dest_file_path = os.path.join(target_model_dir, filename)
                                with z.open(member) as src, open(dest_file_path, "wb") as dst:
                                    shutil.copyfileobj(src, dst)
                                extracted_files.append(filename)
                    is_fallback = True
                    fallback_count += 1
                except Exception as loc_z_err:
                    print(f"[WARN] Local zip fallback failed for {model_name}: {loc_z_err}")

            if not extracted_files and os.path.exists(local_train):
                # Copy directly from local training run
                candidate_files = [
                    "confusion_matrix.png",
                    "confusion_matrix_normalized.png",
                    "results.png",
                    "results.csv",
                    "args.yaml",
                ]
                for cf in candidate_files:
                    cf_path = os.path.join(local_train, cf)
                    if os.path.exists(cf_path):
                        dest_file_path = os.path.join(target_model_dir, cf)
                        shutil.copy2(cf_path, dest_file_path)
                        extracted_files.append(cf)
                is_fallback = True
                fallback_count += 1

        # Check if results.csv exists and generate results.xml if not already present
        csv_path = os.path.join(target_model_dir, "results.csv")
        xml_path = os.path.join(target_model_dir, "results.xml")
        if os.path.exists(csv_path) and not os.path.exists(xml_path):
            if convert_results_csv_to_xml(csv_path, xml_path, model_name):
                extracted_files.append("results.xml")

        if extracted_files:
            success_count += 1
            source_tag = "[LOCAL FALLBACK]" if is_fallback else "[NETWORK ZIP]"
            print(f"[{idx:02d}/{len(zip_files)}] {source_tag} SUCCESS {model_name}: Extracted {len(extracted_files)} files ({', '.join(extracted_files)})")
        else:
            failed_models.append(model_name)
            print(f"[{idx:02d}/{len(zip_files)}] FAILED {model_name}: No metrics found or failed to read")

    print("\n" + "=" * 70)
    print("Extraction Summary Report:")
    print(f"  * Total archives scanned: {len(zip_files)}")
    print(f"  * Successfully extracted: {success_count}")
    if fallback_count > 0:
        print(f"  * Rescued via local fallback: {fallback_count}")
    if failed_models:
        print(f"  * Failed ({len(failed_models)}): {', '.join(failed_models)}")
    else:
        print("  * All models extracted with 100% success!")
    print(f"  * Destination folder: {dest_dir}")
    print("=" * 70)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract metrics folder from training archives to Training Metrics directory.")
    parser.add_argument("--source", default=DEFAULT_SOURCE_DIR, help="Source path containing dataset zip files")
    parser.add_argument("--dest", default=DEFAULT_DEST_DIR, help="Destination Training Metrics directory")
    parser.add_argument("--fallback", default=LOCAL_RUNS_DIR, help="Local runs directory for fallback")

    args = parser.parse_args()
    extract_metrics_for_all(args.source, args.dest, args.fallback)
