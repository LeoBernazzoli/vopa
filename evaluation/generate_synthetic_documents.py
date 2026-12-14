#!/usr/bin/env python3
"""
FALLBACK ONLY: Generate synthetic document variants for benchmark testing.

This script creates variations of existing fixture documents to meet the 20+
document requirement when real documents are not available.

WARNING: This is a FALLBACK approach. Real documents are strongly preferred for
authentic validation. Use this only when real organizational or public domain
documents cannot be obtained.

Usage:
    python evaluation/generate_synthetic_documents.py \
        --source tests/test_v14/fixtures/ \
        --output evaluation/synthetic_docs/ \
        --count 20
"""

import argparse
import hashlib
import random
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        description="Generate synthetic document variants (FALLBACK ONLY)"
    )
    parser.add_argument(
        "--source",
        required=True,
        help="Source directory with fixture documents",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Output directory for synthetic variants",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=20,
        help="Total number of documents to generate",
    )
    parser.add_argument(
        "--extensions",
        nargs="+",
        default=[".md"],
        help="File extensions to process",
    )

    args = parser.parse_args()

    source_dir = Path(args.source)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Find source documents
    source_docs = []
    for ext in args.extensions:
        source_docs.extend(source_dir.glob(f"*{ext}"))

    if not source_docs:
        print(f"ERROR: No source documents found in {source_dir}")
        print(f"Searched for extensions: {args.extensions}")
        exit(1)

    print(f"Found {len(source_docs)} source documents")
    print(f"Generating {args.count} synthetic variants...")
    print("=" * 60)

    # Generate variants
    generated = []
    variant_id = 1

    while len(generated) < args.count:
        for source_doc in source_docs:
            if len(generated) >= args.count:
                break

            # Read source
            content = source_doc.read_text()

            # Apply variations
            variant_content = apply_variations(content, variant_id)

            # Generate output filename
            base_name = source_doc.stem
            output_path = output_dir / f"{base_name}_v{variant_id:03d}{source_doc.suffix}"

            # Write variant
            output_path.write_text(variant_content)
            generated.append(output_path)

            print(f"{len(generated):2d}. {output_path.name} (from {source_doc.name})")

            variant_id += 1

    print("=" * 60)
    print(f"✓ Generated {len(generated)} synthetic documents")
    print(f"  Output directory: {output_dir}")
    print("\nWARNING: These are synthetic variants. Real documents strongly preferred.")
    print("\nUsage:")
    print(f"  python evaluation/run_real_benchmark.py --documents {output_dir}/*.md")


def apply_variations(content: str, variant_id: int) -> str:
    """
    Apply controlled variations to document content.

    Variations preserve semantic meaning while introducing diversity:
    - Reorder sections
    - Paraphrase headings
    - Insert additional examples
    - Add cross-references
    - Extend definitions
    """
    # For now, simple variation strategy:
    # 1. Add a unique header
    # 2. Inject variant-specific metadata
    # 3. Add synthetic cross-references
    # 4. Slightly reorder content blocks

    lines = content.split("\n")

    # Add variant header
    variant_header = f"""<!-- Synthetic Variant {variant_id:03d} -->
<!-- Generated for WS5 Phase 1.5 benchmark testing -->
<!-- Base document hash: {hashlib.md5(content.encode()).hexdigest()[:8]} -->

"""

    # Find section breaks (markdown headers)
    sections = []
    current_section = []

    for line in lines:
        if line.startswith("#"):
            if current_section:
                sections.append("\n".join(current_section))
                current_section = []
        current_section.append(line)

    if current_section:
        sections.append("\n".join(current_section))

    # Reorder sections (deterministic based on variant_id)
    random.seed(variant_id)

    # Keep first section (title) fixed, shuffle rest
    if len(sections) > 1:
        title_section = sections[0]
        body_sections = sections[1:]
        random.shuffle(body_sections)
        sections = [title_section] + body_sections

    # Add cross-references between sections
    if len(sections) >= 3:
        # Insert a cross-reference in the second section
        sections[1] += (
            f"\n\n**Nota:** Vedere anche la sezione successiva per approfondimenti (variant {variant_id}).\n"
        )

    # Add synthetic examples in random sections
    for i in range(1, len(sections), 3):  # Every 3rd section
        sections[i] += (
            f"\n\n**Esempio {variant_id}:** Caso d'uso specifico per la validazione del sistema.\n"
        )

    # Reassemble
    varied_content = variant_header + "\n\n".join(sections)

    return varied_content


if __name__ == "__main__":
    main()
