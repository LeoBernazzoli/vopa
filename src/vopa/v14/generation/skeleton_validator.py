"""Skeleton Validator - validates CoursePackage structural integrity and quality.

Checks hard constraints, objective-beat-assessment alignment, and computes
a multi-dimensional quality score to determine pass/repair/fail verdict.
"""

from dataclasses import dataclass, field
from enum import Enum

from vopa.v14.models.enums import BeatType, BloomLevel
from vopa.v14.models.runtime import CourseModule, CoursePackage

# Ordered bloom levels for comparison
_BLOOM_ORDER = [
    BloomLevel.REMEMBER,
    BloomLevel.UNDERSTAND,
    BloomLevel.APPLY,
    BloomLevel.ANALYZE,
    BloomLevel.EVALUATE,
    BloomLevel.CREATE,
]
_BLOOM_INDEX = {level: idx for idx, level in enumerate(_BLOOM_ORDER)}

MAX_ENTITIES_PER_TEACH = 3

# Violation codes used by SkeletonValidator.classify_violations
_BLOCKING_CODES = frozenset({"EMPTY_MODULES", "MISSING_OBJECTIVES"})
_REPAIRABLE_CODES = frozenset(
    {
        "EMPTY_BEATS",
        "NO_TEACH_BEAT",
        "MISSING_TITLE",
        "EXCESSIVE_TEACH_SIZE",
        "EMPTY_CONTENT_POINTS",
        "ORPHAN_OBJECTIVE",
    }
)

PLACEHOLDER_PATTERNS = [
    "Placeholder content",
    "Content about ",
    "Verification question placeholder",
    "Expected answer placeholder",
    "Bridge connecting concepts",
]

# Beat types excluded from bloom progression checks
_PROGRESSION_SKIP_TYPES = {BeatType.HOOK, BeatType.RECAP}


@dataclass
class Violation:
    """A single constraint violation found during validation."""

    code: str
    severity: str  # "critical", "error", "warning"
    module_idx: int  # -1 for course-level
    description: str


@dataclass
class AlignmentEntry:
    """Alignment data for a single objective."""

    objective_id: str
    covered_by_beat_ids: list[str] = field(default_factory=list)
    assessed_by_question_ids: list[str] = field(default_factory=list)


@dataclass
class AlignmentMatrix:
    """Cross-reference of objectives to beats and assessment questions."""

    entries: list[AlignmentEntry] = field(default_factory=list)
    uncovered_objectives: list[str] = field(default_factory=list)
    unassessed_objectives: list[str] = field(default_factory=list)
    orphan_beat_entity_ids: list[str] = field(default_factory=list)


@dataclass
class QualityScore:
    """Multi-dimensional quality score (0-100 total)."""

    coverage: float = 0.0
    coherence: float = 0.0
    diversity: float = 0.0
    progression: float = 0.0
    grounding: float = 0.0
    total: float = 0.0
    details: dict = field(default_factory=dict)


class QualityVerdict(str, Enum):
    """Final validation verdict."""

    PASS = "pass"
    REPAIR = "repair"
    FAIL = "fail"


@dataclass
class ValidationResult:
    """Complete validation output."""

    verdict: QualityVerdict
    violations: list[Violation] = field(default_factory=list)
    alignment: AlignmentMatrix = field(default_factory=AlignmentMatrix)
    score: QualityScore = field(default_factory=QualityScore)


