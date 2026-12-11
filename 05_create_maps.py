from pathlib import Path

import geopandas as gpd
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.cm import ScalarMappable

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
RESULTS = ROOT / 'results'
MAPS = ROOT / 'maps'
MAPS.mkdir(exist_ok=True)
YEARS = list(range(2019, 2027))
CRS = 'EPSG:26919'
GRAY, MAUVE, PLUM, DEEP = '#E6E5E1', '#CFAFBE', '#693647', '#472039'
def font(family, size, weight='normal'):
    return fm.FontProperties(family=family, size=size, weight=weight)

TITLE = font('DejaVu Sans', 24, 'bold')
SUBTITLE = font('DejaVu Sans', 12)
BODY = font('DejaVu Sans', 10, 'light')
SMALL = font('DejaVu Sans', 8, 'light')
YEAR_FONT = font('DejaVu Sans', 9)

plt.rcParams.update({
    'font.family': BODY.get_family(),
    'font.weight': 'light',
    'font.size': 10,
    'text.color': DEEP,
    'axes.labelcolor': DEEP,
    'axes.titlecolor': DEEP,
    'xtick.color': DEEP,
    'ytick.color': DEEP,
    'legend.labelcolor': DEEP,
    'figure.facecolor': 'white',
    'axes.facecolor': 'white',
    'savefig.facecolor': 'white'
})

maine = gpd.read_file(DATA / 'maine_boundary.gpkg').to_crs(CRS)
zips = gpd.read_file(DATA / 'maine_zip_boundaries.gpkg').to_crs(CRS)
maine.geometry = maine.geometry.make_valid()
zips.geometry = zips.geometry.make_valid().intersection(maine.geometry.union_all())
zips['zip_code'] = zips['zip_code'].astype(str).str.zfill(5)
if len(zips) != 427 or zips.zip_code.duplicated().any() or zips.geometry.is_empty.any():
    raise RuntimeError('Invalid ZIP boundaries after clipping.')

def read_zips(name):
    df = pd.read_csv(RESULTS / name, dtype={'zip_code': str})
    df['zip_code'] = df['zip_code'].str.zfill(5)
    return df

annual = read_zips('annual_minimum_driving_time.csv')
change = read_zips('minimum_time_change_2019_2026.csv')
summary = pd.read_csv(RESULTS / 'annual_minimum_time_summary.csv').sort_values('year')
expected = set(zips.zip_code)
if set(annual.year) != set(YEARS) or annual.duplicated(['zip_code','year']).any():
    raise RuntimeError('Invalid annual ZIP-year records.')
for year in YEARS:
    if set(annual.loc[annual.year == year, 'zip_code']) != expected:
        raise RuntimeError(f'ZIP mismatch in {year}.')
if change.zip_code.duplicated().any() or set(change.zip_code) != expected:
    raise RuntimeError('Invalid change records.')
if not np.isfinite(annual.driving_minutes).all() or (annual.driving_minutes < 0).any():
    raise RuntimeError('Invalid driving times.')
if not np.isfinite(change.minutes_change).all() or (change.minutes_change < -1e-6).any():
    raise RuntimeError('Invalid time changes.')
if list(summary.year) != YEARS or not np.isfinite(summary[['mean_driving_minutes','median_driving_minutes']]).all().all():
    raise RuntimeError('Invalid annual summary.')

h = pd.read_csv(DATA / 'hospital_coordinates.csv')
h['closure_year'] = pd.to_numeric(h.closure_year, errors='raise')
if len(h) != 31 or h.hospital.duplicated().any() or h[['longitude','latitude']].isna().any().any():
    raise RuntimeError('Expected 31 unique geocoded hospitals.')
h = gpd.GeoDataFrame(h, geometry=gpd.points_from_xy(h.longitude,h.latitude), crs='EPSG:4326').to_crs(CRS)

def available(year):
    return h[h.closure_year.isna() | (h.closure_year > year)]

closed = h[h.closure_year.notna() & (h.closure_year <= 2026)]

# Optional NH outline for geographic context; never shade NH as Maine ZCTAs.
nh_path = DATA / 'new_hampshire_boundary.gpkg'
nh = gpd.read_file(nh_path).to_crs(CRS) if nh_path.exists() else None

def save(fig, name):
    fig.savefig(MAPS / name, dpi=300, facecolor='white')
    plt.close(fig)
    print(f'Saved: {name}')

def heading(fig, title, subtitle):
    fig.text(.5,.965,title,ha='center',va='top',fontproperties=TITLE,color=DEEP)
    fig.text(.5,.885,subtitle.upper(),ha='center',va='top',fontproperties=SUBTITLE,color=DEEP)

