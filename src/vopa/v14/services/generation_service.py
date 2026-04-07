"""GenerationService — wraps CourseGenerationPipeline with CKB loading."""

import logging
from copy import deepcopy

from vopa.v14.generation.pipeline import CourseConfig, CourseGenerationPipeline
from vopa.v14.models.runtime import CoursePackage
from vopa.v14.models.review import EditOperation
from vopa.v14.rendering.export_protocol import ExportResult
from vopa.v14.storage.protocol import CKBStoreProtocol

logger = logging.getLogger(__name__)


class GenerationService:
    """Load a persisted CKB and generate course content."""

    def __init__(
        self,
        store: CKBStoreProtocol,
        openrouter_api_key: str | None = None,
        generation_model: str | None = None,
    ) -> None:
        self.store = store
        self.openrouter_api_key = openrouter_api_key
        self.generation_model = generation_model

    def generate_from_stored(
        self,
        ckb_id: str,
        config: CourseConfig,
        anthropic_client=None,
    ) -> CoursePackage:
        """Load CKB from store, create pipeline, generate package.

        Args:
            ckb_id: ID or name of saved CKB.
            config: Course generation configuration.
            anthropic_client: Optional Anthropic client for LLM generation.

        Returns:
            Generated CoursePackage.
        """
        from vopa.v14.factory import create_generation_pipeline

        ckb, metadata = self.store.load(ckb_id)
        pipeline = create_generation_pipeline(
            ckb=ckb,
            anthropic_client=anthropic_client,
            openrouter_api_key=None if anthropic_client is not None else self.openrouter_api_key,
            generation_model=self.generation_model,
        )
        return pipeline.generate(config)

    def generate_blueprint_from_stored(
        self,
        ckb_id: str,
        config: CourseConfig,
        anthropic_client=None,
    ):
        """Load CKB and generate blueprint only."""
        from vopa.v14.factory import create_generation_pipeline

        ckb, _metadata = self.store.load(ckb_id)
        pipeline = create_generation_pipeline(
            ckb=ckb,
            anthropic_client=anthropic_client,
            openrouter_api_key=None if anthropic_client is not None else self.openrouter_api_key,
            generation_model=self.generation_model,
        )
        return pipeline.generate_blueprint(config)

    def generate_variants(
        self,
        ckb_id_or_name: str,
        config: CourseConfig,
        profiles: list[str],
        anthropic_client=None,
    ) -> dict[str, CoursePackage]:
        """Generate multiple output variants from a single blueprint.

        Generates the blueprint once, then reuses it across requested profiles.
        If one profile fails, logs warning and continues.
        """
        from vopa.v14.factory import create_generation_pipeline

        ckb, metadata = self.store.load(ckb_id_or_name)
        pipeline = create_generation_pipeline(
            ckb=ckb,
            anthropic_client=anthropic_client,
            openrouter_api_key=None if anthropic_client is not None else self.openrouter_api_key,
            generation_model=self.generation_model,
        )
        blueprint = pipeline.generate_blueprint(config)

        variants: dict[str, CoursePackage] = {}
        for profile_name in profiles:
            variant_config = deepcopy(config)
            variant_config.output_format = profile_name
            try:
                package = pipeline.generate_package(variant_config, blueprint)
                variants[profile_name] = package
            except Exception as exc:
                logger.warning(
                    "Variant generation failed for profile '%s': %s",
                    profile_name,
                    exc,
                )
        return variants

    def export_from_stored(
        self,
        ckb_id: str,
        config: CourseConfig,
        format: str,
        output_path: str,
        anthropic_client=None,
        **export_options,
    ) -> ExportResult:
        """Generate a package from stored CKB and export it in one step."""
        from vopa.v14.rendering.export_factory import get_exporter

        package = self.generate_from_stored(
            ckb_id=ckb_id,
            config=config,
            anthropic_client=anthropic_client,
        )
        exporter = get_exporter(format)
        return exporter.export(package, output_path, **export_options)

    def apply_edit(
        self,
        ckb_id: str,
        package: CoursePackage,
        edit: EditOperation,
        config: CourseConfig,
        anthropic_client=None,
    ) -> CoursePackage:
        """Apply a structured edit to an existing package and regenerate affected parts.

        Args:
            ckb_id: ID or name of the CKB.
            package: The current CoursePackage to edit.
            edit: The edit operation to apply.
            config: Course configuration.
            anthropic_client: Optional Anthropic client.

        Returns:
            Updated CoursePackage after edit + selective regeneration + quality gate.
        """
        from vopa.v14.factory import create_generation_pipeline
        from vopa.v14.models.review import EditOperationType

        # Lightweight operations: apply directly without LLM regeneration.
        if edit.operation in {
            EditOperationType.RENAME_MODULE,
            EditOperationType.REPLACE_BEAT_VISUAL_ASSET,
            EditOperationType.SUPPRESS_BEAT_VISUAL_ASSET,
            EditOperationType.ENABLE_AUTO_BEAT_VISUAL_ASSET,
        }:
            errors = edit.validate()
            if errors:
                raise ValueError(f"Invalid edit: {'; '.join(errors)}")
            from vopa.v14.generation.edit_operations import EditOperationApplier
            from vopa.v14.generation.review_state_machine import ReviewStateMachine

            state_machine = ReviewStateMachine(package)
            applier = EditOperationApplier()
            before, after = applier.apply(package, edit)
            state_machine.apply_edit(edit, before, after)
            return package

        ckb, _ = self.store.load(ckb_id)
        pipeline = create_generation_pipeline(
            ckb=ckb,
            anthropic_client=anthropic_client,
            openrouter_api_key=None if anthropic_client is not None else self.openrouter_api_key,
            generation_model=self.generation_model,
        )
        return pipeline.apply_edit_and_regenerate(package, edit, config)

    def get_review_state(self, package: CoursePackage) -> dict:
        """Get the current review state and audit log for a package.

        Returns dict with: state, edit_count, audit_count.
        """
        from vopa.v14.generation.review_state_machine import ReviewStateMachine

        sm = ReviewStateMachine(package)
        return {
            "state": sm.state.value,
            "edit_count": len(sm.edit_log),
            "audit_count": len(sm.audit_log),
        }

    def approve_package(self, package: CoursePackage, actor: str = "admin") -> CoursePackage:
        """Move package from review_ready to approved.

        Args:
            package: The package to approve.
            actor: Who is approving.

        Returns:
            The approved package (same object, state updated).
        """
        from vopa.v14.generation.review_state_machine import ReviewStateMachine

        sm = ReviewStateMachine(package)
        sm.approve(actor=actor)
        return package

    def submit_for_review(self, package: CoursePackage, actor: str = "system") -> CoursePackage:
        """Move package from draft to review_ready."""
        from vopa.v14.generation.review_state_machine import ReviewStateMachine

        sm = ReviewStateMachine(package)
        sm.submit_for_review(actor=actor)
        return package
