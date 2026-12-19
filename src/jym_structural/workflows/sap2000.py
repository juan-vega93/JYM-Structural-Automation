"""One reusable read workflow; no analysis, load writes or file persistence."""

from pydantic import BaseModel, ConfigDict, Field

from jym_structural.adapters.sap2000 import ComSap2000Gateway, OutputSelection


class ResultsRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    case: str = Field(min_length=1, pattern=r"\S")
    frame: str | None = Field(default=None, min_length=1, pattern=r"\S")
    displacement_joint: str | None = Field(default=None, min_length=1, pattern=r"\S")
    reaction_joint: str | None = Field(default=None, min_length=1, pattern=r"\S")


def collect_results(gateway: ComSap2000Gateway, request: ResultsRequest) -> dict:
    """Read explicitly requested objects in one case; always attempt selection restore.

    Restoration failure propagates (with the original query failure as context),
    rather than returning a snapshot that claims successful restoration.
    """
    request = ResultsRequest.model_validate(request.model_dump())
    if not any((request.frame, request.displacement_joint, request.reaction_joint)):
        raise ValueError("Request at least one frame or joint result")
    saved = gateway.get_output_selection()
    result = {"case": request.case}
    try:
        gateway.set_output_selection(OutputSelection(cases=(request.case,)))
        for key, identifier, reader in (
            ("frame_forces", request.frame, gateway.get_member_results),
            ("displacements", request.displacement_joint, gateway.get_joint_displacements),
            ("reactions", request.reaction_joint, gateway.get_joint_reactions),
        ):
            if identifier is not None:
                result[key] = reader(identifier).model_dump(mode="json")
    finally:
        gateway.set_output_selection(saved)
    result["output_selection_restored"] = True
    return result
