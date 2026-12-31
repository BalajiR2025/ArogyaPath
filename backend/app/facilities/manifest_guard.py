"""Provenance manifest validator for files in data/imports/."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import yaml

UNKNOWN_SOURCE_LABEL = "Source unknown"
REQUIRED_PROVENANCE_FIELDS = (
    "source_name",
    "source_url",
    "date_retrieved",
    "permission_or_licence",
    "collected_by",
    "notes",
)


@dataclass(frozen=True, slots=True)
class ManifestCheckResult:
    """Result of checking a data/imports/ file against MANIFEST.yaml."""

    file_name: str
    unfilled_fields: tuple[str, ...]
    use_unknown_source_label: bool
    source_name: str
    source_url: str


def _is_unfilled(value: object) -> bool:
    if value is None:
        return True
    s = str(value).strip()
    return not s or s.upper() == "TO FILL"


def check_import_manifest(
    target_path: Path,
    *,
    allow_unknown_source: bool = False,
    manifest_path: Path | None = None,
) -> ManifestCheckResult:
    """Validate provenance fields in data/imports/MANIFEST.yaml before importing."""
    resolved = target_path.resolve()
    is_in_imports = resolved.parent.name == "imports" and resolved.parent.parent.name == "data"
    m_path = manifest_path or (resolved.parent / "MANIFEST.yaml")

    if not is_in_imports and manifest_path is None:
        return ManifestCheckResult(
            file_name=target_path.name,
            unfilled_fields=(),
            use_unknown_source_label=False,
            source_name="Primary Source",
            source_url="",
        )

    if not m_path.exists():
        if allow_unknown_source:
            return ManifestCheckResult(
                file_name=target_path.name,
                unfilled_fields=REQUIRED_PROVENANCE_FIELDS,
                use_unknown_source_label=True,
                source_name=UNKNOWN_SOURCE_LABEL,
                source_url=UNKNOWN_SOURCE_LABEL,
            )
        raise ValueError(
            f"Import refused: missing {m_path}. Create MANIFEST.yaml or pass --allow-unknown-source."
        )

    raw = yaml.safe_load(m_path.read_text(encoding="utf-8")) or {}
    entries = {
        str(item.get("file_name", "")): item
        for item in raw.get("files", [])
        if isinstance(item, dict)
    }
    entry = entries.get(target_path.name)
    if entry is None:
        if allow_unknown_source:
            return ManifestCheckResult(
                file_name=target_path.name,
                unfilled_fields=REQUIRED_PROVENANCE_FIELDS,
                use_unknown_source_label=True,
                source_name=UNKNOWN_SOURCE_LABEL,
                source_url=UNKNOWN_SOURCE_LABEL,
            )
        raise ValueError(
            f"Import refused: '{target_path.name}' is not listed in {m_path}. "
            "Add it to MANIFEST.yaml or pass --allow-unknown-source."
        )

    unfilled = tuple(f for f in REQUIRED_PROVENANCE_FIELDS if _is_unfilled(entry.get(f)))
    if unfilled and not allow_unknown_source:
        raise ValueError(
            f"Import refused for '{target_path.name}': MANIFEST.yaml still has TO FILL fields "
            f"({', '.join(unfilled)}). Fill them in or pass --allow-unknown-source."
        )

    if unfilled and allow_unknown_source:
        return ManifestCheckResult(
            file_name=target_path.name,
            unfilled_fields=unfilled,
            use_unknown_source_label=True,
            source_name=UNKNOWN_SOURCE_LABEL,
            source_url=UNKNOWN_SOURCE_LABEL,
        )

    return ManifestCheckResult(
        file_name=target_path.name,
        unfilled_fields=(),
        use_unknown_source_label=False,
        source_name=str(entry["source_name"]).strip(),
        source_url=str(entry["source_url"]).strip(),
    )
