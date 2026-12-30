"""
Check geometry of a project for overlaps by testing random points:
zones and the world zone (SHIELD-HIT12A, FLUKA), or figures in the tree of figures (Geant4).
"""

import random
from dataclasses import replace
from itertools import combinations, product

from converter import solid_figures
from converter.common import rotate

Box = tuple[list[float], list[float]]  # lower and upper corner

# boxes overlapping by less than this [cm] are treated as touching
TOLERANCE = 1e-9


def _figure_axes(figure: solid_figures.SolidFigure) -> list[list[float]]:
    """Return axes of the figure as placed by the converter."""
    return [rotate(axis, figure.rotation) for axis in ([1, 0, 0], [0, 1, 0], [0, 0, 1])]


def _local_coordinates(point: list[float], figure: solid_figures.SolidFigure, axes: list[list[float]]) -> list[float]:
    """Return coordinates of the point in the frame of the figure, by projecting it on the figure axes."""
    offset = [point[i] - figure.position[i] for i in range(3)]
    return [sum(offset[i] * axis[i] for i in range(3)) for axis in axes]


def _contains(figure: solid_figures.SolidFigure, axes: list[list[float]], point: list[float]) -> bool:
    """Tell whether the point is inside the figure or on its surface."""
    x, y, z = _local_coordinates(point, figure, axes)
    if isinstance(figure, solid_figures.BoxFigure):
        return (
            abs(x) <= figure.x_edge_length / 2
            and abs(y) <= figure.y_edge_length / 2
            and abs(z) <= figure.z_edge_length / 2
        )
    if isinstance(figure, solid_figures.CylinderFigure):
        return figure.inner_radius**2 <= x * x + y * y <= figure.radius_bottom**2 and abs(z) <= figure.height / 2
    return x * x + y * y + z * z <= figure.radius**2


def _bounding_box(figure: solid_figures.SolidFigure, axes: list[list[float]]) -> Box:
    """Return the axis-aligned box around the figure."""
    if isinstance(figure, solid_figures.BoxFigure):
        half = (figure.x_edge_length / 2, figure.y_edge_length / 2, figure.z_edge_length / 2)
        extent = [sum(abs(axes[j][i]) * half[j] for j in range(3)) for i in range(3)]
    elif isinstance(figure, solid_figures.CylinderFigure):
        radius, half_height = figure.radius_bottom, figure.height / 2
        extent = [radius * (1 - axes[2][i] ** 2) ** 0.5 + half_height * abs(axes[2][i]) for i in range(3)]
    else:
        extent = [figure.radius] * 3
    return [figure.position[i] - extent[i] for i in range(3)], [figure.position[i] + extent[i] for i in range(3)]


def _intersect(a: Box, b: Box) -> Box | None:
    """Return the common part of two boxes, or None if they do not overlap."""
    low, high = [max(a[0][i], b[0][i]) for i in range(3)], [min(a[1][i], b[1][i]) for i in range(3)]
    return (low, high) if all(high[i] - low[i] > TOLERANCE for i in range(3)) else None


def _union(a: Box, b: Box) -> Box:
    """Return the box around both boxes."""
    return [min(a[0][i], b[0][i]) for i in range(3)], [max(a[1][i], b[1][i]) for i in range(3)]


def _zone_box(zone: dict, figures: dict) -> Box | None:
    """Return the box around the zone, or None if the zone takes no space."""
    # subtracted figures do not make a zone bigger
    result = None
    for row in zone["unionOperations"]:
        row_box = None
        for op in row:
            if op["mode"] != "subtraction":
                box = _bounding_box(*figures[op["objectUuid"]])
                row_box = box if row_box is None else _intersect(row_box, box)
                if row_box is None:
                    break
        if row_box is not None:
            result = row_box if result is None else _union(result, row_box)
    return result


def _in_zone(zone: dict, figures: dict, point: list[float]) -> bool:
    """Tell whether the point is inside the zone."""
    # a zone is a union of rows, each row is the first figure intersected and subtracted with the others
    return any(
        all(_contains(*figures[op["objectUuid"]], point) != (op["mode"] == "subtraction") for op in row)
        for row in zone["unionOperations"]
    )


def _crop_zone(zone: dict, boxes: dict, box: Box) -> dict:
    """Return the zone without subtracted figures that do not reach the box."""
    rows = []
    for row in zone["unionOperations"]:
        kept = []
        for op in row:
            reaches_box = _intersect(boxes[op["objectUuid"]], box) is not None
            if op["mode"] != "subtraction" or reaches_box:
                kept.append(op)
        rows.append(kept)
    return {**zone, "unionOperations": rows}


def _random_point(box: Box, rng: random.Random) -> list[float]:
    """Return a random point in the box."""
    low, high = box
    return [rng.uniform(low[i], high[i]) for i in range(3)]


