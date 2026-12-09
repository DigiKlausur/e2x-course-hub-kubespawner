from pathlib import Path
from typing import Self

from e2x_course_hub.contract import SpawnRole
from pydantic import BaseModel, ConfigDict, ValidationInfo, field_validator

from ..utils import load_yaml, require_all_spawn_roles


def resolve_path(root: Path, path: str) -> Path:
    return (root / path).resolve()


def _resolve_in_context(value: Path, info: ValidationInfo) -> Path:
    """Resolve a path against the 'root' directory passed via validation context, if any."""
    root = (info.context or {}).get("root")
    return resolve_path(root, str(value)) if root else value


class Config(BaseModel):
    """Paths to the catalog source files, as declared in the top-level config file."""

    model_config = ConfigDict(extra="forbid")

    mount_catalog_file: Path
    image_catalog_file: Path
    resource_category_catalog_file: Path
    workspace_preset_catalog_file: Path | None = None  # without one, there are no presets
    profiles: dict[SpawnRole, Path]  # one profile file per role

    @field_validator(
        "mount_catalog_file", "image_catalog_file", "resource_category_catalog_file", mode="after"
    )
    @classmethod
    def _resolve_catalog_file(cls, value: Path, info: ValidationInfo) -> Path:
        return _resolve_in_context(value, info)

    @field_validator("workspace_preset_catalog_file", mode="after")
    @classmethod
    def _resolve_optional_catalog_file(
        cls, value: Path | None, info: ValidationInfo
    ) -> Path | None:
        return _resolve_in_context(value, info) if value is not None else None

    @field_validator("profiles", mode="after")
    @classmethod
    def _resolve_profiles_for_all_roles(
        cls, value: dict[SpawnRole, Path], info: ValidationInfo
    ) -> dict[SpawnRole, Path]:
        require_all_spawn_roles(value, "profiles")
        return {role: _resolve_in_context(path, info) for role, path in value.items()}

    @classmethod
    def from_yaml(cls, file_path: Path) -> Self:
        """Load a Config from a YAML file, resolving relative paths against its directory."""
        data = load_yaml(file_path)
        return cls.model_validate(data, context={"root": file_path.parent})
