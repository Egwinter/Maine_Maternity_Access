from pathlib import Path
import argparse
import pandas as pd
import requests
import geopandas as gpd

DATA_DIR = Path(__file__).resolve().parent / 'data'
OSRM_URL = 'http://localhost:5000'
SNAP_THRESHOLD = 1000
PROJECTED_CRS = 'EPSG:26919'
GEOGRAPHIC_CRS = 'EPSG:4326'

def read_points(name):
    return pd.read_csv(DATA_DIR / name, dtype={'zip_code': str})

def route(points, hospitals):
    records = []
    destinations = [f'{r.longitude},{r.latitude}' for r in hospitals.itertuples()]
    for start in range(0, len(points), 50):
        batch = points.iloc[start:start+50]
        origins = [f'{r.longitude},{r.latitude}' for r in batch.itertuples()]
        n = len(origins)
        response = requests.get(OSRM_URL + '/table/v1/driving/' + ';'.join(origins + destinations), params={
            'sources': ';'.join(map(str, range(n))),
            'destinations': ';'.join(map(str, range(n, n+len(destinations)))),
            'annotations': 'distance,duration'}, timeout=120)
        response.raise_for_status()
        data = response.json()
        if data['code'] != 'Ok':
            raise RuntimeError(data)
        for i, z in enumerate(batch.itertuples()):
            for j, h in enumerate(hospitals.itertuples()):
                d, t = data['distances'][i][j], data['durations'][i][j]
                records.append(dict(zip_code=z.zip_code, hospital=h.hospital,
                    driving_miles=d/1609.344 if d is not None else None,
                    driving_minutes=t/60 if t is not None else None,
                    route_found=d is not None and t is not None,
                    zip_snap_meters=data['sources'][i]['distance'],
                    hospital_snap_meters=data['destinations'][j]['distance']))
        print(f'Routed {start+n}/{len(points)} ZIP areas')
    return pd.DataFrame(records)

