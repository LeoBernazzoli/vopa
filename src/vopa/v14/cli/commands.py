"""VOPA CLI commands — ingest, generate, list, inspect, delete, run."""

import argparse
import json
import logging
import os
import sys
import time
from copy import deepcopy
from pathlib import Path

from vopa.v14.storage.config import get_default_db_path

logger = logging.getLogger(__name__)


def _get_store(db_path: str | None = None):
    from vopa.v14.storage.sqlite_store import SQLiteCKBStore

    path = db_path or str(get_default_db_path())
    return SQLiteCKBStore(path)


def _coerce_enum(enum_cls, value, default):
    """Convert YAML/string enum values to enum members."""
    if value is None:
        return default
    if isinstance(value, enum_cls):
        return value
    if isinstance(value, str):
        candidate = value.strip()
        try:
            return enum_cls(candidate)
        except Exception:
            pass
        try:
            return enum_cls[candidate.upper()]
        except Exception:
            pass
    return default


def _build_course_config(config_data: dict):
    """Build a strongly-typed CourseConfig from YAML dict."""
    from vopa.v14.models.admin import AdminInstructions
    from vopa.v14.models.config import (
        Audience,
        CourseAssessment,
        CourseConfig,
        ModuleFormat,
        Scope,
        ScopeDocument,
        Structure,
        VoiceConfig,
    )
    from vopa.v14.models.enums import (
        AssessmentStyle,
        BloomLevel,
        CheckFrequency,
        CourseDifficulty,
        CourseStatus,
        DocumentPriority,
        InteractionLevel,
        Seniority,
        Tone,
        VoiceFlexibility,
    )

    data = config_data or {}

    audience_data = data.get("audience", {})
    if isinstance(audience_data, Audience):
        audience = audience_data
    else:
        audience = Audience(
            role=audience_data.get("role", "learner"),
            seniority=_coerce_enum(Seniority, audience_data.get("seniority"), Seniority.ENTRY),
            department=audience_data.get("department"),
            assumed_knowledge=audience_data.get("assumed_knowledge") or [],
            learning_context=audience_data.get("learning_context"),
        )

    scope_data = data.get("scope", {})
    if isinstance(scope_data, Scope):
        scope = scope_data
    else:
        source_documents = []
        for item in scope_data.get("source_documents") or []:
            if isinstance(item, ScopeDocument):
                source_documents.append(item)
            else:
                source_documents.append(
                    ScopeDocument(
                        document_id=item.get("document_id", ""),
                        priority=_coerce_enum(
                            DocumentPriority,
                            item.get("priority"),
                            DocumentPriority.PRIMARY,
                        ),
                    )
                )
        scope = Scope(
            source_documents=source_documents,
            include_topics=scope_data.get("include_topics"),
            exclude_topics=scope_data.get("exclude_topics"),
            context_topics=scope_data.get("context_topics"),
        )

    structure_data = data.get("structure", {})
    if isinstance(structure_data, Structure):
        structure = structure_data
    else:
        module_format_data = structure_data.get("module_format", {})
        if isinstance(module_format_data, ModuleFormat):
            module_format = module_format_data
        else:
            module_format = ModuleFormat(
                include_hook=module_format_data.get("include_hook", True),
                include_practice=module_format_data.get("include_practice", True),
                include_recap=module_format_data.get("include_recap", True),
                check_frequency=_coerce_enum(
                    CheckFrequency,
                    module_format_data.get("check_frequency"),
                    CheckFrequency.PER_MODULE,
                ),
            )

        structure = Structure(
            max_modules=structure_data.get("max_modules", 5),
            target_duration_minutes=structure_data.get("target_duration_minutes", 30),
            difficulty=_coerce_enum(
                CourseDifficulty,
                structure_data.get("difficulty"),
                CourseDifficulty.BASE,
            ),
            max_bloom_level=_coerce_enum(
                BloomLevel,
                structure_data.get("max_bloom_level"),
                BloomLevel.ANALYZE,
            ),
            module_format=module_format,
        )

    voice_data = data.get("voice", {})
    if isinstance(voice_data, VoiceConfig):
        voice = voice_data
    else:
        voice = VoiceConfig(
            tone=_coerce_enum(Tone, voice_data.get("tone"), Tone.FRIENDLY),
            interaction_level=_coerce_enum(
                InteractionLevel,
                voice_data.get("interaction_level"),
                InteractionLevel.MEDIUM,
            ),
            persona_name=voice_data.get("persona_name"),
            flexibility=_coerce_enum(
                VoiceFlexibility,
                voice_data.get("flexibility"),
                VoiceFlexibility.BALANCED,
            ),
        )

    assessment_data = data.get("assessment", {})
    if isinstance(assessment_data, CourseAssessment):
        assessment = assessment_data
    else:
        assessment = CourseAssessment(
            passing_score=assessment_data.get("passing_score", 0.7),
            retry_on_fail=assessment_data.get("retry_on_fail", True),
            max_retries=assessment_data.get("max_retries", 2),
            assessment_style=_coerce_enum(
                AssessmentStyle,
                assessment_data.get("assessment_style"),
                AssessmentStyle.MIXED,
            ),
        )

    raw_admin = data.get("admin_instructions", "")
    if isinstance(raw_admin, AdminInstructions):
        admin_instructions = raw_admin
    elif isinstance(raw_admin, dict):
        admin_instructions = AdminInstructions.from_dict(raw_admin)
    elif isinstance(raw_admin, str):
        # Backward-compatible free-form string support.
        admin_instructions = AdminInstructions(notes=raw_admin)
    else:
        admin_instructions = ""

    config_kwargs = dict(
        title=data.get("title", ""),
        description=data.get("description"),
        language=data.get("language", "it"),
        created_by=data.get("created_by", ""),
        status=_coerce_enum(CourseStatus, data.get("status"), CourseStatus.DRAFT),
        audience=audience,
        scope=scope,
        structure=structure,
        voice=voice,
        assessment=assessment,
        output_format=data.get("output_format", "full_course"),
        admin_instructions=admin_instructions,
        admin_prompt_section=data.get("admin_prompt_section", ""),
    )
    if data.get("id"):
        config_kwargs["id"] = data["id"]
    return CourseConfig(**config_kwargs)


