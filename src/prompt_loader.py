"""Load trusted, repository-owned prompt assets independently of working directory."""
from __future__ import annotations

import json
from pathlib import Path

PROMPT_ROOT = Path(__file__).resolve().parents[1] / "prompts"


def load_prompt(relative_path: str) -> str:
    """Read a required UTF-8 prompt; missing or empty assets fail closed."""
    path = PROMPT_ROOT / relative_path
    value = path.read_text(encoding="utf-8").strip()
    if not value:
        raise ValueError(f"Empty required prompt asset: {relative_path}")
    return value


def load_examples(relative_path: str, *, required_keys: set[str] | None = None) -> dict[str, str]:
    """Read synthetic examples without changing their text or ordering."""
    values = json.loads(load_prompt(relative_path))
    if not isinstance(values, dict) or not values or any(
        not isinstance(k, str) or not k or not isinstance(v, str) or not v.strip()
        for k, v in values.items()
    ):
        raise ValueError(f"Invalid few-shot asset: {relative_path}")
    if required_keys is not None and required_keys - values.keys():
        missing = ", ".join(sorted(required_keys - values.keys()))
        raise ValueError(f"Missing required examples in {relative_path}: {missing}")
    return values