def _find_overlaps(zones: list[tuple[dict, Box]], figures: dict, rng: random.Random, points: int) -> list[list[str]]:
    """Return names of pairs of zones sharing a part of space, testing points where their boxes overlap."""
    boxes = {uuid: _bounding_box(*figure) for uuid, figure in figures.items()}
    overlaps = []
    for (a, box_a), (b, box_b) in combinations(zones, 2):
        common = _intersect(box_a, box_b)
        if common is None:
            continue
        a, b = _crop_zone(a, boxes, common), _crop_zone(b, boxes, common)
        for _ in range(points):
            p = _random_point(common, rng)
            if _in_zone(a, figures, p) and _in_zone(b, figures, p):
                overlaps.append([a["name"], b["name"]])
                break
    return overlaps


def _find_outside(
    zones: list[tuple[dict, Box]],
    figures: dict,
    container: solid_figures.SolidFigure,
    rng: random.Random,
    points: int,
) -> list[str]:
    """
    Return names of zones sticking out of the container (the world zone or the parent figure),
    testing points in the box around each zone.
    """
    container_axes = _figure_axes(container)
    convex = not (isinstance(container, solid_figures.CylinderFigure) and container.inner_radius > 0)
    outside = []
    for zone, box in zones:
        # in a convex container a box with all corners in it lies in it as a whole
        if convex and all(_contains(container, container_axes, list(corner)) for corner in product(*zip(*box))):
            continue
        for _ in range(points):
            p = _random_point(box, rng)
            if _in_zone(zone, figures, p) and not _contains(container, container_axes, p):
                outside.append(zone["name"])
                break
    return outside


def validate_zones(editor_json: dict, points_per_check: int = 2000, seed: int = 0) -> dict:
    """
    Return names of overlapping zones and of zones sticking out of the world zone.
    Problems smaller than about 1 / points_per_check of the box where points are tested can be missed.
    """
    for zone in editor_json["zoneManager"]["zones"]:
        for row in zone["unionOperations"]:
            for op in row:
                if op["mode"] not in ("union", "intersection", "subtraction"):
                    raise ValueError(f"Unexpected CSG operation: {op['mode']}")

    figures = {}
    for figure_json in editor_json["figureManager"]["figures"]:
        figure = solid_figures.parse_figure(figure_json)
        figures[figure.uuid] = (figure, _figure_axes(figure))
    world = solid_figures.parse_figure(editor_json["zoneManager"]["worldZone"])

    # zones taking no space have no box and are left out
    zones = [(zone, _zone_box(zone, figures)) for zone in editor_json["zoneManager"]["zones"]]
    zones = [(zone, box) for zone, box in zones if box is not None]

    rng = random.Random(seed)
    return {
        "overlaps": _find_overlaps(zones, figures, rng, points_per_check),
        "outside_world": _find_outside(zones, figures, world, rng, points_per_check),
    }


def _parse_geant4_figure(figure_json: dict) -> solid_figures.SolidFigure:
    """Parse the figure with the inner radius of a cylinder, as Geant4 makes it a tube."""
    figure = solid_figures.parse_figure(figure_json)
    if isinstance(figure, solid_figures.CylinderFigure):
        figure.inner_radius = float(figure_json["geometryData"]["parameters"].get("innerRadius", 0))
    return figure


def validate_hierarchy(editor_json: dict, points_per_check: int = 2000, seed: int = 0) -> dict:
    """
    Return names of overlapping siblings and of figures sticking out of their parent (Geant4 placement rules).
    Children are checked in the frame of their parent, as their positions and rotations are relative to it.
    """
    rng = random.Random(seed)
    overlaps, outside_parent = [], []
    nodes = [editor_json["figureManager"]["figures"][0]]  # the world figure, root of the tree
    while nodes:
        node = nodes.pop()
        children = node.get("children", [])
        nodes.extend(children)

        # every child is checked as a zone made of this one figure
        figures, zones = {}, []
        for child in children:
            figure = _parse_geant4_figure(child)
            axes = _figure_axes(figure)
            figures[figure.uuid] = (figure, axes)
            zone = {"name": child["name"], "unionOperations": [[{"mode": "union", "objectUuid": figure.uuid}]]}
            zones.append((zone, _bounding_box(figure, axes)))
        parent = replace(_parse_geant4_figure(node), position=(0, 0, 0), rotation=(0, 0, 0))
        overlaps += _find_overlaps(zones, figures, rng, points_per_check)
        outside_parent += [
            [name, node["name"]] for name in _find_outside(zones, figures, parent, rng, points_per_check)
        ]
    return {"overlaps": overlaps, "outside_parent": outside_parent}