def _autofill_scope_documents(config, ckb) -> None:
    """If config scope docs are missing/invalid, use all CKB docs as PRIMARY."""
    from vopa.v14.models.config import ScopeDocument
    from vopa.v14.models.enums import DocumentPriority

    known_doc_ids = set(ckb.documents.keys())
    current_docs = config.scope.source_documents or []
    docs_are_valid = bool(current_docs) and all(
        d.document_id in known_doc_ids for d in current_docs
    )
    if docs_are_valid:
        return
    if not known_doc_ids:
        return

    logger.warning("Config scope documents missing/invalid, auto-filling from loaded CKB")
    config.scope.source_documents = [
        ScopeDocument(document_id=doc_id, priority=DocumentPriority.PRIMARY)
        for doc_id in known_doc_ids
    ]


def _load_package_from_json(path: str):
    """Load CoursePackage from JSON file."""
    from vopa.v14.models.runtime import CoursePackage

    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return CoursePackage.from_dict(data)


def _ensure_exporter_registered(format_name: str) -> None:
    """Import exporter module so registration side-effects run."""
    key = (format_name or "").strip().lower()
    if key == "markdown":
        import vopa.v14.rendering.markdown_exporter  # noqa: F401
    elif key == "scorm":
        import vopa.v14.rendering.scorm_exporter  # noqa: F401
    elif key == "slides":
        import vopa.v14.rendering.slide_exporter  # noqa: F401