def map_canvas(title, subtitle, include_nh=False):
    fig = plt.figure(figsize=(10,11))
    ax = fig.add_axes([.045,.12,.69,.73])
    heading(fig,title,subtitle)
    bounds = np.array([maine.total_bounds, h.total_bounds]) if include_nh else np.array([maine.total_bounds])
    xmin,ymin = bounds[:,:2].min(axis=0)
    xmax,ymax = bounds[:,2:].max(axis=0)
    ax.set_xlim(xmin-18000,xmax+18000)
    ax.set_ylim(ymin-18000,ymax+18000)
    ax.set_aspect('equal')
    ax.set_axis_off()
    return fig,ax

def outline(ax, include_nh=False):
    if include_nh and nh is not None:
        nh.boundary.plot(ax=ax,color='#AAA5A7',linewidth=.6,zorder=2,aspect=None)
    maine.boundary.plot(ax=ax,color=PLUM,linewidth=.7,zorder=3,aspect=None)

def markers(ax, hospitals, is_closed=False, size=38):
    if hospitals.empty:
        return
    ax.scatter(hospitals.geometry.x,hospitals.geometry.y,s=size,
               marker='X' if is_closed else 'o',c=DEEP if is_closed else MAUVE,
               edgecolors='white' if is_closed else PLUM,linewidths=.65,zorder=5)

def marker_key(is_closed=False,label=None):
    return Line2D([],[],linestyle='none',marker='X' if is_closed else 'o',
                  markerfacecolor=DEEP if is_closed else MAUVE,
                  markeredgecolor='white' if is_closed else PLUM,markersize=8,
                  label=label or ('Closed center' if is_closed else 'Operational center'))

def no_coverage():
    return Patch(facecolor='white',edgecolor='#999999',linewidth=.5,label='No Maine ZCTA coverage')

def legend(fig, handles, title=None):
    leg=fig.legend(handles=handles,title=title,loc='upper left',bbox_to_anchor=(.735,.83),
                   frameon=False,prop=BODY,borderaxespad=0,labelspacing=.85)
    leg.get_title().set_fontproperties(SUBTITLE)
    leg.get_title().set_color(DEEP)

def scale_bar(fig, ax):
    # Convert 50 km in map coordinates to figure coordinates after aspect adjustment.
    fig.canvas.draw()
    p=ax.transData.transform([(0,0),(50000,0)])
    width=(p[1,0]-p[0,0])/fig.bbox.width
    x,y=.94-width,.13
    fig.add_artist(Line2D([x,x+width],[y,y],transform=fig.transFigure,color=DEEP,linewidth=1.6))
    for end in (x,x+width):
        fig.add_artist(Line2D([end,end],[y-.004,y+.004],transform=fig.transFigure,color=DEEP,linewidth=1))
    fig.text(x+width/2,y+.012,'50 km',ha='center',fontproperties=SMALL)

def note(fig, text):
    fig.text(.05,.055,text,ha='left',va='bottom',fontproperties=SMALL,color=DEEP,linespacing=1.5)

# Figure 1: all 31 historical facilities, including selected NH locations.
fig,ax=map_canvas('INPATIENT BIRTHING CENTERS\nMAINE & NEIGHBORING NEW HAMPSHIRE','Locations and closures, 2019–2026',True)
zips.plot(ax=ax,color=GRAY,edgecolor='#D5D3CF',linewidth=.2,aspect=None)
outline(ax,True)
opened=available(2026)
markers(ax,opened,size=48)
markers(ax,closed,True,65)
for row in closed.itertuples():
    if row.hospital == "Northern Maine Medical Center":
        offset = (8, -12)
    else:
        offset = (5, 5)
    ax.annotate(str(int(row.closure_year)),(row.geometry.x,row.geometry.y),xytext=offset,
                textcoords='offset points',fontproperties=YEAR_FONT,color=DEEP,zorder=6)
legend(fig,[marker_key(label=f'Operational ({len(opened)})'),marker_key(True,f'Closed ({len(closed)})'),no_coverage()])
scale_bar(fig,ax)
note(fig,'Status as of December 2026. Labels indicate inpatient birthing center closure year.\nIncludes five selected New Hampshire facilities; ZIP shading covers Maine only.')
save(fig,'figure_01_hospital_locations_closures.png')

# Figure 2: statewide trends and population impact
impact = pd.read_csv(RESULTS / 'annual_affected_population.csv').sort_values('year')
if list(impact.year) != YEARS:
    raise RuntimeError('Unexpected population study years.')

