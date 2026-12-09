from e2x_course_hub_kubespawner.schemas.catalog import SpawnRoleDefinitions
from e2x_course_hub_kubespawner.schemas.profiles import ProfileDefinition
from e2x_course_hub_kubespawner.schemas.resources import ResourceCategoryDefinition


def category(default: str, options: dict[str, dict]) -> ResourceCategoryDefinition:
    return ResourceCategoryDefinition.model_validate(
        {
            "display_name": "Category",
            "description": "Category",
            "default_option": default,
            "options": {
                name: {"display_name": name, "description": name, "resources": resources}
                for name, resources in options.items()
            },
        }
    )


# A role split into a cpu and a memory category, each setting its own fields
ROLE = SpawnRoleDefinitions(
    profile_definition=ProfileDefinition(),
    resource_category_definitions={
        "cpu": category("normal", {"normal": {"cpu_limit": 1}, "large": {"cpu_limit": 4}}),
        "memory": category("normal", {"normal": {"mem_limit": "2G"}, "large": {"mem_limit": "8G"}}),
    },
)


def test_categories_without_a_value_use_their_default():
    resources = ROLE.get_resources({})

    assert (resources.cpu_limit, resources.mem_limit) == (1, "2G")


def test_selected_options_of_all_categories_are_merged():
    resources = ROLE.get_resources({"cpu": "large", "memory": "large"})

    assert (resources.cpu_limit, resources.mem_limit) == (4, "8G")


def test_values_for_categories_the_catalog_no_longer_has_are_ignored():
    resources = ROLE.get_resources({"cpu": "large", "gpu": "a100"})

    assert (resources.cpu_limit, resources.mem_limit) == (4, "2G")