def cmd_ingest(args: argparse.Namespace) -> None:
    """Ingest a document and save the CKB."""
    from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
    from vopa.v14.factory import create_ingestion_pipeline
    from vopa.v14.storage.metadata import CKBMetadata

    store = _get_store(args.db)
    ckb = CompanyKnowledgeBase()

    # Build pipeline
    anthropic_client = None

    normalize = not getattr(args, "no_normalize", False)
    pipeline = create_ingestion_pipeline(
        ckb=ckb,
        anthropic_client=anthropic_client,
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY"),
        k_voting=3 if anthropic_client else 0,
        parser=args.parser,
        ocr_backend=args.ocr_backend,
        normalize_entities=normalize,
    )

    # Resolve input files (backward-compatible: single pdf_path still accepted)
    pdf_paths = list(getattr(args, "pdf_paths", []) or [])
    if not pdf_paths:
        single_path = getattr(args, "pdf_path", None)
        if single_path:
            pdf_paths = [single_path]
    if not pdf_paths:
        raise ValueError("No input files provided for ingest")

    # Parse priorities
    priorities_arg = (getattr(args, "priorities", "") or "").strip()
    if priorities_arg:
        priorities = [p.strip().lower() for p in priorities_arg.split(",") if p.strip()]
        if len(priorities) != len(pdf_paths):
            raise ValueError(f"--priorities expects {len(pdf_paths)} values, got {len(priorities)}")
    else:
        priorities = ["primary"] * len(pdf_paths)

    t0 = time.time()

    ingest_kwargs = {}
    if args.pages:
        ingest_kwargs["page_range"] = args.pages
    if args.parser:
        ingest_kwargs["parser"] = args.parser
    ingest_kwargs["ocr_backend"] = args.ocr_backend

    if len(pdf_paths) == 1:
        pipeline.ingest_file(
            pdf_paths[0],
            document_priority=priorities[0],
            **ingest_kwargs,
        )
    else:
        file_list = [
            {
                "path": path,
                "priority": priority,
                "page_range": args.pages,
                "parser": args.parser,
                "ocr_backend": args.ocr_backend,
            }
            for path, priority in zip(pdf_paths, priorities, strict=False)
        ]
        pipeline.ingest_files(file_list)

    elapsed = time.time() - t0

    # Build metadata and save
    metadata = CKBMetadata.from_ckb(
        ckb,
        name=args.name,
        source_filename=(
            Path(pdf_paths[0]).name
            if len(pdf_paths) == 1
            else f"{Path(pdf_paths[0]).name} +{len(pdf_paths) - 1}"
        ),
        source_file_hash="",
        page_range=args.pages,
        parser_used=args.parser or "pymupdf",
        extraction_model=args.model or "simple",
        ingestion_time_seconds=elapsed,
    )

    ckb_id = store.save(ckb, metadata)
    stats = ckb.stats()
    print(
        f"CKB {ckb_id} saved ({len(pdf_paths)} doc). "
        f"{stats['entities']} entities, {stats['relations']} relations, "
        f"{stats['chunks']} chunks. ({elapsed:.1f}s)"
    )
    store.close()


def cmd_generate(args: argparse.Namespace) -> None:
    """Generate course package from a saved CKB."""
    import yaml

    from vopa.v14.factory import create_generation_pipeline
    from vopa.v14.models.blueprint import CourseBlueprint

    store = _get_store(args.db)
    ckb, metadata = store.load(args.ckb_id)

    # Load config
    with open(args.config) as f:
        config_data = yaml.safe_load(f)
    config = _build_course_config(config_data)
    _autofill_scope_documents(config, ckb)

    # Build pipeline
    anthropic_client = None

    pipeline = create_generation_pipeline(
        ckb=ckb,
        anthropic_client=anthropic_client,
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY"),
    )
    blueprint_only = bool(getattr(args, "blueprint_only", False))
    blueprint_path = getattr(args, "blueprint", None)

    profiles_arg = (getattr(args, "profiles", "") or "").strip()
    if blueprint_only and blueprint_path:
        raise ValueError("--blueprint-only and --blueprint are mutually exclusive")
    if profiles_arg and (blueprint_only or blueprint_path):
        raise ValueError("--profiles cannot be combined with --blueprint-only or --blueprint")

    if blueprint_only:
        blueprint = pipeline.generate_blueprint(config)
        output_path = args.output or f"{args.ckb_id}_blueprint.json"
        with open(output_path, "w") as f:
            json.dump(blueprint.to_dict(), f, indent=2, ensure_ascii=False)
        print(f"Blueprint saved to {output_path}. {len(blueprint.modules)} modules.")
    elif profiles_arg:
        profile_names = [p.strip() for p in profiles_arg.split(",") if p.strip()]
        if not profile_names:
            raise ValueError("No profiles provided after parsing --profiles")

        blueprint = pipeline.generate_blueprint(config)
        generated = 0
        for profile_name in profile_names:
            variant_config = deepcopy(config)
            variant_config.output_format = profile_name
            try:
                package = pipeline.generate_package(variant_config, blueprint)
            except Exception as exc:
                logger.warning("Profile '%s' skipped: %s", profile_name, exc)
                continue

            output_path = f"{args.ckb_id}_{profile_name}.json"
            with open(output_path, "w") as f:
                json.dump(package.to_dict(), f, indent=2, ensure_ascii=False)
            generated += 1
            print(f"Package ({profile_name}) saved to {output_path}.")

        print(f"Generated {generated}/{len(profile_names)} profile variants.")
    else:
        if blueprint_path:
            with open(blueprint_path, encoding="utf-8") as f:
                blueprint_data = json.load(f)
            blueprint = CourseBlueprint.from_dict(blueprint_data)
            package = pipeline.generate_package(config, blueprint)
        else:
            package = pipeline.generate(config)

        output_path = args.output or f"{args.ckb_id}_package.json"
        with open(output_path, "w") as f:
            json.dump(package.to_dict(), f, indent=2, ensure_ascii=False)

        module_count = len(getattr(package, "modules", []))
        print(f"Package saved to {output_path}. {module_count} modules.")
    store.close()