fig = plt.figure(figsize=(11, 12))
fig.text(.5, .97, 'MATERNITY ACCESS TRENDS', ha='center', va='top', fontproperties=TITLE)
fig.text(.5, .925, 'MAINE ZIP AREAS, 2019–2026', ha='center', fontproperties=SUBTITLE)
ax = fig.add_axes([.12, .55, .76, .30])
ax.set_title('Minimum driving time to inpatient birthing center', fontproperties=SUBTITLE, pad=14)
for col,label,color,marker,offset in [('mean_driving_minutes','Mean',DEEP,'o',10),('median_driving_minutes','Median', '#956078','s',-15)]:
    ax.plot(summary.year,summary[col],color=color,marker=marker,linewidth=2.4,label=label)
    for year,value in zip(summary.year,summary[col]):
        ax.annotate(f'{value:.2f}',(year,value),xytext=(0,offset),textcoords='offset points',ha='center',fontproperties=SMALL,color=DEEP)
ax.set_xticks(YEARS)
ax.set_ylabel('Driving time (minutes)',fontproperties=BODY)
ax.set_ylim(0,summary[['mean_driving_minutes','median_driving_minutes']].max().max()*1.22)
ax.spines[['top','right']].set_visible(False)
ax.grid(axis='y',alpha=.2)
ax.set_axisbelow(True)
ax.legend(frameon=False,loc='upper left',prop=BODY)

ax = fig.add_axes([.12, .17, .76, .27])
ax.set_title('Geographic and population impact relative to 2019', fontproperties=SUBTITLE, pad=14)
# Left axis: affected ZIP areas

bars = ax.bar(impact['year'], impact['affected_zip_codes'], color=MAUVE, width=0.62, label='Affected ZIP areas', zorder=2)

ax.set_ylabel('Number of affected ZIP areas', fontproperties=BODY)

ax.set_ylim(0, 180)
ax.set_yticks(np.arange(0, 181, 30))
ax.set_xticks(YEARS)

ax.bar_label(
    bars,
    padding=-15,
    fontproperties=BODY,
    color=DEEP,
    labels=[
        str(v) if v > 0 else ""
        for v in impact["affected_zip_codes"]
    ]
)
ax.grid(axis='y', color=GRAY, linewidth=0.8, linestyle='--')

ax.set_axisbelow(True)

# Right axis: percentage of study population

from matplotlib.ticker import PercentFormatter

ax2 = ax.twinx()

line, = ax2.plot(
    impact["year"],
    impact["percent_population_affected"],
    color=DEEP,
    marker="o",
    markersize=6,
    linewidth=2.5,
    label="Percentage of study population",
    zorder=5
)

ax2.set_ylabel('Percentage of study population', fontproperties=BODY, color=DEEP, labelpad=12)

ax2.set_ylim(0, 25)
ax2.set_yticks(np.arange(0, 26, 5))

ax2.yaxis.set_major_formatter(PercentFormatter(xmax=100, decimals=0))

# Percentage labels

for row in impact.itertuples():

    if row.percent_population_affected > 0:

        if row.year == 2024:
            offset = (-1, 14)
        else:
            offset = (0, 12)
        ax2.annotate(
            f"{row.percent_population_affected:.1f}%",
            xy=(
                row.year,
                row.percent_population_affected
            ),
            xytext=offset,
            textcoords="offset points",
            ha="center",
            fontproperties=BODY,
            color=DEEP
        )

# Clean chart borders

ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)

ax2.spines["top"].set_visible(False)
ax2.spines["left"].set_visible(False)

ax.spines["left"].set_color(PLUM)
ax.spines["bottom"].set_color(PLUM)
ax2.spines["right"].set_color(DEEP)

fig.legend(handles=[bars, line], loc='lower center', bbox_to_anchor=(.5, .105), ncol=2, frameon=False, prop=BODY)
note(fig, 'Unweighted driving-time statistics across 427 Maine ZIP areas; eligible selected NH facilities included.\nFixed December 2026 road network; estimated one-way driving time.\nAffected ZIP areas have increased minimum driving time relative to 2019.\nPopulation percentages use fixed 2024 ACS estimates. Source: Cubit Planning, 2024 American Community Survey.')
save(fig, 'figure_02_annual_access_trends.png')

# Figures 10–12: Continuous gradient maps
# Maine-only extent and markers; NH included in calculations

TIME_CMAP = LinearSegmentedColormap.from_list(
    'maternity_time',
    [
        '#E6E5E1',
        '#DFC9D4',
        '#CFAFBE',
        '#A6758B',
        '#693647',
        '#472039'
    ],
    N=256
)

CHANGE_CMAP = LinearSegmentedColormap.from_list(
    'maternity_change',
    [
        '#DFC9D4',
        '#CFAFBE',
        '#A6758B',
        '#693647',
        '#472039'
    ],
    N=256
)

TIME_NORM = Normalize(vmin=0, vmax=90, clip=True)
CHANGE_NORM = Normalize(vmin=0, vmax=60, clip=True)

# Continuous polygon shading

