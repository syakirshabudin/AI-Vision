"""Compare 0-image projects from YOLO_Incomplete_Projects CSV against network Project Learning folders."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from dataclasses import dataclass, field
import os
from pathlib import Path

NETWORK_FOLDERS = [
    ("Project Learning", r"\\mypenm0vdspc01\vdspc_image\Project Learning"),
    ("Project learning2", r"\\mypenm0vdspc01\vdspc_image\Project learning2"),
    ("Project learning3", r"\\mypenm0vdspc01\vdspc_image\Project learning3"),
]

IMG_EXTS = (".jpg", ".jpeg", ".png", ".bmp")


def normalize_name(name: str) -> str:
    """Normalize a project/folder name for fuzzy matching."""
    return name.lower().replace("-", "").replace(" ", "").replace("_", "")


@dataclass
class ZeroImageProject:
    project: str
    machines: list[str] = field(default_factory=list)
    customers: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)


@dataclass
class FolderCheckResult:
    source_label: str
    folder_path: str
    false_call_count: int = 0
    true_call_count: int = 0
    other_count: int = 0

    @property
    def total_count(self) -> int:
        return self.false_call_count + self.true_call_count + self.other_count


def load_zero_image_projects(csv_path: Path) -> tuple[int, int, dict[str, ZeroImageProject]]:
    """Read CSV and return (total_rows, zero_image_rows, unique_projects_by_name)."""
    total_rows = 0
    zero_rows = 0
    projects: dict[str, ZeroImageProject] = {}

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            total_rows += 1
            raw_total = (row.get("TOTAL_IMAGES") or "").strip()
            try:
                total_images = int(float(raw_total)) if raw_total else 0
            except ValueError:
                continue

            if total_images != 0:
                continue

            zero_rows += 1
            project_name = (row.get("PROJECT") or "").strip()
            if not project_name:
                continue

            entry = projects.setdefault(project_name, ZeroImageProject(project=project_name))
            machine = (row.get("MACHINE") or "").strip()
            customer = (row.get("CUSTOMER") or "").strip()
            source = (row.get("SOURCE") or "").strip()

            if machine and machine not in entry.machines:
                entry.machines.append(machine)
            if customer and customer not in entry.customers:
                entry.customers.append(customer)
            if source and source not in entry.sources:
                entry.sources.append(source)

    return total_rows, zero_rows, projects


def index_network_folder(base_path: str) -> tuple[dict[str, str], dict[str, str]]:
    """Index immediate subdirectories of a network folder for fast exact and normalized lookup."""
    exact_map: dict[str, str] = {}
    norm_map: dict[str, str] = {}
    if not os.path.isdir(base_path):
        return exact_map, norm_map

    with os.scandir(base_path) as it:
        for entry in it:
            if entry.is_dir():
                exact_map[entry.name] = entry.path
                norm_map.setdefault(normalize_name(entry.name), entry.path)
    return exact_map, norm_map


def count_images_in_project_folder(source_label: str, folder_path: str) -> FolderCheckResult:
    """Count False Call, True Call, and other images inside a matched project folder."""
    result = FolderCheckResult(source_label=source_label, folder_path=folder_path)
    for root, _, files in os.walk(folder_path):
        rel = os.path.relpath(root, folder_path)
        top_folder = "" if rel == "." else rel.split(os.sep)[0].lower().replace(" ", "")

        img_count = sum(1 for fname in files if fname.lower().endswith(IMG_EXTS))
        if img_count == 0:
            continue

        if top_folder == "falsecall":
            result.false_call_count += img_count
        elif top_folder == "truecall":
            result.true_call_count += img_count
        else:
            result.other_count += img_count

    return result


def main() -> None:
    script_dir = Path(__file__).resolve().parent
    default_csv = script_dir / "YOLO_Incomplete_Projects_2026-11-19.csv"
    default_out = script_dir / "YOLO_Zero_Images_Network_Comparison.csv"

    parser = argparse.ArgumentParser(
        description="List 0-image projects from CSV and compare against network Project Learning folders."
    )
    parser.add_argument("--csv", type=Path, default=default_csv, help="Path to incomplete projects CSV.")
    parser.add_argument("--output", type=Path, default=default_out, help="Path to write comparison CSV.")
    parser.add_argument("--workers", type=int, default=12, help="Parallel workers for network folder scanning.")
    args = parser.parse_args()

    if not args.csv.is_file():
        raise FileNotFoundError(f"CSV file not found: {args.csv}")

    total_rows, zero_rows, projects = load_zero_image_projects(args.csv)
    print(f"CSV: {args.csv}")
    print(f"Total rows: {total_rows} | Rows with 0 TOTAL_IMAGES: {zero_rows} | Unique 0-image projects: {len(projects)}")

    print("\nIndexing network folders...")
    folder_indexes: list[tuple[str, dict[str, str], dict[str, str]]] = []
    for label, path in NETWORK_FOLDERS:
        if os.path.isdir(path):
            exact_map, norm_map = index_network_folder(path)
            print(f"  [OK] {label}: {len(exact_map)} project folders indexed ({path})")
            folder_indexes.append((label, exact_map, norm_map))
        else:
            print(f"  [WARN] {label}: path not accessible ({path})")

    # Match projects to network folders
    scan_tasks: list[tuple[str, str, str]] = []
    for proj_name in sorted(projects):
        norm_proj = normalize_name(proj_name)
        for label, exact_map, norm_map in folder_indexes:
            matched_path = exact_map.get(proj_name) or norm_map.get(norm_proj)
            if matched_path:
                scan_tasks.append((proj_name, label, matched_path))

    print(f"\nMatched {len(scan_tasks)} project-folder pairs across network sources. Counting images...")

    results_by_project: dict[str, list[FolderCheckResult]] = {p: [] for p in projects}
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        future_to_proj = {
            executor.submit(count_images_in_project_folder, label, matched_path): proj_name
            for proj_name, label, matched_path in scan_tasks
        }
        for future in as_completed(future_to_proj):
            proj_name = future_to_proj[future]
            results_by_project[proj_name].append(future.result())

    # Summarize and write output CSV
    trainable_projects = []
    folder_found_empty = []
    not_found_projects = []

    rows_out = []
    for proj_name in sorted(projects):
        meta = projects[proj_name]
        folder_results = sorted(results_by_project[proj_name], key=lambda r: r.source_label)
        fc_total = sum(r.false_call_count for r in folder_results)
        tc_total = sum(r.true_call_count for r in folder_results)
        other_total = sum(r.other_count for r in folder_results)
        grand_total = fc_total + tc_total + other_total

        has_data = grand_total > 0
        if has_data:
            trainable_projects.append((proj_name, meta, folder_results, fc_total, tc_total, other_total, grand_total))
        elif folder_results:
            folder_found_empty.append((proj_name, folder_results))
        else:
            not_found_projects.append(proj_name)

        rows_out.append({
            "PROJECT": proj_name,
            "MACHINES": "; ".join(meta.machines),
            "CUSTOMERS": "; ".join(meta.customers),
            "SOURCES": "; ".join(meta.sources),
            "FOUND_IN_NETWORK": "YES" if folder_results else "NO",
            "FOUND_IN_FOLDERS": "; ".join(r.source_label for r in folder_results),
            "FALSE_CALL_IMAGES": fc_total,
            "TRUE_CALL_IMAGES": tc_total,
            "OTHER_IMAGES": other_total,
            "TOTAL_NETWORK_IMAGES": grand_total,
            "HAS_DATA_TO_TRAIN": "YES" if has_data else "NO",
            "MATCHED_PATHS": "; ".join(r.folder_path for r in folder_results),
        })

    # Sort output CSV so trainable projects with most images appear first
    rows_out.sort(key=lambda r: (-int(r["TOTAL_NETWORK_IMAGES"]), r["PROJECT"]))

    with args.output.open("w", encoding="utf-8", newline="") as f:
        fieldnames = list(rows_out[0].keys()) if rows_out else [
            "PROJECT", "MACHINES", "CUSTOMERS", "SOURCES", "FOUND_IN_NETWORK",
            "FOUND_IN_FOLDERS", "FALSE_CALL_IMAGES", "TRUE_CALL_IMAGES",
            "OTHER_IMAGES", "TOTAL_NETWORK_IMAGES", "HAS_DATA_TO_TRAIN", "MATCHED_PATHS",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows_out)

    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Unique 0-image projects in CSV : {len(projects)}")
    print(f"Found with images (>0)         : {len(trainable_projects)}  <-- HAS DATA TO TRAIN")
    print(f"Folder exists but 0 images     : {len(folder_found_empty)}")
    print(f"Not found in network folders   : {len(not_found_projects)}")
    print(f"Detailed report saved to       : {args.output}")

    if trainable_projects:
        print("\nModels with data to train (sorted by total images desc):")
        trainable_projects.sort(key=lambda x: (-x[6], x[0]))
        for proj_name, meta, folder_results, fc, tc, other, total in trainable_projects:
            sources_str = ", ".join(f"{r.source_label} ({r.total_count})" for r in folder_results if r.total_count > 0)
            print(
                f"  - {proj_name:<35} | Total: {total:>6} "
                f"(FC: {fc:>5}, TC: {tc:>5}, Other: {other:>4}) | {sources_str}"
            )


if __name__ == "__main__":
    main()
