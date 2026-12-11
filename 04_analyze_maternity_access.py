from pathlib import Path
import pandas as pd

DATA_DIR = Path(__file__).resolve().parent / 'data'
RESULTS_DIR = DATA_DIR.parent / 'results'
RESULTS_DIR.mkdir(exist_ok=True)
START_YEAR, END_YEAR = 2019, 2026
YEARS = range(START_YEAR, END_YEAR + 1)
TOLERANCE = THRESHOLD = 1e-6
POPULATION_YEAR = 2024
hospitals = pd.read_csv(DATA_DIR / 'hospital_coordinates.csv')
hospitals['closure_year'] = pd.to_numeric(hospitals.closure_year, errors='raise')
distances = pd.read_csv(DATA_DIR / 'driving_distance_matrix.csv', dtype={'zip_code': str})
distances['zip_code'] = distances.zip_code.str.zfill(5)
distances = distances[distances.route_found.astype(str).str.strip().str.lower().eq('true')]
if distances.zip_code.nunique() != 427 or distances.duplicated(['zip_code','hospital']).any():
    raise RuntimeError('Invalid routing matrix.')

def analyze(primary, secondary, hospital_column):
    frames = []
    for year in YEARS:
        available = hospitals[hospitals.closure_year.isna() | (hospitals.closure_year > year)]
        selected = distances[distances.hospital.isin(available.hospital)].sort_values(['zip_code',primary,secondary,'hospital']).drop_duplicates('zip_code').copy()
        if len(selected) != 427:
            raise RuntimeError(f'Missing ZIP results for {year}')
        selected['year'] = year
        selected['available_hospitals'] = len(available)
        selected['snap_flag'] = selected.zip_snap_meters > 1000
        frames.append(selected.rename(columns={'hospital': hospital_column}))
    annual = pd.concat(frames, ignore_index=True)[['zip_code','year',hospital_column,primary,secondary,'available_hospitals','zip_snap_meters','hospital_snap_meters','snap_flag']].sort_values(['zip_code','year']).reset_index(drop=True)
    grouped = annual.groupby('zip_code')
    annual['previous_hospital'] = grouped[hospital_column].shift()
    annual['hospital_changed'] = (annual[hospital_column] != annual.previous_hospital).astype('boolean')
    annual.loc[annual.year == START_YEAR,'hospital_changed'] = pd.NA
    for unit in ('miles','minutes') if primary == 'driving_miles' else ('minutes','miles'):
        annual[f'annual_{unit}_change'] = grouped[f'driving_{unit}'].diff()
        annual[f'baseline_{unit}'] = grouped[f'driving_{unit}'].transform('first')
        annual[f'{unit}_change_since_2019'] = annual[f'driving_{unit}'] - annual[f'baseline_{unit}']
    if (annual[f'annual_{primary.removeprefix("driving_")}_change'] < -TOLERANCE).any():
        raise RuntimeError('Unexpected decrease in minimum access metric.')
    units = ['miles', 'minutes'] if primary == 'driving_miles' else ['minutes', 'miles']
    columns = [c for c in annual.columns if not c.startswith(('annual_', 'baseline_')) and not c.endswith('_change_since_2019')]
    columns += [f'annual_{u}_change' for u in units] + [f'baseline_{u}' for u in units] + [f'{u}_change_since_2019' for u in units]
    return annual[columns]

annual = analyze('driving_miles','driving_minutes','nearest_hospital')
#annual zip results
annual.to_csv(RESULTS_DIR / 'annual_maternity_access.csv', index=False)

# annual summary
summary = annual.groupby("year").agg(
    zip_codes=("zip_code", "nunique"),
    available_hospitals=("available_hospitals", "first"),

    mean_driving_miles=("driving_miles", "mean"),
    median_driving_miles=("driving_miles", "median"),
    min_driving_miles=("driving_miles", "min"),
    max_driving_miles=("driving_miles", "max"),

    mean_driving_minutes=("driving_minutes", "mean"),
    median_driving_minutes=("driving_minutes", "median"),
    min_driving_minutes=("driving_minutes", "min"),
    max_driving_minutes=("driving_minutes", "max"),

    mean_miles_change_since_2019=(
        "miles_change_since_2019", "mean"
    ),

    mean_minutes_change_since_2019=(
        "minutes_change_since_2019", "mean"
    ),

    zip_codes_with_increased_distance=(
        "miles_change_since_2019",
        lambda x: (x > 0.000001).sum()
    ),

    zip_codes_with_hospital_change=(
        "hospital_changed",
        lambda x: x.sum(min_count=1)
    ),

    flagged_zip_codes=("snap_flag", "sum")

).reset_index()

