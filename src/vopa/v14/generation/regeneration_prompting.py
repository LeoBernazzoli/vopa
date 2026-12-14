"""Helpers for threading typed regeneration guidance into V15 prompts."""

from __future__ import annotations

from typing import Any

from vopa.v14.models.admin import AdminInstructions
from vopa.v14.models.config import CourseConfig

_REWRITE_MODE_GUIDANCE = {
    "refine": "Migliora chiarezza, precisione e flusso senza cambiare inutilmente la struttura.",
    "expand": "Aggiungi contesto utile, esempi e passaggi intermedi senza introdurre dettagli non supportati.",
    "compress": "Comprimi all'essenziale; elimina ridondanze e mantieni solo il segnale didattico alto.",
    "reframe": "Mantieni la verita dei contenuti ma cambia cornice e punto di vista per il pubblico target.",
    "simplify": "Riduci jargon e complessita sintattica; usa spiegazioni semplici e concrete.",
    "deepen": "Aggiungi razionale, relazioni causali, edge case e criteri di decisione.",
}

_RETRIEVAL_SCOPE_GUIDANCE = {
    "module_only": "Privilegia le evidenze del modulo corrente; usa solo il contesto strettamente necessario.",
    "module_plus_neighbors": "Usa anche il contesto dei moduli adiacenti per coerenza e prerequisiti locali.",
    "project_context": "Puoi usare il contesto dell'intero progetto, ma resta focalizzato sul modulo target.",
}

_SCOPE_GUIDANCE = {
    "full_module": "Rigenera in modo coerente tutto il modulo target.",
    "intro": "Concentrati sull'apertura/transition del modulo e sul framing iniziale.",
    "objectives": "Concentrati sulla formulazione degli obiettivi e dei verbi cognitivi.",
    "beats_subset": "Concentrati solo sui beat target e mantieni continuita con i beat preservati.",
    "assessment_context": "Concentrati su domande, criteri e segnali di verifica; non riscrivere il modulo inutilmente.",
}

_TARGET_GUIDANCE = {
    "blueprint_objectives": "Stai guidando la riscrittura degli objective statements.",
    "blueprint_transition": "Stai guidando la riscrittura della transition/introduction del modulo.",
    "skeleton_content_points": "Stai guidando la scrittura dei contenuti dei beat del modulo.",
    "skeleton_practice": "Stai guidando la scrittura dello scenario pratico.",
    "skeleton_recap": "Stai guidando il riepilogo finale del modulo.",
    "skeleton_check": "Stai guidando la verifica intermedia del modulo.",
    "skeleton_misconceptions": "Stai guidando la previsione delle misconcezioni del learner.",
    "assessment_key_points": "Stai guidando i key points della risposta corretta.",
    "assessment_question": "Stai guidando la formulazione della domanda di assessment.",
    "assessment_wrong_answers": "Stai guidando la generazione di errori plausibili.",
    "assessment_criteria": "Stai guidando i criteri osservabili di assessment conversazionale.",
}


def resolve_admin_instructions(config: CourseConfig) -> AdminInstructions | None:
    raw = config.admin_instructions
    if isinstance(raw, AdminInstructions):
        return raw
    if isinstance(raw, dict):
        return AdminInstructions.from_dict(raw)
    if isinstance(raw, str):
        return AdminInstructions(notes=raw)
    return None


def resolve_regeneration_contract(config: CourseConfig) -> dict[str, Any] | None:
    admin = resolve_admin_instructions(config)
    if admin is None or not isinstance(admin.regeneration_contract, dict):
        return None
    return dict(admin.regeneration_contract)


def build_regeneration_prompt_brief(
    config: CourseConfig,
    *,
    prompt_target: str,
) -> str:
    contract = resolve_regeneration_contract(config)
    if not contract:
        return ""

    scope = str(contract.get("regeneration_scope") or "full_module").strip() or "full_module"
    rewrite_mode = str(contract.get("rewrite_mode") or "refine").strip() or "refine"
    retrieval_scope = str(contract.get("retrieval_scope") or "module_only").strip() or "module_only"
    preserve = [str(item) for item in (contract.get("preserve") or []) if str(item)]
    target_beats = [int(idx) for idx in (contract.get("target_beat_indices") or [])]

    lines = [
        "Typed regeneration guidance:",
        f"- prompt_target: {prompt_target}",
        f"- regeneration_scope: {scope}",
        f"- scope_guidance: {_SCOPE_GUIDANCE.get(scope, _SCOPE_GUIDANCE['full_module'])}",
        f"- rewrite_mode: {rewrite_mode}",
        f"- rewrite_guidance: {_REWRITE_MODE_GUIDANCE.get(rewrite_mode, _REWRITE_MODE_GUIDANCE['refine'])}",
        f"- retrieval_scope: {retrieval_scope}",
        f"- retrieval_guidance: {_RETRIEVAL_SCOPE_GUIDANCE.get(retrieval_scope, _RETRIEVAL_SCOPE_GUIDANCE['module_only'])}",
    ]

    target_guidance = _TARGET_GUIDANCE.get(prompt_target)
    if target_guidance:
        lines.append(f"- target_guidance: {target_guidance}")
    if target_beats:
        lines.append(f"- target_beat_indices: {target_beats}")
    if preserve:
        lines.append(f"- preserve: {preserve}")
        lines.append(
            "- preserve_guidance: non dipendere da cambi su campi dichiarati come preservati dal runtime."
        )
    if contract.get("target_bloom_level"):
        lines.append(f"- target_bloom_level: {contract['target_bloom_level']}")
    if contract.get("instructions"):
        lines.append(f"- instructions: {contract['instructions']}")
    if contract.get("reason"):
        lines.append(f"- reason: {contract['reason']}")
    return "\n".join(lines)


def append_regeneration_prompt_brief(
    user_prompt: str,
    config: CourseConfig,
    *,
    prompt_target: str,
) -> str:
    brief = build_regeneration_prompt_brief(config, prompt_target=prompt_target)
    if not brief:
        return user_prompt
    return f"{user_prompt}\n\n{brief}"
