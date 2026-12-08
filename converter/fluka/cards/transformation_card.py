from dataclasses import dataclass, field
from converter.common import format_float
from converter.fluka.cards.card import Card
from converter.fluka.helper_parsers.figure_parser import FlukaBox, FlukaFigure

# FLUKA reads names given in SDUM from a 10 characters wide column
MAX_NAME_LENGTH = 10


def normalize_angle(angle: float) -> float:
    """Return the same rotation angle in degrees in the range from -180 to 180, as FLUKA documents for ROT-DEFI"""
    return (float(angle) + 180) % 360 - 180


@dataclass
class TransformationsCard:
    """
    Class representing roto-translations of rotated boxes in Fluka input. They have to be
    outside of the geometry description. Every rotated box is represented by three lines
    with the same transformation index and name, combined by Fluka into one transformation:
        codewd - "ROT-DEFI"
        what(1) - axis + 1000 * index: axis 1, 2, 3 is rotation about the X, Y and Z axis,
                  index 1, 2, ... is a separate transformation for every rotated box
        what(2) - polar angle, always 0
        what(3) - rotation angle, from -180 to 180 degrees
        what(4) - what(6) - translation, applied before the rotation (first line only)
        sdum - name of the transformation
    Used with a minus in $Start_transform (inverse transformation), it rotates the box like the
    editor does (three.js Euler 'XYZ') and moves it to its position.
        documentation: https://flukafiles.web.cern.ch/manual/chapters/description_input/description_options/rot-defi.html # skipcq: FLK-W505
    """

    data: list[FlukaFigure] = field(default_factory=list)
    codewd: str = "ROT-DEFI"

    def __str__(self) -> str:
        """Return card as string."""
        result = ""
        rotated_boxes = [figure for figure in self.data if type(figure) is FlukaBox and figure.is_rotated]
        for index, figure in enumerate(rotated_boxes, start=1):
            name = figure.transformation_name
            if len(name) > MAX_NAME_LENGTH:
                raise ValueError(f"Transformation name {name} is longer than {MAX_NAME_LENGTH} characters")
            angle_x, angle_y, angle_z = (str(format_float(normalize_angle(angle), 10)) for angle in figure.rotation)
            offsets = [str(format_float(-float(coordinate), 10)) for coordinate in figure.position]
            result += f"* rotation and position of box {figure.name}\n"
            x_axis, y_axis, z_axis = (str(1000 * index + axis) for axis in (1, 2, 3))
            result += str(Card(self.codewd, [x_axis, "0.0", angle_x, *offsets], name)) + "\n"
            result += str(Card(self.codewd, [y_axis, "0.0", angle_y], name)) + "\n"
            result += str(Card(self.codewd, [z_axis, "0.0", angle_z], name)) + "\n"
        return result.strip()
