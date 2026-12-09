from collections.abc import Iterable
from typing import Self

from e2x_course_hub.contract import (
    ResourceCategory,
    ResourceOption,
    SpawnRole,
)
from pydantic import BaseModel, ConfigDict, RootModel, model_validator

from ..utils import require_all_spawn_roles


class Resources(BaseModel):
    """Resource settings of a resource option; each maps 1:1 to a KubeSpawner trait.

    A field left out (None) is not overridden, so KubeSpawner's own setting applies.
    """

    model_config = ConfigDict(extra="forbid")

    cpu_guarantee: float | None = None
    cpu_limit: float | None = None
    mem_guarantee: str | None = None
    mem_limit: str | None = None


def merge_resources(parts: Iterable[Resources]) -> Resources:
    """Combine the fields the parts set into one Resources."""
    merged = {}
    for part in parts:
        merged.update(part.model_dump(exclude_none=True))
    return Resources.model_validate(merged)


class ResourceOptionDefinition(BaseModel):
    """An option of a resource category and the resources it sets."""

    model_config = ConfigDict(extra="forbid")

    display_name: str
    description: str
    warning: str | None = None
    metadata: dict[str, str] | None = None
    resources: Resources

    def to_option(self) -> ResourceOption:
        return ResourceOption(
            display_name=self.display_name,
            description=self.description,
            warning=self.warning,
            metadata=self.metadata,
        )


class ResourceCategoryDefinition(BaseModel):
    """A resource category of a spawn role, with its options and default option."""

    model_config = ConfigDict(extra="forbid")

    display_name: str
    description: str
    default_option: str
    options: dict[str, ResourceOptionDefinition]

    def to_category(self) -> ResourceCategory:
        """Convert to the contract type, which also checks that the default option exists."""
        return ResourceCategory(
            display_name=self.display_name,
            description=self.description,
            default_option=self.default_option,
            options={name: option.to_option() for name, option in self.options.items()},
        )


class ResourceCategoryCatalog(RootModel[dict[SpawnRole, dict[str, ResourceCategoryDefinition]]]):
    """The resource category file: the categories of every spawn role, keyed by role."""

    @model_validator(mode="after")
    def _require_categories_for_all_roles(self) -> Self:
        require_all_spawn_roles(self.root, "resource categories")
        return self
