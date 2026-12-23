import pytest

from converter.overlap_validation import validate_hierarchy, validate_zones


def box(uuid, position, size=(2, 2, 2), rotation=(0, 0, 0)):
    """Return a box figure in the editor JSON format, rotation in degrees"""
    width, height, depth = size
    return {
        "uuid": uuid,
        "name": uuid,
        "geometryData": {
            "geometryType": "BoxGeometry",
            "position": list(position),
            "rotation": list(rotation),
            "parameters": {"width": width, "height": height, "depth": depth},
        },
    }


def cylinder(uuid, position, radius, height, rotation=(0, 0, 0), inner_radius=0):
    """Return a cylinder figure in the editor JSON format, rotation in degrees"""
    return {
        "uuid": uuid,
        "name": uuid,
        "geometryData": {
            "geometryType": "HollowCylinderGeometry",
            "position": list(position),
            "rotation": list(rotation),
            "parameters": {"innerRadius": inner_radius, "radius": radius, "depth": height},
        },
    }


def sphere(uuid, position, radius):
    """Return a sphere figure in the editor JSON format"""
    return {
        "uuid": uuid,
        "name": uuid,
        "geometryData": {
            "geometryType": "SphereGeometry",
            "position": list(position),
            "rotation": [0, 0, 0],
            "parameters": {"radius": radius},
        },
    }


def zone(name, *operations):
    """Return a zone made of one row of (mode, figure uuid) operations"""
    return {"name": name, "unionOperations": [[{"mode": mode, "objectUuid": uuid} for mode, uuid in operations]]}


def project(figures, zones, world=None):
    """Return a project with a 10 cm world box, unless another world figure is given"""
    return {
        "figureManager": {"figures": figures},
        "zoneManager": {
            "zones": [
                {"name": name, "unionOperations": [[{"mode": "union", "objectUuid": uuid}]]} for name, uuid in zones
            ],
            "worldZone": world or box("world", (0, 0, 0), (10, 10, 10)),
        },
    }


def with_children(figure, *children):
    """Return the figure with children placed relative to it, as in the Geant4 tree of figures"""
    return {**figure, "children": list(children)}


def tree(world):
    """Return a Geant4 project with the given world figure as the root of the tree"""
    return {"figureManager": {"figures": [world]}}


def test_overlapping_zones_are_found():
    """Test if two zones sharing a part of space are reported"""
    data = project([box("a", (0, 0, 0)), box("b", (1, 0, 0))], [("A", "a"), ("B", "b")])
    assert validate_zones(data) == {"overlaps": [["A", "B"]], "outside_world": []}


def test_touching_zones_do_not_overlap():
    """Test if zones only sharing a face are not reported"""
    size = (0.2, 0.2, 0.2)
    data = project([box("a", (0.1, 0, 0), size), box("b", (0.3, 0, 0), size)], [("A", "a"), ("B", "b")])
    assert validate_zones(data)["overlaps"] == []


def test_zone_outside_world_is_found():
    """Test if a zone sticking out of the world zone is reported"""
    data = project([box("a", (0, 0, 5))], [("A", "a")])
    assert validate_zones(data) == {"overlaps": [], "outside_world": ["A"]}


def test_zone_in_box_corner_outside_cylinder_world_is_found():
    """Test if a zone inside the box around a cylinder world, but outside the cylinder, is reported"""
    world = cylinder("world", (0, 0, 0), radius=5, height=10)
    assert validate_zones(project([box("a", (4, 4, 0))], [("A", "a")], world))["outside_world"] == ["A"]
    assert validate_zones(project([box("a", (0, 0, 0))], [("A", "a")], world))["outside_world"] == []


def test_validate_zones_runs_both_checks():
    """Test if validate_zones returns results of both checks"""
    data = project(
        [box("a", (0, 0, 0)), box("b", (1, 0, 0)), box("c", (0, 0, 5))], [("A", "a"), ("B", "b"), ("C", "c")]
    )
    assert validate_zones(data) == {"overlaps": [["A", "B"]], "outside_world": ["C"]}


