"""Unit tests for MeshGuard 3D Generative Studio + Google ADK FastAPI Server (`meshguard.server`)."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re

import pytest
from fastapi.testclient import TestClient

from meshguard.config.settings import get_settings
from meshguard.server import SaveCustomPartRequest, app, create_studio_app

MINIMAL_ASCII_STL = (
    b"solid unit_tetra\n"
    b"  facet normal 0 0 1\n"
    b"    outer loop\n"
    b"      vertex 0 0 0\n"
    b"      vertex 20 0 0\n"
    b"      vertex 0 20 0\n"
    b"    endloop\n"
    b"  endfacet\n"
    b"endsolid unit_tetra\n"
)


@pytest.fixture()
def studio_client() -> TestClient:
    """Return a FastAPI TestClient bound to the unified ADK + Studio server."""
    get_settings.cache_clear()
    return TestClient(app)


def test_root_redirects_to_studio_and_studio_serves_html(studio_client: TestClient) -> None:
    """Verify `GET /` redirects to `/studio` and `GET /studio` renders Studio workbench HTML."""
    redirect_resp = studio_client.get("/", follow_redirects=False)
    assert redirect_resp.status_code in {200, 307, 308}
    if redirect_resp.status_code in {307, 308}:
        assert redirect_resp.headers["location"] == "/studio"

    studio_resp = studio_client.get("/studio")
    assert studio_resp.status_code == 200
    assert "text/html" in studio_resp.headers["content-type"]
    html = studio_resp.text
    assert "MeshGuard 3D Generative Studio" in html
    assert "/studio/static/studio.js" in html
    assert "/studio/static/studio.css" in html
    assert "/dev-ui/" in html


def test_static_assets_serve_without_hardcoded_localhost_urls(studio_client: TestClient) -> None:
    """Verify `studio.js` and `studio.css` return 200 OK with strictly origin-relative paths."""
    js_resp = studio_client.get("/studio/static/studio.js")
    css_resp = studio_client.get("/studio/static/studio.css")

    assert js_resp.status_code == 200
    assert css_resp.status_code == 200
    assert "localhost:8000" not in js_resp.text
    assert "127.0.0.1:8000" not in js_resp.text
    assert "http://localhost" not in js_resp.text
    assert "localhost:8000" not in css_resp.text

    # Confirm all 4 A2UI card builders & ADK /run_sse + HITL confirmation hooks exist in client JS
    assert "/run_sse" in js_resp.text
    assert "adk_request_confirmation" in js_resp.text
    assert "inspect_stl_geometry" in js_resp.text
    assert "repair_and_scale_stl" in js_resp.text
    assert "evaluate_material_and_safety_factor" in js_resp.text
    assert "export_approved_ecn_revision" in js_resp.text


def test_official_google_adk_endpoints_coexist(studio_client: TestClient) -> None:
    """Verify official Google ADK `/list-apps` and `/dev-ui/` coexist alongside `/studio`."""
    apps_resp = studio_client.get("/list-apps")
    assert apps_resp.status_code == 200
    apps_list = apps_resp.json()
    assert isinstance(apps_list, list)
    assert "meshguard" in apps_list

    dev_ui_resp = studio_client.get("/dev-ui/")
    assert dev_ui_resp.status_code == 200
    assert "text/html" in dev_ui_resp.headers["content-type"]


def test_studio_config_exposes_gemini_4_routing(studio_client: TestClient) -> None:
    """Verify `/api/studio/config` reports the 3-tier Gemini 4 routing configuration."""
    resp = studio_client.get("/api/studio/config")
    assert resp.status_code == 200
    data = resp.json()
    assert data["app_name"] == "meshguard"
    assert data["location"] == "global"
    assert data["models"]["fast"]["model"] == "gemini-4-hydrogen"
    assert data["models"]["vision"]["model"] == "gemini-4-hydrogen"
    assert data["models"]["reasoning"]["model"] == "gemini-4-neon"


def test_stl_catalog_includes_flagship_and_real_world_parts(studio_client: TestClient) -> None:
    """Verify `/api/stl/catalog` returns >= 9 automotive & CNC parts with metadata and URLs."""
    resp = studio_client.get("/api/stl/catalog")
    assert resp.status_code == 200
    payload = resp.json()
    assets = payload["assets"]
    assert payload["count"] >= 9
    assert len(assets) >= 9

    filenames = {item["filename"] for item in assets}
    expected_filenames = {
        "bracket_rev_a.stl",
        "c3x_mount_8deg.stl",
        "solidworks_featuretype_datum.stl",
        "adis16480_imu_housing.stl",
    }
    assert expected_filenames.issubset(filenames)

    by_name = {item["filename"]: item for item in assets}
    c3x = by_name["c3x_mount_8deg.stl"]
    assert c3x["exists"] is True
    assert c3x["size_bytes"] > 84
    assert c3x["stl_url"] == "/api/stl/files/assets/c3x_mount_8deg.stl"


def test_governed_stl_streaming_and_path_traversal_confinement(
    studio_client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify binary STL streaming works and path traversal / invalid scopes are blocked."""
    stl_resp = studio_client.get("/api/stl/files/assets/c3x_mount_8deg.stl")
    assert stl_resp.status_code == 200
    assert len(stl_resp.content) > 1000

    # Invalid storage scope
    bad_scope_resp = studio_client.get("/api/stl/files/secret/foo.stl")
    assert bad_scope_resp.status_code in {400, 403, 404}

    # Encoded and unencoded path traversal attempts
    for malicious_url in (
        "/api/stl/files/assets/..%2Fpyproject.toml",
        "/api/stl/files/assets/..%2F..%2Fpyproject.toml",
        "/api/stl/files/assets/..%5Cpyproject.toml",
        "/api/stl/files/assets/pyproject.toml",
        "/api/outputs/..%2Fpyproject.toml",
    ):
        blocked = studio_client.get(malicious_url)
        assert blocked.status_code in {400, 403, 404}, f"Failed to block {malicious_url}"

    # Verify `/api/outputs/{filename}` serves governed JSON/STL artifacts from outputs_dir
    outputs_dir = tmp_path / "governed_outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    sample_ecn = outputs_dir / "ECN-EV-BRKT-402-Rev_B.json"
    sample_ecn.write_text(json.dumps({"ecn_id": "ECN-EV-BRKT-402-Rev_B"}), encoding="utf-8")

    monkeypatch.setenv("MESHGUARD_OUTPUTS_DIR", str(outputs_dir))
    get_settings.cache_clear()
    try:
        out_resp = studio_client.get("/api/outputs/ECN-EV-BRKT-402-Rev_B.json")
        assert out_resp.status_code == 200
        assert out_resp.json()["ecn_id"] == "ECN-EV-BRKT-402-Rev_B"
    finally:
        get_settings.cache_clear()


