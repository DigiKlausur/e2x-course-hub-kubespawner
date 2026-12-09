from e2x_course_hub.contract import WorkspacePreset
from pydantic import RootModel


class WorkspacePresetCatalog(RootModel[dict[str, WorkspacePreset]]):
    """The workspace preset file: preset name -> preset, in the contract's own shape.

    The spawner only passes presets through to the hub; spawning never reads them.
    """
