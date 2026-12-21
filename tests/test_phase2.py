"""Comprehensive tests for Gamma World v2 Phase 2."""

from __future__ import annotations

import base64
import json
import random
import struct
import zlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine.character_store import CharacterStore
from app.engine.characters import (
    AttributeRollMethod,
    Attributes,
    CharacterType,
    FinalizeCharacterRequest,
    GenerateCharacterRequest,
    IntermediateCharacter,
    MutationCategory,
    MutationSelectionMethod,
    MutationSlot,
    compute_derived_modifiers,
    finalize_character,
    generate_character,
)
from app.engine.data_store import load_game_data
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


def _make_minimal_png() -> bytes:
    """Create a valid 1x1 PNG in memory."""
    sig = b"\x89PNG\r\n\x1a\n"

    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\x00\x00\x00")
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


@pytest.fixture()
def game_data():
    return load_game_data(REPO_ROOT / "data")


@pytest.fixture()
def legacy_fixture_dirs(tmp_path: Path) -> tuple[Path, Path]:
    """Create synthetic legacy character JSONs and portraits under tmp_path."""
    legacy_dir = tmp_path / "legacy_characters"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    images_dir = tmp_path / "images"
    char_images_dir = images_dir / "characters"
    char_images_dir.mkdir(parents=True, exist_ok=True)

    png_bytes = _make_minimal_png()
    fixtures = [
        {
            "id": "big-b-1746116888-b518e2",
            "name": "Big B",
            "character_type": "Humanoid",
            "attributes": {
                "mental_strength": 15,
                "intelligence": 15,
                "dexterity": 9,
                "charisma": 15,
                "constitution": 15,
                "physical_strength": 13,
            },
            "hit_points": 54,
            "physical_mutations": [
                {"number": 42, "name": "Sonic Attack Ability", "is_defect": False, "description": "3d6 sonic burst."},
                {"number": 49, "name": "Wings", "is_defect": False, "description": "Usable wings."},
                {"number": 38, "name": "Regeneration", "is_defect": False, "description": "Heals damage."},
            ],
            "mental_mutations": [
                {"number": 38, "name": "Repulsion Field", "is_defect": False, "description": "Improved force field."},
                {"number": 49, "name": "Will Force", "is_defect": False, "description": "Double one ability."},
                {"number": 13, "name": "Force Field Generation", "is_defect": False, "description": "5d6 energy wall."},
                {"number": 24, "name": "Mental Blast", "is_defect": False, "description": "3d6 mental assault."},
            ],
            "backstory": "Big B is a striking figure, even in the shattered ruins.",
            "portrait_in_chars": True,
        },
        {
            "id": "felix-1746714338-13e412",
            "name": "Felix",
            "character_type": "Mutated Animal",
            "base_animal_species": "Cat",
            "attributes": {
                "mental_strength": 11,
                "intelligence": 12,
                "dexterity": 15,
                "charisma": 10,
                "constitution": 11,
                "physical_strength": 12,
            },
            "hit_points": 32,
            "physical_mutations": [],
            "mental_mutations": [],
            "backstory": "Felix prowls the shattered overpasses.",
        },
        {
            "id": "radiated-roger-1746714420-1b8da3",
            "name": "Radiated Roger",
            "character_type": "Humanoid",
            "attributes": {
                "mental_strength": 7,
                "intelligence": 14,
                "dexterity": 15,
                "charisma": 11,
                "constitution": 13,
                "physical_strength": 18,
            },
            "hit_points": 42,
            "physical_mutations": [
                {"name": "Taller", "is_defect": False, "description": "Towering stature."},
            ],
            "mental_mutations": [
                {"name": "Force Field Generation", "is_defect": False, "description": "5d6 energy wall."},
            ],
            "backstory": "Radiated Roger dominates the horizon.",
        },
        {
            "id": "sneaky-steve-1746714551-2f3987",
            "name": "Sneaky Steve",
            "character_type": "Pure Strain Human",
            "attributes": {
                "mental_strength": 15,
                "intelligence": 10,
                "dexterity": 16,
                "charisma": 13,
                "constitution": 9,
                "physical_strength": 13,
            },
            "hit_points": 26,
            "physical_mutations": [],
            "mental_mutations": [],
            "backstory": "In the shattered ruins walks Sneaky Steve.",
        },
        {
            "id": "wiggles-1753368215-3d82d9",
            "name": "Wiggles",
            "character_type": "Mutated Animal",
            "base_animal_species": "Weasel",
            "attributes": {
                "mental_strength": 12,
                "intelligence": 11,
                "dexterity": 14,
                "charisma": 10,
                "constitution": 12,
                "physical_strength": 10,
            },
            "hit_points": 28,
            "physical_mutations": [],
            "mental_mutations": [],
            "backstory": "Wiggles tunnels under crumbling bunkers.",
        },
    ]

    index_entries: list[dict[str, object]] = []
    for item in fixtures:
        char_id = str(item["id"])
        raw = {
            "name": item["name"],
            "character_type": item["character_type"],
            "attributes": item["attributes"],
            "hit_points": item["hit_points"],
            "physical_mutations": item["physical_mutations"],
            "mental_mutations": item["mental_mutations"],
            "backstory": item["backstory"],
            "generation_log": [f"Legacy fixture for {item['name']}."],
        }
        if item.get("base_animal_species"):
            raw["base_animal_species"] = item["base_animal_species"]
        (legacy_dir / f"{char_id}.json").write_text(json.dumps(raw), encoding="utf-8")

        if item.get("portrait_in_chars"):
            (char_images_dir / f"{char_id}.png").write_bytes(png_bytes)
        else:
            (images_dir / f"{char_id}.png").write_bytes(png_bytes)

        index_entries.append({"id": char_id, "name": item["name"], "image": f"{char_id}.png", "saved": 1746116888})

    (legacy_dir / "index.json").write_text(json.dumps(index_entries), encoding="utf-8")
    return legacy_dir, images_dir