def test_stl_upload_accepts_valid_stl_and_rejects_malicious_filenames(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify `POST /api/stl/upload` confines uploads to `MESHGUARD_ASSETS_DIR` and blocks bad names."""
    temp_assets = tmp_path / "temp_assets"
    temp_outputs = tmp_path / "temp_outputs"
    temp_assets.mkdir(parents=True, exist_ok=True)
    temp_outputs.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("MESHGUARD_ASSETS_DIR", str(temp_assets))
    monkeypatch.setenv("MESHGUARD_OUTPUTS_DIR", str(temp_outputs))
    get_settings.cache_clear()

    try:
        isolated_app = create_studio_app()
        client = TestClient(isolated_app)

        # Valid minimal STL upload
        ok_resp = client.post(
            "/api/stl/upload",
            files={"file": ("custom_sensor_bracket.stl", MINIMAL_ASCII_STL, "model/stl")},
        )
        assert ok_resp.status_code == 200
        uploaded = ok_resp.json()
        assert uploaded["status"] == "uploaded"
        assert uploaded["filename"] == "custom_sensor_bracket.stl"
        assert uploaded["size_bytes"] == len(MINIMAL_ASCII_STL)
        assert uploaded["stl_url"] == "/api/stl/files/assets/custom_sensor_bracket.stl"
        assert (temp_assets / "custom_sensor_bracket.stl").is_file()

        # Uploaded custom STL dynamically appears in `/api/stl/catalog`
        cat_resp = client.get("/api/stl/catalog")
        assert cat_resp.status_code == 200
        cat_names = {a["filename"] for a in cat_resp.json()["assets"]}
        assert "custom_sensor_bracket.stl" in cat_names

        # Empty 0-byte STL upload is rejected
        empty_resp = client.post(
            "/api/stl/upload",
            files={"file": ("empty_part.stl", b"", "model/stl")},
        )
        assert empty_resp.status_code in {400, 403}

        # Disallowed extensions and path traversal filenames are rejected
        for bad_filename in (
            "malware.exe",
            "dropper.py",
            "../escape.stl",
            "..\\escape.stl",
            "nested/escape.stl",
        ):
            bad_resp = client.post(
                "/api/stl/upload",
                files={"file": (bad_filename, MINIMAL_ASCII_STL, "application/octet-stream")},
            )
            assert bad_resp.status_code in {400, 403}, f"Expected rejection for {bad_filename}"
    finally:
        get_settings.cache_clear()


def test_zero_raw_print_calls_in_server_and_ui_package() -> None:
    """Verify `src/meshguard/` contains zero `print(...)` calls per AGENTS.md invariant."""
    repo_root = get_settings().repo_root
    src_meshguard = repo_root / "src" / "meshguard"
    offenders: list[str] = []

    for py_file in sorted(src_meshguard.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "print"
            ):
                offenders.append(f"{py_file.relative_to(repo_root)}:{node.lineno}")

    assert offenders == [], f"Found forbidden print() calls in src/meshguard/: {offenders}"


def test_3d_defect_overlay_and_two_screen_dom_parity(studio_client: TestClient) -> None:
    """Verify 3D defect locator endpoint, Nerd Fonts Symbols, GFM Markdown, and 2-screen DOM parity."""
    # 1. Defective flagship EV bracket returns exact 3D open-hole & flipped-normal coordinates
    def_resp = studio_client.get("/api/stl/defects/assets/bracket_rev_a.stl")
    assert def_resp.status_code == 200
    d = def_resp.json()
    assert d["has_defects"] is True
    assert d["open_boundary_edge_count"] == 3
    assert len(d["boundary_segments"]) == 3
    assert len(d["hole_clusters"]) >= 1
    assert d["inverted_face_count"] >= 1
    assert len(d["inverted_faces"]) >= 1
    assert d["scale_anomaly"]["code"] == "UNIT_SCALE_INCH_ANOMALY"
    assert d["scale_anomaly"]["recommended_scale_factor"] == 25.4

    # 2. Real-world SolidWorks inch block & ADIS16480 meter IMU chassis scale anomalies
    sw_resp = studio_client.get("/api/stl/defects/assets/solidworks_featuretype_datum.stl")
    assert sw_resp.status_code == 200
    assert sw_resp.json()["scale_anomaly"]["code"] == "UNIT_SCALE_INCH_ANOMALY"

    imu_resp = studio_client.get("/api/stl/defects/assets/adis16480_imu_housing.stl")
    assert imu_resp.status_code == 200
    assert imu_resp.json()["scale_anomaly"]["code"] == "UNIT_SCALE_METER_ANOMALY"

    # 3. Clean 1:1 mm Comma 3X mount passes with 0 defects
    c3x_resp = studio_client.get("/api/stl/defects/assets/c3x_mount_8deg.stl")
    assert c3x_resp.status_code == 200
    assert c3x_resp.json()["has_defects"] is False

    # 4. Verify 2-screen layout, Nerd Fonts Symbols, GFM Markdown libraries & 100% DOM ID parity
    html = studio_client.get("/studio").text
    js = studio_client.get("/studio/static/studio.js").text
    assert "nerdfonts.com/assets/css/webfont.css" in html
    assert '"marked"' in html
    assert '"dompurify"' in html
    assert 'id="screenIngest"' in html
    assert 'id="screenTriage"' in html

    html_ids = set(re.findall(r'id="([^"]+)"', html))
    js_ids = set(re.findall(r'getElementById\(["\']([^"\']+)["\']\)', js))
    assert js_ids - html_ids == set()

    # 5. Verify /favicon.ico and /favicon.svg return 200 OK
    ico_resp = studio_client.get("/favicon.ico")
    svg_resp = studio_client.get("/favicon.svg")
    assert ico_resp.status_code == 200
    assert len(ico_resp.content) > 40
    assert svg_resp.status_code == 200
    assert "<svg" in svg_resp.text


def test_ai_shape_to_spec_advisor_and_streaming_ux_contracts(studio_client: TestClient) -> None:
    """Verify shape-to-spec correlation endpoint, data-driven operating profiles, `streaming: true`, and truthful ribbon."""
    # 1. Deterministic 3D shape-to-spec correlation (`use_ai=False`) with legacy alias resolution
    rec_resp = studio_client.post(
        "/api/stl/ai-recommend-specs",
        json={
            "filename": "four_mount.stl",
            "subsystem_role": "adas_windshield_mount",
            "use_ai": False,
        },
    )
    assert rec_resp.status_code == 200
    rec = rec_resp.json()
    assert rec["filename"] == "four_mount.stl"
    assert rec["operating_profile"] == "elevated_moderate"
    assert rec["subsystem_role"] == "elevated_moderate"
    assert rec["recommended_load_n"] > 0.0
    assert rec["recommended_temp_c"] == 95.0
    assert rec["recommended_mass_budget_g"] > 0.0
    assert "cm³" in rec["mass_rationale"]
    assert rec["geometry_profile"]["volume_cm3"] > 0
    assert isinstance(rec["operating_profiles"], list)
    assert len(rec["operating_profiles"]) >= 5

    # 2. Inch-scale bracket auto-normalizes internal beam sizing to millimeters
    brkt_resp = studio_client.post(
        "/api/stl/ai-recommend-specs",
        json={
            "filename": "bracket_rev_a.stl",
            "subsystem_role": "ev_powertrain_bracket",
            "use_ai": False,
        },
    )
    assert brkt_resp.status_code == 200
    brkt_json = brkt_resp.json()
    assert brkt_json["operating_profile"] == "high_temp_heavy"
    assert brkt_json["recommended_temp_c"] == 145.0
    assert brkt_json["geometry_profile"]["lever_span_mm"] > 50.0

    # 3. Path traversal in filename is strictly blocked
    bad_resp = studio_client.post(
        "/api/stl/ai-recommend-specs",
        json={"filename": "../pyproject.toml", "use_ai": False},
    )
    assert bad_resp.status_code in {400, 403, 404}

    # 4. Verify real-time token streaming (`streaming: true`) & Cloud Run artifact chips in `studio.js`
    js = studio_client.get("/studio/static/studio.js").text
    assert "streaming: true" in js
    assert "streaming: false" not in js
    assert "scrubLocalDesktopPaths" in js
    assert "upgradeCloudArtifactChips" in js
    assert "INSPECTION PASSED" in js
    assert "DEFECTS FOUND:" in js


def test_clean_preload_html_state_zero_hardcoded_part_or_backtick_stl(
    studio_client: TestClient,
) -> None:
    """Verify `GET /studio` returns clean neutral pre-load HTML with zero `EV-BRKT-402` or ``.stl`` backticks."""
    resp = studio_client.get("/studio")
    assert resp.status_code == 200
    html = resp.text
    assert "EV-BRKT-402" not in html
    assert "`.stl`" not in html


def test_custom_part_e2e_lifecycle_and_strict_schema_confinement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify isolated E2E custom `.stl` upload -> AI spec sizing -> custom catalog persistence & security gates."""
    repo_outputs_store = get_settings().repo_root / "outputs" / "custom_catalog_parts.json"
    existed_before = repo_outputs_store.exists()

    temp_assets = tmp_path / "isolated_assets"
    temp_outputs = tmp_path / "isolated_outputs"
    temp_assets.mkdir(parents=True, exist_ok=True)
    temp_outputs.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("MESHGUARD_ASSETS_DIR", str(temp_assets))
    monkeypatch.setenv("MESHGUARD_OUTPUTS_DIR", str(temp_outputs))
    get_settings.cache_clear()

    try:
        isolated_app = create_studio_app()
        client = TestClient(isolated_app)

        # 1. Upload custom `.stl`
        up_resp = client.post(
            "/api/stl/upload",
            files={"file": ("rear_subframe_sensor_mnt.stl", MINIMAL_ASCII_STL, "model/stl")},
        )
        assert up_resp.status_code == 200
        assert up_resp.json()["filename"] == "rear_subframe_sensor_mnt.stl"

        # 2. Deterministic shape-to-spec recommendation (`use_ai=False`) on uploaded custom `.stl`
        spec_resp = client.post(
            "/api/stl/ai-recommend-specs",
            json={
                "filename": "rear_subframe_sensor_mnt.stl",
                "subsystem_role": "ev_powertrain_bracket",
                "use_ai": False,
            },
        )
        assert spec_resp.status_code == 200
        spec_data = spec_resp.json()
        assert spec_data["filename"] == "rear_subframe_sensor_mnt.stl"
        assert spec_data["recommended_load_n"] > 0

        # 3. Persist edited custom part + specs via `POST /api/stl/catalog/custom`
        save_resp = client.post(
            "/api/stl/catalog/custom",
            json={
                "filename": "rear_subframe_sensor_mnt.stl",
                "part_id": "EV-SUB-901",
                "name": "Rear Subframe Sensor Mount",
                "domain": "EV Chassis",
                "subsystem_role": "ev_powertrain_bracket",
                "recommended_load_n": 740.0,
                "recommended_temp_c": 130.0,
                "recommended_mass_budget_g": 195.0,
            },
        )
        assert save_resp.status_code == 200
        saved_body = save_resp.json()
        assert saved_body["status"] == "saved"
        assert saved_body["asset"]["is_saved_custom"] is True
        assert saved_body["asset"]["asset_id"] == "EV-SUB-901"
        assert (temp_outputs / "custom_catalog_parts.json").is_file()

        # 4. Verify `GET /api/stl/catalog` merges persisted custom specs & flags `is_saved_custom=True`
        cat_resp = client.get("/api/stl/catalog")
        assert cat_resp.status_code == 200
        by_filename = {item["filename"]: item for item in cat_resp.json()["assets"]}
        assert "rear_subframe_sensor_mnt.stl" in by_filename
        custom_entry = by_filename["rear_subframe_sensor_mnt.stl"]
        assert custom_entry["asset_id"] == "EV-SUB-901"
        assert custom_entry["name"] == "Rear Subframe Sensor Mount"
        assert custom_entry["domain"] == "EV Chassis"
        assert custom_entry["recommended_load_n"] == 740.0
        assert custom_entry["recommended_temp_c"] == 130.0
        assert custom_entry["recommended_mass_budget_g"] == 195.0
        assert custom_entry["is_saved_custom"] is True

        # 5. Verify PII redaction scrubs emails before writing custom catalog JSON
        pii_resp = client.post(
            "/api/stl/catalog/custom",
            json={
                "filename": "rear_subframe_sensor_mnt.stl",
                "part_id": "EV-SUB-901",
                "name": "Rear Subframe Sensor Mount",
                "domain": "EV Chassis Contact eng.lead@example.com",
                "subsystem_role": "ev_powertrain_bracket",
                "recommended_load_n": 740.0,
                "recommended_temp_c": 130.0,
                "recommended_mass_budget_g": 195.0,
            },
        )
        assert pii_resp.status_code == 200
        assert "eng.lead@example.com" not in (temp_outputs / "custom_catalog_parts.json").read_text(
            encoding="utf-8"
        )

        # 6. Verify path traversal, missing STL, non-STL, and `extra="forbid"` unknown fields are rejected
        traversal_resp = client.post(
            "/api/stl/catalog/custom",
            json={
                "filename": "../escape.stl",
                "part_id": "BAD-001",
                "name": "Traversal Attempt",
                "recommended_load_n": 300.0,
                "recommended_temp_c": 90.0,
                "recommended_mass_budget_g": 120.0,
            },
        )
        assert traversal_resp.status_code in {400, 403, 404, 422}

        missing_resp = client.post(
            "/api/stl/catalog/custom",
            json={
                "filename": "does_not_exist.stl",
                "part_id": "MISS-404",
                "name": "Missing Mesh",
                "recommended_load_n": 300.0,
                "recommended_temp_c": 90.0,
                "recommended_mass_budget_g": 120.0,
            },
        )
        assert missing_resp.status_code in {400, 403, 404, 422}

        extra_field_resp = client.post(
            "/api/stl/catalog/custom",
            json={
                "filename": "rear_subframe_sensor_mnt.stl",
                "part_id": "EV-SUB-901",
                "name": "Rear Subframe Sensor Mount",
                "recommended_load_n": 740.0,
                "recommended_temp_c": 130.0,
                "recommended_mass_budget_g": 195.0,
                "unexpected_extra_field": "forbid_me",
            },
        )
        assert extra_field_resp.status_code == 422

        # 7. Verify frontend `studio.js` custom-save JSON payload keys match `SaveCustomPartRequest` 100%
        js_src = client.get("/studio/static/studio.js").text
        post_block_match = re.search(
            r'fetch\(["\']\./api/stl/catalog/custom["\']\s*,\s*\{.*?body:\s*JSON\.stringify\(\{(.*?)\}\)',
            js_src,
            re.DOTALL,
        )
        assert post_block_match is not None
        js_payload_keys = set(re.findall(r"([a-zA-Z_][a-zA-Z0-9_]*)\s*:", post_block_match.group(1)))
        allowed_schema_keys = set(SaveCustomPartRequest.model_fields.keys())
        assert js_payload_keys.issubset(allowed_schema_keys)
        required_schema_keys = {
            k for k, f in SaveCustomPartRequest.model_fields.items() if f.is_required()
        }
        assert required_schema_keys.issubset(js_payload_keys)
    finally:
        get_settings.cache_clear()

    if not existed_before:
        assert not repo_outputs_store.exists()


def test_google_ai_stack_architecture_endpoint_and_ui_inspector_parity(
    studio_client: TestClient,
) -> None:
    """Verify `/api/studio/architecture` 5-topic payload and `studio.html`/`studio.js` inspector parity."""
    arch_resp = studio_client.get("/api/studio/architecture")
    assert arch_resp.status_code == 200
    payload = arch_resp.json()

    assert payload["app_name"] == "meshguard"
    runtime = payload["runtime"]
    assert {"fast", "vision", "reasoning"}.issubset(set(runtime["models"].keys()))
    assert runtime["models"]["vision"]["model"] == "gemini-4-hydrogen"
    assert runtime["models"]["reasoning"]["model"] == "gemini-4-neon"

    expected_topics = {"overview", "vision_sizing", "model_routing", "guardrails", "hitl_memory"}
    topics = payload["topics"]
    assert set(topics.keys()) == expected_topics

    for topic_key in expected_topics:
        topic = topics[topic_key]
        assert isinstance(topic["badge"], str) and topic["badge"].strip()
        assert isinstance(topic["title"], str) and topic["title"].strip()
        assert isinstance(topic["summary"], str) and topic["summary"].strip()
        assert isinstance(topic["pipeline_steps"], list) and len(topic["pipeline_steps"]) >= 3
        assert isinstance(topic["stack_components"], list) and len(topic["stack_components"]) >= 3
        assert isinstance(topic["code_snippet"], str) and topic["code_snippet"].strip()
        assert isinstance(topic["demo_talking_points"], list) and len(topic["demo_talking_points"]) >= 2

    html = studio_client.get("/studio").text
    js = studio_client.get("/studio/static/studio.js").text

    assert 'id="archInspectorDrawer"' in html
    assert 'id="customPartComposer"' in html
    assert "archInspectorDrawer" in js
    assert "customPartComposer" in js
    assert "pipeline_steps" in js
    assert "stack_components" in js
    assert "code_snippet" in js
    assert "demo_talking_points" in js

    html_arch_triggers = set(re.findall(r'data-arch-topic="([^"]+)"', html))
    assert expected_topics.issubset(html_arch_triggers)

    html_ids = set(re.findall(r'id="([^"]+)"', html))
    js_ids = set(re.findall(r'getElementById\(["\']([^"\']+)["\']\)', js))
    assert js_ids - html_ids == set()


def test_generated_brand_logo_and_landing_media_assets_served(
    studio_client: TestClient,
) -> None:
    """Verify `/favicon.ico` and all 5 generated Studio media assets return 200 OK with >1000 bytes."""
    media_urls = (
        "/favicon.ico",
        "/studio/static/media/meshguard_logo.png",
        "/studio/static/media/hero_cad_pipeline.jpg",
        "/studio/static/media/feature_ortho_sheet.png",
        "/studio/static/media/feature_physics_gate.jpg",
        "/studio/static/media/feature_hitl_ecn.jpg",
    )
    for url in media_urls:
        resp = studio_client.get(url)
        assert resp.status_code == 200, f"Expected 200 OK for {url}, got {resp.status_code}"
        assert len(resp.content) > 1000, f"Expected >1000 bytes for {url}, got {len(resp.content)}"


def test_past_flows_execution_history_and_non_blank_adk_dev_ui_session_contract(
    studio_client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify `/api/studio/executions`, showcase session detail, ADK `/dev-ui/` trace contract, and traversal defense."""
    # 1. Cold-hit ADK session endpoint first on an isolated instance to prove immediate `/dev-ui/` seeding
    monkeypatch.setenv("MESHGUARD_SESSION_DB_URL", f"sqlite:///{tmp_path / 'cold_showcase.db'}")
    monkeypatch.setenv("MESHGUARD_OUTPUTS_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        with TestClient(create_studio_app()) as cold_client:
            cold_adk_resp = cold_client.get(
                "/apps/meshguard/users/user/sessions/demo-ev-brkt-402-showcase"
            )
            assert cold_adk_resp.status_code == 200
            assert len(cold_adk_resp.json().get("events") or []) >= 4
    finally:
        monkeypatch.delenv("MESHGUARD_SESSION_DB_URL", raising=False)
        monkeypatch.delenv("MESHGUARD_OUTPUTS_DIR", raising=False)
        get_settings.cache_clear()

    # 2. Verify `/api/studio/executions` list contract on main studio_client
    list_resp = studio_client.get("/api/studio/executions")
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["app_name"] == "meshguard"
    assert list_data["count"] >= 1
    assert isinstance(list_data["latest_executed_session_id"], str)
    assert len(list_data["latest_executed_session_id"].strip()) > 0

    by_sid = {item["session_id"]: item for item in list_data["executions"]}
    assert "demo-ev-brkt-402-showcase" in by_sid
    showcase = by_sid["demo-ev-brkt-402-showcase"]
    assert showcase["user_id"] == "user"
    assert showcase["stage_reached"] == "ecn_released"
    assert showcase["ecn_id"] == "ECN-EV-BRKT-402-Rev_B"
    assert (
        showcase["dev_ui_url"]
        == "/dev-ui/?app=meshguard&userId=user&session=demo-ev-brkt-402-showcase"
    )
    assert {
        "inspect_stl_geometry",
        "repair_and_scale_stl",
        "evaluate_material_and_safety_factor",
        "export_approved_ecn_revision",
    }.issubset(set(showcase["tools_invoked"]))

    # 3. Verify `/api/studio/executions/demo-ev-brkt-402-showcase` detail & ADK session trace
    detail_resp = studio_client.get("/api/studio/executions/demo-ev-brkt-402-showcase")
    assert detail_resp.status_code == 200
    detail_json = detail_resp.json()
    assert detail_json["summary"]["session_id"] == "demo-ev-brkt-402-showcase"
    assert detail_json["summary"]["stage_reached"] == "ecn_released"
    session_events = detail_json["session"]["events"]
    assert isinstance(session_events, list) and len(session_events) >= 4

    adk_sess_resp = studio_client.get(
        "/apps/meshguard/users/user/sessions/demo-ev-brkt-402-showcase"
    )
    assert adk_sess_resp.status_code == 200
    adk_events = adk_sess_resp.json().get("events") or []
    assert len(adk_events) >= 4

    # 4. Verify invalid / path-traversal / missing session IDs are rejected with 400/403/404
    for bad_exec_url in (
        "/api/studio/executions/..%2Fsecret",
        "/api/studio/executions/..%5Csecret",
        "/api/studio/executions/missing-session-xyz",
    ):
        bad_resp = studio_client.get(bad_exec_url)
        assert bad_resp.status_code in {400, 403, 404}, f"Unexpected status for {bad_exec_url}"


def test_landing_page_icon_only_theme_button_arch_wrapping_and_dom_parity(
    studio_client: TestClient,
) -> None:
    """Verify Landing Page, icon-only theme button, JS camel/snake dual support, CSS wrapping, and DOM parity."""
    html = studio_client.get("/studio").text
    js = studio_client.get("/studio/static/studio.js").text
    css = studio_client.get("/studio/static/studio.css").text

    # 1. Landing page, history drawer, media assets, and icon-only sr-only theme label
    assert 'id="screenLanding"' in html
    assert 'id="historyDrawer"' in html
    assert "meshguard_logo.png" in html
    assert "hero_cad_pipeline.jpg" in html
    assert re.search(r'<span[^>]*id="themeToggleLabel"[^>]*class="sr-only"', html) or re.search(
        r'<span[^>]*class="sr-only"[^>]*id="themeToggleLabel"', html
    )

    # 2. Studio JS USER_ID, inline code formatting, past execution restore & camel/snake dual keys
    assert 'const USER_ID = "user";' in js
    assert "function fmtInlineCode(" in js
    assert "async function restorePastExecution(" in js
    assert "function getActiveDevUiUrl(" in js
    assert "part.functionCall || part.function_call" in js
    assert "part.functionResponse || part.function_response" in js

    # 3. Architecture drawer CSS wrapping invariants (`min-width: 0` + `overflow-wrap: anywhere`)
    pipe_block = re.search(r"\.arch-pipeline-grid\s*\{([^}]*)\}", css, re.DOTALL)
    assert pipe_block is not None
    assert "min-width: 0" in pipe_block.group(1)
    assert "overflow-wrap: anywhere" in pipe_block.group(1)

    comp_block = re.search(
        r"\.arch-components-table,\s*\.arch-stack-table\s*\{([^}]*)\}", css, re.DOTALL
    )
    assert comp_block is not None
    assert "min-width: 0" in comp_block.group(1)
    assert "overflow-wrap: anywhere" in comp_block.group(1)

    # 4. Strict 100% DOM ID parity & clean working tree check
    html_ids = set(re.findall(r'id="([^"]+)"', html))
    js_ids = set(re.findall(r'getElementById\(["\']([^"\']+)["\']\)', js))
    assert js_ids - html_ids == set()

    repo_outputs_store = get_settings().repo_root / "outputs" / "custom_catalog_parts.json"
    if repo_outputs_store.exists():
        stored_text = repo_outputs_store.read_text(encoding="utf-8")
        assert "rear_subframe_sensor_mnt.stl" not in stored_text
        assert "EV-SUB-901" not in stored_text


def test_unclipped_flex_stage_a2ui_noshrink_and_itemized_preflight_defects(
    studio_client: TestClient,
) -> None:
    """Verify dynamic flex height prevents bottom clipping, A2UI cards never shrink on restore, and all 3 defect classes render."""
    js = studio_client.get("/studio/static/studio.js").text
    css = studio_client.get("/studio/static/studio.css").text

    # 1. Dynamic flex stage height (`flex: 1 1 0%`, zero hardcoded `calc(100vh - 68px)` clipping)
    assert "calc(100vh - 68px)" not in css
    stage_block = re.search(r"\.gm3-stage\s*\{([^}]*)\}", css, re.DOTALL)
    assert stage_block is not None
    assert "flex: 1 1 0%" in stage_block.group(1)
    assert "min-height: 0" in stage_block.group(1)

    # 2. Restored A2UI cards never crush vertically inside `.copilot-stream`
    a2ui_block = re.search(r"\.a2ui-card\s*\{([^}]*)\}", css, re.DOTALL)
    assert a2ui_block is not None
    assert "flex-shrink: 0" in a2ui_block.group(1)

    # 3. Pre-Flight card resolves all extent keys and itemizes Hole + Flipped Normal + Scale defects
    assert "m.extents_xyz" in js
    assert "preflight-defects-list" in js
    assert "Open Boundary Hole" in js
    assert "Flipped Facet Normal" in js
    assert "Unit-Scale World-Law Mismatch" in js


def test_visual_material_showcase_and_domain_schema_parity(studio_client: TestClient) -> None:
    """Verify `studio.js` binds exact `domain.py` Pydantic output keys (`candidates`, `overall_qualified`, `exported_stl_path`) and renders the Visual 5-Material Showcase."""
    js = studio_client.get("/studio/static/studio.js").text
    css = studio_client.get("/studio/static/studio.css").text

    # 1. Exact Pydantic output schema bindings across Tools 1–4
    assert "resp.candidates" in js
    assert "m.overall_qualified" in js
    assert "evals[0]?.peak_bending_stress_mpa" in js
    assert "resp.orthographic_png_path" in js
    assert "resp.exported_stl_path" in js
    assert "resp.sha256_stl_digest" in js

    # 2. Visual 5-Material Showcase swatches, 3-gauge bars, 4-gate badges, 3D PBR preview & 0-qualified remediation
    assert "mat-gauges-3col" in js
    assert "mat-gates-row" in js
    assert "phys-summary-strip" in js
    assert "applyMaterialFinish(" in js
    assert "await_remediate_physics" in js
    assert "physics-remediation-box" in css
    assert ".mat-swatch" in css


def test_uploaded_stl_ondemand_4view_orthographic_sheet(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify newly uploaded custom `.stl` files immediately expose and render a valid 4-view orthographic PNG on demand."""
    temp_assets = tmp_path / "ortho_assets"
    temp_outputs = tmp_path / "ortho_outputs"
    temp_assets.mkdir(parents=True, exist_ok=True)
    temp_outputs.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("MESHGUARD_ASSETS_DIR", str(temp_assets))
    monkeypatch.setenv("MESHGUARD_OUTPUTS_DIR", str(temp_outputs))
    get_settings.cache_clear()

    try:
        isolated_app = create_studio_app()
        client = TestClient(isolated_app)

        # 1. Upload fresh custom `.stl` before any Step 2 pre-flight has run
        up_resp = client.post(
            "/api/stl/upload",
            files={"file": ("custom_ev_housing.stl", MINIMAL_ASCII_STL, "model/stl")},
        )
        assert up_resp.status_code == 200
        up_body = up_resp.json()
        assert up_body["views_url"] == "/api/stl/views/assets/custom_ev_housing.stl"

        # 2. Catalog must immediately advertise a non-null `default_views_url`
        cat_resp = client.get("/api/stl/catalog")
        assert cat_resp.status_code == 200
        by_name = {item["filename"]: item for item in cat_resp.json()["assets"]}
        assert by_name["custom_ev_housing.stl"]["default_views_url"] == "/api/stl/views/assets/custom_ev_housing.stl"

        # 3. Calling `GET /api/stl/views/assets/custom_ev_housing.stl` renders a crisp 4-view PNG on demand
        views_resp = client.get("/api/stl/views/assets/custom_ev_housing.stl")
        assert views_resp.status_code == 200
        assert views_resp.headers["content-type"].startswith("image/png")
        assert views_resp.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(views_resp.content) > 5_000

        # 4. Path traversal & non-STL requests must be rejected
        trav_resp = client.get("/api/stl/views/assets/..%2Fpyproject.toml")
        assert trav_resp.status_code in {400, 403, 404}
        bad_ext = client.get("/api/stl/views/assets/custom_ev_housing.json")
        assert bad_ext.status_code in {400, 403, 404}
    finally:
        get_settings.cache_clear()


def test_uploaded_stl_persistence_dropdown_group_and_gemini_enterprise_copy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify uploaded STL files persist via `MESHGUARD_UPLOADS_DIR`, appear at the top of the catalog & UI, and all copy reflects Gemini Enterprise."""
    temp_assets_a = tmp_path / "container_a_assets"
    temp_assets_b = tmp_path / "container_b_assets"
    persistent_uploads = tmp_path / "gcs_uploads_store"
    temp_outputs_a = tmp_path / "container_a_outputs"
    temp_outputs_b = tmp_path / "container_b_outputs"
    for d in (temp_assets_a, temp_assets_b, persistent_uploads, temp_outputs_a, temp_outputs_b):
        d.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("MESHGUARD_ASSETS_DIR", str(temp_assets_a))
    monkeypatch.setenv("MESHGUARD_UPLOADS_DIR", str(persistent_uploads))
    monkeypatch.setenv("MESHGUARD_OUTPUTS_DIR", str(temp_outputs_a))
    get_settings.cache_clear()

    try:
        client_a = TestClient(create_studio_app())
        up_resp = client_a.post(
            "/api/stl/upload",
            files={"file": ("supplier_gearbox_lug.stl", MINIMAL_ASCII_STL, "model/stl")},
        )
        assert up_resp.status_code == 200
        assert (persistent_uploads / "supplier_gearbox_lug.stl").is_file()

        # Simulate a fresh Cloud Run container cold start (`temp_assets_b` starts completely empty)
        monkeypatch.setenv("MESHGUARD_ASSETS_DIR", str(temp_assets_b))
        monkeypatch.setenv("MESHGUARD_OUTPUTS_DIR", str(temp_outputs_b))
        get_settings.cache_clear()

        client_b = TestClient(create_studio_app())
        cat_resp = client_b.get("/api/stl/catalog")
        assert cat_resp.status_code == 200
        assert "no-store" in cat_resp.headers.get("cache-control", "")

        assets_list = cat_resp.json()["assets"]
        assert assets_list[0]["filename"] == "supplier_gearbox_lug.stl"
        assert assets_list[0]["is_custom_upload"] is True
        assert (temp_assets_b / "supplier_gearbox_lug.stl").is_file()

        # Verify UI top-of-dropdown `⬆ Uploaded STL Models (Workspace)` + quick-select strip + Step 1 4-View button
        html = client_b.get("/studio").text
        js = client_b.get("/studio/static/studio.js").text
        arch = json.dumps(client_b.get("/api/studio/architecture").json())

        assert 'id="uploadedStlStrip"' in html
        assert 'id="btnIngestOrthoModal"' in html
        assert "Uploaded STL Models (Workspace)" in js
        assert "renderUploadedStlStrip" in js

        # Verify Gemini Enterprise branding across HTML, JS, and /api/studio/architecture (zero stale user-facing 'Vertex AI')
        assert "Gemini Enterprise" in html
        assert "Gemini Enterprise" in js
        assert "Gemini Enterprise" in arch
        assert "Vertex AI" not in html
        assert "Vertex AI" not in js
        assert "Vertex AI" not in arch
    finally:
        get_settings.cache_clear()


def test_operating_dimensions_no_hardcoding_and_ai_profile_added_to_dropdown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Operating Dimensions & Conditions has zero hardcoded vehicle presets, sizes tiny parts proportionally, and auto-adds AI profiles to the dropdown."""
    import trimesh

    temp_assets = tmp_path / "assets"
    temp_outputs = tmp_path / "outputs"
    temp_uploads = tmp_path / "uploads"
    for d in (temp_assets, temp_outputs, temp_uploads):
        d.mkdir(parents=True, exist_ok=True)

    # Create a real watertight small 3D component (20 x 10 x 5 mm = 1.0 cm³ -> ~2.7g in 6061-T6)
    tiny_mesh = trimesh.creation.box(extents=[20.0, 10.0, 5.0])
    tiny_stl_bytes = tiny_mesh.export(file_type="stl")

    monkeypatch.setenv("MESHGUARD_ASSETS_DIR", str(temp_assets))
    monkeypatch.setenv("MESHGUARD_OUTPUTS_DIR", str(temp_outputs))
    monkeypatch.setenv("MESHGUARD_UPLOADS_DIR", str(temp_uploads))
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "False")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "")
    get_settings.cache_clear()

    try:
        client = TestClient(create_studio_app())

        # 1. Verify HTML Step 1 uses domain-agnostic "Operating Dimensions & Conditions" with zero hardcoded vehicle options or 450/110/160 values
        html = client.get("/studio").text
        assert "Operating Dimensions &amp; Conditions" in html
        assert "Vehicle Application" not in html
        assert "Heavy-Duty Truck" not in html
        assert "ADAS Camera / Optical Mount" not in html
        assert 'value="450"' not in html
        assert 'value="110"' not in html
        assert 'value="160"' not in html

        # 2. Upload the small 1.0 cm³ STL and verify catalog provides data-driven operating_profiles & no fake hardcoded 450/110/160 on uploaded assets
        up_resp = client.post(
            "/api/stl/upload",
            files={"file": ("micro_sensor_clip.stl", tiny_stl_bytes, "model/stl")},
        )
        assert up_resp.status_code == 200

        cat_before = client.get("/api/stl/catalog").json()
        assert "operating_profiles" in cat_before
        assert any(p["id"] == "auto" for p in cat_before["operating_profiles"])
        uploaded_item = next(a for a in cat_before["assets"] if a["filename"] == "micro_sensor_clip.stl")
        assert uploaded_item["recommended_load_n"] is None
        assert uploaded_item["recommended_mass_budget_g"] is None

        # 3. Trigger AI Recommend (`use_ai=True`) -> proportional mass (< 15 g, NOT hardcoded 25 g floor!) + persists new `ai_micro_sensor_clip` profile to dropdown list!
        rec_resp = client.post(
            "/api/stl/ai-recommend-specs",
            json={"filename": "micro_sensor_clip.stl", "subsystem_role": "auto", "use_ai": True},
        )
        assert rec_resp.status_code == 200
        rec = rec_resp.json()
        assert rec["operating_profile"] == "ai_micro_sensor_clip"
        assert rec["geometry_profile"]["volume_cm3"] == pytest.approx(1.0, abs=0.05)
        assert 0.5 <= rec["recommended_mass_budget_g"] < 15.0
        assert rec["created_profile"]["id"] == "ai_micro_sensor_clip"
        assert rec["created_profile"]["is_ai_generated"] is True
        assert any(p["id"] == "ai_micro_sensor_clip" for p in rec["operating_profiles"])

        # 4. Subsequent GET /api/stl/catalog includes the newly persisted AI profile for the dropdown
        cat_after = client.get("/api/stl/catalog").json()
        ai_prof = next(
            (p for p in cat_after["operating_profiles"] if p["id"] == "ai_micro_sensor_clip"),
            None,
        )
        assert ai_prof is not None
        assert ai_prof["source_filename"] == "micro_sensor_clip.stl"
        assert ai_prof["recommended_mass_budget_g"] == rec["recommended_mass_budget_g"]

        # 5. Re-selecting that AI profile from the dropdown (`use_ai=False`) restores its exact saved values
        reselect_resp = client.post(
            "/api/stl/ai-recommend-specs",
            json={
                "filename": "micro_sensor_clip.stl",
                "subsystem_role": "ai_micro_sensor_clip",
                "use_ai": False,
            },
        )
        assert reselect_resp.status_code == 200
        reselected = reselect_resp.json()
        assert reselected["operating_profile"] == "ai_micro_sensor_clip"
        assert reselected["recommended_load_n"] == rec["recommended_load_n"]
        assert reselected["recommended_mass_budget_g"] == rec["recommended_mass_budget_g"]
    finally:
        get_settings.cache_clear()


