"""Tests for WS5 Phase 1 serving policy enforcement."""

from vopa.v14.ontology.serving_policy import (
    KillSwitchConfig,
    ServingPolicyEnforcer,
    Triple,
    create_kill_switch_config,
    create_serving_policy_enforcer,
)


class TestServingPolicyEnforcer:
    """Test Phase 1 serving policy enforcement."""

    def test_initialization(self):
        """Test policy enforcer initializes with Phase 1 settings."""
        enforcer = ServingPolicyEnforcer()

        assert enforcer.dual_mode_enabled is False
        assert enforcer.kill_switch_active is False
        assert enforcer.candidate_serving_enabled is False

    def test_known_and_validated_servable(self):
        """Test known + SHACL validated triple is servable."""
        enforcer = ServingPolicyEnforcer()
        triple = Triple(subject="Entity1", predicate="hasDomain", object="Domain1")

        decision = enforcer.is_servable(
            triple=triple,
            territory="known",
            shacl_validated=True,
            blocking_violations=[],
            warning_violations=[],
        )

        assert decision.servable is True
        assert decision.territory == "known"
        assert decision.shacl_validated is True
        assert len(decision.blocking_violations) == 0

    def test_unknown_territory_not_servable(self):
        """Test unknown territory triple is NOT servable (Phase 1)."""
        enforcer = ServingPolicyEnforcer()
        triple = Triple(subject="Entity1", predicate="hasDomain", object="Domain1")

        decision = enforcer.is_servable(
            triple=triple,
            territory="unknown",
            shacl_validated=True,
        )

        assert decision.servable is False
        assert "unknown territory not served" in decision.reason
        assert decision.territory == "unknown"

    def test_candidate_territory_not_servable(self):
        """Test candidate territory triple is NOT servable (Phase 1)."""
        enforcer = ServingPolicyEnforcer()
        triple = Triple(subject="Entity1", predicate="hasDomain", object="Domain1")

        decision = enforcer.is_servable(
            triple=triple,
            territory="candidate",
            shacl_validated=True,
        )

        assert decision.servable is False
        assert "candidate territory not served" in decision.reason

    def test_shacl_failed_not_servable(self):
        """Test triple failing SHACL validation is NOT servable."""
        enforcer = ServingPolicyEnforcer()
        triple = Triple(subject="Entity1", predicate="hasDomain", object="Domain1")

        decision = enforcer.is_servable(
            triple=triple,
            territory="known",
            shacl_validated=False,
            blocking_violations=["BC2", "BC4"],
        )

        assert decision.servable is False
        assert "SHACL validation failed" in decision.reason
        assert "BC2" in decision.reason
        assert "BC4" in decision.reason
        assert decision.shacl_validated is False

    def test_warning_violations_non_blocking(self):
        """Test warning violations are logged but non-blocking."""
        enforcer = ServingPolicyEnforcer()
        triple = Triple(subject="Entity1", predicate="hasDomain", object="Domain1")

        decision = enforcer.is_servable(
            triple=triple,
            territory="known",
            shacl_validated=True,
            blocking_violations=[],
            warning_violations=["WC1", "WC2"],
        )

        assert decision.servable is True  # Still servable!
        assert "warnings" in decision.reason
        assert "WC1" in decision.reason
        assert "WC2" in decision.reason
        assert len(decision.warning_violations) == 2

    def test_filter_servable_triples(self):
        """Test batch filtering of servable vs excluded triples."""
        enforcer = ServingPolicyEnforcer()

        triples = [
            {"id": "t1", "territory": "known", "shacl_validated": True, "blocking_violations": []},
            {
                "id": "t2",
                "territory": "unknown",
                "shacl_validated": True,
                "blocking_violations": [],
            },
            {
                "id": "t3",
                "territory": "known",
                "shacl_validated": False,
                "blocking_violations": ["BC2"],
            },
            {
                "id": "t4",
                "territory": "known",
                "shacl_validated": True,
                "blocking_violations": [],
                "warning_violations": ["WC1"],
            },
        ]

        servable, excluded = enforcer.filter_servable_triples(triples)

        # t1 and t4 should be servable (t4 has warnings but still served)
        assert len(servable) == 2
        assert servable[0]["id"] == "t1"
        assert servable[1]["id"] == "t4"

        # t2 and t3 should be excluded
        assert len(excluded) == 2
        assert excluded[0]["id"] == "t2"
        assert excluded[1]["id"] == "t3"
        assert "exclusion_reason" in excluded[0]
        assert "exclusion_reason" in excluded[1]