def cmd_export(args: argparse.Namespace) -> None:
    """Export course package to markdown/scorm/slides."""
    from vopa.v14.factory import create_generation_pipeline
    from vopa.v14.rendering.export_factory import get_exporter

    _ensure_exporter_registered(args.format)

    if args.package:
        package = _load_package_from_json(args.package)
    else:
        if not args.ckb_id:
            raise ValueError("Provide ckb_id or use --package")
        if not args.config:
            raise ValueError("--config is required when exporting from ckb_id")

        import yaml

        store = _get_store(args.db)
        ckb, _ = store.load(args.ckb_id)
        with open(args.config, encoding="utf-8") as f:
            config_data = yaml.safe_load(f)
        config = _build_course_config(config_data)
        _autofill_scope_documents(config, ckb)

        anthropic_client = None
        try:
            import anthropic

            anthropic_client = anthropic.Anthropic()
        except Exception:
            pass

        pipeline = create_generation_pipeline(ckb=ckb, anthropic_client=anthropic_client)
        package = pipeline.generate(config)
        store.close()

    ext_by_format = {"markdown": ".md", "scorm": ".zip", "slides": ".pptx"}
    output_path = args.output
    if not output_path:
        stem = Path(args.package).stem if args.package else args.ckb_id
        output_path = f"{stem}_{args.format}{ext_by_format.get(args.format, '')}"

    exporter = get_exporter(args.format)
    result = exporter.export(package, output_path)
    print(f"Exported {result.format} to {result.output_path} ({result.file_size_bytes} bytes).")


def cmd_list(args: argparse.Namespace) -> None:
    """List all saved CKBs."""
    store = _get_store(args.db)
    entries = store.list()

    if not entries:
        print("No CKBs saved.")
        store.close()
        return

    # Header
    print(
        f"{'ID':<14} {'Name':<20} {'Source':<25} {'Entities':>8} {'Relations':>9} {'Chunks':>6} {'Date'}"
    )
    print("-" * 100)

    for m in entries:
        name = m.name or "-"
        date_str = m.created_at.strftime("%Y-%m-%d %H:%M")
        print(
            f"{m.ckb_id:<14} {name:<20} {m.source_filename:<25} "
            f"{m.n_entities:>8} {m.n_relations:>9} {m.n_chunks:>6} {date_str}"
        )

        if args.verbose:
            for tname, tcount in sorted(m.entity_types.items()):
                print(f"  {tname}: {tcount}")

    print(f"\nTotal: {len(entries)} CKB(s)")
    store.close()


def cmd_inspect(args: argparse.Namespace) -> None:
    """Inspect a saved CKB in detail."""
    store = _get_store(args.db)
    ckb, metadata = store.load(args.ckb_id)
    stats = ckb.stats()

    print(f"CKB: {metadata.ckb_id}")
    if metadata.name:
        print(f"Name: {metadata.name}")
    print(f"Source: {metadata.source_filename}")
    if metadata.page_range:
        print(f"Pages: {metadata.page_range}")
    print(f"Created: {metadata.created_at.strftime('%Y-%m-%d %H:%M')}")
    print(
        f"Pipeline: v{metadata.pipeline_version} / {metadata.parser_used} / {metadata.extraction_model}"
    )
    print(f"Ingestion time: {metadata.ingestion_time_seconds:.1f}s")
    print()

    print(f"Entities: {stats['entities']}")
    print(f"Relations: {stats['relations']}")
    print(f"Chunks: {stats['chunks']}")
    print(f"Entity types: {stats['entity_type_definitions']}")
    print(f"Hierarchy nodes: {stats['hierarchy_nodes']}")
    print(f"Glossary entries: {stats['glossary_entries']}")
    print()

    # Entity type breakdown
    if ckb.entity_type_definitions:
        print("Entity Type Definitions:")
        for etd in ckb.entity_type_definitions:
            count = len(ckb.find_entities_by_type(etd.name))
            print(
                f"  {etd.name}: {count} entities (bloom={etd.bloom_default}, base={etd.base_type})"
            )
    print()

    # Top entities by importance
    sorted_entities = sorted(ckb.entities.values(), key=lambda e: e.importance_score, reverse=True)
    print("Top entities:")
    for e in sorted_entities[:10]:
        print(f"  [{e.entity_type}] {e.canonical_name} (confidence={e.confidence:.2f})")

    store.close()


