from pathlib import Path
import geopandas as gpd

DATA = Path(__file__).resolve().parent / 'data'
DATA.mkdir(exist_ok=True)
CRS = 'EPSG:26919'
BASE = 'https://www2.census.gov/geo/tiger/TIGER2026'
states = gpd.read_file(f'{BASE}/STATE/tl_2026_us_state.zip').to_crs(CRS)
maine = states[states.NAME == 'Maine']
maine.to_file(DATA / 'maine_boundary.gpkg', driver='GPKG')
zips = gpd.read_file(f'{BASE}/ZCTA520/tl_2026_us_zcta520.zip', bbox=tuple(maine.to_crs('EPSG:4269').total_bounds)).to_crs(CRS)
# Keep complete ZCTAs with positive-area overlap, not clipped polygons.
zips = zips[zips.geometry.intersection(maine.geometry.union_all()).area > 0].copy()
zips['zip_code'] = zips.ZCTA5CE20.astype(str).str.zfill(5)
zips = zips[['zip_code','geometry']]
if len(zips) != 427 or zips.zip_code.duplicated().any():
    raise RuntimeError('Unexpected ZIP geography.')
zips.to_file(DATA / 'maine_zip_boundaries.gpkg', driver='GPKG')
points = zips.copy()
points.geometry = zips.geometry.representative_point()
points = points.to_crs('EPSG:4326')
points['latitude'], points['longitude'] = points.geometry.y, points.geometry.x
points.to_file(DATA / 'maine_zip_points.gpkg', driver='GPKG')
points[['zip_code','latitude','longitude']].sort_values('zip_code').to_csv(DATA / 'zip_code_points.csv', index=False)
print(f'Saved {len(points)} ZIP areas and representative points.')