@pytest.mark.parametrize("rotation, touched", [((0, 0, 0), "Ahead"), ((0, 0, 90), "Beside")])
def test_rotated_box_overlaps_neighbour_along_its_length(rotation, touched):
    """Test if a 6 cm bar along X reaches the neighbour ahead of it, and after rotating by 90 deg around Z the one beside it"""
    data = project(
        [box("bar", (0, 0, 0), (6, 0.5, 0.5), rotation), box("ahead", (2.5, 0, 0)), box("beside", (0, 2.5, 0))],
        [("Bar", "bar"), ("Ahead", "ahead"), ("Beside", "beside")],
    )
    assert validate_zones(data)["overlaps"] == [["Bar", touched]]


@pytest.mark.parametrize("rotation, outside", [((0, 0, 0), True), ((0, 0, 45), False)])
def test_rotated_box_fits_in_world(rotation, outside):
    """Test if a 12 cm bar sticks out of the 10 cm world along X, but fits in it along the diagonal"""
    data = project([box("bar", (0, 0, 0), (12, 0.5, 0.5), rotation)], [("Bar", "bar")])
    assert validate_zones(data)["outside_world"] == (["Bar"] if outside else [])


def test_zone_filling_hole_does_not_overlap():
    """Test if a zone filling exactly the hole cut out of another zone is not reported"""
    data = project([box("outer", (0, 0, 0), (4, 4, 4)), box("inner", (0, 0, 0))], [("Inner", "inner")])
    data["zoneManager"]["zones"].append(zone("Shell", ("union", "outer"), ("subtraction", "inner")))
    assert validate_zones(data)["overlaps"] == []


@pytest.mark.parametrize("rotation, touched", [((0, 0, 0), "Above"), ((90, 0, 0), "Beside")])
def test_rotated_cylinder_overlaps_neighbour_along_its_axis(rotation, touched):
    """Test if a 6 cm cylinder along Z reaches the neighbour above it, and after rotating by 90 deg around X the one beside it"""
    data = project(
        [cylinder("rod", (0, 0, 0), 0.5, 6, rotation), box("above", (0, 0, 2.5)), box("beside", (0, 2.5, 0))],
        [("Rod", "rod"), ("Above", "above"), ("Beside", "beside")],
    )
    assert validate_zones(data)["overlaps"] == [["Rod", touched]]


def test_sphere_in_cylinder_world_with_box_corners_outside():
    """Test if a sphere inside a cylinder world is not reported, although corners of the box around it are outside"""
    world = cylinder("world", (0, 0, 0), radius=5, height=10)
    assert validate_zones(project([sphere("s", (0, 0, 0), 4)], [("S", "s")], world))["outside_world"] == []


@pytest.mark.parametrize("neighbour_position, overlap", [((0.5, 0, 0), True), ((0.15, 0.85, 0.85), False)])
def test_intersection_of_figures(neighbour_position, overlap):
    """
    Test a zone made of the common part of a box and a sphere, with a neighbour inside the lens,
    or inside both boxes around the figures but outside the sphere
    """
    data = project(
        [box("b", (0, 0, 0)), sphere("s", (1, 0, 0), 1), box("n", neighbour_position, (0.2, 0.2, 0.2))], [("N", "n")]
    )
    data["zoneManager"]["zones"].append(zone("Lens", ("union", "b"), ("intersection", "s")))
    assert validate_zones(data)["overlaps"] == ([["N", "Lens"]] if overlap else [])


def test_subtracted_part_outside_world_is_not_reported():
    """Test if a zone is not reported when only its subtracted part, still inside the box around it, is outside the world"""
    data = project([box("a", (0, 0, 5)), box("cut", (0, 0, 6))], [])
    data["zoneManager"]["zones"].append(zone("Trimmed", ("union", "a"), ("subtraction", "cut")))
    assert validate_zones(data)["outside_world"] == []


