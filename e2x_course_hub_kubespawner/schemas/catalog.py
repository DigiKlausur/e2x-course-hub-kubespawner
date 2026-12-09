from e2x_course_hub.contract import (
    InfrastructureCatalogOptions,
    SpawnRole,
    SpawnRoleOptions,
    SpawnRoleSelection,
    SpawnSelection,
    WorkspacePreset,
)
from pydantic import BaseModel, field_validator

from ..errors import MissingSpawnRoleError, UnavailableSelectionError
from ..utils import PlaceholderContext, require_all_spawn_roles
from .image import Image, ImageFamilyDefinitions
from .mount import Mount, MountDefinitions, deduplicate_mounts
from .profiles import ProfileDefinition
from .resources import ResourceCategoryDefinition, Resources, merge_resources


class SpawnRoleDefinitions(BaseModel):
    """Definitions for a specific spawn role: its profile and resource categories."""

    profile_definition: ProfileDefinition
    resource_category_definitions: dict[str, ResourceCategoryDefinition]

    def to_options(self) -> SpawnRoleOptions:
        # The profile stays inside the spawner; only resources cross the contract.
        return SpawnRoleOptions(
            resource_categories={
                name: category.to_category()
                for name, category in self.resource_category_definitions.items()
            },
        )

    def get_resources(self, resource_selections: dict[str, str]) -> Resources:
        """The merged resources of the selected options, with defaults filled in."""
        selections = self.to_options().resolve_resource_selections(resource_selections)
        return merge_resources(
            self.resource_category_definitions[category].options[option].resources
            for category, option in selections.items()
        )


class InfrastructureCatalogDefinitions(BaseModel):
    """The complete infrastructure catalog definitions: image families, spawn roles, mounts
    and workspace presets."""

    image_family_definitions: ImageFamilyDefinitions
    spawn_role_definitions: dict[SpawnRole, SpawnRoleDefinitions]
    mount_definitions: MountDefinitions
    workspace_presets: dict[str, WorkspacePreset] = {}  # only passed through to the hub

    @field_validator("spawn_role_definitions", mode="after")
    @classmethod
    def _require_definitions_for_all_roles(
        cls, value: dict[SpawnRole, SpawnRoleDefinitions]
    ) -> dict[SpawnRole, SpawnRoleDefinitions]:
        require_all_spawn_roles(value, "spawn role definitions")
        return value

    def _get_role_definitions(self, spawn_role: SpawnRole) -> SpawnRoleDefinitions:
        role_definitions = self.spawn_role_definitions.get(spawn_role)
        if not role_definitions:
            raise MissingSpawnRoleError("spawn role definitions", [spawn_role.value])
        return role_definitions

    def to_options(self) -> InfrastructureCatalogOptions:
        return InfrastructureCatalogOptions(
            image_family_options=self.image_family_definitions.to_options(),
            spawn_role_options={
                role: definitions.to_options()
                for role, definitions in self.spawn_role_definitions.items()
            },
            workspace_presets=self.workspace_presets,
        )

    def assert_selection_available(self, spawn_selection: SpawnSelection) -> None:
        """Raise if the selection names an image or resource option the catalog doesn't have.

        Uses the contract's find_unavailable, so spawner and hub agree on what is unavailable.
        """
        role_selection = SpawnRoleSelection(resource_selections=spawn_selection.resource_selections)
        unavailable = self.to_options().find_unavailable(
            spawn_selection.image, {spawn_selection.spawn_role: role_selection}
        )
        if unavailable:
            raise UnavailableSelectionError(unavailable)

    def get_profile_for_selection(self, spawn_selection: SpawnSelection) -> ProfileDefinition:
        """
        Get the profile definition for a given spawn selection: the profile of its role.
        Args:
            spawn_selection (SpawnSelection): The spawn selection to get the profile for.
        Returns:
            ProfileDefinition: The profile of the selection's spawn role.
        """
        return self._get_role_definitions(spawn_selection.spawn_role).profile_definition

    def get_resources_for_selection(self, spawn_selection: SpawnSelection) -> Resources:
        """
        Get the resources for a given spawn selection.
        Args:
            spawn_selection (SpawnSelection): The spawn selection to get the resources for.
        Returns:
            Resources: The merged resources of the selected options, with defaults filled in.
        """
        role_definitions = self._get_role_definitions(spawn_selection.spawn_role)
        return role_definitions.get_resources(spawn_selection.resource_selections)

    def get_image_for_selection(self, spawn_selection: SpawnSelection) -> Image:
        """
        Get the image for a given spawn selection.
        Args:
            spawn_selection (SpawnSelection): The spawn selection to get the image for.
        Returns:
            Image: The image corresponding to the spawn selection.
        """
        return self.image_family_definitions.get_image_for_selection(spawn_selection)

    def resolve_mounts(
        self,
        profile: ProfileDefinition,
        ctx: PlaceholderContext,
        archive_term_ids: list[str],
        course_readonly: bool = False,
    ) -> list[Mount]:
        """
        Resolve the mounts of a profile, including archive mounts if the profile has them.
        Args:
            profile (ProfileDefinition): The profile whose mounts to resolve.
            ctx (PlaceholderContext): The values for the mount placeholders.
            archive_term_ids (list[str]): The term IDs to mount as read-only archives.
            course_readonly (bool): Whether to mount the current course term read-only.
        Returns:
            list[Mount]: The resolved, deduplicated mounts.
        """
        resolved_mounts = self.mount_definitions.resolve_many(names=profile.mounts, ctx=ctx)
        if course_readonly and "course_term" in resolved_mounts:
            resolved_mounts["course_term"] = resolved_mounts["course_term"].as_readonly()
        mounts = list(resolved_mounts.values())

        if profile.has_archive_mounts:
            mounts.extend(
                self.mount_definitions.resolve_archive_mounts(ctx=ctx, term_ids=archive_term_ids)
            )
        return deduplicate_mounts(mounts)