def cmd_delete(args: argparse.Namespace) -> None:
    """Delete a saved CKB."""
    store = _get_store(args.db)

    if not args.force:
        if not store.exists(args.ckb_id):
            print(f"CKB not found: {args.ckb_id}")
            store.close()
            return
        response = input(f"Delete CKB {args.ckb_id}? [y/N] ")
        if response.lower() != "y":
            print("Cancelled.")
            store.close()
            return

    deleted = store.delete(args.ckb_id)
    if deleted:
        print(f"Deleted CKB {args.ckb_id}")
    else:
        print(f"CKB not found: {args.ckb_id}")
    store.close()


def cmd_run(args: argparse.Namespace) -> None:
    """Backward-compatible: ingest + generate in one shot."""
    import yaml

    from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
    from vopa.v14.factory import create_generation_pipeline, create_ingestion_pipeline

    ckb = CompanyKnowledgeBase()

    # Build ingestion pipeline
    anthropic_client = None
    if args.model and args.model != "simple":
        try:
            import anthropic

            anthropic_client = anthropic.Anthropic()
        except Exception:
            pass

    normalize = not getattr(args, "no_normalize", False)
    pipeline = create_ingestion_pipeline(
        ckb=ckb,
        anthropic_client=anthropic_client,
        k_voting=3 if anthropic_client else 0,
        parser=args.parser,
        ocr_backend=args.ocr_backend,
        normalize_entities=normalize,
    )

    # Ingest
    ingest_kwargs = {}
    if args.pages:
        ingest_kwargs["page_range"] = args.pages
    if args.parser:
        ingest_kwargs["parser"] = args.parser
    ingest_kwargs["ocr_backend"] = args.ocr_backend

    pipeline.ingest_file(args.pdf_path, **ingest_kwargs)

    # Generate
    with open(args.config) as f:
        config_data = yaml.safe_load(f)
    config = _build_course_config(config_data)
    _autofill_scope_documents(config, ckb)

    gen_pipeline = create_generation_pipeline(ckb=ckb, anthropic_client=anthropic_client)
    package = gen_pipeline.generate(config)

    # Output
    output_path = args.output or "package.json"
    with open(output_path, "w") as f:
        json.dump(package.to_dict(), f, indent=2, ensure_ascii=False)

    print(f"Package saved to {output_path}. {len(package.modules)} modules.")

    if not args.skip_voice:
        from vopa.v14.factory import create_voice_renderer
        from vopa.v14.models.voice import VoiceDeliveryConfig

        try:
            renderer = create_voice_renderer(ckb=ckb, anthropic_client=anthropic_client)
            voice_pkg = renderer.render(package, VoiceDeliveryConfig(agent_name="Tutor"))
            voice_output = f"{Path(output_path).stem}_voice_package.json"
            with open(voice_output, "w") as f:
                json.dump(voice_pkg.to_dict(), f, indent=2, ensure_ascii=False)
            print(f"Voice package saved to {voice_output}.")
        except Exception as e:
            logger.warning(f"Voice rendering failed: {e}")
            print(f"Warning: voice rendering skipped ({e})")


def cmd_review(args: argparse.Namespace) -> None:
    """Show review state for a package."""
    package = _load_package_from_json(args.package)

    from vopa.v14.generation.review_state_machine import ReviewStateMachine

    sm = ReviewStateMachine(package)

    print(f"Review state: {sm.state.value}")
    print(f"Edits: {len(sm.edit_log)}")
    print(f"Audit entries: {len(sm.audit_log)}")

    if args.verbose:
        for entry in sm.audit_log:
            print(
                f"  [{entry.get('timestamp', '?')}] {entry.get('operation', '?')} -> {entry.get('target', '?')} (by {entry.get('actor', '?')})"
            )