def shade(ax, data, column, cmap, norm, change_map=False):

    mapped = zips.merge(data, on='zip_code', how='left', validate='one_to_one')

    if mapped[column].isna().any():
        raise RuntimeError(f'Missing values in {column}.')

    if change_map:

        unchanged = mapped[mapped[column] <= 0.000001]
        increased = mapped[mapped[column] > 0.000001]

        if not unchanged.empty:
            unchanged.plot(ax=ax, color='#E6E5E1', edgecolor='#B8ADB2', linewidth=0.2, aspect=None)

        if not increased.empty:
            increased.plot(ax=ax, column=column, cmap=cmap, norm=norm, edgecolor='#B8ADB2', linewidth=0.2, aspect=None)

    else:

        mapped.plot(ax=ax, column=column, cmap=cmap, norm=norm, edgecolor='#B8ADB2', linewidth=0.2, aspect=None)

    outline(ax)

# Continuous gradient color bar

def gradient_legend(fig, cmap, norm, ticks, labels, title, position=(.76, .57, .022, .25)):

    sm = ScalarMappable(cmap=cmap, norm=norm)
    sm.set_array([])

    # Position: left, bottom, width, height
    cax = fig.add_axes(position)

    cbar = fig.colorbar(sm, cax=cax, orientation='vertical', ticks=ticks)

    cbar.ax.set_yticklabels(labels)

    cbar.ax.set_title(title, fontproperties=BODY, color=DEEP, loc='left', pad=10)

    cbar.ax.tick_params(colors=DEEP, length=3)

    for label in cbar.ax.get_yticklabels():
        label.set_fontproperties(BODY)
        label.set_color(DEEP)

    cbar.outline.set_visible(False)

# Supplemental legend below gradient

def supplemental_legend(fig, handles, anchor=(.745, .54)):

    fig.legend(handles=handles, loc='upper left', bbox_to_anchor=anchor, frameon=False, prop=BODY, labelcolor=DEEP)

# Figure 3: side-by-side driving time comparison
fig = plt.figure(figsize=(15, 10))
fig.text(.5, .965, 'MINIMUM DRIVING TIME TO INPATIENT BIRTHING CENTER', ha='center', va='top', fontproperties=TITLE)
fig.text(.5, .90, 'MAINE | 2019–2026', ha='center', fontproperties=SUBTITLE)
xmin, ymin, xmax, ymax = maine.total_bounds
for year, left in [(2019, .035), (2026, .405)]:
    ax = fig.add_axes([left, .15, .36, .67])
    ax.set_xlim(xmin-18000, xmax+18000)
    ax.set_ylim(ymin-18000, ymax+18000)
    ax.set_aspect('equal')
    ax.set_axis_off()
    ax.set_title(str(year), fontproperties=SUBTITLE, pad=12)
    shade(ax, annual[annual.year == year], 'driving_minutes', TIME_CMAP, TIME_NORM)
    active = available(year)
    markers(ax, active[active.state == 'ME'], size=25)

gradient_legend(fig, TIME_CMAP, TIME_NORM,
                ticks=[0, 15, 30, 45, 60, 75, 90],
                labels=['0', '15', '30', '45', '60', '75', '90+'],
                title='Driving time (min)', position=[.81, .54, .015, .25])
supplemental_legend(fig, [no_coverage(), marker_key(label='Open Maine center')], anchor=(.80, .50))
scale_bar(fig, ax)
note(fig, 'Estimated one-way driving time from ZIP representative points.\nEligible Maine and selected NH centers included; only Maine markers displayed.\nFixed December 2026 road network.')
save(fig, 'figure_03_driving_time_comparison.png')

# Figure 4: Increase in minimum driving time

fig, ax = map_canvas('INCREASE IN MINIMUM DRIVING TIME\nTO INPATIENT BIRTHING CENTER', 'Maine | 2019–2026')

shade(ax, change, 'minutes_change', CHANGE_CMAP, CHANGE_NORM, change_map=True)

markers(ax, closed[closed.state == 'ME'], True, 40)

gradient_legend(
    fig,
    CHANGE_CMAP,
    CHANGE_NORM,
    ticks=[0, 10, 20, 30, 40, 50, 60],
    labels=['0', '10', '20', '30', '40', '50', '60+'],
    title='Additional minutes'
)

supplemental_legend(
    fig,
    [
        Patch(
            facecolor='#E6E5E1',
            edgecolor='#AAA5A7',
            linewidth=.4,
            label='No increase'
        ),
        no_coverage(),
        marker_key(True, 'Closed Maine center')
    ]
)

scale_bar(fig, ax)

note(
    fig,
    'Change in estimated one-way minimum driving time relative to 2019.\n'
    'Eligible Maine and selected NH centers included; only Maine closures displayed.\n'
    'Fixed December 2026 road network.'
)

save(fig, 'figure_04_driving_time_increase.png')

print('Mapping complete: 4 figures created.')
