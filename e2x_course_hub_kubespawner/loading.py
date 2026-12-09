"""Orchestrates loading the full infrastructure catalog from the files a Config points to.

Every file is loaded even if an earlier one fails, so all problems are reported at once
in a single CatalogValidationError.
"""

from pathlib import Path
from typing import TypeVar

import yaml
from e2x_course_hub.contract import SpawnRole
from pydantic import BaseModel

from .errors import CatalogValidationError
from .schemas.catalog import InfrastructureCatalogDefinitions, SpawnRoleDefinitions
from .schemas.config import Config
from .schemas.image import ImageFamilyDefinitions
from .schemas.mount import MountDefinitions
from .schemas.presets import WorkspacePresetCatalog
from .schemas.profiles import ProfileDefinition
from .schemas.resources import ResourceCategoryCatalog
from .utils import load_yaml
from .validation import find_catalog_errors

# Everything that can go wrong reading or validating a file.
# ValueError covers pydantic's ValidationError and our CatalogError.
_LOAD_ERRORS = (OSError, yaml.YAMLError, TypeError, ValueError)

Model = TypeVar("Model", bound=BaseModel)


def load_config(config_file: Path) -> Config:
    """Load the top-level config file, raising a CatalogValidationError if it is invalid."""
    try:
        return Config.from_yaml(config_file)
    except _LOAD_ERRORS as e:
        raise CatalogValidationError([f"{config_file}: {e}"]) from e


def _load_model(model: type[Model], path: Path, errors: list[str]) -> Model | None:
    """Load a YAML file into *model*; on failure record the error and return None."""
    try:
        return model.model_validate(load_yaml(path))
    except _LOAD_ERRORS as e:
        errors.append(f"{path}: {e}")
        return None


def _load_profiles(config: Config, errors: list[str]) -> dict[SpawnRole, ProfileDefinition]:
    """Load the profile file of every role, skipping (and recording) the ones that fail."""
    profiles = {}
    for role, path in config.profiles.items():
        profile = _load_model(ProfileDefinition, path, errors)
        if profile is not None:
            profiles[role] = profile
    return profiles


def _load_presets(config: Config, errors: list[str]) -> WorkspacePresetCatalog | None:
    """Load the workspace presets; without a preset file there are none."""
    if config.workspace_preset_catalog_file is None:
        return WorkspacePresetCatalog({})
    return _load_model(WorkspacePresetCatalog, config.workspace_preset_catalog_file, errors)


def load_infrastructure_catalog(config: Config) -> InfrastructureCatalogDefinitions:
    """
    Load and validate the complete infrastructure catalog definitions.

    Raises:
        CatalogValidationError: With every problem found in the catalog files.
    """
    errors: list[str] = []
    image_families = _load_model(ImageFamilyDefinitions, config.image_catalog_file, errors)
    resource_categories = _load_model(
        ResourceCategoryCatalog, config.resource_category_catalog_file, errors
    )
    mounts = _load_model(MountDefinitions, config.mount_catalog_file, errors)
    profiles = _load_profiles(config, errors)
    presets = _load_presets(config, errors)

    # The None checks are implied by errors, but tell the type checker the files were loaded
    if (
        errors
        or image_families is None
        or resource_categories is None
        or mounts is None
        or presets is None
    ):
        raise CatalogValidationError(errors)

    catalog = InfrastructureCatalogDefinitions(
        image_family_definitions=image_families,
        spawn_role_definitions={
            role: SpawnRoleDefinitions(
                profile_definition=profiles[role],
                resource_category_definitions=resource_categories.root[role],
            )
            for role in SpawnRole
        },
        mount_definitions=mounts,
        workspace_presets=presets.root,
    )

    errors = find_catalog_errors(catalog)
    if errors:
        raise CatalogValidationError(errors)
    return catalog