@pytest.fixture()
def isolated_settings(tmp_path: Path, legacy_fixture_dirs: tuple[Path, Path]) -> Settings:
    legacy_dir, images_dir = legacy_fixture_dirs
    return Settings(
        app_root=APP_ROOT,
        repo_root=REPO_ROOT,
        data_dir=REPO_ROOT / "data",
        web_dir=REPO_ROOT / "web",
        characters_dir=tmp_path / "characters",
        legacy_characters_dir=legacy_dir,
        images_dir=images_dir,
    )


@pytest.fixture()
def client(isolated_settings: Settings):
    app = create_app(isolated_settings)
    with TestClient(app) as test_client:
        yield test_client


# --- 1. PSH +3 CH Cap 18 & Derived 1E Modifiers ---


def test_psh_charisma_bonus_capped_at_18_and_no_mutations(game_data):
    # Find a seed that rolls CH >= 16 so +3 hits the 18 cap
    found_capped = False
    for seed in range(200):
        res = generate_character(
            GenerateCharacterRequest(
                name="Captain Vance",
                character_type=CharacterType.PSH,
                attribute_method=AttributeRollMethod.HEROIC_4D6,
                seed=seed,
            ),
            game_data,
        )
        assert res.status == "complete"
        assert res.character is not None
        assert res.character.physical_mutations == []
        assert res.character.mental_mutations == []
        assert res.character.modifiers.psh_robot_recognition is True
        assert res.character.attributes.charisma <= 18
        if res.character.attributes.charisma == 18:
            found_capped = True
            break
    assert found_capped, "Expected at least one seeded PSH roll to cap CH at 18"


def test_derived_1e_modifiers_high_and_low(game_data):
    high = Attributes(
        mental_strength=16,
        intelligence=18,
        dexterity=17,
        charisma=18,
        constitution=14,
        physical_strength=18,
    )
    high_mods = compute_derived_modifiers(high, CharacterType.PSH, game_data.attributes)
    assert high_mods.in_artifact_mod == -3
    assert high_mods.dx_to_hit_mod == 2
    assert high_mods.ps_damage_mod == 3
    assert high_mods.ch_max_followers == 15
    assert high_mods.ch_morale_mod == 3
    assert high_mods.ch_reaction_mod == 3
    assert high_mods.psh_robot_recognition is True

    low = Attributes(
        mental_strength=5,
        intelligence=4,
        dexterity=3,
        charisma=3,
        constitution=6,
        physical_strength=4,
    )
    low_mods = compute_derived_modifiers(low, CharacterType.HUMANOID, game_data.attributes)
    assert low_mods.in_artifact_mod == 3
    assert low_mods.dx_to_hit_mod == -3
    assert low_mods.ps_damage_mod == -2
    assert low_mods.ch_max_followers == 1
    assert low_mods.ch_morale_mod == -3
    assert low_mods.ch_reaction_mod == -3
    assert low_mods.psh_robot_recognition is False

    mid = Attributes(
        mental_strength=10,
        intelligence=10,
        dexterity=10,
        charisma=10,
        constitution=10,
        physical_strength=10,
    )
    mid_mods = compute_derived_modifiers(mid, CharacterType.MUTATED_ANIMAL, game_data.attributes)
    assert mid_mods.in_artifact_mod == 0
    assert mid_mods.dx_to_hit_mod == 0
    assert mid_mods.ps_damage_mod == 0
    assert mid_mods.ch_max_followers == 4
    assert mid_mods.ch_morale_mod == 0
    assert mid_mods.ch_reaction_mod == 0


