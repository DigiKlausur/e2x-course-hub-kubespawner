"""Checks a loaded catalog the way the hub and a spawn would use it.

Using the same code as the hub and spawning means a catalog that passes cannot fail later
on default options, workspace presets, placeholders, unknown mounts or conflicting mount
paths.
"""

from .errors import CatalogError
from .schemas.catalog import InfrastructureCatalogDefinitions, SpawnRoleDefinitions
from .utils import PlaceholderContext

_SAMPLE_CONTEXT = PlaceholderContext(
    username="validation-user",
    course_id="validation-course",
    term_id="validation-term",
)
# A second term, so archive mounts are checked against the mounts of the current term
_SAMPLE_ARCHIVE_TERM_ID = "validation-archive-term"


def _find_shared_resource_fields(role_definitions: SpawnRoleDefinitions) -> list[str]:
    """Resource fields that more than one category of the role sets, as error messages.

    Each field may belong to at most one category, so merging the selected options never
    depends on their order.
    """
    categories_by_field: dict[str, list[str]] = {}
    for name, category in role_definitions.resource_category_definitions.items():
        fields = {
            field
            for option in category.options.values()
            for field in option.resources.model_dump(exclude_none=True)
        }
        for field in sorted(fields):
            categories_by_field.setdefault(field, []).append(name)
    return [
        f"field '{field}' is set by several categories: {names}"
        for field, names in categories_by_field.items()
        if len(names) > 1
    ]


def find_catalog_errors(catalog: InfrastructureCatalogDefinitions) -> list[str]:
    """Check the catalog the way the hub and a spawn would use it, returning all errors found.

    Builds the hub's options (checks default options and workspace presets), checks that no
    resource field is set by two categories of a role, and resolves the environment and
    mounts of every role's profile.
    """
    errors = []
    try:
        catalog.to_options()
    except ValueError as e:
        errors.append(f"Catalog options: {e}")
    for role, role_definitions in catalog.spawn_role_definitions.items():
        for error in _find_shared_resource_fields(role_definitions):
            errors.append(f"Resource categories of role '{role.value}': {error}")
        profile = role_definitions.profile_definition
        where = f"Profile of role '{role.value}'"
        try:
            profile.resolve_environment(_SAMPLE_CONTEXT)
        except CatalogError as e:
            errors.append(f"{where}, environment: {e}")
        try:
            catalog.resolve_mounts(
                profile, _SAMPLE_CONTEXT, archive_term_ids=[_SAMPLE_ARCHIVE_TERM_ID]
            )
        except CatalogError as e:
            errors.append(f"{where}, mounts: {e}")
    return errors
