"""Prompt template management for V14 components.

Loads YAML templates and renders them with variable substitution.
"""

import logging
from pathlib import Path
from typing import Optional

import yaml

logger = logging.getLogger(__name__)

_PROMPTS_DIR = Path(__file__).parent


class PromptManager:
    """Loads and renders prompt templates from YAML files.

    Usage:
        pm = PromptManager()
        system = pm.get("entity_extraction", "system")
        user = pm.render("entity_extraction", "user", section="...", text="...")
    """

    def __init__(self, prompts_dir: Optional[Path] = None) -> None:
        self._dir = prompts_dir or _PROMPTS_DIR
        self._cache: dict[str, dict[str, str]] = {}

    def _load(self, component: str) -> dict[str, str]:
        """Load and cache a component's prompts from its YAML file."""
        if component in self._cache:
            return self._cache[component]

        path = self._dir / f"{component}.yaml"
        if not path.exists():
            raise FileNotFoundError(
                f"Prompt template not found: {path}"
            )

        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        prompts = data.get("prompts", {})
        self._cache[component] = prompts
        return prompts

    def get(self, component: str, prompt_name: str) -> str:
        """Get a raw template string."""
        prompts = self._load(component)
        if prompt_name not in prompts:
            raise KeyError(
                f"Prompt '{prompt_name}' not found in component '{component}'. "
                f"Available: {list(prompts.keys())}"
            )
        return prompts[prompt_name]

    def render(self, component: str, prompt_name: str, **kwargs: object) -> str:
        """Render a template with variable substitution."""
        template = self.get(component, prompt_name)
        try:
            return template.format(**kwargs)
        except KeyError as e:
            raise KeyError(
                f"Missing variable {e} when rendering "
                f"'{component}/{prompt_name}'"
            ) from e

    def reload(self, component: Optional[str] = None) -> None:
        """Reload templates from disk. Pass component name or None for all."""
        if component:
            self._cache.pop(component, None)
        else:
            self._cache.clear()

    def list_components(self) -> list[str]:
        """List available component names (YAML files)."""
        return sorted(
            p.stem for p in self._dir.glob("*.yaml")
        )

    def list_prompts(self, component: str) -> list[str]:
        """List prompt names within a component."""
        return list(self._load(component).keys())


# Module-level singleton
prompt_manager = PromptManager()
