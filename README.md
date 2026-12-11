# Geographic Access to Maternity Care in Maine, 2019–2026

A geospatial analysis of the impact of inpatient birthing center closures on driving time, driving distance, and geographic access to maternity care across Maine.

## Key Findings

Between 2019 and 2026:

- Maine's inpatient birthing centers decreased from **26 to 16**.
- Mean minimum driving time increased from **37.27 to 44.74 minutes (20.0%)**.
- **135 of 427 ZIP areas** experienced increased minimum driving time.
- Approximately **295,143 residents (21.3% of the study population)** live in affected ZIP areas.
- The largest increase in minimum driving time was approximately **67 minutes**.

## Visualizations

![Hospital locations and closures](maps/figure_01_hospital_locations_closures.png)

![Annual access trends](maps/figure_02_annual_access_trends.png)

![Driving time comparison](maps/figure_03_driving_time_comparison.png)

![Increase in driving time](maps/figure_04_driving_time_increase.png)

## Methodology

Driving distances and travel times were calculated between 427 Maine ZIP areas and 31 historical inpatient birthing centers, including five neighboring New Hampshire facilities. Hospital availability was adjusted annually based on maternity service closure years.

The analysis uses a fixed December 2026 road network, representative ZCTA points, and 2024 population estimates. Results represent modeled geographic accessibility rather than individual patient travel times. Seven island-associated ZIP areas retain flagged road-snapping distances.

## Technical Skills

Python · Pandas · GeoPandas · Shapely · NumPy · Matplotlib · OSRM · OpenStreetMap · Docker

## Data Sources

- U.S. Census Bureau TIGER/Line geographic data
- OpenStreetMap road network data via Geofabrik
- Cubit Planning, 2024 American Community Survey population estimates
- Mills, Dora. 2025. “Maine’s Rural Maternity Crisis: A Policy Agenda.” Maine Policy Review 34 (2): 59–73 — historical maternity service closures and policy context.

## Repository

Five sequential Python scripts cover hospital data preparation, geographic processing, routing and quality control, accessibility analysis, and visualization.

The `data`, `results`, and `maps` directories contain selected supporting data, analytical outputs, and final figures. Large routing network files and third-party population inputs are excluded.

Python dependencies are listed in `requirements.txt`. Full routing reproduction requires a locally configured OSRM server and the original road network data.