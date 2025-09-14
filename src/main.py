import os
from string import ascii_lowercase
from typing import Dict, List, Tuple, Optional
from qgis.core import QgsVectorLayer, QgsFeature, edit


POINT_DISTANCE: float = 1.0 # this is maximum distance from a stream for a point to be treated as “on the stream”
SCRIPT_DIR = os.path.dirname(__file__)
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)
DATA_DIR = os.path.join(PROJECT_DIR, "data")
GPKG_PATH = os.path.join(DATA_DIR, "zadanie2.gpkg")
POINTS_LAYER_NAME: str = "punkty"
STREAMS_LAYER_NAME: str = "cieki"


def load_layer_from_gpkg(gpkg_path: str, layer_name: str) -> QgsVectorLayer:
    """
    Loads a vector layer from a GeoPackage file.

    Args:
        gpkg_path (str): Path to the GeoPackage file.
        layer_name (str): Name of the layer inside the GeoPackage.

    Returns:
        QgsVectorLayer: Loaded vector layer.

    Raises:
        ValueError: If the layer cannot be loaded.
    """
    uri: str = f"{gpkg_path}|layername={layer_name}"
    layer: QgsVectorLayer = QgsVectorLayer(uri, layer_name, "ogr")
    if not layer.isValid():
        raise ValueError(f"Failed to load layer '{layer_name}' from '{gpkg_path}'")
    return layer


def assign_numbers(points_list: List[Tuple[QgsFeature, float]]) -> Dict[int, str]:
    """
        Assign sequential numbers to points along a stream.

        Rules:
            - Preserve old numbers if they exist.
            - If no old numbers exist, assign 1P, 2P, ...
            - Points before the first old number: sequential or with 'nowy' suffix.
            - Points between old numbers: add letters.
            - Points after the last old number: continue incrementing.

        Args:
            points_list (List[Tuple[QgsFeature, float]]): List of tuples (point feature, distance along stream).

        Returns:
            Dict[int, str]: Mapping of feature ID to assigned number string.
        """
    points_list.sort(key=lambda x: x[1])
    assigned_numbers: Dict[int, str] = {}
    total_points = len(points_list)
    old_number_indices = [i for i, (point_feat, _) in enumerate(points_list) if point_feat["numer-stary"]]

    if not old_number_indices:
        for i, (point_feat, _) in enumerate(points_list):
            assigned_numbers[point_feat.id()] = f"{i + 1}P"
        return assigned_numbers

    first_old_idx = old_number_indices[0]
    first_old_feat = points_list[first_old_idx][0]
    try:
        first_old_number = int("".join(filter(str.isdigit, first_old_feat["numer-stary"])))
    except (TypeError, ValueError):
        first_old_number = None

    if first_old_idx > 0:
        seq_length = first_old_idx
        if first_old_number is None or seq_length < first_old_number:
            for i in range(seq_length):
                assigned_numbers[points_list[i][0].id()] = f"{i + 1}P"
        else:
            for i in range(seq_length):
                assigned_numbers[points_list[i][0].id()] = f"{i + 1}Pnowy"

    assigned_numbers[first_old_feat.id()] = first_old_feat["numer-stary"]
    try:
        last_number = int("".join(filter(str.isdigit, first_old_feat["numer-stary"])))
    except (TypeError, ValueError):
        last_number = 0

    i = first_old_idx + 1
    last_letter_idx: Optional[int] = None

    while i < total_points:
        point_feat, _ = points_list[i]
        if point_feat["numer-stary"]:
            assigned_numbers[point_feat.id()] = point_feat["numer-stary"]
            try:
                last_number = int("".join(filter(str.isdigit, point_feat["numer-stary"])))
            except (TypeError, ValueError):
                last_number = 0
            last_letter_idx = None
        else:
            next_old_idx = next(
                (j for j in range(i + 1, total_points) if points_list[j][0]["numer-stary"]),
                None
            )
            if next_old_idx is not None:
                last_letter_idx = 0 if last_letter_idx is None else last_letter_idx + 1
                letter = chr(97 + (last_letter_idx % 26))
                assigned_numbers[point_feat.id()] = f"{last_number}P{letter}"
            else:
                last_number += 1
                assigned_numbers[point_feat.id()] = f"{last_number}P"
        i += 1

    return assigned_numbers


points_layer: QgsVectorLayer = load_layer_from_gpkg(GPKG_PATH, POINTS_LAYER_NAME)
streams_layer: QgsVectorLayer = load_layer_from_gpkg(GPKG_PATH, STREAMS_LAYER_NAME)


"""
Group points by the closest stream within the defined POINT_DISTANCE.
"""
points_grouped_by_stream: Dict[str, List[Tuple[QgsFeature, float]]] = {}
for point in points_layer.getFeatures():
    point_geom = point.geometry()
    closest_stream: Optional[QgsFeature] = None
    min_distance: Optional[float] = None

    for stream in streams_layer.getFeatures():
        distance = point_geom.distance(stream.geometry())
        if min_distance is None or distance < min_distance:
            min_distance = distance
            closest_stream = stream

    if min_distance is not None and min_distance <= POINT_DISTANCE and closest_stream:
        stream_id = closest_stream["oznaczenie"]
        distance_along = closest_stream.geometry().lineLocatePoint(point_geom)
        points_grouped_by_stream.setdefault(stream_id, []).append((point, distance_along))


"""
Assign sequential numbers to points for each stream.
"""
assigned_numbers_dict: Dict[int, str] = {}
for stream_id, points in points_grouped_by_stream.items():
    numbers = assign_numbers(points)
    assigned_numbers_dict.update(numbers)


"""
Update the 'numer-nowy' field in the points layer with assigned numbers.
"""
new_number_idx = points_layer.fields().indexFromName("numer-nowy")
with edit(points_layer):
    for point_feat in points_layer.getFeatures():
        if point_feat.id() in assigned_numbers_dict:
            points_layer.changeAttributeValue(point_feat.id(), new_number_idx, assigned_numbers_dict[point_feat.id()])
