from pydantic import BaseModel, ConfigDict

from ..utils import PlaceholderContext, resolve_placeholders


class ProfileDefinition(BaseModel):
    """The profile of a spawn role: its environment and mounts. Stays inside the spawner."""

    model_config = ConfigDict(extra="forbid")

    environment: dict[str, str | float | int | bool] = {}
    mounts: list[str] = []
    has_archive_mounts: bool = False

    def resolve_environment(self, ctx: PlaceholderContext) -> dict[str, str | float | int | bool]:
        """Resolve placeholders in the environment using the standard context."""
        return resolve_placeholders(self.environment, ctx)