class SkeletonValidator:
    """Validates a CoursePackage for structural integrity and quality."""

    PASS_THRESHOLD = 70
    REPAIR_THRESHOLD = 40

    def validate(self, package: CoursePackage) -> ValidationResult:
        """Run all checks and return full validation result."""
        violations = self._check_hard_constraints(package)
        alignment = self._check_alignment(package)
        violations.extend(self._alignment_violations(alignment))
        violations.extend(self._check_placeholder_content(package))
        score = self._compute_score(package, alignment)
        verdict = self._determine_verdict(violations, score)

        classified = self.classify_violations(violations)
        score.details["blocking_violation_codes"] = [v.code for v in classified["blocking"]]

        return ValidationResult(
            verdict=verdict,
            violations=violations,
            alignment=alignment,
            score=score,
        )

    @staticmethod
    def classify_violations(violations: list[Violation]) -> dict[str, list[Violation]]:
        """Classify violations into blocking, repairable, and advisory.

        - blocking: critical severity + error codes that cannot be auto-fixed (MISSING_OBJECTIVES)
        - repairable: errors and warnings that the critic/repairer can handle
        - advisory: warnings that don't block publishing
        """
        result: dict[str, list[Violation]] = {"blocking": [], "repairable": [], "advisory": []}
        for v in violations:
            if v.severity == "critical" or v.code in _BLOCKING_CODES:
                result["blocking"].append(v)
            elif v.code in _REPAIRABLE_CODES:
                result["repairable"].append(v)
            else:
                result["advisory"].append(v)
        return result

    def _alignment_violations(self, alignment: AlignmentMatrix) -> list[Violation]:
        """Generate violations from alignment gaps."""
        violations: list[Violation] = []
        for obj_id in alignment.uncovered_objectives:
            violations.append(
                Violation(
                    code="ORPHAN_OBJECTIVE",
                    severity="warning",
                    module_idx=-1,
                    description=f"Objective {obj_id} has no TEACH/EXAMPLE beat coverage.",
                )
            )
        for obj_id in alignment.unassessed_objectives:
            violations.append(
                Violation(
                    code="UNASSESSED_OBJECTIVE",
                    severity="warning",
                    module_idx=-1,
                    description=f"Objective {obj_id} has no assessment question.",
                )
            )
        return violations

    def _check_placeholder_content(self, package: CoursePackage) -> list[Violation]:
        """Detect placeholder content left by auto-repair."""
        violations: list[Violation] = []
        for idx, module in enumerate(package.modules or []):
            beats = module.skeleton.beats if module.skeleton else []
            for beat in beats:
                # Check content_points
                for cp in beat.content_points or []:
                    if any(cp.point.startswith(p) for p in PLACEHOLDER_PATTERNS):
                        violations.append(
                            Violation(
                                code="PLACEHOLDER_CONTENT",
                                severity="warning",
                                module_idx=idx,
                                description=(
                                    f"Module {idx}, beat {beat.id}: "
                                    f"contains placeholder content: {cp.point[:60]}"
                                ),
                            )
                        )
                # Check CHECK question/answer
                if beat.type == BeatType.CHECK:
                    if beat.question and any(
                        beat.question.startswith(p) for p in PLACEHOLDER_PATTERNS
                    ):
                        violations.append(
                            Violation(
                                code="PLACEHOLDER_CONTENT",
                                severity="warning",
                                module_idx=idx,
                                description=(
                                    f"Module {idx}, beat {beat.id}: "
                                    f"contains placeholder question: {beat.question[:60]}"
                                ),
                            )
                        )
                    if beat.expected_answer and any(
                        beat.expected_answer.startswith(p) for p in PLACEHOLDER_PATTERNS
                    ):
                        violations.append(
                            Violation(
                                code="PLACEHOLDER_CONTENT",
                                severity="warning",
                                module_idx=idx,
                                description=(
                                    f"Module {idx}, beat {beat.id}: "
                                    f"contains placeholder answer: {beat.expected_answer[:60]}"
                                ),
                            )
                        )
        return violations

    # ------------------------------------------------------------------
    # Hard constraint checks
    # ------------------------------------------------------------------

    def _check_hard_constraints(self, package: CoursePackage) -> list[Violation]:
        violations: list[Violation] = []

        if not package.modules:
            violations.append(
                Violation(
                    code="EMPTY_MODULES",
                    severity="critical",
                    module_idx=-1,
                    description="Package has 0 modules.",
                )
            )
            return violations

        for idx, module in enumerate(package.modules):
            violations.extend(self._check_module(idx, module))

        return violations

    def _check_module(self, idx: int, module: CourseModule) -> list[Violation]:
        violations: list[Violation] = []

        if not module.title or not module.title.strip():
            violations.append(
                Violation(
                    code="MISSING_TITLE",
                    severity="error",
                    module_idx=idx,
                    description=f"Module {idx} has an empty title.",
                )
            )

        if not module.objectives:
            violations.append(
                Violation(
                    code="MISSING_OBJECTIVES",
                    severity="error",
                    module_idx=idx,
                    description=f"Module {idx} has 0 objectives.",
                )
            )

        beats = module.skeleton.beats if module.skeleton else []

        if not beats:
            violations.append(
                Violation(
                    code="EMPTY_BEATS",
                    severity="critical",
                    module_idx=idx,
                    description=f"Module {idx} has 0 beats.",
                )
            )
            return violations

        has_teach = any(b.type == BeatType.TEACH for b in beats)
        if not has_teach:
            violations.append(
                Violation(
                    code="NO_TEACH_BEAT",
                    severity="error",
                    module_idx=idx,
                    description=f"Module {idx} has no TEACH beat.",
                )
            )

        for beat in beats:
            if beat.type == BeatType.TEACH:
                if len(beat.entity_ids) > MAX_ENTITIES_PER_TEACH:
                    violations.append(
                        Violation(
                            code="EXCESSIVE_TEACH_SIZE",
                            severity="warning",
                            module_idx=idx,
                            description=(
                                f"Module {idx}, beat {beat.id}: TEACH beat has "
                                f"{len(beat.entity_ids)} entity_ids (max {MAX_ENTITIES_PER_TEACH})."
                            ),
                        )
                    )
                if not beat.content_points:
                    violations.append(
                        Violation(
                            code="EMPTY_CONTENT_POINTS",
                            severity="warning",
                            module_idx=idx,
                            description=(
                                f"Module {idx}, beat {beat.id}: TEACH beat has 0 content_points."
                            ),
                        )
                    )

            if beat.estimated_duration_seconds <= 0:
                violations.append(
                    Violation(
                        code="ZERO_DURATION",
                        severity="warning",
                        module_idx=idx,
                        description=(
                            f"Module {idx}, beat {beat.id}: duration is "
                            f"{beat.estimated_duration_seconds}s (<= 0)."
                        ),
                    )
                )

        if module.estimated_duration_minutes > 60:
            violations.append(
                Violation(
                    code="EXCESSIVE_MODULE_DURATION",
                    severity="warning",
                    module_idx=idx,
                    description=(
                        f"Module {idx} estimated duration is "
                        f"{module.estimated_duration_minutes} minutes (> 60)."
                    ),
                )
            )

        return violations

    # ------------------------------------------------------------------
    # Alignment check
    # ------------------------------------------------------------------

    def _check_alignment(self, package: CoursePackage) -> AlignmentMatrix:
        all_entries: list[AlignmentEntry] = []
        all_uncovered: list[str] = []
        all_unassessed: list[str] = []
        all_orphan_entity_ids: list[str] = []

        for module in package.modules or []:
            objectives = module.objectives or []
            beats = module.skeleton.beats if module.skeleton else []
            questions = (
                module.assessment.questions
                if module.assessment and module.assessment.questions
                else []
            )

            # Collect objective entity sets
            obj_entity_map: dict[str, set[str]] = {}
            for obj in objectives:
                obj_entity_map[obj.id] = set(obj.entity_ids or [])

            # All objective entity_ids (union)
            all_obj_entities: set[str] = set()
            for eid_set in obj_entity_map.values():
                all_obj_entities.update(eid_set)

            # Map objectives to covering beats (TEACH and EXAMPLE only)
            coverage_beats: list = [
                b for b in beats if b.type in (BeatType.TEACH, BeatType.EXAMPLE)
            ]

            # Map objectives to questions
            question_map: dict[str, list[str]] = {}
            for q in questions:
                qobj = q.objective_id or ""
                if qobj:
                    question_map.setdefault(qobj, []).append(q.id)

            for obj in objectives:
                obj_eids = set(obj.entity_ids or [])
                covering_beat_ids = []
                for b in coverage_beats:
                    beat_eids = set(b.entity_ids or [])
                    if obj_eids & beat_eids:
                        covering_beat_ids.append(b.id)

                assessed_qids = question_map.get(obj.id, [])

                entry = AlignmentEntry(
                    objective_id=obj.id,
                    covered_by_beat_ids=covering_beat_ids,
                    assessed_by_question_ids=assessed_qids,
                )
                all_entries.append(entry)

                if not covering_beat_ids:
                    all_uncovered.append(obj.id)
                if not assessed_qids:
                    all_unassessed.append(obj.id)

            # Orphan beat entities: entity_ids in TEACH beats not in any objective
            for b in beats:
                if b.type == BeatType.TEACH:
                    for eid in b.entity_ids or []:
                        if eid not in all_obj_entities:
                            all_orphan_entity_ids.append(eid)

        return AlignmentMatrix(
            entries=all_entries,
            uncovered_objectives=all_uncovered,
            unassessed_objectives=all_unassessed,
            orphan_beat_entity_ids=all_orphan_entity_ids,
        )

    # ------------------------------------------------------------------
    # Quality score
    # ------------------------------------------------------------------

    def _compute_score(self, package: CoursePackage, alignment: AlignmentMatrix) -> QualityScore:
        modules = package.modules or []

        coverage = self._score_coverage(modules, alignment)
        coherence = self._score_coherence(modules)
        diversity = self._score_diversity(modules)
        progression = self._score_progression(modules)
        grounding = self._score_grounding(modules)

        total = coverage + coherence + diversity + progression + grounding

        return QualityScore(
            coverage=coverage,
            coherence=coherence,
            diversity=diversity,
            progression=progression,
            grounding=grounding,
            total=total,
            details={
                "coverage": {"value": coverage, "max": 20},
                "coherence": {"value": coherence, "max": 20},
                "diversity": {"value": diversity, "max": 20},
                "progression": {"value": progression, "max": 20},
                "grounding": {"value": grounding, "max": 20},
            },
        )

    def _score_coverage(self, modules: list[CourseModule], alignment: AlignmentMatrix) -> float:
        total_objectives = len(alignment.entries)
        if total_objectives == 0:
            return 0.0
        covered = sum(1 for e in alignment.entries if e.covered_by_beat_ids)
        return 20.0 * covered / total_objectives

    def _score_coherence(self, modules: list[CourseModule]) -> float:
        total_pairs = 0
        regression_count = 0

        for module in modules:
            beats = module.skeleton.beats if module.skeleton else []
            # Filter out HOOK and RECAP
            prog_beats = [b for b in beats if b.type not in _PROGRESSION_SKIP_TYPES]
            for i in range(len(prog_beats) - 1):
                total_pairs += 1
                b_cur = _BLOOM_INDEX.get(prog_beats[i].bloom_level, 0)
                b_next = _BLOOM_INDEX.get(prog_beats[i + 1].bloom_level, 0)
                if b_cur > b_next:
                    regression_count += 1

        if total_pairs == 0:
            return 20.0
        return 20.0 * (1.0 - regression_count / total_pairs)

    def _score_diversity(self, modules: list[CourseModule]) -> float:
        if not modules:
            return 0.0
        patterns: set[tuple] = set()
        for module in modules:
            beats = module.skeleton.beats if module.skeleton else []
            pattern = tuple(b.type for b in beats)
            patterns.add(pattern)
        distinct = len(patterns)
        denominator = max(1, len(modules) * 0.6)
        return 20.0 * min(1.0, distinct / denominator)

    # Tolerance for avg-bloom regressions between adjacent modules.
    # Within-level variation (e.g., 2.67 → 2.50) is not a real regression:
    # it is caused by different HOOK/RECAP beat counts across module sizes.
    PROGRESSION_TOLERANCE = 0.3

    def _score_progression(self, modules: list[CourseModule]) -> float:
        if len(modules) <= 1:
            return 20.0

        avg_blooms: list[float] = []
        for module in modules:
            beats = module.skeleton.beats if module.skeleton else []
            if not beats:
                avg_blooms.append(0.0)
                continue
            total = sum(_BLOOM_INDEX.get(b.bloom_level, 0) for b in beats)
            avg_blooms.append(total / len(beats))

        regressions = 0
        pairs = len(avg_blooms) - 1
        for i in range(pairs):
            delta = avg_blooms[i] - avg_blooms[i + 1]
            if delta > self.PROGRESSION_TOLERANCE:
                regressions += 1

        return 20.0 * (1.0 - regressions / max(1, pairs))

    def _score_grounding(self, modules: list[CourseModule]) -> float:
        total_points = 0
        grounded_points = 0

        for module in modules:
            beats = module.skeleton.beats if module.skeleton else []
            for beat in beats:
                if beat.type == BeatType.TEACH:
                    for cp in beat.content_points or []:
                        total_points += 1
                        if cp.source_chunk_id and cp.source_chunk_id.strip():
                            grounded_points += 1

        if total_points == 0:
            return 10.0  # neutral
        return 20.0 * grounded_points / total_points

    # ------------------------------------------------------------------
    # Verdict
    # ------------------------------------------------------------------

    def _determine_verdict(
        self, violations: list[Violation], score: QualityScore
    ) -> QualityVerdict:
        has_critical = any(v.severity == "critical" for v in violations)
        if has_critical:
            return QualityVerdict.FAIL

        if score.total < self.REPAIR_THRESHOLD:
            return QualityVerdict.FAIL

        has_error = any(v.severity == "error" for v in violations)
        if score.total < self.PASS_THRESHOLD or has_error:
            return QualityVerdict.REPAIR

        return QualityVerdict.PASS
