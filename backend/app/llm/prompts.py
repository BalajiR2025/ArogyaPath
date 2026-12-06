"""Prompt template loader and delimiter sanitization helpers."""

from functools import lru_cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


@lru_cache
def load_prompt_template(filename: str) -> str:
    """Load a versioned prompt template from llm/prompts/."""
    path = PROMPTS_DIR / filename
    return path.read_text(encoding="utf-8")


def sanitize_for_delimiter(text: str) -> str:
    """Neutralize delimiter sequences inside untrusted user data."""
    return text.replace("<<<", "[[").replace(">>>", "]]")


def render_prompt(filename: str, **kwargs: str) -> str:
    """Render a prompt template safely without str.format brace collisions on JSON examples."""
    template = load_prompt_template(filename)
    rendered = template
    for key, value in kwargs.items():
        placeholder = "{" + key + "}"
        safe_val = sanitize_for_delimiter(value) if key == "user_text" else value
        rendered = rendered.replace(placeholder, safe_val)
    return rendered
