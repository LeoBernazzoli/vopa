#!/usr/bin/env python3
"""
WS5 Phase 1.5 - Real Document Benchmark Execution

Executes full ingestion pipeline on 20+ real documents with ontology enabled,
collecting run metadata and latency metrics for quality gate evaluation.

Usage:
    python evaluation/run_real_benchmark.py --documents path/to/docs/*.pdf --output evaluation/ws5_phase1_5_real_runs.json
"""

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from vopa.v14.factory import (
    create_ingestion_pipeline,
    create_sqlite_store,
)


def main():
    parser = argparse.ArgumentParser(description="Run real document benchmark with ontology")
    parser.add_argument(
        "--documents",
        nargs="+",
        required=True,
        help="Paths to documents to ingest (20+ required)",
    )
    parser.add_argument(
        "--output",
        default="evaluation/ws5_phase1_5_real_runs.json",
        help="Output JSON file for run results",
    )
    parser.add_argument(
        "--latency-report",
        default="evaluation/ws5_phase1_5_latency_report.md",
        help="Output markdown file for latency metrics",
    )
    parser.add_argument(
        "--parser",
        default="adaptive",
        choices=["pymupdf", "adaptive", "mistral", "dotsocr"],
        help="Parser to use for document ingestion",
    )
    parser.add_argument(
        "--normalize",
        action="store_true",
        help="Enable entity normalization",
    )
    parser.add_argument(
        "--min-entities",
        type=int,
        default=15,
        help="Minimum entities to select after normalization",
    )
    args = parser.parse_args()

    # Validate document count
    doc_paths = [Path(p) for p in args.documents]
    valid_docs = [p for p in doc_paths if p.exists() and p.is_file()]

    if len(valid_docs) < 20:
        print(f"ERROR: Need at least 20 documents, got {len(valid_docs)}")
        print(f"Valid documents found: {len(valid_docs)}")
        print(f"Missing/invalid: {len(doc_paths) - len(valid_docs)}")
        sys.exit(1)

    print(f"Starting benchmark with {len(valid_docs)} documents")
    print(f"Parser: {args.parser}")
    print(f"Entity normalization: {args.normalize}")
    print(f"Min entities: {args.min_entities}")
    print("-" * 60)

    # Initialize pipeline with ontology enabled
    pipeline = create_ingestion_pipeline(
        parser_name=args.parser,
        normalize_entities=args.normalize,
        min_entities=args.min_entities,
        enable_ontology=True,  # CRITICAL: Enable ontology stages
    )

    store = create_sqlite_store()

    # Storage for results
    run_results = []
    stage_latencies = defaultdict(list)

    # Execute ingestion for each document
    for idx, doc_path in enumerate(valid_docs, 1):
        print(f"\n[{idx}/{len(valid_docs)}] Processing: {doc_path.name}")

        run_start = time.time()
        run_result = {
            "doc_index": idx,
            "doc_name": doc_path.name,
            "doc_path": str(doc_path),
            "parser": args.parser,
            "normalize_entities": args.normalize,
            "min_entities": args.min_entities,
            "status": "unknown",
            "error": None,
            "stages": {},
            "total_time_seconds": 0.0,
        }

        try:
            # Run ingestion
            pipeline.ingest_file(str(doc_path))
            ckb = pipeline.ckb

            # Extract stage metrics from pipeline
            # Note: This assumes Wave A added stage timing instrumentation
            # If not available, we'll capture at least total time
            if hasattr(pipeline, "stage_timings"):
                for stage_name, duration in pipeline.stage_timings.items():
                    run_result["stages"][stage_name] = duration
                    stage_latencies[stage_name].append(duration)

            # Save to store
            from vopa.v14.storage.metadata import CKBMetadata

            metadata = CKBMetadata.from_ckb(
                ckb,
                name=doc_path.stem,
                source_filename=doc_path.name,
                source_file_hash="",
                parser_used=args.parser,
                extraction_model="claude" if not args.normalize else "normalized",
                ingestion_time_seconds=time.time() - run_start,
            )
            ckb_id = store.save(ckb, metadata)

            run_result["status"] = "success"
            run_result["ckb_id"] = ckb_id
            run_result["entity_count"] = len(ckb.entities)
            run_result["relation_count"] = len(ckb.relations)
            run_result["chunk_count"] = len(ckb.chunks)

            print(f"  ✓ Success: {len(ckb.entities)} entities, {len(ckb.relations)} relations")

        except Exception as e:
            run_result["status"] = "failure"
            run_result["error"] = str(e)
            print(f"  ✗ Failed: {e}")

        finally:
            run_result["total_time_seconds"] = time.time() - run_start
            run_results.append(run_result)

    # Calculate aggregate metrics
    print("\n" + "=" * 60)
    print("BENCHMARK SUMMARY")
    print("=" * 60)

    success_count = sum(1 for r in run_results if r["status"] == "success")
    failure_count = len(run_results) - success_count

    print("\nOverall:")
    print(f"  Total runs: {len(run_results)}")
    print(f"  Successes: {success_count} ({success_count / len(run_results) * 100:.1f}%)")
    print(f"  Failures: {failure_count} ({failure_count / len(run_results) * 100:.1f}%)")

    if success_count > 0:
        successful_runs = [r for r in run_results if r["status"] == "success"]
        avg_time = sum(r["total_time_seconds"] for r in successful_runs) / len(successful_runs)
        avg_entities = sum(r["entity_count"] for r in successful_runs) / len(successful_runs)
        avg_relations = sum(r["relation_count"] for r in successful_runs) / len(successful_runs)

        print("\nSuccessful runs averages:")
        print(f"  Time: {avg_time:.2f}s")
        print(f"  Entities: {avg_entities:.1f}")
        print(f"  Relations: {avg_relations:.1f}")

    # Save run results
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w") as f:
        json.dump(
            {
                "metadata": {
                    "total_documents": len(valid_docs),
                    "parser": args.parser,
                    "normalize_entities": args.normalize,
                    "min_entities": args.min_entities,
                    "success_count": success_count,
                    "failure_count": failure_count,
                },
                "runs": run_results,
            },
            f,
            indent=2,
        )

    print(f"\n✓ Run results saved to: {output_path}")

    # Generate latency report
    generate_latency_report(run_results, stage_latencies, Path(args.latency_report))

    print(f"✓ Latency report saved to: {args.latency_report}")

    # Exit with error if any failures
    sys.exit(0 if failure_count == 0 else 1)


