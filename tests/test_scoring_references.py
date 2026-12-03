import copy
import json
import re
from pathlib import Path

import pytest

from converter.api import get_parser_from_str, run_parser
from converter.fluka.helper_parsers.scoring_parser import parse_scorings

TESTS = Path(__file__).parent
PROJECTS = {
    "shieldhit": TESTS / "shieldhit" / "resources" / "project.json",
    "fluka": TESTS / "fluka" / "project.json",
    "geant4": TESTS / "geant4" / "resources" / "project.json",
}


def load_project(simulator: str) -> dict:
    """Return a fresh copy of the test project of the simulator."""
    with open(PROJECTS[simulator], "r") as file_handle:
        return copy.deepcopy(json.load(file_handle))


def convert(simulator: str, project: dict) -> dict:
    """Convert the project with the parser of the simulator."""
    return run_parser(get_parser_from_str(simulator), project)


def first_filtered_quantity(project: dict) -> tuple[dict, dict]:
    """Return the first output with a filtered quantity and that quantity."""
    for output in project["scoringManager"]["outputs"]:
        for quantity in output["quantities"]:
            if quantity.get("filter"):
                return output, quantity
    raise AssertionError("The test project has no filtered quantity")


def output_pattern(output: dict) -> str:
    """Return a regex matching the start of an error about the output."""
    return f'^Output "{re.escape(output["name"])}"'


def quantity_pattern(output: dict, quantity: dict) -> str:
    """Return a regex matching the start of an error about the quantity in the output."""
    return f'^Quantity "{re.escape(quantity["name"])}" in output "{re.escape(output["name"])}"'


@pytest.mark.parametrize("simulator", PROJECTS)
def test_project_converts(simulator: str) -> None:
    """Test that the unchanged test projects still convert."""
    assert convert(simulator, load_project(simulator))


@pytest.mark.parametrize("simulator", PROJECTS)
def test_removed_detector(simulator: str) -> None:
    """Test that an output pointing to a removed detector names the output."""
    project = load_project(simulator)
    output = project["scoringManager"]["outputs"][0]
    output["detectorUuid"] = "removed-detector"

    with pytest.raises(
        ValueError,
        match=output_pattern(output) + r" uses a detector that does not exist \(uuid removed-detector\)\.$",
    ):
        convert(simulator, project)


@pytest.mark.parametrize("simulator", PROJECTS)
def test_removed_filter(simulator: str) -> None:
    """Test that a quantity pointing to a removed filter names the quantity and its output."""
    project = load_project(simulator)
    output, quantity = first_filtered_quantity(project)
    quantity["filter"] = "removed-filter"

    with pytest.raises(
        ValueError,
        match=quantity_pattern(output, quantity) + r" uses a filter that does not exist \(uuid removed-filter\)\.$",
    ):
        convert(simulator, project)


@pytest.mark.parametrize("simulator", PROJECTS)
@pytest.mark.parametrize("filter_uuid", ["", None])
def test_filter_checked_but_not_selected(simulator: str, filter_uuid) -> None:
    """Test that a quantity with Filter checked but no filter selected names the quantity and its output."""
    project = load_project(simulator)
    output, quantity = first_filtered_quantity(project)
    quantity["filter"] = filter_uuid

    with pytest.raises(
        ValueError,
        match=quantity_pattern(output, quantity) + r" has Filter checked but no filter selected\.$",
    ):
        convert(simulator, project)


@pytest.mark.parametrize("simulator", PROJECTS)
@pytest.mark.parametrize("detector_uuid", ["absent", None, ""])
def test_output_without_detector(simulator: str, detector_uuid) -> None:
    """Test that an output without a detector names the output."""
    project = load_project(simulator)
    output = project["scoringManager"]["outputs"][0]
    if detector_uuid == "absent":
        del output["detectorUuid"]
    else:
        output["detectorUuid"] = detector_uuid

    with pytest.raises(ValueError, match=output_pattern(output) + r" has no detector selected\.$"):
        convert(simulator, project)


@pytest.mark.parametrize(
    "simulator, simulator_name", [("shieldhit", "SHIELD-HIT12A"), ("fluka", "FLUKA"), ("geant4", "Geant4")]
)
def test_zone_output(simulator: str, simulator_name: str) -> None:
    """Test that a zone output explains that zone scoring is not supported."""
    project = load_project(simulator)
    output = project["scoringManager"]["outputs"][0]
    output["scoringType"] = "ZONE"
    del output["detectorUuid"]
    output["zoneUuid"] = "zone-uuid"

    with pytest.raises(
        ValueError,
        match=output_pattern(output) + rf" scores in a zone, which {simulator_name} conversion does not support\.",
    ):
        convert(simulator, project)


def test_fluka_removed_filter_in_output_with_unsupported_detector() -> None:
    """Test that FLUKA reports a removed filter even when the output detector is skipped as unsupported."""
    project = load_project("fluka")
    output, quantity = first_filtered_quantity(project)
    detectors = {detector["uuid"]: detector for detector in project["detectorManager"]["detectors"]}
    detector = detectors[output["detectorUuid"]]
    detector["geometryData"]["geometryType"] = "Zone"
    quantity["filter"] = "removed-filter"

    with pytest.raises(
        ValueError,
        match=quantity_pattern(output, quantity) + r" uses a filter that does not exist ",
    ):
        parse_scorings(project["detectorManager"], project["scoringManager"])


def test_fluka_skips_quantity_with_unsupported_filter() -> None:
    """Test that FLUKA still skips a quantity whose filter exists but cannot be converted."""
    project = load_project("fluka")
    _, quantity = first_filtered_quantity(project)
    filters = {scoring_filter["uuid"]: scoring_filter for scoring_filter in project["scoringManager"]["filters"]}
    scoring_filter = filters[quantity["filter"]]
    scoring_filter["rules"] = [{"keyword": "E", "operator": "less_than", "value": 1.0}]

    scorings = parse_scorings(project["detectorManager"], project["scoringManager"])

    assert [scoring.quantities for scoring in scorings] == [[]]