def test_unexpected_operation_raises_error():
    """Test if a zone with an unknown operation raises an error instead of being treated as an intersection"""
    data = project([box("a", (0, 0, 0)), box("b", (1, 0, 0))], [])
    data["zoneManager"]["zones"].append(zone("Z", ("union", "a"), ("reverse-subtraction", "b")))
    with pytest.raises(ValueError, match="Unexpected CSG operation: reverse-subtraction"):
        validate_zones(data)


def test_zone_cylinder_ignores_inner_radius():
    """Test if a zone cylinder has no hole, as SHIELD-HIT12A and FLUKA ignore its inner radius"""
    data = project([cylinder("t", (0, 0, 0), 3, 4, inner_radius=2), box("r", (0, 0, 0))], [("T", "t"), ("R", "r")])
    assert validate_zones(data)["overlaps"] == [["T", "R"]]


def test_children_inside_parent_are_not_reported():
    """Test if separate children lying inside their parent are not reported"""
    world = with_children(box("World", (0, 0, 0), (10, 10, 10)), box("A", (-2, 0, 0)), box("B", (2, 0, 0)))
    assert validate_hierarchy(tree(world)) == {"overlaps": [], "outside_parent": []}


def test_child_sticking_out_of_parent_is_found():
    """Test if a figure sticking out of its parent is reported, although it lies inside the world"""
    vacuum = with_children(box("Vacuum", (0, 0, 0), (4, 4, 4)), box("Target", (1.5, 0, 0)))
    world = with_children(box("World", (0, 0, 0), (10, 10, 10)), vacuum)
    assert validate_hierarchy(tree(world)) == {"overlaps": [], "outside_parent": [["Target", "Vacuum"]]}


def test_overlapping_siblings_are_found():
    """Test if two children of the same parent sharing a part of space are reported"""
    world = with_children(box("World", (0, 0, 0), (10, 10, 10)), box("A", (0, 0, 0)), box("B", (1, 0, 0)))
    assert validate_hierarchy(tree(world)) == {"overlaps": [["A", "B"]], "outside_parent": []}


def test_children_are_checked_in_frame_of_parent():
    """
    Test if a child is placed relative to its shifted and rotated parent: an 8 cm rod at the origin of
    a 10 cm arm rotated by 45 deg lies along the arm, it would stick out if placed in world coordinates
    """
    arm = with_children(box("Arm", (2, 0, 0), (10, 1, 1), (0, 0, 45)), box("Rod", (0, 0, 0), (8, 0.5, 0.5)))
    world = with_children(box("World", (0, 0, 0), (30, 30, 30)), arm)
    assert validate_hierarchy(tree(world)) == {"overlaps": [], "outside_parent": []}


@pytest.mark.parametrize("rod_radius, overlap", [(1, False), (2.5, True)])
def test_rod_in_hole_of_tube(rod_radius, overlap):
    """Test if a rod in the hole of a sibling tube is not reported, unless it reaches the wall"""
    tube = cylinder("Tube", (0, 0, 0), 3, 4, inner_radius=2)
    world = with_children(box("World", (0, 0, 0), (10, 10, 10)), tube, cylinder("Rod", (0, 0, 0), rod_radius, 4))
    assert validate_hierarchy(tree(world))["overlaps"] == ([["Tube", "Rod"]] if overlap else [])


@pytest.mark.parametrize("inner_radius, outside", [(0, False), (2, True)])
def test_bar_across_hole_of_parent_tube(inner_radius, outside):
    """Test if a bar crossing the hole of its parent tube sticks out, although all its box corners lie in the wall"""
    parent = with_children(
        cylinder("Tube", (0, 0, 0), 5, 4, inner_radius=inner_radius), box("Bar", (0, 0, 0), (8, 0.5, 0.5))
    )
    world = with_children(box("World", (0, 0, 0), (20, 20, 20)), parent)
    assert validate_hierarchy(tree(world))["outside_parent"] == ([["Bar", "Tube"]] if outside else [])