summary.to_csv(RESULTS_DIR / 'annual_statewide_summary.csv', index=False)

#change from 2019 to 2026
change = annual[
    annual["year"] == 2019
][
    [
        "zip_code",
        "nearest_hospital",
        "driving_miles",
        "driving_minutes"
    ]
].merge(
    annual[
        annual["year"] == 2026
    ][
        [
            "zip_code",
            "nearest_hospital",
            "driving_miles",
            "driving_minutes",
            "snap_flag"
        ]
    ],
    on="zip_code",
    suffixes=("_2019", "_2026"),
    validate="one_to_one"
)

change['miles_change'] = change['driving_miles_2026'] - change['driving_miles_2019']

change['minutes_change'] = change['driving_minutes_2026'] - change['driving_minutes_2019']

change['percent_miles_change'] = change['miles_change'] / change['driving_miles_2019'] * 100

change['hospital_changed'] = change['nearest_hospital_2019'] != change['nearest_hospital_2026']

change = change.sort_values('miles_change', ascending=False)

change.to_csv(RESULTS_DIR / 'access_change_2019_2026.csv', index=False)

distance_based = annual.copy()
annual = analyze('driving_minutes','driving_miles','quickest_hospital')
distance_based = distance_based[
    [
        "zip_code",
        "year",
        "nearest_hospital",
        "driving_minutes",
        "driving_miles"
    ]
].rename(
    columns={
        "driving_minutes": "nearest_hospital_minutes",
        "driving_miles": "nearest_hospital_miles"
    }
)

annual = annual.merge(distance_based, on=['zip_code', 'year'], how='left', validate='one_to_one')

annual['different_hospital'] = annual['quickest_hospital'] != annual['nearest_hospital']

annual['minutes_saved'] = annual['nearest_hospital_minutes'] - annual['driving_minutes']

annual['additional_miles'] = annual['driving_miles'] - annual['nearest_hospital_miles']

# 8. Quality control

expected_records = 427 * len(YEARS)

if len(annual) != expected_records:
    raise RuntimeError("Unexpected record count.")

if annual.duplicated(["zip_code", "year"]).any():
    raise RuntimeError("Duplicate ZIP-year records.")

required_columns = [
    "driving_minutes",
    "driving_miles",
    "nearest_hospital",
    "nearest_hospital_minutes",
    "nearest_hospital_miles"
]

if annual[required_columns].isna().any().any():
    raise RuntimeError("Missing analysis values.")

unexpected_decreases = (annual['annual_minutes_change'] < -TOLERANCE).sum()

if unexpected_decreases > 0:
    raise RuntimeError(
        "Unexpected decreases in minimum driving time."
    )

if (annual["minutes_saved"] < -TOLERANCE).any():
    raise RuntimeError(
        "Quickest hospital is slower than nearest hospital."
    )

if (annual["additional_miles"] < -TOLERANCE).any():
    raise RuntimeError(
        "Quickest hospital has fewer miles than "
        "the minimum-distance hospital."
    )

# 9. Save annual ZIP-level results

annual.to_csv(RESULTS_DIR / 'annual_minimum_driving_time.csv', index=False)

# 10. Calculate annual statewide summary

summary = annual.groupby("year").agg(

    zip_codes=(
        "zip_code",
        "nunique"
    ),

    available_hospitals=(
        "available_hospitals",
        "first"
    ),

    mean_driving_minutes=(
        "driving_minutes",
        "mean"
    ),

    median_driving_minutes=(
        "driving_minutes",
        "median"
    ),

    min_driving_minutes=(
        "driving_minutes",
        "min"
    ),

    max_driving_minutes=(
        "driving_minutes",
        "max"
    ),

    mean_driving_miles=(
        "driving_miles",
        "mean"
    ),

    mean_minutes_change_since_2019=(
        "minutes_change_since_2019",
        "mean"
    ),

    zip_codes_with_increased_time=(
        "minutes_change_since_2019",
        lambda x: (x > TOLERANCE).sum()
    ),

    zip_codes_with_hospital_change=(
        "hospital_changed",
        lambda x: x.sum(min_count=1)
    ),

    zip_codes_with_different_hospital=(
        "different_hospital",
        "sum"
    ),

    mean_minutes_saved=(
        "minutes_saved",
        "mean"
    ),

    flagged_zip_codes=(
        "snap_flag",
        "sum"
    )

).reset_index()

summary.to_csv(RESULTS_DIR / 'annual_minimum_time_summary.csv', index=False)

# 11. Calculate total change from 2019 to 2026

