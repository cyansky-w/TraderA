"""Check module manifests against their schema and process constraints."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[2]
V5_SCHEMA = json.loads((ROOT / "contracts" / "manifest_v5.schema.json").read_text(encoding="utf-8"))
SCHEMAS = {5: V5_SCHEMA}


def test_manifest_presets_schema_accepts_valid_and_rejects_invalid():
    schema = Draft202012Validator(V5_SCHEMA)
    preset = {"id": "desk", "title": "工作台", "panels": [{"id": "a", "type": "demo.main"}],
              "layout": {"panel": "a", "weight": 1}}
    base = {"manifestVersion": 5, "id": "demo", "name": "Demo", "version": "1.0.0", "entries": {}}
    schema.validate({**base, "presets": [preset]})
    for layout in ({"panel": "a", "weight": 0}, {"orientation": "diagonal", "children": [{"panel": "a"}] * 2},
                   {"orientation": "vertical", "children": [{"panel": "a"}]}, {"panel": "a", "children": []}):
        with pytest.raises(ValidationError):
            schema.validate({**base, "presets": [{**preset, "layout": layout}]})
    with pytest.raises(ValidationError):
        schema.validate({**base, "presets": [{k: v for k, v in preset.items() if k != "layout"}]})


def test_official_presets_reference_only_own_or_required_modules():
    expected = {"chart": "watch", "quant": "research", "agent": "ai", "developer": "development", "trading": "day-trading"}
    manifests = {p.parent.name: json.loads(p.read_text(encoding="utf-8"))
                 for p in ROOT.glob("modules/*/talyx.module.json")}
    assert expected.keys() <= manifests.keys()
    for owner, manifest in manifests.items():
        presets = manifest.get("presets", [])
        ids = {preset["id"] for preset in presets}
        assert len(ids) == len(presets)
        if owner in expected:
            assert expected[owner] in ids, owner
        allowed = {owner, *manifest.get("requires", {})}
        for preset in presets:
            for panel in preset["panels"]:
                target, local = panel["type"].split(".", 1)
                assert target in allowed, (owner, panel)
                assert local in manifests[target].get("panels", {}), (owner, panel)


_MANIFEST_PATTERNS = (
    "modules/*/talyx.module.json",
    "examples/*/talyx.module.json",
    "user/installed-modules/*/talyx.module.json",
)


def _manifests() -> list[Path]:
    found: list[Path] = []
    for pattern in _MANIFEST_PATTERNS:
        found.extend(ROOT.glob(pattern))
    return sorted(found)


def test_schema_itself_is_valid_202012() -> None:
    for schema in SCHEMAS.values():
        Draft202012Validator.check_schema(schema)


def test_official_module_guides_and_topics_load():
    from host.catalog import read_docs, read_guide

    for path in sorted(ROOT.glob("modules/*/talyx.module.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if "ai" in manifest:
            ai = manifest["ai"]
            read_guide(path.parent, ai["guide"])
            read_docs(path.parent, ai.get("docs", []))


def test_all_manifests_conform() -> None:
    manifests = _manifests()
    assert manifests, "No module manifests found"
    for path in manifests:
        data = json.loads(path.read_text(encoding="utf-8"))
        version = data.get("manifestVersion", 3)
        assert version in SCHEMAS
        validator = Draft202012Validator(SCHEMAS[version])
        errors = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
        assert not errors, f"{path} does not conform to manifest v{version}: " + "; ".join(
            f"{'.'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors
        )


def _contract(owner: str) -> dict | None:
    """The owner's generated contract, when the owner is the platform or a version-5 module."""
    if owner == "platform":
        return json.loads((ROOT / "host" / "public" / "contract.json").read_text(encoding="utf-8"))
    manifest = ROOT / "modules" / owner / "talyx.module.json"
    if not manifest.exists() or json.loads(manifest.read_text(encoding="utf-8"))["manifestVersion"] != 5:
        return None
    return json.loads((manifest.parent / "public" / "contract.json").read_text(encoding="utf-8"))


def test_what_a_module_provides_is_the_descriptor_its_owner_declares() -> None:
    """A version-5 manifest's provides entry is ``{id, descriptor}``, the descriptor shaped as the point's owner
    declares it; the window reads it as declared, so a wrong shape would draw nothing."""
    checked = 0
    for path in _manifests():
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("manifestVersion") != 5:
            continue
        for point, entries in data.get("provides", {}).items():
            owner, name = point.split(".", 1)
            contract = _contract(owner)
            if contract is None:
                continue
            schema = {**contract["extensionPoints"][name]["descriptor"], "$defs": contract["$defs"]}
            for entry in entries:
                errors = list(Draft202012Validator(schema).iter_errors(entry["descriptor"]))
                assert not errors, f"{path} {point} {entry['id']}: " + "; ".join(error.message for error in errors)
                checked += 1
    assert checked


def test_user_installed_modules_never_run_in_process() -> None:
    """User-installed modules run in separate processes."""
    for path in sorted(ROOT.glob("user/installed-modules/*/talyx.module.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        lane = data.get("runtime", {}).get("backend")
        assert lane != "in_process", f"{path}: user-installed module cannot declare in_process"