def generate_latency_report(
    run_results: list[dict[str, Any]], stage_latencies: dict[str, list[float]], output_path: Path
):
    """Generate markdown latency report with p50/p95/p99 metrics."""

    def percentile(data: list[float], p: float) -> float:
        if not data:
            return 0.0
        sorted_data = sorted(data)
        idx = int(len(sorted_data) * p)
        return sorted_data[min(idx, len(sorted_data) - 1)]

    successful_runs = [r for r in run_results if r["status"] == "success"]
    total_times = [r["total_time_seconds"] for r in successful_runs]

    lines = [
        "# WS5 Phase 1.5 - Real Document Benchmark Latency Report",
        "",
        f"**Total Documents:** {len(run_results)}",
        f"**Successful Runs:** {len(successful_runs)}",
        f"**Failed Runs:** {len(run_results) - len(successful_runs)}",
        "",
        "## Overall Latency",
        "",
        "| Metric | Time (seconds) |",
        "|--------|----------------|",
        f"| Mean | {sum(total_times) / len(total_times) if total_times else 0:.2f} |",
        f"| Median (p50) | {percentile(total_times, 0.50):.2f} |",
        f"| p95 | {percentile(total_times, 0.95):.2f} |",
        f"| p99 | {percentile(total_times, 0.99):.2f} |",
        f"| Min | {min(total_times) if total_times else 0:.2f} |",
        f"| Max | {max(total_times) if total_times else 0:.2f} |",
        "",
    ]

    if stage_latencies:
        lines.extend(
            [
                "## Per-Stage Latency",
                "",
                "| Stage | Mean (s) | p50 (s) | p95 (s) | p99 (s) |",
                "|-------|----------|---------|---------|---------|",
            ]
        )

        for stage_name in sorted(stage_latencies.keys()):
            timings = stage_latencies[stage_name]
            lines.append(
                f"| {stage_name} | {sum(timings) / len(timings):.2f} | "
                f"{percentile(timings, 0.50):.2f} | "
                f"{percentile(timings, 0.95):.2f} | "
                f"{percentile(timings, 0.99):.2f} |"
            )

        lines.append("")

    # Failure breakdown
    if len(run_results) > len(successful_runs):
        lines.extend(
            [
                "## Failure Breakdown",
                "",
            ]
        )

        error_counts = defaultdict(int)
        for run in run_results:
            if run["status"] == "failure":
                error_counts[run.get("error", "Unknown error")] += 1

        lines.append("| Error | Count |")
        lines.append("|-------|-------|")
        for error, count in sorted(error_counts.items(), key=lambda x: -x[1]):
            lines.append(f"| {error[:80]} | {count} |")
        lines.append("")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines))


if __name__ == "__main__":
    main()
