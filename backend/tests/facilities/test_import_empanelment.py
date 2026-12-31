"""Tests for empanelment converter, scheme/specialty YAML mappings, OSM merge, and Nominatim geocoder."""

from pathlib import Path
import httpx
import yaml

from scripts.import_empanelment import (
    convert_and_merge_empanelment,
    geocode_missing_coordinates,
    load_scheme_mapping,
    load_specialty_mapping,
)


def test_scheme_and_specialty_mappings_exist_and_never_guess_unmapped() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    schemes = load_scheme_mapping(repo_root / "data" / "mappings" / "scheme_names.yaml")
    specs = load_specialty_mapping(repo_root / "data" / "mappings" / "specialty_to_capability.yaml")

    assert schemes["cmchis"] == "CMCHIS"
    assert schemes["pmjay"] == "PM-JAY"
    assert schemes["namai_kaakum"] == "Nammai Kaakkum"
    assert "cardiology" in specs and "cardiology" in (specs["cardiology"] or [])
    assert specs["follow_up_procedure"] is None


def test_converter_on_sample_file_and_merge_rules(tmp_path: Path) -> None:
    imports_dir = tmp_path / "data" / "imports"
    imports_dir.mkdir(parents=True)
    import_csv = imports_dir / "empanelment_registry.csv"
    import_csv.write_text(
        "name,district,lat,lon,address,phone,hospital_type,grade_level,capabilities,schemes_accepted,sources\n"
        "Apollo Speciality Hospital,Chennai,13.0600,80.2500,\"21 Greams Lane, Chennai 600006\",044-28293333,Pvt,A1,cardiology;emergency_room;follow_up_procedure,pmjay;cmchis;unknown_scheme,src\n"
        "New Unmatched Clinic,Kanchipuram,12.8342,79.7036,\"10 Gandhi Rd, Kanchipuram 631501\",044-27220000,Govt,A3,general_medicine,namai_kaakum,src\n",
        encoding="utf-8",
    )
    manifest = imports_dir / "MANIFEST.yaml"
    manifest.write_text(
        yaml.safe_dump(
            {
                "files": [
                    {
                        "file_name": "empanelment_registry.csv",
                        "source_name": "Official Registry",
                        "source_url": "https://example.gov.in/registry",
                        "date_retrieved": "2026-12-30",
                        "permission_or_licence": "Government Open Data",
                        "collected_by": "test",
                        "notes": "sample",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    osm_csv = tmp_path / "osm.csv"
    osm_csv.write_text(
        "name,type,facility_class,confidence_tier,lat,lon,district,address,pincode,phone,open_24x7,is_major,capabilities,schemes_accepted,sources_json,source_url,last_verified\n"
        'Apollo Speciality Hospital,private,multispeciality_hospital,mapped,13.060100,80.250100,Chennai,Greams Road,,044-1111,false,false,opd_clinic,,"[{""name"":""OSM"",""url"":""https://osm.org"",""retrieved_at"":""2026-12-01""}]",https://osm.org,2026-12-01T00:00:00Z\n'
        'OSM Only Clinic,private,clinic,mapped,13.050000,80.240000,Chennai,Adyar,,,false,false,,,"[{""name"":""OSM"",""url"":""https://osm.org"",""retrieved_at"":""2026-12-01""}]",https://osm.org,2026-12-01T00:00:00Z\n',
        encoding="utf-8",
    )

    repo_root = Path(__file__).resolve().parents[3]
    res = convert_and_merge_empanelment(
        import_csv=import_csv,
        osm_csv=osm_csv,
        scheme_map_path=repo_root / "data" / "mappings" / "scheme_names.yaml",
        spec_map_path=repo_root / "data" / "mappings" / "specialty_to_capability.yaml",
        manifest_path=manifest,
        allowed_districts={"Chennai", "Kancheepuram"},
    )

    by_name = {r["name"]: r for r in res.merged_rows}
    assert len(by_name) == 3

    # Empanelled wins on schemes & capabilities & tier='listed', OSM keeps coordinates
    apollo = by_name["Apollo Speciality Hospital"]
    assert apollo["confidence_tier"] == "listed"
    assert set(apollo["schemes_accepted"]) == {"PM-JAY", "CMCHIS"}
    assert set(apollo["capabilities"]) == {"cardiology", "emergency"}
    assert apollo["lat"] == 13.0601
    assert apollo["lon"] == 80.2501
    assert apollo["pincode"] == "600006"

    # Alias district normalised & Nammai Kaakkum mapped
    kanchi = by_name["New Unmatched Clinic"]
    assert kanchi["district"] == "Kancheepuram"
    assert kanchi["schemes_accepted"] == ["Nammai Kaakkum"]

    # OSM-only facility stays in mapped tier as fallback
    osm_only = by_name["OSM Only Clinic"]
    assert osm_only["confidence_tier"] == "mapped"

    # Unmapped specialty & scheme reported, never guessed
    assert res.unmapped_specialties["follow_up_procedure"] == 1
    assert res.unmapped_schemes["unknown_scheme"] == 1


def test_nominatim_geocoder_respects_tn_bounds_and_never_overwrites(tmp_path: Path) -> None:
    rows = [
        {"name": "Existing Coords", "address": "", "district": "Chennai", "lat": 13.08, "lon": 80.27},
        {"name": "Valid Missing", "address": "Anna Salai", "district": "Chennai", "lat": None, "lon": None},
        {"name": "Out Of State", "address": "Delhi", "district": "Chennai", "lat": None, "lon": None},
    ]

    def _mock_get(_url: str, *, params: dict, headers: dict, timeout: float) -> httpx.Response:
        assert "contact:" in headers["User-Agent"]
        q = params["q"]
        if "Valid Missing" in q:
            return httpx.Response(200, json=[{"lat": "13.0604", "lon": "80.2496", "importance": "0.2"}])
        return httpx.Response(200, json=[{"lat": "28.6139", "lon": "77.2090", "importance": "0.8"}])

    before, after, low = geocode_missing_coordinates(
        rows,
        cache_path=tmp_path / "nom_cache.json",
        max_requests=5,
        http_get=_mock_get,
        sleep_fn=lambda _s: None,
    )
    assert before == 1
    assert after == 2
    assert low == 1
    assert rows[0]["lat"] == 13.08  # never overwritten
    assert rows[1]["lat"] == 13.0604
    assert rows[1]["geocode_low_confidence"] is True
    assert rows[2]["lat"] is None  # out-of-state rejected


def test_scheme_directory_filter_and_recommender_scheme_matched(client, db_session, tmp_path: Path) -> None:
    from app.facilities.importer import import_facilities_csv

    csv_file = tmp_path / "fac.csv"
    csv_file.write_text(
        "name,type,facility_class,confidence_tier,lat,lon,district,open_24x7,capabilities,schemes_accepted,source_url,last_verified\n"
        "Scheme Hosp,private,multispeciality_hospital,listed,13.0827,80.2707,Chennai,true,emergency;cardiology,CMCHIS;PM-JAY,https://example.org/1,2026-12-01T00:00:00Z\n"
        "NoCap Clinic,private,clinic,mapped,13.0830,80.2710,Chennai,false,,Nammai Kaakkum,https://example.org/2,2026-12-01T00:00:00Z\n",
        encoding="utf-8",
    )
    import_facilities_csv(db_session, csv_file)
    db_session.commit()
    client.app.state.facility_index.refresh_from_db(db_session)

    dir_resp = client.get("/facilities/directory?scheme=PM-JAY")
    assert dir_resp.status_code == 200
    facs = dir_resp.json()["facilities"]
    assert len(facs) == 1
    assert facs[0]["name"] == "Scheme Hosp"

    rec_resp = client.get(
        "/facilities/recommend?level=RED&need=cardiac&lat=13.08&lon=80.27&scheme=CMCHIS"
    )
    assert rec_resp.status_code == 200
    recs = rec_resp.json()["recommendations"]
    assert len(recs) == 1
    assert recs[0]["scheme_matched"] is True