change = annual[
    annual["year"] == START_YEAR
][
    [
        "zip_code",
        "quickest_hospital",
        "driving_minutes",
        "driving_miles"
    ]
].merge(
    annual[
        annual["year"] == END_YEAR
    ][
        [
            "zip_code",
            "quickest_hospital",
            "driving_minutes",
            "driving_miles",
            "snap_flag"
        ]
    ],
    on="zip_code",
    suffixes=("_2019", "_2026"),
    validate="one_to_one"
)

change['minutes_change'] = change['driving_minutes_2026'] - change['driving_minutes_2019']

change['miles_change'] = change['driving_miles_2026'] - change['driving_miles_2019']

change['percent_minutes_change'] = change['minutes_change'] / change['driving_minutes_2019'] * 100

change['hospital_changed'] = change['quickest_hospital_2019'] != change['quickest_hospital_2026']

change = change.sort_values('minutes_change', ascending=False)

change.to_csv(RESULTS_DIR / 'minimum_time_change_2019_2026.csv', index=False)

population = pd.read_excel(
    DATA_DIR / "zip_population_2024.xlsx",
    sheet_name="2024AmericanCommunitySurvey",
    header=4,
    dtype={"name": str}
)

# Retain ZIP code rows only.
# This excludes the statewide Maine total.

population = population[population['name'].str.fullmatch('\\d{5}', na=False)].copy()

population = population[
    ["name", "population", "most_current_pop_year"]
].rename(columns={
    "name": "zip_code",
    "population": "population_2024"
})

population['population_2024'] = pd.to_numeric(population['population_2024'], errors='raise')

# Validate population data

if population["zip_code"].duplicated().any():
    raise RuntimeError("Duplicate population ZIP codes.")

if population["population_2024"].isna().any():
    raise RuntimeError("Missing population values.")

if (population["population_2024"] < 0).any():
    raise RuntimeError("Negative population values.")

if not population["most_current_pop_year"].eq(
    POPULATION_YEAR
).all():
    raise RuntimeError("Unexpected population year.")

population = population[['zip_code', 'population_2024']]

print("\n--- POPULATION DATA ---")
print(f"ZIP codes: {len(population)}")
print(f"Total population: {population['population_2024'].sum():,}")

# 4. Validate ZIP code matches

analysis_zips = set(annual["zip_code"])
population_zips = set(population["zip_code"])

missing_zips = analysis_zips - population_zips
extra_zips = population_zips - analysis_zips

print("\n--- ZIP CODE MATCHING ---")
print(f"Analysis ZIP codes: {len(analysis_zips)}")
print(f"Population ZIP codes: {len(population_zips)}")
print(f"Missing population ZIP codes: {len(missing_zips)}")
print(f"Extra population ZIP codes: {len(extra_zips)}")

if missing_zips or extra_zips:
    print("Missing ZIP codes:", sorted(missing_zips))
    print("Extra ZIP codes:", sorted(extra_zips))
    raise RuntimeError("ZIP code datasets do not match.")

annual = annual.merge(population, on='zip_code', how='left', validate='many_to_one')

if annual.duplicated(["zip_code", "year"]).any():
    raise RuntimeError("Duplicate ZIP-year records.")

if set(annual["year"]) != set(
    range(START_YEAR, END_YEAR + 1)
):
    raise RuntimeError("Unexpected study years.")

for year in range(START_YEAR, END_YEAR + 1):

    year_zips = set(annual.loc[annual['year'] == year, 'zip_code'])

    if year_zips != analysis_zips:
        raise RuntimeError(
            f"Unexpected ZIP codes for {year}."
        )

if annual["minutes_change_since_2019"].isna().any():
    raise RuntimeError("Missing driving time changes.")

# 5. Identify affected ZIP areas

annual['affected'] = annual['minutes_change_since_2019'] > THRESHOLD

annual['affected_population'] = annual['population_2024'].where(annual['affected'], 0)

# 6. Calculate annual population impact

summary = annual.groupby("year").agg(
    total_zip_codes=("zip_code", "nunique"),
    affected_zip_codes=("affected", "sum"),
    total_population=("population_2024", "sum"),
    affected_population=("affected_population", "sum")
).reset_index()

summary['percent_zip_codes_affected'] = summary['affected_zip_codes'] / summary['total_zip_codes'] * 100

summary['percent_population_affected'] = summary['affected_population'] / summary['total_population'] * 100

# 7. Save results

population.to_csv(DATA_DIR / 'zip_population_2024.csv', index=False)

annual.to_csv(RESULTS_DIR / 'annual_access_with_population.csv', index=False)

summary.to_csv(RESULTS_DIR / 'annual_affected_population.csv', index=False)

# 8. Print results

print("\n--- ANNUAL POPULATION IMPACT ---")
print(summary.round(2).to_string(index=False))

print("\nPopulation analysis complete!")
