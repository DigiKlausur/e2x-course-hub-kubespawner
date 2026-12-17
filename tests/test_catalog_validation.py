import logging
from types import SimpleNamespace

import pytest
from tornado.web import HTTPError

from e2x_course_hub_kubespawner.cli import main
from e2x_course_hub_kubespawner.errors import CatalogValidationError
from e2x_course_hub_kubespawner.hooks import CATALOG_UNAVAILABLE_MESSAGE, get_profile_list_hook
from e2x_course_hub_kubespawner.loading import load_config, load_infrastructure_catalog


def load(config_file):
    return load_infrastructure_catalog(load_config(config_file))


def assert_invalid(config_file, *expected: str) -> list[str]:
    """Assert loading fails and every expected text appears in one of the errors."""
    with pytest.raises(CatalogValidationError) as exc_info:
        load(config_file)
    errors = exc_info.value.errors
    for text in expected:
        assert any(text in error for error in errors), f"{text!r} not in {errors}"
    return errors


def test_valid_catalog_loads(catalog_data, write_catalog):
    catalog = load(write_catalog(catalog_data))

    assert set(catalog.spawn_role_definitions) == {"student", "grader"}


# Every spawn role is required everywhere


def test_image_family_requires_every_role(catalog_data, write_catalog):
    del catalog_data["images.yaml"]["families"]["datascience"]["images"]["grader"]

    assert_invalid(write_catalog(catalog_data), "images.yaml", "missing: ['grader']")


def test_resource_categories_require_every_role(catalog_data, write_catalog):
    del catalog_data["categories.yaml"]["student"]

    assert_invalid(write_catalog(catalog_data), "categories.yaml", "missing: ['student']")


def test_resource_categories_reject_unknown_role(catalog_data, write_catalog):
    catalog_data["categories.yaml"]["grader-readonly"] = catalog_data["categories.yaml"]["grader"]

    assert_invalid(write_catalog(catalog_data), "categories.yaml", "grader-readonly")


def test_config_requires_profiles_for_every_role(catalog_data, write_catalog):
    del catalog_data["config.yaml"]["profiles"]["grader"]

    assert_invalid(write_catalog(catalog_data), "config.yaml", "missing: ['grader']")


# Typos in keys


def test_unknown_keys_are_rejected(catalog_data, write_catalog):
    catalog_data["grader.yaml"]["has_archive_mount"] = True

    assert_invalid(write_catalog(catalog_data), "grader.yaml", "has_archive_mount")


# Dry-run of every profile


def test_unknown_mount_in_profile(catalog_data, write_catalog):
    catalog_data["student.yaml"]["mounts"].append("exchange")

    assert_invalid(write_catalog(catalog_data), "Profile of role 'student'", "Mount 'exchange'")


def test_unknown_placeholder_key(catalog_data, write_catalog):
    catalog_data["student.yaml"]["environment"]["NB_USER"] = "${{inputs.usr}}"

    assert_invalid(write_catalog(catalog_data), "environment", "Parameter 'usr'")


def test_malformed_placeholder(catalog_data, write_catalog):
    catalog_data["mounts.yaml"]["student_home"]["subPath"] = "students/${{input.username}}"

    assert_invalid(write_catalog(catalog_data), "mounts", "Malformed placeholder")


def test_archive_mounts_conflict_without_term_in_mount_path(catalog_data, write_catalog):
    catalog_data["mounts.yaml"]["course_term"]["mountPath"] = "/home/${{inputs.username}}/course"

    assert_invalid(write_catalog(catalog_data), "role 'grader'", "Conflicting mounts")


# Workspace presets

PRESET = {
    "display_name": "Basics",
    "description": "Standard notebook",
    "image": {"family": "datascience", "tag": "2026-07-14"},
    "spawn_role_selections": {
        role: {"resource_selections": {"compute": "normal"}} for role in ("student", "grader")
    },
}


def with_presets(catalog_data: dict, presets: dict) -> dict:
    catalog_data["config.yaml"]["workspace_preset_catalog_file"] = "presets.yaml"
    catalog_data["presets.yaml"] = presets
    return catalog_data


def test_without_preset_file_there_are_no_presets(catalog_data, write_catalog):
    options = load(write_catalog(catalog_data)).to_options()

    assert options.workspace_presets == {}