def rebuild_points(points, hospitals):
    # Optional: regenerate corrections using the merged ME/NH road extract.
    import osmium
    from shapely.geometry import Point
    from shapely.ops import nearest_points
    from shapely import wkb
    OSM_FILE = DATA_DIR / 'maine-nh.osm.pbf'
    MAX_NEW_SNAP, MAX_CANDIDATES = 25, 20
    matrix = route(points, hospitals)
    boundaries = gpd.read_file(DATA_DIR / 'maine_zip_boundaries.gpkg').to_crs(PROJECTED_CRS)
    boundaries['zip_code'] = boundaries.zip_code.astype(str).str.zfill(5)
    point_gdf = gpd.GeoDataFrame(points.copy(), geometry=gpd.points_from_xy(points.longitude, points.latitude), crs=GEOGRAPHIC_CRS).to_crs(PROJECTED_CRS)
    snaps = matrix.groupby('zip_code').zip_snap_meters.max()
    flagged = snaps[snaps > SNAP_THRESHOLD]
    flagged_zips = flagged.index.tolist()
    target_boundaries = boundaries[boundaries.zip_code.isin(flagged_zips)]
    if not flagged_zips:
        return points.copy()
    DRIVABLE_HIGHWAYS = {
        "motorway",
        "motorway_link",
        "trunk",
        "trunk_link",
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
        "unclassified",
        "residential",
        "living_street",
        "service"
    }

    RESTRICTED_ACCESS = {'no', 'private', 'agricultural', 'forestry'}

    target_geographic = target_boundaries.to_crs(GEOGRAPHIC_CRS)

    target_index = target_geographic.sindex

    factory = osmium.geom.WKBFactory()

    class RoadHandler(osmium.SimpleHandler):

        def __init__(self):
            super().__init__()
            self.roads = []

        def way(self, way):

            highway = way.tags.get("highway")

            if highway not in DRIVABLE_HIGHWAYS:
                return

            if way.tags.get("area") == "yes":
                return

            access = (
                way.tags.get("motorcar")
                or way.tags.get("motor_vehicle")
                or way.tags.get("vehicle")
                or way.tags.get("access")
            )

            if access in RESTRICTED_ACCESS:
                return

            try:
                geometry = wkb.loads(factory.create_linestring(way), hex=True)
            except Exception:
                return

            if geometry.is_empty:
                return

            matches = target_index.query(geometry, predicate='intersects')

            if len(matches) > 0:
                self.roads.append({'osm_id': way.id, 'highway': highway, 'geometry': geometry})

    print("\nExtracting candidate roads...", flush=True)

    handler = RoadHandler()

    handler.apply_file(str(OSM_FILE), locations=True, idx='flex_mem')

    if not handler.roads:
        raise RuntimeError("No candidate roads extracted.")

    roads = gpd.GeoDataFrame(handler.roads, crs=GEOGRAPHIC_CRS).to_crs(PROJECTED_CRS)

    print(f"Candidate roads extracted: {len(roads)}")

    session = requests.Session()

    hospital_coordinates = [f'{row.longitude},{row.latitude}' for row in hospitals.itertuples()]

    def to_lon_lat(point):

        geographic_point = gpd.GeoSeries([point], crs=PROJECTED_CRS).to_crs(GEOGRAPHIC_CRS).iloc[0]

        return geographic_point.x, geographic_point.y

    def verify_candidate(point, boundary):

        lon, lat = to_lon_lat(point)

        response = session.get(f'{OSRM_URL}/nearest/v1/driving/{lon},{lat}', params={'number': 1}, timeout=30)

        response.raise_for_status()
        data = response.json()

        if data.get("code") != "Ok":
            return None

        waypoint = data["waypoints"][0]

        if waypoint["distance"] > MAX_NEW_SNAP:
            return None

        snapped_lon, snapped_lat = waypoint["location"]

        snapped_point = gpd.GeoSeries([Point(snapped_lon, snapped_lat)], crs=GEOGRAPHIC_CRS).to_crs(PROJECTED_CRS).iloc[0]

        # The snapped road point must remain inside the ZIP
        if not boundary.covers(snapped_point):
            return None

        coordinates = [f'{snapped_lon},{snapped_lat}'] + hospital_coordinates

        response = session.get(
            f"{OSRM_URL}/table/v1/driving/"
            + ";".join(coordinates),
            params={
                "sources": "0",
                "destinations": ";".join(
                    str(i)
                    for i in range(1, len(coordinates))
                ),
                "annotations": "distance,duration"
            },
            timeout=120
        )

        response.raise_for_status()
        table = response.json()

        if table.get("code") != "Ok":
            return None

        # Verify that the table request also snaps inside the ZIP
        source = table["sources"][0]

        table_lon, table_lat = source["location"]

        table_point = gpd.GeoSeries([Point(table_lon, table_lat)], crs=GEOGRAPHIC_CRS).to_crs(PROJECTED_CRS).iloc[0]

        if not boundary.covers(table_point):
            return None

        if source["distance"] > MAX_NEW_SNAP:
            return None

        # Count hospitals reachable from the adjusted point
        reachable = sum(
            distance is not None
            and duration is not None
            for distance, duration in zip(
                table["distances"][0],
                table["durations"][0]
            )
        )

        if reachable == 0:
            return None

        return {
            "longitude": snapped_lon,
            "latitude": snapped_lat,
            "new_snap_meters": source["distance"],
            "reachable_hospitals": reachable,
            "geometry": snapped_point
        }

    adjustments = []

    for number, zip_code in enumerate(flagged_zips, 1):

        print(f'\nProcessing {number}/{len(flagged_zips)}: {zip_code}', flush=True)

        original_row = point_gdf[point_gdf['zip_code'] == zip_code].iloc[0]

        original_point = original_row.geometry

        boundary = target_boundaries[target_boundaries['zip_code'] == zip_code].geometry.union_all()

        record = {
            "zip_code": zip_code,
            "original_latitude": original_row.latitude,
            "original_longitude": original_row.longitude,
            "original_snap_meters": flagged.loc[zip_code],
            "adjusted_latitude": original_row.latitude,
            "adjusted_longitude": original_row.longitude,
            "new_snap_meters": None,
            "relocation_meters": 0,
            "reachable_hospitals": None,
            "status": "manual_review"
        }

        road_indices = roads.sindex.query(boundary, predicate='intersects')

        candidates = []

        for index in road_indices:

            road = roads.geometry.iloc[index]

            clipped_road = road.intersection(boundary)

            if clipped_road.is_empty:
                continue

            if clipped_road.length == 0:
                continue

            candidate = nearest_points(original_point, clipped_road)[1]

            distance = original_point.distance(candidate)

            candidates.append((distance, candidate))

        candidates.sort(key=lambda item: item[0])

        if not candidates:

            record["status"] = "no_candidate_roads"

            print("No candidate roads inside ZIP boundary.")

            adjustments.append(record)
            continue

        # Try nearby candidate roads in distance order
        for distance, candidate in candidates[:MAX_CANDIDATES]:

            verified = verify_candidate(candidate, boundary)

            if verified is None:
                continue

            record.update({
                "adjusted_latitude": verified["latitude"],
                "adjusted_longitude": verified["longitude"],
                "new_snap_meters": verified["new_snap_meters"],
                "relocation_meters": original_point.distance(
                    verified["geometry"]
                ),
                "reachable_hospitals": verified[
                    "reachable_hospitals"
                ],
                "status": "adjusted"
            })

            print(f"Adjusted point by {record['relocation_meters']:.1f} meters")

            print(f"New snapping distance: {record['new_snap_meters']:.2f} meters")

            print(f"Reachable hospitals: {record['reachable_hospitals']}")

            break

        if record["status"] != "adjusted":
            print("No verified replacement. Manual review needed.")

        adjustments.append(record)

    adjustments_df = pd.DataFrame(adjustments)

    adjustments_df.to_csv(DATA_DIR / 'zip_point_adjustments.csv', index=False)

    adjusted_points = points.copy()

    for row in adjustments_df.itertuples():

        if row.status != "adjusted":
            continue

        mask = adjusted_points["zip_code"] == row.zip_code

        adjusted_points.loc[mask, 'latitude'] = row.adjusted_latitude

        adjusted_points.loc[mask, 'longitude'] = row.adjusted_longitude

    adjusted_points.to_csv(DATA_DIR / 'zip_code_points_adjusted.csv', index=False)

    adjusted_gdf = gpd.GeoDataFrame(
        adjusted_points,
        geometry=gpd.points_from_xy(
            adjusted_points.longitude,
            adjusted_points.latitude
        ),
        crs=GEOGRAPHIC_CRS
    ).to_crs(PROJECTED_CRS)

    adjusted_gdf.to_file(DATA_DIR / 'maine_zip_points_adjusted.gpkg', driver='GPKG')

    return adjusted_points

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rebuild-snapping', action='store_true', help='Recompute point corrections instead of using reviewed points.')
    args = parser.parse_args()
    points = read_points('zip_code_points.csv')
    hospitals = pd.read_csv(DATA_DIR / 'hospital_coordinates.csv')
    if args.rebuild_snapping:
        points = rebuild_points(points, hospitals)
    else:
        points = read_points('zip_code_points_adjusted.csv')
    if len(points) != 427 or len(hospitals) != 31 or points.zip_code.duplicated().any() or hospitals.hospital.duplicated().any():
        raise RuntimeError('Unexpected input counts or duplicate identifiers.')
    for frame in (points, hospitals):
        if frame[['latitude','longitude']].isna().any().any():
            raise RuntimeError('Missing coordinates.')
    matrix = route(points, hospitals)
    flagged = matrix[(~matrix.route_found) | (matrix.zip_snap_meters > 1000) |
                     (matrix.hospital_snap_meters > 250) | (matrix.driving_miles == 0) |
                     (matrix.driving_minutes == 0)]
    flagged.to_csv(DATA_DIR / 'flagged_routes.csv', index=False)
    if len(matrix) != 427*31 or matrix.duplicated(['zip_code','hospital']).any() or not matrix.route_found.all() or matrix[['driving_miles','driving_minutes']].isna().any().any():
        raise RuntimeError('Incomplete routing matrix; inspect flagged_routes.csv.')
    matrix.to_csv(DATA_DIR / 'driving_distance_matrix.csv', index=False)
    print(f'Saved {len(matrix)} routes; {len(flagged)} flagged records.')

if __name__ == '__main__':
    main()