# --- 2. Method 1 & Method 2 Generation with Seeded RNG + Duplicate Rejection ---


def test_method1_deterministic_seeded_generation(game_data):
    req = GenerateCharacterRequest(
        name="Rax",
        character_type=CharacterType.MUTATED_ANIMAL,
        base_animal_species="Badger",
        attribute_method=AttributeRollMethod.STANDARD_3D6,
        mutation_method=MutationSelectionMethod.RANDOM_ROLL,
        seed=42,
    )
    r1 = generate_character(req, game_data, rng=random.Random(42))
    r2 = generate_character(req, game_data, rng=random.Random(42))
    assert r1.model_dump() == r2.model_dump()


def test_method2_manual_defect_selection_and_finalization(game_data):
    # Find a seed that produces at least 1 defect slot and 1 beneficial choice slot
    pending_res = None
    for seed in range(50):
        res = generate_character(
            GenerateCharacterRequest(
                name="Mirella",
                character_type=CharacterType.HUMANOID,
                attribute_method=AttributeRollMethod.HEROIC_4D6,
                mutation_method=MutationSelectionMethod.PLAYER_CHOICE_DEFECT_ASSIGN,
                choose_defects=True,
                seed=seed,
            ),
            game_data,
        )
        if res.status == "pending_choices" and res.intermediate is not None:
            has_defect = any(s.is_defect_slot for s in res.intermediate.mutation_slots)
            has_good = any(not s.is_defect_slot for s in res.intermediate.mutation_slots)
            if has_defect and has_good:
                pending_res = res
                break

    assert pending_res is not None and pending_res.intermediate is not None
    assert len(pending_res.selectable_physical_defects) > 0
    assert len(pending_res.selectable_mental_defects) > 0

    selections: dict[str, str] = {}
    phys_good_idx = 0
    phys_def_idx = 0
    ment_good_idx = 0
    ment_def_idx = 0
    for slot in pending_res.intermediate.mutation_slots:
        if not slot.is_choice_required:
            continue
        if slot.category == MutationCategory.PHYSICAL:
            if slot.is_defect_slot:
                selections[slot.slot_id] = pending_res.selectable_physical_defects[phys_def_idx].name
                phys_def_idx += 1
            else:
                selections[slot.slot_id] = pending_res.selectable_physical[phys_good_idx].name
                phys_good_idx += 1
        else:
            if slot.is_defect_slot:
                selections[slot.slot_id] = pending_res.selectable_mental_defects[ment_def_idx].name
                ment_def_idx += 1
            else:
                selections[slot.slot_id] = pending_res.selectable_mental[ment_good_idx].name
                ment_good_idx += 1

    final = finalize_character(
        FinalizeCharacterRequest(intermediate=pending_res.intermediate, selections=selections),
        game_data,
    )
    assert final.name == "Mirella"
    assert final.current_hp == final.max_hp
    assert any(m.is_defect for m in (final.physical_mutations + final.mental_mutations))


def test_duplicate_slot_selection_rejected(game_data):
    attrs = Attributes(
        mental_strength=12,
        intelligence=12,
        dexterity=12,
        charisma=12,
        constitution=12,
        physical_strength=12,
    )
    inter = IntermediateCharacter(
        name="DupTest",
        character_type=CharacterType.HUMANOID,
        attributes=attrs,
        modifiers=compute_derived_modifiers(attrs, CharacterType.HUMANOID, game_data.attributes),
        max_hp=40,
        domars=100,
        mutation_slots=[
            MutationSlot(
                slot_id="physical-0",
                category=MutationCategory.PHYSICAL,
                slot_index=1,
                is_choice_required=True,
                is_defect_slot=False,
            ),
            MutationSlot(
                slot_id="physical-1",
                category=MutationCategory.PHYSICAL,
                slot_index=2,
                is_choice_required=True,
                is_defect_slot=False,
            ),
        ],
    )
    with pytest.raises(ValueError, match="Duplicate physical"):
        finalize_character(
            FinalizeCharacterRequest(
                intermediate=inter,
                selections={"physical-0": "Wings", "physical-1": "Wings"},
            ),
            game_data,
        )