class TestServingPolicyWithDictTriples:
    """Test serving policy with dict-based triples."""

    def test_dict_triple_known_validated(self):
        """Test policy enforcement with dict triple."""
        enforcer = ServingPolicyEnforcer()
        triple_dict = {
            "subject": "Entity1",
            "predicate": "hasDomain",
            "object": "Domain1",
            "territory": "known",
            "shacl_validated": True,
        }

        decision = enforcer.is_servable(
            triple=triple_dict,
            territory=triple_dict["territory"],
            shacl_validated=triple_dict["shacl_validated"],
        )

        assert decision.servable is True


class TestKillSwitchConfig:
    """Test kill-switch configuration (Phase 2 skeleton)."""

    def test_kill_switch_disabled_in_phase1(self):
        """Test kill-switch is disabled in Phase 1."""
        config = KillSwitchConfig()

        assert config.enabled is False
        assert config.min_automation_rate == 0.0
        assert config.min_serving_quality == 0.0
        assert config.max_blocking_violation_rate == 1.0

    def test_kill_switch_never_triggers_when_disabled(self):
        """Test disabled kill-switch never triggers."""
        config = KillSwitchConfig(enabled=False)

        # Even with terrible metrics, doesn't trigger
        should_trigger = config.should_trigger(
            automation_rate=0.1,
            serving_quality=0.1,
            blocking_violation_rate=0.9,
        )

        assert should_trigger is False

    def test_kill_switch_enabled_triggers_on_low_automation(self):
        """Test enabled kill-switch triggers on low automation rate."""
        config = KillSwitchConfig(
            enabled=True,
            min_automation_rate=0.85,
            min_serving_quality=0.85,
            max_blocking_violation_rate=0.15,
        )

        should_trigger = config.should_trigger(
            automation_rate=0.70,  # Below 0.85
            serving_quality=0.90,
            blocking_violation_rate=0.10,
        )

        assert should_trigger is True

    def test_kill_switch_enabled_triggers_on_low_quality(self):
        """Test enabled kill-switch triggers on low serving quality."""
        config = KillSwitchConfig(
            enabled=True,
            min_automation_rate=0.85,
            min_serving_quality=0.85,
            max_blocking_violation_rate=0.15,
        )

        should_trigger = config.should_trigger(
            automation_rate=0.90,
            serving_quality=0.70,  # Below 0.85
            blocking_violation_rate=0.10,
        )

        assert should_trigger is True

    def test_kill_switch_enabled_triggers_on_high_violations(self):
        """Test enabled kill-switch triggers on high blocking violation rate."""
        config = KillSwitchConfig(
            enabled=True,
            min_automation_rate=0.85,
            min_serving_quality=0.85,
            max_blocking_violation_rate=0.15,
        )

        should_trigger = config.should_trigger(
            automation_rate=0.90,
            serving_quality=0.90,
            blocking_violation_rate=0.20,  # Above 0.15
        )

        assert should_trigger is True

    def test_kill_switch_enabled_no_trigger_when_healthy(self):
        """Test enabled kill-switch doesn't trigger with healthy metrics."""
        config = KillSwitchConfig(
            enabled=True,
            min_automation_rate=0.85,
            min_serving_quality=0.85,
            max_blocking_violation_rate=0.15,
        )

        should_trigger = config.should_trigger(
            automation_rate=0.92,
            serving_quality=0.89,
            blocking_violation_rate=0.08,
        )

        assert should_trigger is False


class TestFactoryFunctions:
    """Test factory functions."""

    def test_create_serving_policy_enforcer(self):
        """Test factory creates Phase 1 enforcer."""
        enforcer = create_serving_policy_enforcer()

        assert isinstance(enforcer, ServingPolicyEnforcer)
        assert enforcer.dual_mode_enabled is False
        assert enforcer.kill_switch_active is False

    def test_create_kill_switch_config(self):
        """Test factory creates Phase 1 kill-switch (inactive)."""
        config = create_kill_switch_config()

        assert isinstance(config, KillSwitchConfig)
        assert config.enabled is False


