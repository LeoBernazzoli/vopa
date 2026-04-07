#!/usr/bin/env python3
"""
Helper script to discover and validate documents for WS5 Phase 1.5 benchmark.

Scans directories for suitable documents and reports counts/sizes.

Usage:
    python evaluation/find_benchmark_documents.py --scan tests/test_v14/fixtures/
    python evaluation/find_benchmark_documents.py --scan /path/to/training/docs/ --min-size 1000
"""

import argparse
import hashlib
from pathlib import Path
from typing import List


def main():
    parser = argparse.ArgumentParser(description="Find documents for benchmark execution")
    parser.add_argument(
        "--scan",
        nargs="+",
        required=True,
        help="Directories to scan for documents",
    )
    parser.add_argument(
        "--extensions",
        nargs="+",
        default=[".pdf", ".docx", ".md", ".html", ".txt"],
        help="File extensions to include",
    )
    parser.add_argument(
        "--min-size",
        type=int,
        default=100,
        help="Minimum file size in bytes",
    )
    parser.add_argument(
        "--max-size",
        type=int,
        default=100_000_000,  # 100 MB
        help="Maximum file size in bytes",
    )
    parser.add_argument(
        "--output-list",
        help="Write document paths to file (one per line)",
    )

    args = parser.parse_args()

    # Collect all matching documents
    documents: List[Path] = []

    for scan_path_str in args.scan:
        scan_path = Path(scan_path_str)

        if not scan_path.exists():
            print(f"WARNING: Path does not exist: {scan_path}")
            continue

        if scan_path.is_file():
            # Single file provided
            if scan_path.suffix.lower() in args.extensions:
                documents.append(scan_path)
        else:
            # Directory scan
            for ext in args.extensions:
                documents.extend(scan_path.rglob(f"*{ext}"))

    # Filter by size
    valid_documents = []
    for doc in documents:
        size = doc.stat().st_size

        if size < args.min_size:
            print(f"SKIP (too small): {doc.name} ({size} bytes)")
            continue

        if size > args.max_size:
            print(f"SKIP (too large): {doc.name} ({size} bytes)")
            continue

        valid_documents.append(doc)

    # Sort by name for consistency
    valid_documents.sort()

    # Report
    print("\n" + "=" * 60)
    print("DOCUMENT DISCOVERY REPORT")
    print("=" * 60)
    print(f"\nScanned paths: {len(args.scan)}")
    print(f"Extensions: {', '.join(args.extensions)}")
    print(f"Size range: {args.min_size} - {args.max_size} bytes")
    print(f"\nTotal found: {len(documents)}")
    print(f"Valid after filtering: {len(valid_documents)}")

    if len(valid_documents) >= 20:
        print(f"\n✓ Sufficient documents for benchmark ({len(valid_documents)} >= 20)")
    else:
        print(f"\n✗ Insufficient documents ({len(valid_documents)} < 20 required)")

    if valid_documents:
        print("\nDocument breakdown:")

        # By extension
        ext_counts = {}
        for doc in valid_documents:
            ext = doc.suffix.lower()
            ext_counts[ext] = ext_counts.get(ext, 0) + 1

        for ext, count in sorted(ext_counts.items()):
            print(f"  {ext}: {count} documents")

        # Size statistics
        sizes = [doc.stat().st_size for doc in valid_documents]
        avg_size = sum(sizes) / len(sizes)
        print(f"\nSize statistics:")
        print(f"  Average: {avg_size/1024:.1f} KB")
        print(f"  Min: {min(sizes)/1024:.1f} KB")
        print(f"  Max: {max(sizes)/1024:.1f} KB")

        # List documents
        print(f"\nDocument list:")
        for idx, doc in enumerate(valid_documents, 1):
            size_kb = doc.stat().st_size / 1024
            print(f"  {idx:2d}. {doc.name:40s} ({size_kb:8.1f} KB)")

    # Write output list if requested
    if args.output_list and valid_documents:
        output_path = Path(args.output_list)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, "w") as f:
            for doc in valid_documents:
                f.write(f"{doc.absolute()}\n")

        print(f"\n✓ Document list saved to: {output_path}")
        print(f"  Usage: python evaluation/run_real_benchmark.py --documents $(cat {output_path})")

    # Exit code
    exit_code = 0 if len(valid_documents) >= 20 else 1
    exit(exit_code)


if __name__ == "__main__":
    main()