# --- 3. Legacy 5-Character Migration ---


def test_legacy_five_character_migration(isolated_settings: Settings, game_data):
    store = CharacterStore(
        characters_dir=isolated_settings.characters_dir,
        legacy_characters_dir=isolated_settings.legacy_characters_dir,
        game_data=game_data,
        images_dir=isolated_settings.images_dir,
    )
    listed = store.list_characters()
    assert len(listed) >= 5
    names = {c.name for c in listed}
    assert {"Big B", "Felix", "Radiated Roger", "Sneaky Steve", "Wiggles"}.issubset(names)

    big_b = store.get_character("big-b-1746116888-b518e2")
    assert big_b is not None
    assert big_b.portrait_url == "/assets/images/characters/big-b-1746116888-b518e2.png"
    assert big_b.max_hp == 54
    assert big_b.current_hp == 54
    assert big_b.modifiers.ch_reaction_mod == 2
    assert len(big_b.physical_mutations) == 3
    assert len(big_b.mental_mutations) == 4
    assert big_b.backstory.startswith("Big B is a striking figure")

    # Verify fallback to images_dir/<char_id>.png when not inside images_dir/characters/
    felix = store.get_character("felix-1746714338-13e412")
    assert felix is not None
    assert felix.portrait_url == "/assets/images/felix-1746714338-13e412.png"


# --- 4. CRUD API, Portrait Upload, Path Traversal Rejection, Prompt Builder & Graceful 503 ---


def test_character_crud_api_and_portrait_upload(client: TestClient):
    # List includes at least the 5 canonical migrated legacy characters
    resp = client.get("/api/characters")
    assert resp.status_code == 200
    listed_names = {c["name"] for c in resp.json()}
    assert len(resp.json()) >= 5
    assert {"Big B", "Felix", "Radiated Roger", "Sneaky Steve", "Wiggles"}.issubset(listed_names)

    # Filter by type
    psh_resp = client.get("/api/characters", params={"type": "Pure Strain Human"})
    assert psh_resp.status_code == 200
    assert len(psh_resp.json()) == 1
    assert psh_resp.json()[0]["name"] == "Sneaky Steve"

    # Generate a PSH character via API
    gen_resp = client.post(
        "/api/characters/generate",
        json={
            "name": "Nova Prime",
            "character_type": "Pure Strain Human",
            "attribute_method": "4d6_drop_lowest",
            "seed": 7,
        },
    )
    assert gen_resp.status_code == 200
    gen_body = gen_resp.json()
    assert gen_body["status"] == "complete"
    sheet = gen_body["character"]

    # Save with valid PNG portrait
    png_b64 = base64.b64encode(_make_minimal_png()).decode("ascii")
    save_resp = client.post(
        "/api/characters",
        json={"character": sheet, "portrait_base64": f"data:image/png;base64,{png_b64}"},
    )
    assert save_resp.status_code == 201
    saved = save_resp.json()
    char_id = saved["id"]
    assert saved["portrait_url"] == f"/assets/portraits/{char_id}.png"

    # Portrait is served via /assets/portraits/<id>.png
    img_resp = client.get(saved["portrait_url"])
    assert img_resp.status_code == 200
    assert img_resp.content.startswith(b"\x89PNG\r\n\x1a\n")

    # Update live play-sheet fields
    put_resp = client.put(
        f"/api/characters/{char_id}",
        json={
            "current_hp": 12,
            "armor_class": 6,
            "xp": 450,
            "domars": 250,
            "gold": 15,
            "stage_id": 3,
            "inventory": [{"name": "Blaster Pistol", "quantity": 1, "notes": "8 charges"}],
            "notes": "Found near Pitz Burke",
            "backstory": "Survivor of Vault 19.",
        },
    )
    assert put_resp.status_code == 200
    updated = put_resp.json()
    assert updated["current_hp"] == 12
    assert updated["armor_class"] == 6
    assert updated["xp"] == 450
    assert updated["stage_id"] == 3
    assert updated["inventory"][0]["name"] == "Blaster Pistol"

    # Delete returns 200 JSON {deleted: true} (no 303 redirect)
    del_resp = client.delete(f"/api/characters/{char_id}")
    assert del_resp.status_code == 200
    assert del_resp.json() == {"deleted": True, "id": char_id}

    # Subsequent GET and DELETE return 404
    assert client.get(f"/api/characters/{char_id}").status_code == 404
    assert client.delete(f"/api/characters/{char_id}").status_code == 404