class TestPhase1PolicyConservative:
    """Test Phase 1 policy is conservative (no auto-generation)."""

    def test_no_symmetric_relation_generation(self):
        """Test policy doesn't auto-generate symmetric relations."""
        enforcer = ServingPolicyEnforcer()

        # If we have (A relatedTo B), we DON'T automatically serve (B relatedTo A)
        # This test documents that symmetric relation auto-generation is NOT done
        triple_a_to_b = Triple(subject="A", predicate="relatedTo", object="B")

        decision = enforcer.is_servable(
            triple=triple_a_to_b,
            territory="known",
            shacl_validated=True,
        )

        # The original triple is servable
        assert decision.servable is True

        # But we DO NOT auto-generate the inverse
        # (This would require a separate extraction/validation step)
        # Phase 1 policy: serve only what passed SHACL validation


class TestEndToEndScenarios:
    """Test complete serving policy scenarios."""

    def test_batch_filtering_realistic_data(self):
        """Test batch filtering with realistic triple data."""
        enforcer = ServingPolicyEnforcer()

        triples = [
            # 1. Perfect triple
            {
                "subject": "Topic1",
                "predicate": "hasDomain",
                "object": "FoodSafety",
                "territory": "known",
                "shacl_validated": True,
                "blocking_violations": [],
                "warning_violations": [],
            },
            # 2. Known but missing definition (warning only)
            {
                "subject": "Topic2",
                "predicate": "hasDomain",
                "object": "QualityMgmt",
                "territory": "known",
                "shacl_validated": True,
                "blocking_violations": [],
                "warning_violations": ["WC1"],  # DefinitionRecommendedShape
            },
            # 3. Unknown territory (Phase 1 excludes)
            {
                "subject": "Topic3",
                "predicate": "hasDomain",
                "object": "UnknownDomain",
                "territory": "unknown",
                "shacl_validated": True,
                "blocking_violations": [],
                "warning_violations": [],
            },
            # 4. Candidate (Phase 1 excludes)
            {
                "subject": "Topic4",
                "predicate": "requiresSkill",
                "object": "Skill1",
                "territory": "candidate",
                "shacl_validated": True,
                "blocking_violations": [],
                "warning_violations": [],
            },
            # 5. Known but SHACL failed (missing evidence span)
            {
                "subject": "Topic5",
                "predicate": "hasDomain",
                "object": "Domain2",
                "territory": "known",
                "shacl_validated": False,
                "blocking_violations": ["BC2"],  # EvidenceSpanMandatoryShape
                "warning_violations": [],
            },
        ]

        servable, excluded = enforcer.filter_servable_triples(triples)

        # Should serve: triples 1 and 2 (warnings non-blocking)
        assert len(servable) == 2
        assert servable[0]["subject"] == "Topic1"
        assert servable[1]["subject"] == "Topic2"

        # Should exclude: triples 3, 4, 5
        assert len(excluded) == 3
        assert any(t["subject"] == "Topic3" for t in excluded)  # Unknown
        assert any(t["subject"] == "Topic4" for t in excluded)  # Candidate
        assert any(t["subject"] == "Topic5" for t in excluded)  # SHACL failed

    def test_phase1_policy_summary(self):
        """Test Phase 1 policy enforcement summary."""
        enforcer = ServingPolicyEnforcer()

        # Phase 1 Policy Summary:
        # ✓ Known territory + SHACL validated → SERVE
        # ✓ Known territory + SHACL validated + warnings → SERVE (log warnings)
        # ✗ Unknown territory → EXCLUDE
        # ✗ Candidate territory → EXCLUDE
        # ✗ SHACL validation failed → EXCLUDE

        test_cases = [
            ({"territory": "known", "shacl_validated": True, "blocking_violations": []}, True),
            (
                {
                    "territory": "known",
                    "shacl_validated": True,
                    "blocking_violations": [],
                    "warning_violations": ["WC1"],
                },
                True,
            ),
            ({"territory": "unknown", "shacl_validated": True, "blocking_violations": []}, False),
            ({"territory": "candidate", "shacl_validated": True, "blocking_violations": []}, False),
            (
                {"territory": "known", "shacl_validated": False, "blocking_violations": ["BC2"]},
                False,
            ),
        ]

        for triple_data, expected_servable in test_cases:
            decision = enforcer.is_servable(
                triple={"subject": "Test", "predicate": "test", "object": "Test"},
                **triple_data,
            )
            assert decision.servable == expected_servable