def test_presets_are_passed_to_the_hub(catalog_data, write_catalog):
    catalog = load(write_catalog(with_presets(catalog_data, {"basics": PRESET})))

    preset = catalog.to_options().workspace_presets["basics"]
    assert preset.image.family == "datascience"
    assert preset.spawn_role_selections["student"].resource_selections == {"compute": "normal"}


def test_invalid_preset_file_is_reported(catalog_data, write_catalog):
    broken = {**PRESET, "imag": PRESET["image"]}

    assert_invalid(write_catalog(with_presets(catalog_data, {"basics": broken})), "presets.yaml")


def test_preset_with_unknown_option_is_rejected(catalog_data, write_catalog):
    broken = {
        **PRESET,
        "spawn_role_selections": {"student": {"resource_selections": {"compute": "huge"}}},
    }

    assert_invalid(write_catalog(with_presets(catalog_data, {"basics": broken})), "basics")


def test_preset_without_an_option_for_every_role_and_category_is_rejected(
    catalog_data, write_catalog
):
    incomplete = {
        **PRESET,
        "spawn_role_selections": {"student": PRESET["spawn_role_selections"]["student"]},
    }

    assert_invalid(
        write_catalog(with_presets(catalog_data, {"basics": incomplete})),
        "workspace preset 'basics'",
        "Missing resource options for spawn role 'grader': compute",
    )


def test_preset_without_a_tag_is_rejected(catalog_data, write_catalog):
    untagged = {**PRESET, "image": {"family": "datascience"}}

    assert_invalid(write_catalog(with_presets(catalog_data, {"basics": untagged})), "tag")


# Hub options and merge rule


def test_unknown_default_option_is_rejected(catalog_data, write_catalog):
    catalog_data["categories.yaml"]["student"]["compute"]["default_option"] = "huge"

    assert_invalid(write_catalog(catalog_data), "Catalog options", "default_option 'huge'")


def memory_category(field: str) -> dict:
    return {
        "display_name": "Memory",
        "description": "Memory",
        "default_option": "normal",
        "options": {
            "normal": {
                "display_name": "Normal",
                "description": "Normal",
                "resources": {field: "1G"},
            }
        },
    }


def test_two_categories_must_not_set_the_same_field(catalog_data, write_catalog):
    catalog_data["categories.yaml"]["student"]["memory"] = memory_category("mem_limit")

    assert_invalid(
        write_catalog(catalog_data),
        "role 'student'",
        "field 'mem_limit' is set by several categories: ['compute', 'memory']",
    )


def test_categories_with_separate_fields_are_valid(catalog_data, write_catalog):
    catalog_data["categories.yaml"]["student"]["memory"] = memory_category("mem_guarantee")

    load(write_catalog(catalog_data))  # does not raise


# Error collection


def test_errors_from_several_files_are_collected(catalog_data, write_catalog):
    del catalog_data["categories.yaml"]["student"]
    catalog_data["student.yaml"]["has_archive_mount"] = True

    errors = assert_invalid(write_catalog(catalog_data), "categories.yaml", "student.yaml")
    assert len(errors) == 2


def test_missing_file_is_reported(catalog_data, write_catalog):
    del catalog_data["mounts.yaml"]

    assert_invalid(write_catalog(catalog_data), "mounts.yaml")


# CLI


def test_cli_accepts_valid_catalog(catalog_data, write_catalog, capsys):
    assert main([str(write_catalog(catalog_data))]) == 0
    assert "Catalog is valid" in capsys.readouterr().out


def test_cli_lists_problems_of_invalid_catalog(catalog_data, write_catalog, capsys):
    del catalog_data["categories.yaml"]["student"]

    assert main([str(write_catalog(catalog_data))]) == 1
    assert "missing: ['student']" in capsys.readouterr().err


# Runtime


def test_hook_shows_unavailable_page_for_invalid_catalog(catalog_data, write_catalog, caplog):
    config_file = write_catalog(catalog_data)
    config = load_config(config_file)
    (config_file.parent / "student.yaml").write_text("display_name: [unclosed")
    spawner = SimpleNamespace(
        user=SimpleNamespace(name="alice", groups=[]),
        log=logging.getLogger("test-spawner"),
    )
    hook = get_profile_list_hook(spawn_offering_provider=None, config=config)  # pyright: ignore[reportArgumentType], not reached

    with pytest.raises(HTTPError) as exc_info:
        hook(spawner)

    assert exc_info.value.status_code == 503
    assert exc_info.value.log_message == CATALOG_UNAVAILABLE_MESSAGE
    assert "student.yaml" in caplog.text
