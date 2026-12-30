from pathlib import Path
from math import log10, ceil, isclose, sin, cos, radians
from typing import Literal


class Parser:
    """Abstract parser, the template for implementing other parsers."""

    def __init__(self) -> None:
        self.info = {
            "version": "",
            "label": "",
            "simulator": "",
        }

    def parse_configs(self, json: dict) -> None:
        """Convert the json dict to the 4 config dataclasses."""
        raise NotImplementedError

    def save_configs(self, target_dir: str):
        """
        Save the configs as text files in the target_dir.
        The files are: beam.dat, mat.dat, detect.dat and geo.dat.
        """
        if not Path(target_dir).exists():
            raise ValueError("Target directory does not exist.")

        for file_name, content in self.get_configs_json().items():
            with open(Path(target_dir, file_name), "w") as conf_f:
                conf_f.write(content)

    def get_configs_json(self) -> dict:
        """
        Return a dict representation of the config files. Each element has
        the config files name as key and its content as value.
        """
        configs_json = {
            "info.json": str(self.info),
        }
        return configs_json


def format_float(number: float, n: int) -> float:
    """
    Format float to be up to n characters wide, as precise as possible and as short
    as possible (in descending priority). so for example given 12.333 for n=5 you will
    get 12.33, n=7 will be 12.333
    """
    result = number
    # If number is zero we just want to get 0.0 (it would mess up the log10 operation below)
    if isclose(result, 0.0, rel_tol=1e-9):
        return 0.0

    length = n

    # Adjust length for decimal separator ('.')
    length -= 1

    # Sign messes up the log10 we use do determine how long the number is. We use
    # abs() to fix that, but we need to remember the sign and update `n` accordingly
    sign = 1

    if number < 0:
        result = abs(number)
        sign = -1
        # Adjust length for the sign
        length -= 1

    whole_length = ceil(log10(result))

    # Check if it will be possible to fit the number
    if whole_length > length - 1:
        raise ValueError(
            f"Number is to big to be formatted. Minimum length: {whole_length - sign + 1},\
requested length: {n}"
        )

    # Adjust n for the whole numbers, log returns reasonable outputs for values greater
    # than 1, for other values it returns nonpositive numbers, but we would like 1
    # to be returned. We solve that by taking the greater value between the returned and
    # and 1.
    length -= max(whole_length, 1)

    result = float(sign * round(result, length))

    # Check if the round function truncated the number, warn the user if it did.
    if not isclose(result, number):
        print(f"WARN: number was truncated when converting: {number} -> {result}")

    # Formatting negative numbers smaller than the desired precision could result in -0.0 or 0.0 randomly.
    # To avoid this we catch -0.0 and return 0.0.
    if isclose(result, 0.0, rel_tol=1e-9):
        return 0.0

    return result


def is_heavy_ion(pdg: int) -> bool:
    """Check if particle is a heavy ion based on its PDG code."""
    return pdg >= 1000000000


def extract_mass_number(pdg: int) -> int:
    """Extract mass number A from PDG code."""
    return pdg % 10000 // 10


def extract_atomic_number(pdg: int) -> int:
    """Extract atomic number Z from PDG code."""
    return pdg // 10000 % 1000


def convert_beam_energy(particle_parser_metadata, energy, energy_unit) -> (float, Literal["MeV", "MeV/nucl"], float):
    """
    Validates that energy_unit is listed in `particle_parser_metadata['allowed_units']`
    and converts it to `particle_parser_metadata['target_unit']` if necessary.

    :returns: tuple `(energy, energy unit, scale factor)` after conversion
    """
    allowed_units = particle_parser_metadata["allowed_units"]
    a = particle_parser_metadata.get("a", 1)
    # Check if unit is allowed (i.e. MeV/nucl doesn't make sense for kaons, muons, etc.)
    if energy_unit not in allowed_units:
        particle_name = particle_parser_metadata["name"]
        raise ValueError(f"Unit '{energy_unit}' not allowed for particle '{particle_name}'")

    # Convert to target unit and save the converted unit for display
    if energy_unit == "MeV" and particle_parser_metadata["target_unit"] == "MeV/nucl":
        # converting from MeV to MeV/nucl means we need to divide kinetic energy by mass number A
        energy_scale_factor = 1 / a
        energy_unit = particle_parser_metadata["target_unit"]
    elif energy_unit == "MeV/nucl" and particle_parser_metadata["target_unit"] == "MeV":
        energy_scale_factor = a
        energy_unit = particle_parser_metadata["target_unit"]
    else:
        # MeV->MeV or MeV/nucl->MeV/nucl, hence no conversion needed, we don't need to scale
        energy_scale_factor = 1

    return energy * energy_scale_factor, energy_unit, energy_scale_factor


def rotate(vector: list[float], angles: list[float], degrees: bool = True) -> list[float]:
    """
    Rotate a vector in 3D around XYZ axes, assuming Euler angles.

    Proper Euler angles uses z-x-z, x-y-x, y-z-y, z-y-z, x-z-x, y-x-y axis sequences, here we
    stick to other convention called Tait-Bryan angles, the same as in the editor (three.js Euler
    with order 'XYZ'). First we rotate vector around Z axis by third angle, then around Y axis
    and finally around X axis. The individual rotations are usually known as yaw, pitch and roll.

    If degrees is True, then the given angle are assumed to be in degrees. Otherwise radians are used.
    """
    rad_x, rad_y, rad_z = [radians(angle) for angle in angles] if degrees else angles

    x, y, z = vector

    # Rotation around z-axis
    x, y = x * cos(rad_z) - y * sin(rad_z), x * sin(rad_z) + y * cos(rad_z)

    # Rotation around y-axis
    x, z = x * cos(rad_y) + z * sin(rad_y), -x * sin(rad_y) + z * cos(rad_y)

    # Rotation around x-axis
    y, z = y * cos(rad_x) - z * sin(rad_x), y * sin(rad_x) + z * cos(rad_x)

    return [x, y, z]
