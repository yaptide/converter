from converter import solid_figures
from converter.fluka.cards.figure_card import FiguresCard
from converter.fluka.cards.transformation_card import TransformationsCard
from converter.fluka.helper_parsers.figure_parser import parse_box


def rotated_box(name="fig0", position=(3.0, -2.0, 1.0), rotation=(30, 40, 50)):
    """Return a rotated box parsed for Fluka"""
    box = parse_box(
        solid_figures.BoxFigure(
            position=position, rotation=rotation, x_edge_length=10, y_edge_length=1, z_edge_length=1
        )
    )
    box.name = name
    return box


def test_rotated_box_is_placed_by_transformation():
    """Test if a rotated box is written as RPP centered at the origin"""
    lines = str(FiguresCard(data=[rotated_box()])).splitlines()
    i = lines.index("$Start_transform -rfig0")
    assert lines[i + 1].startswith("RPP fig0 -5.0 +5.0 -0.5 +0.5 -0.5 +0.5")
    assert lines[i + 2] == "$End_transform"


def test_rot_defi_cards():
    """Test if ROT-DEFI cards rotate about X, Y, Z and translate by minus the position"""
    assert str(TransformationsCard(data=[rotated_box()])).splitlines() == [
        "* rotation and position of box fig0",
        "ROT-DEFI      1001.0       0.0      30.0      -3.0       2.0      -1.0rfig0",
        "ROT-DEFI      1002.0       0.0      40.0                              rfig0",
        "ROT-DEFI      1003.0       0.0      50.0                              rfig0",
    ]


def test_rotated_boxes_have_separate_transformations():
    """Test if every rotated box gets its own transformation index, as Fluka combines cards sharing one"""
    boxes = [
        rotated_box("fig0", position=(1.0, 0.0, 0.0), rotation=(30, 0, 0)),
        parse_box(solid_figures.BoxFigure(position=(0.0, 0.0, 9.0))),
        rotated_box("fig2", position=(0.0, 5.0, 0.0), rotation=(0, 0, 45)),
    ]
    assert str(TransformationsCard(data=boxes)).splitlines() == [
        "* rotation and position of box fig0",
        "ROT-DEFI      1001.0       0.0      30.0      -1.0       0.0       0.0rfig0",
        "ROT-DEFI      1002.0       0.0       0.0                              rfig0",
        "ROT-DEFI      1003.0       0.0       0.0                              rfig0",
        "* rotation and position of box fig2",
        "ROT-DEFI      2001.0       0.0       0.0       0.0      -5.0       0.0rfig2",
        "ROT-DEFI      2002.0       0.0       0.0                              rfig2",
        "ROT-DEFI      2003.0       0.0      45.0                              rfig2",
    ]


def test_rot_defi_angles_are_normalized():
    """Test if rotation angles are written in the range from -180 to 180 degrees, as documented for ROT-DEFI"""
    box = rotated_box(rotation=(270, 180, -200))
    angles = [line[30:40].strip() for line in str(TransformationsCard(data=[box])).splitlines()[1:]]
    assert angles == ["-90.0", "-180.0", "160.0"]


def test_rotated_world_fits_transformation_name():
    """Test if the longest figure names (world and boundary of the world zone) give valid transformation names"""
    boxes = [rotated_box("figworld"), rotated_box("figbound")]
    lines = str(TransformationsCard(data=boxes)).splitlines()
    assert lines[1].endswith("rfigworld")
    assert lines[5].endswith("rfigbound")
    assert "$Start_transform -rfigworld" in str(FiguresCard(data=boxes))


def test_unrotated_box_has_no_transformation():
    """Test if a box without rotation gets no transformation"""
    box = parse_box(solid_figures.BoxFigure(position=(1.0, 2.0, 3.0), x_edge_length=2))
    box.name = "fig0"
    assert str(TransformationsCard(data=[box])) == ""
    assert "$Start_transform" not in str(FiguresCard(data=[box]))
