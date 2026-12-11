import pandas as pd
from geopy.geocoders import Nominatim
from geopy.extra.rate_limiter import RateLimiter
from pathlib import Path

# Hospital name, address, closure year
hospital_data = [
    ("Bridgton Hospital", "10 Hospital Drive, Bridgton, ME", 2021),
    ("Northern Maine Medical Center", "194 East Main Street, Fort Kent, ME", 2023),
    ("St Mary's Regional", "93 Campus Avenue, Lewiston, ME", 2022),
    ("Rumford Community", "420 Franklin Street, Rumford, ME", 2023),
    ("York Hospital", "3 Loving Kindness Way, York, ME", 2023),
    ("MH Waldo", "118 Northport Avenue, Belfast, ME", 2025),
    ("Houlton Regional", "20 Hartford Street, Houlton, ME", 2025),
    ("Mt Desert Island", "10 Wayman Lane, Bar Harbor, ME", 2025),
    ("Northern Light Inland Hospital", "200 Kennedy Memorial Drive, Waterville, ME", 2025),
    ("MH Lincoln", "35 Miles Street, Damariscotta, ME", 2026),
    ("MH Franklin", "111 Franklin Health Commons, Farmington, ME", None),
    ("MH Stephens", "181 Main Street, Norway, ME", None),
    ("MH Mid Coast", "123 Medical Center Drive, Brunswick, ME", None),
    ("MH Pen Bay", "6 Glen Cove Drive, Rockport, ME", None),
    ("MH Maine Medical Center Biddeford", "1 Medical Center Drive, Biddeford, ME", None),
    ("MH Maine Medical Center Portland", "22 Bramhall Street, Portland, ME", None),
    ("Central Maine Medical", "300 Main Street, Lewiston, ME", None),
    ("Cary Medical Center", "163 Van Buren Road, Caribou, ME", None),
    ("Mayo Regional", "897 West Main Street, Dover-Foxcroft, ME", None),
    ("Redington-Fairview", "46 Fairview Avenue, Skowhegan, ME", None),
    ("Down East Community", "11 Hospital Drive, Machias, ME", None),
    ("MaineGeneral Alfond Center for Health", "35 Medical Center Parkway, Augusta, ME", None),
    ("Northern Light A.R. Gould", "140 Academy Street, Presque Isle, ME", None),
    ("Northern Light Mercy Hospital", "175 Fore River Parkway, Portland, ME", None),
    ("Northern Light Eastern Maine Medical Center", "489 State Street, Bangor, ME", None),
    ("Northern Light Maine Coast Hospital", "50 Union Street, Ellsworth, ME", None),
    ("Portsmouth Regional Hospital", "333 Borthwick Avenue, Portsmouth, NH 03801", None),
    ("Frisbie Memorial Hospital", "11 Whitehall Road, Rochester, NH 03867", 2022),
    ("Wentworth-Douglass Hospital", "789 Central Avenue, Dover, NH 03820", None),
    ("MaineHealth Memorial Hospital", "3073 White Mountain Highway, North Conway, NH 03860", None),
    ("Androscoggin Valley Hospital", "59 Page Hill Road, Berlin, NH 03570", None)
]

hospitals = pd.DataFrame(hospital_data, columns=['hospital', 'address', 'closure_year'])
hospitals['closure_year'] = hospitals.closure_year.astype('Int64')
hospitals['state'] = hospitals.address.str.extract(r', (ME|NH)(?: |$)')[0]
hospitals['address'] += ', USA'
geocode = RateLimiter(Nominatim(user_agent='maine_maternity_access_research', timeout=10).geocode, min_delay_seconds=1)
for i, row in hospitals.iterrows():
    location = geocode(row.address, country_codes='us')
    if location is None:
        raise RuntimeError(f'Address not found: {row.address}')
    hospitals.loc[i, ['latitude', 'longitude']] = [location.latitude, location.longitude]
data = Path(__file__).resolve().parent / 'data'
data.mkdir(exist_ok=True)
hospitals[['hospital','address','latitude','longitude','closure_year','state']].to_csv(data / 'hospital_coordinates.csv', index=False)
print(f'Saved {len(hospitals)} hospitals.')