def cmd_edit(args: argparse.Namespace) -> None:
    """Apply a structured edit to a package."""
    package = _load_package_from_json(args.package)

    from vopa.v14.models.review import EditOperation, EditOperationType

    edit = EditOperation(
        operation=EditOperationType(args.operation),
        params=json.loads(args.params),
        actor=args.actor or "cli",
        reason=args.reason or "",
    )

    errors = edit.validate()
    if errors:
        print(f"Invalid edit: {'; '.join(errors)}", file=sys.stderr)
        sys.exit(1)

    # Apply edit only (no regeneration — use regenerate command for that)
    from vopa.v14.generation.edit_operations import EditOperationApplier
    from vopa.v14.generation.review_state_machine import ReviewStateMachine

    sm = ReviewStateMachine(package)
    applier = EditOperationApplier()
    before, after = applier.apply(package, edit)
    sm.apply_edit(edit, before, after)

    # Save updated package
    output_path = args.output or args.package
    with open(output_path, "w") as f:
        json.dump(package.to_dict(), f, indent=2, ensure_ascii=False)

    print(f"Edit applied: {args.operation}. Saved to {output_path}")
    print(f"Review state: {sm.state.value}")


def cmd_approve(args: argparse.Namespace) -> None:
    """Approve a package (review_ready -> approved)."""
    package = _load_package_from_json(args.package)

    from vopa.v14.generation.review_state_machine import ReviewStateMachine

    sm = ReviewStateMachine(package)

    if args.submit:
        sm.submit_for_review(actor=args.actor or "cli")
        print(f"Submitted for review. State: {sm.state.value}")
    else:
        sm.approve(actor=args.actor or "cli")
        print(f"Approved. State: {sm.state.value}")

    output_path = args.output or args.package
    with open(output_path, "w") as f:
        json.dump(package.to_dict(), f, indent=2, ensure_ascii=False)
    print(f"Saved to {output_path}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="vopa", description="VOPA Course Generator CLI")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    default_ocr_backend = "mistral" if os.getenv("MISTRAL_API_KEY") else "local"

    # ingest
    p_ingest = subparsers.add_parser("ingest", help="Ingest a document and save CKB")
    p_ingest.add_argument("pdf_paths", nargs="+", help="Path(s) to input files")
    p_ingest.add_argument("--pages", help="Page range (e.g. 126-146)")
    p_ingest.add_argument(
        "--priorities",
        help="Comma-separated priorities per file (e.g. primary,supporting). Default: all primary",
    )
    p_ingest.add_argument(
        "--parser",
        choices=["pymupdf", "adaptive", "mistral", "dotsocr"],
        help="Parser to use",
    )
    p_ingest.add_argument("--name", help="Optional name for the CKB")
    p_ingest.add_argument("--model", help="Extraction model (default: simple)")
    p_ingest.add_argument(
        "--no-normalize", action="store_true", help="Disable entity normalization"
    )
    p_ingest.add_argument(
        "--ocr-backend",
        choices=["local", "mock", "mistral", "replicate", "vllm", "http"],
        default=default_ocr_backend,
        help="OCR backend (adaptive parser: local/mock/mistral, dotsocr: mock/replicate/vllm/http)",
    )
    p_ingest.add_argument("--db", help="Database path (default: ~/.vopa/vopa.db)")

    # generate
    p_generate = subparsers.add_parser("generate", help="Generate package from saved CKB")
    p_generate.add_argument("ckb_id", help="CKB ID or name")
    p_generate.add_argument("--config", required=True, help="Path to config YAML")
    p_generate.add_argument("--output", help="Output path (default: <ckb_id>_package.json)")
    p_generate.add_argument(
        "--blueprint-only",
        action="store_true",
        help="Generate and save blueprint only (no package generation)",
    )
    p_generate.add_argument(
        "--blueprint",
        help="Path to a saved blueprint JSON to use for package generation",
    )
    p_generate.add_argument(
        "--profiles",
        help="Comma-separated output profiles (e.g. full_course,summary)",
    )
    p_generate.add_argument("--db", help="Database path")

    # export
    p_export = subparsers.add_parser("export", help="Export course to SCORM/slides/markdown")
    p_export.add_argument(
        "ckb_id", nargs="?", help="CKB ID or name (optional if --package is used)"
    )
    p_export.add_argument("--config", help="Path to config YAML (required without --package)")
    p_export.add_argument("--package", help="Path to pre-generated package JSON")
    p_export.add_argument("--format", required=True, choices=["markdown", "scorm", "slides"])
    p_export.add_argument("--output", help="Output path")
    p_export.add_argument("--db", help="Database path")

    # list
    p_list = subparsers.add_parser("list", help="List saved CKBs")
    p_list.add_argument("--verbose", action="store_true", help="Show entity type breakdown")
    p_list.add_argument("--db", help="Database path")

    # inspect
    p_inspect = subparsers.add_parser("inspect", help="Inspect a saved CKB")
    p_inspect.add_argument("ckb_id", help="CKB ID or name")
    p_inspect.add_argument("--db", help="Database path")

    # delete
    p_delete = subparsers.add_parser("delete", help="Delete a saved CKB")
    p_delete.add_argument("ckb_id", help="CKB ID or name")
    p_delete.add_argument("--force", action="store_true", help="Skip confirmation")
    p_delete.add_argument("--db", help="Database path")

    # run (backward compat)
    p_run = subparsers.add_parser("run", help="Ingest + generate in one shot (backward compat)")
    p_run.add_argument("pdf_path", help="Path to PDF file")
    p_run.add_argument("--config", required=True, help="Path to config YAML")
    p_run.add_argument("--pages", help="Page range")
    p_run.add_argument("--parser", choices=["pymupdf", "adaptive", "mistral", "dotsocr"])
    p_run.add_argument(
        "--ocr-backend",
        choices=["local", "mock", "mistral", "replicate", "vllm", "http"],
        default=default_ocr_backend,
        help="OCR backend (adaptive parser: local/mock/mistral, dotsocr: mock/replicate/vllm/http)",
    )
    p_run.add_argument("--model", help="Extraction model")
    p_run.add_argument("--name", help="Optional run name (reserved for compatibility)")
    p_run.add_argument("--no-normalize", action="store_true", help="Disable entity normalization")
    p_run.add_argument(
        "--skip-voice", action="store_true", help="Skip voice rendering (skeleton only)"
    )
    p_run.add_argument("--output", help="Output path")

    # review
    p_review = subparsers.add_parser("review", help="Show package review state")
    p_review.add_argument("package", help="Path to package JSON")
    p_review.add_argument("-v", "--verbose", action="store_true", help="Show audit log")

    # edit
    p_edit = subparsers.add_parser("edit", help="Apply structured edit to a package")
    p_edit.add_argument("package", help="Path to package JSON")
    p_edit.add_argument(
        "--operation",
        required=True,
        choices=[
            "split_module",
            "merge_modules",
            "move_entity",
            "set_module_bloom_target",
            "force_include_topic",
            "force_exclude_topic",
            "regenerate_module",
        ],
        help="Edit operation type",
    )
    p_edit.add_argument("--params", required=True, help="JSON params for the operation")
    p_edit.add_argument("--actor", help="Who is making this edit")
    p_edit.add_argument("--reason", help="Why this edit is being made")
    p_edit.add_argument("--output", help="Output path (default: overwrite input)")

    # approve
    p_approve = subparsers.add_parser("approve", help="Approve or submit package for review")
    p_approve.add_argument("package", help="Path to package JSON")
    p_approve.add_argument(
        "--submit", action="store_true", help="Submit for review instead of approving"
    )
    p_approve.add_argument("--actor", help="Who is approving")
    p_approve.add_argument("--output", help="Output path (default: overwrite input)")

    args = parser.parse_args()

    if args.verbose:
        logging.basicConfig(level=logging.DEBUG)
    else:
        logging.basicConfig(level=logging.WARNING)

    if args.command is None:
        parser.print_help()
        sys.exit(1)

    commands = {
        "ingest": cmd_ingest,
        "generate": cmd_generate,
        "export": cmd_export,
        "list": cmd_list,
        "inspect": cmd_inspect,
        "delete": cmd_delete,
        "run": cmd_run,
        "review": cmd_review,
        "edit": cmd_edit,
        "approve": cmd_approve,
    }

    try:
        commands[args.command](args)
    except KeyError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except FileNotFoundError as e:
        print(f"Error: File not found: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        if args.verbose:
            import traceback

            traceback.print_exc()
        sys.exit(1)