def test_auth_health_tracking_refresh_and_live_ux_loaders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify `/api/studio/auth/status`, `/api/studio/auth/refresh`, live UX loaders, and SSE error recovery contracts."""
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    import google.auth
    from google.auth.exceptions import RefreshError
    import meshguard.server as server_mod

    # Reset auth status cache before probing
    server_mod._AUTH_STATUS_CACHE["checked_at"] = 0.0
    server_mod._AUTH_STATUS_CACHE["payload"] = None
    server_mod._LAST_AUTH_STATE = None

    try:
        # 1. Expired Google Cloud ADC -> `reauth_required` with actionable CLI command
        monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "True")
        monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-proj")
        monkeypatch.delenv("K_SERVICE", raising=False)
        get_settings.cache_clear()

        class _ExpiredCreds:
            valid = False
            expired = True
            expiry = None

            def refresh(self, _req: object) -> None:
                raise RefreshError("Reauthentication is needed.")

        monkeypatch.setattr(
            google.auth,
            "default",
            lambda scopes=None: (_ExpiredCreds(), "demo-proj"),
        )
        client = TestClient(create_studio_app())
        exp_resp = client.get("/api/studio/auth/status?force=true")
        assert exp_resp.status_code == 200
        assert "no-store" in exp_resp.headers.get("cache-control", "")
        exp_data = exp_resp.json()
        assert exp_data["status"] == "reauth_required"
        assert exp_data["error_type"] == "RefreshError"
        assert "gcloud auth application-default login" in exp_data["reauth_command"]

        # 2. On Cloud Run (`K_SERVICE` set), POST /api/studio/auth/refresh & /signout are blocked with HTTP 403
        monkeypatch.setenv("K_SERVICE", "meshguard-npd-studio")
        cr_refresh = client.post("/api/studio/auth/refresh")
        assert cr_refresh.status_code == 403
        cr_signout = client.post("/api/studio/auth/signout")
        assert cr_signout.status_code == 403
        monkeypatch.delenv("K_SERVICE", raising=False)

        # 3. Recovered valid ADC -> `authenticated` + positive `expires_in_seconds` + account label
        class _ValidCreds:
            valid = True
            expired = False
            service_account_email = "engineer-adc@demo-proj.iam.gserviceaccount.com"
            expiry = datetime.now(timezone.utc) + timedelta(minutes=45)

            def refresh(self, _req: object) -> None:
                self.valid = True

        monkeypatch.setattr(
            google.auth,
            "default",
            lambda scopes=None: (_ValidCreds(), "demo-proj"),
        )
        ok_resp = client.get("/api/studio/auth/status?force=true")
        assert ok_resp.status_code == 200
        ok_data = ok_resp.json()
        assert ok_data["status"] == "authenticated"
        assert ok_data["account"] == "engineer-adc@demo-proj.iam.gserviceaccount.com"
        assert ok_data["expires_in_seconds"] > 2000

        # 3b. Local sign-out revokes ADC and clears cache without mutating real home directory
        revoked_cmds: list[list[str]] = []
        spawned_cmds: list[list[str]] = []

        class _FakeProc:
            pid = 42424

            def poll(self) -> None:
                return None

            def terminate(self) -> None:
                pass

        monkeypatch.setattr(server_mod, "_find_gcloud_binary", lambda: "/mock/gcloud")
        monkeypatch.setattr(server_mod.Path, "home", classmethod(lambda cls: Path("/nonexistent_isolated_home")))
        monkeypatch.setattr(
            server_mod.subprocess,
            "run",
            lambda cmd, **kwargs: revoked_cmds.append(list(cmd)) or SimpleNamespace(returncode=0),
        )
        monkeypatch.setattr(
            server_mod.subprocess,
            "Popen",
            lambda cmd, **kwargs: spawned_cmds.append(list(cmd)) or _FakeProc(),
        )

        signout_resp = client.post("/api/studio/auth/signout")
        assert signout_resp.status_code == 200
        assert signout_resp.json()["status"] == "reauth_required"
        assert signout_resp.json()["account"] is None
        assert revoked_cmds and "revoke" in revoked_cmds[-1]

        # 3c. `POST /api/studio/auth/refresh?force_switch=true` revokes & launches fresh SSO even if previously valid
        switch_resp = client.post("/api/studio/auth/refresh?force_switch=true")
        assert switch_resp.status_code == 200
        assert switch_resp.json()["status"] == "reauth_in_progress"
        assert spawned_cmds and spawned_cmds[-1] == ["/mock/gcloud", "auth", "application-default", "login"]
        server_mod._ACTIVE_REAUTH_PROC = None

        # 4. Verify live UX loader, Auth Popover & error-recovery DOM + JS contracts (100% DOM ID parity)
        html = client.get("/studio").text
        js = client.get("/studio/static/studio.js").text
        for dom_id in (
            "globalProgressBar",
            "btnAuthStatus",
            "authMenuPopover",
            "authMenuAccount",
            "btnAuthSwitchAccount",
            "btnAuthSignOut",
            "authAlertBanner",
            "btnAuthRefreshNow",
            "stage3dScanOverlay",
            "orthoLoadingState",
            "btnWizardNextSpinner",
            "btnAiRecommendSpinner",
            "stlDropSpinner",
            "shapeInsightWarning",
        ):
            assert f'id="{dom_id}"' in html

        assert "mountA2UIErrorCard" in js
        assert "createInlineThinkingLoader" in js
        assert "evt.error_details?.error_message" in js
        assert "triggerAuthRefresh" in js
        assert "triggerAuthSignOut" in js
        assert "checkAuthStatus" in js

        html_ids = set(re.findall(r'id="([^"]+)"', html))
        js_ids = set(re.findall(r'getElementById\(["\']([^"\']+)["\']\)', js))
        assert js_ids - html_ids == set()
    finally:
        server_mod._ACTIVE_REAUTH_PROC = None
        server_mod._AUTH_STATUS_CACHE["checked_at"] = 0.0
        server_mod._AUTH_STATUS_CACHE["payload"] = None
        server_mod._LAST_AUTH_STATE = None
        get_settings.cache_clear()


def test_high_sf_ecn_approval_no_loopback_and_signoffs_ledger_toggle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify SF > 50 (e.g. 64.96) releases Rev_B ECN cleanly without HITL loop-back, persists sign-offs, and populates Past Runs toggle."""
    import trimesh
    from meshguard.tools.export_approved_ecn import export_approved_ecn_revision

    temp_assets = tmp_path / "assets"
    temp_outputs = tmp_path / "outputs"
    temp_uploads = tmp_path / "uploads"
    for d in (temp_assets, temp_outputs, temp_uploads):
        d.mkdir(parents=True, exist_ok=True)

    # Watertight 1:1 mm part (160 x 40 x 17.5 mm) matching Wrench.stl proportions
    wrench_stl = temp_outputs / "ev-brkt-wrench_repaired_mm.stl"
    trimesh.creation.box(extents=[160.0, 40.0, 17.5]).export(wrench_stl)

    monkeypatch.setenv("MESHGUARD_ASSETS_DIR", str(temp_assets))
    monkeypatch.setenv("MESHGUARD_OUTPUTS_DIR", str(temp_outputs))
    monkeypatch.setenv("MESHGUARD_UPLOADS_DIR", str(temp_uploads))
    get_settings.cache_clear()

    try:
        # 1. Calling export_approved_ecn_revision with SF=64.96 MUST release cleanly (no le=50.0 error loop!)
        res = export_approved_ecn_revision(
            part_id="EV-BRKT-WRENCH",
            validated_stl_path="outputs/ev-brkt-wrench_repaired_mm.stl",
            target_revision="Rev_B",
            selected_material_id="6061-T6",
            verified_safety_factor=64.96,
            verified_mass_g=50.46,
            engineer_signoff_note="Approved by lead@example.com for Rev_B release.",
        )
        assert res["status"] == "ecn_released"
        assert res["ecn_id"] == "ECN-EV-BRKT-WRENCH-Rev_B"
        assert res["verified_safety_factor"] == pytest.approx(64.96, abs=0.01)
        assert (temp_uploads / "ecn_releases" / "ECN-EV-BRKT-WRENCH-Rev_B.json").is_file()
        assert (temp_uploads / "ecn_releases" / "EV-BRKT-WRENCH_Rev_B.stl").is_file()

        # 2. Verify GET /api/studio/signoffs & GET /api/studio/executions expose the signed ECN ledger
        client = TestClient(create_studio_app())
        so_resp = client.get("/api/studio/signoffs")
        assert so_resp.status_code == 200
        so_data = so_resp.json()
        assert so_data["count"] >= 1
        rec = next((r for r in so_data["signoffs"] if r["ecn_id"] == "ECN-EV-BRKT-WRENCH-Rev_B"), None)
        assert rec is not None
        assert rec["selected_material_id"] == "6061-T6"
        assert rec["verified_safety_factor"] == pytest.approx(64.96, abs=0.01)
        assert rec["ecn_json_url"] == "/api/outputs/ECN-EV-BRKT-WRENCH-Rev_B.json"
        assert rec["rev_b_stl_url"] == "/api/outputs/EV-BRKT-WRENCH_Rev_B.stl"
        assert "[REDACTED_EMAIL]" in rec["engineer_signoff_note"]
        assert "lead@example.com" not in rec["engineer_signoff_note"]

        ex_resp = client.get("/api/studio/executions")
        assert ex_resp.status_code == 200
        ex_data = ex_resp.json()
        assert ex_data["signoff_count"] >= 1
        assert any(r["ecn_id"] == "ECN-EV-BRKT-WRENCH-Rev_B" for r in ex_data["signoffs"])

        # 3. Verify Past Runs / Signed-Off ECNs toggle UI & HITL card settling contracts + 100% DOM ID parity
        html = client.get("/studio").text
        js = client.get("/studio/static/studio.js").text
        for dom_id in (
            "historyViewTabs",
            "tabHistoryRuns",
            "tabHistorySignoffs",
            "historyRunsTabCount",
            "historySignoffsTabCount",
            "historySubbarHint",
        ):
            assert f'id="{dom_id}"' in html
        assert "settleHitlCard" in js
        assert "renderSignoffsList" in js
        assert "setHistoryViewMode" in js

        html_ids = set(re.findall(r'id="([^"]+)"', html))
        js_ids = set(re.findall(r'getElementById\(["\']([^"\']+)["\']\)', js))
        assert js_ids - html_ids == set()
    finally:
        get_settings.cache_clear()
