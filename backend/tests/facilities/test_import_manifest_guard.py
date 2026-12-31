"""Tests for data/imports/MANIFEST.yaml enforcement and --allow-unknown-source."""

from pathlib import Path

import pytest
import yaml

from app.facilities.importer import import_facilities_csv
from app.facilities.manifest_guard import UNKNOWN_SOURCE_LABEL, check_import_manifest


def test_real_imports_manifest_parses_and_refuses_until_filled() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    imports_dir = repo_root / "data" / "imports"
    manifest_path = imports_dir / "MANIFEST.yaml"
    assert manifest_path.exists()

    raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    names = {item["file_name"] for item in raw["files"]}
    assert {"empanelment_registry.csv", "healthcare_schemes.json"}.issubset(names)

    with pytest.raises(ValueError, match="TO FILL"):
        check_import_manifest(imports_dir / "empanelment_registry.csv")

    with pytest.raises(ValueError, match="TO FILL"):
        check_import_manifest(imports_dir / "healthcare_schemes.json")


def test_importer_refuses_unfilled_and_labels_source_unknown_with_flag(
    db_session, tmp_path: Path
) -> None:
    imports_dir = tmp_path / "data" / "imports"
    imports_dir.mkdir(parents=True)
    csv_file = imports_dir / "sample_import.csv"
    csv_file.write_text(
        "name,type,facility_class,confidence_tier,lat,lon,district,open_24x7,capabilities,schemes_accepted,source_url,last_verified\n"
        "Test GH,district,general_hospital,listed,13.0827,80.2707,Chennai,true,emergency,CMCHIS,https://example.org/1,2026-12-01T00:00:00Z\n",
        encoding="utf-8",
    )
    manifest = imports_dir / "MANIFEST.yaml"
    manifest.write_text(
        yaml.safe_dump(
            {
                "files": [
                    {
                        "file_name": "sample_import.csv",
                        "source_name": "TO FILL",
                        "source_url": "TO FILL",
                        "date_retrieved": "TO FILL",
                        "permission_or_licence": "TO FILL",
                        "collected_by": "TO FILL",
                        "notes": "TO FILL",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="TO FILL"):
        import_facilities_csv(db_session, csv_file, manifest_path=manifest)

    summary = import_facilities_csv(
        db_session,
        csv_file,
        allow_unknown_source=True,
        manifest_path=manifest,
    )
    assert summary.created == 1

    from sqlalchemy import select
    from app.models.facility import Facility

    fac = db_session.execute(select(Facility)).scalar_one()
    assert fac.source_url == UNKNOWN_SOURCE_LABEL
    assert fac.sources_json == [
        {
            "name": UNKNOWN_SOURCE_LABEL,
            "url": UNKNOWN_SOURCE_LABEL,
            "retrieved_at": fac.sources_json[0]["retrieved_at"],
        }
    ]