def test_path_traversal_and_invalid_ids_rejected(client: TestClient):
    for bad_id in ["..secret", "bad/id", "BAD_UPPER", "../index", "foo.json"]:
        resp = client.get(f"/api/characters/{bad_id}")
        assert resp.status_code == 404


def test_prompt_builder_and_graceful_503_without_api_key(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    # Ensure GOOGLE_API_KEY is absent and dotenv does not re-inject a key from local .env
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr("app.server.ai_bridge.load_dotenv", lambda **kwargs: False)

    big_b = client.get("/api/characters/big-b-1746116888-b518e2").json()

    backstory_prompt_resp = client.post(
        "/api/characters/prompt",
        json={"character": big_b, "kind": "backstory"},
    )
    assert backstory_prompt_resp.status_code == 200
    assert "Big B" in backstory_prompt_resp.json()["prompt"]
    assert "Sonic Attack Ability" in backstory_prompt_resp.json()["prompt"]

    portrait_prompt_resp = client.post(
        "/api/characters/prompt",
        json={"character": big_b, "kind": "portrait"},
    )
    assert portrait_prompt_resp.status_code == 200
    assert "evil-robot.png" in portrait_prompt_resp.json()["prompt"]

    ai_resp = client.post("/api/characters/ai-backstory", json={"character": big_b})
    assert ai_resp.status_code == 503
    body = ai_resp.json()
    assert body["mode"] == "copy_prompt"
    assert "Big B" in body["prompt"]


def test_portrait_upload_supports_jpeg_webp_resize_and_rejects_invalid(client: TestClient):
    import io

    from PIL import Image

    gen_resp = client.post(
        "/api/characters/generate",
        json={
            "name": "Iris Prism",
            "character_type": "Pure Strain Human",
            "seed": 19,
        },
    )
    assert gen_resp.status_code == 200
    sheet = gen_resp.json()["character"]
    sheet["backstory"] = "Raised in the shattered observatory of Sector 9."

    # Create a large 1200x1200 JPEG portrait and save during initial character creation
    jpeg_buf = io.BytesIO()
    Image.new("RGB", (1200, 1200), color=(42, 96, 68)).save(jpeg_buf, format="JPEG", quality=85)
    jpeg_b64 = base64.b64encode(jpeg_buf.getvalue()).decode("ascii")

    save_resp = client.post(
        "/api/characters",
        json={
            "character": sheet,
            "portrait_base64": f"data:image/jpeg;base64,{jpeg_b64}",
        },
    )
    assert save_resp.status_code == 201
    saved = save_resp.json()
    char_id = saved["id"]
    assert saved["backstory"] == "Raised in the shattered observatory of Sector 9."
    assert saved["portrait_url"] == f"/assets/portraits/{char_id}.png"

    # Stored file is normalized to PNG and downscaled to <= 1024px
    img_resp = client.get(saved["portrait_url"])
    assert img_resp.status_code == 200
    assert img_resp.content.startswith(b"\x89PNG\r\n\x1a\n")
    with Image.open(io.BytesIO(img_resp.content)) as stored_img:
        assert stored_img.width == 1024
        assert stored_img.height == 1024

    # Updating portrait via WebP also converts cleanly to PNG
    webp_buf = io.BytesIO()
    Image.new("RGBA", (320, 320), color=(200, 160, 80, 255)).save(webp_buf, format="WEBP")
    webp_b64 = base64.b64encode(webp_buf.getvalue()).decode("ascii")
    put_resp = client.put(
        f"/api/characters/{char_id}",
        json={"portrait_base64": f"data:image/webp;base64,{webp_b64}"},
    )
    assert put_resp.status_code == 200
    webp_img_resp = client.get(put_resp.json()["portrait_url"])
    assert webp_img_resp.status_code == 200
    assert webp_img_resp.content.startswith(b"\x89PNG\r\n\x1a\n")

    # Non-image payload is cleanly rejected with HTTP 400
    fake_b64 = base64.b64encode(b"<script>alert(1)</script>").decode("ascii")
    bad_resp = client.put(
        f"/api/characters/{char_id}",
        json={"portrait_base64": f"data:image/png;base64,{fake_b64}"},
    )
    assert bad_resp.status_code == 400
