from dataclasses import dataclass
from typing import Optional, Union
import hashlib
import base64

from converter.scoring_errors import output_detector_error, output_zone_error, quantity_filter_error
from converter.fluka.helper_parsers.detector_parser import (
    MeshDetector,
    parse_mesh_detector,
    CylinderDetector,
    parse_cylinder_detector,
)
from converter.common import extract_atomic_number, extract_mass_number, is_heavy_ion
from converter.fluka.helper_parsers.beam_parser import PARTICLE_DICT

__supported_filter_keywords = ("A", "Z")


@dataclass
class CustomFilter:
    """Class representing CustomFilter"""

    name: str
    a: int
    z: int


@dataclass
class ParticleFilter:
    """Class representing ParticleFilter"""

    name: str
    particle: str


@dataclass
class Quantity:
    """Class representing Quantity"""

    name: str
    output_unit: Optional[int]
    scoring_filter: Optional[Union[CustomFilter, ParticleFilter]]
    modifiers: list[any]  # unused
    keyword: str = "DOSE"

    def name_string(self) -> str:
        """Generate unique name for scoring based on its name and output_unit"""
        # Create a consistent hash based on the name and output_unit
        generated_hash = generate_custom_hash(f"{self.name}_{self.output_unit}", 5)

        # Generate the string in the desired format
        return f"{self.name[:4]}_{generated_hash}"


@dataclass
class Scoring:
    """Class representing Scorings for Fluka output"""

    quantities: list[Quantity]
    detector: Union[MeshDetector, CylinderDetector]
    output_unit: int = 21


def get_particle_filter(filter_dict: dict) -> Optional[Union[ParticleFilter, CustomFilter]]:
    """Creates ParticleFilter (or CustomFilter for heavy ions) from dictionary.

    Returns None if filter cannot be created for Fluka.
    """
    pdg = filter_dict.get("particle_PDG")
    if pdg in PARTICLE_DICT:
        return ParticleFilter(name=filter_dict["name"], particle=PARTICLE_DICT[pdg]["name"])
    if is_heavy_ion(pdg):
        return CustomFilter(name=filter_dict["name"], a=extract_mass_number(pdg), z=extract_atomic_number(pdg))

    return None


def get_custom_filter(filter_dict: dict) -> Optional[CustomFilter]:
    """Creates CustomFilter from dictionary.

    Returns empty list if filter cannot be created for Fluka.
    """
    if not filter_dict.get("rules"):
        return None

    a = 0
    z = 0
    for rule in filter_dict["rules"]:
        if rule["keyword"] not in __supported_filter_keywords:
            return None
        if rule["operator"] not in ["equal", "=="]:
            return None
        if rule["keyword"] == "A":
            a = rule["value"]
        elif rule["keyword"] == "Z":
            z = rule["value"]
    return CustomFilter(name=filter_dict["name"], a=a, z=z)


def get_filter(filter_dict: dict) -> Optional[Union[ParticleFilter, CustomFilter]]:
    """Creates filter for Fluka.

    Returns None if filter cannot be created for Fluka.
    """
    if filter_dict.get("particle_PDG") is not None:
        return get_particle_filter(filter_dict)
    return get_custom_filter(filter_dict)


def get_output_detector(detectors_json: dict, output: dict) -> dict:
    """Returns the detector of the output.

    Raises ValueError for a zone output and for a detector that is not selected or does not exist.
    """
    if output.get("scoringType") == "ZONE":
        raise output_zone_error(output["name"], "FLUKA")

    detector_uuid = output.get("detectorUuid")
    for detector in detectors_json["detectors"]:
        if detector_uuid and detector["uuid"] == detector_uuid:
            return detector

    raise output_detector_error(output["name"], detector_uuid)


def check_quantity_filters(output: dict, filter_uuids: set[str]) -> None:
    """Raises ValueError for a quantity of the output whose filter is not selected or does not exist."""
    for quantity in output["quantities"]:
        if "filter" in quantity and quantity["filter"] not in filter_uuids:
            raise quantity_filter_error(quantity["name"], output["name"], quantity["filter"])


def parse_scorings(detectors_json: dict, scorings_json: dict) -> list[Scoring]:
    """Creates list of Scorings from dictionaries"""
    filters: dict[str, Union[ParticleFilter, CustomFilter]] = {}
    filter_uuids = {filter_dict["uuid"] for filter_dict in scorings_json["filters"]}
    for filter_dict in scorings_json["filters"]:
        # Check if supported filter, ignore otherwise
        scoring_filter = get_filter(filter_dict)
        if scoring_filter is not None:
            filters[filter_dict["uuid"]] = scoring_filter

    scorings: list[Scoring] = []
    for output in scorings_json["outputs"]:
        detector = get_output_detector(detectors_json, output)
        check_quantity_filters(output, filter_uuids)

        parsed_detector = parse_detector(detector)
        if not parsed_detector:
            # Skip not cartesian mesh detectors
            continue

        quantities: list[Quantity] = []
        for quantity in output["quantities"]:
            scoring_filter = None
            if "filter" in quantity:
                scoring_filter = filters.get(quantity["filter"])
                if scoring_filter is None:
                    # Skip not supported filter
                    continue

            quantities.append(
                Quantity(
                    name=quantity["name"],
                    output_unit=None,
                    keyword=quantity["keyword"],
                    scoring_filter=scoring_filter,
                    modifiers=quantity.get("modifiers"),
                )
            )

        scorings.append(Scoring(quantities=quantities, detector=parse_detector(detector)))

    return scorings


def parse_detector(detector_dict: dict) -> Optional[Union[MeshDetector, CylinderDetector]]:
    """Creates Detector from dictionary"""
    if detector_dict["geometryData"]["geometryType"] == "Mesh":
        return parse_mesh_detector(detector_dict)
    if detector_dict["geometryData"]["geometryType"] == "Cyl":
        return parse_cylinder_detector(detector_dict)

    return None


def generate_custom_hash(input_string, length=10):
    """Generate custom hash with specific length consisting of only 0-9, a-z and A-Z characters"""
    # Generate a SHA-256 hash
    hash_object = hashlib.sha256(input_string.encode())
    # Get the binary digest
    binary_hash = hash_object.digest()
    # Encode it in standard base64
    base64_hash = base64.b64encode(binary_hash).decode("utf-8")
    # Replace '+' and '/' with alphanumeric characters (e.g., 'a' and 'b')
    base64_hash = base64_hash.replace("+", "a").replace("/", "b")
    # Remove padding '=' and truncate to the desired length
    custom_hash = base64_hash.replace("=", "")[:length]
    return custom_hash
