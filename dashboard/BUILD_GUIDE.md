# Dashboard build guide (Power BI or Tableau)

The dashboard reads the CSV extracts in [`extracts/`](extracts/). They are aggregated, so no patient identifiers
reach the BI tool. Rebuild them with `python dashboard/export_extracts.py` after regenerating data.

A static preview of the layout is in [`preview.png`](preview.png) (rendered by `render_preview.py`); use it as the reference.

## Data model

| Table | Grain | Use |
|---|---|---|
| `readmission_fact_monthly` | month × condition × payer × age group × sex × hospital | All readmission visuals and slicers |
| `department_outliers` | department (all hospitals) and hospital × department | Outlier page |
| `quality_measures` | measure × year × payer | Quality page |
| `cms_benchmark` | CMS measure | Benchmark card / table |
| `los_summary` | month × department × condition × payer × age | Length-of-stay visuals |
| `risk_deciles` | risk score decile | Model page |

Rates must be computed from summed counts, never by averaging rates. That is why the fact table carries
counts, not percentages.

## Power BI

Shortcuts in [`powerbi/`](powerbi): `discharge_radar_theme.json` (View → Themes → Browse for themes) matches
the preview's colors, and `measures.dax` holds every measure below, ready to paste.
Save screenshots of the finished pages to `dashboard/screenshots/` (see the README).

1. **Get data → Text/CSV**, load each file. In Power Query set `discharge_month` to *Date*.
2. Create a date table and relate it to `readmission_fact_monthly[discharge_month]`:
   ```DAX
   Calendar = ADDCOLUMNS(CALENDAR(DATE(2017,1,1), DATE(2026,12,31)),
       "Year", YEAR([Date]), "Month", FORMAT([Date], "MMM yyyy"), "MonthStart", DATE(YEAR([Date]), MONTH([Date]), 1))
   ```
3. Measures (on `readmission_fact_monthly`):
   ```DAX
   Index Admissions   = SUM(readmission_fact_monthly[index_admissions])
   Readmissions       = SUM(readmission_fact_monthly[readmissions])
   Readmission Rate   = DIVIDE([Readmissions], [Index Admissions])
   Acute Return Rate  = DIVIDE(SUM(readmission_fact_monthly[acute_returns]), [Index Admissions])
   Avg LOS (days)     = DIVIDE(SUM(readmission_fact_monthly[total_los_days]), [Index Admissions])
   Readmission Cost   = SUM(readmission_fact_monthly[total_readmission_cost])
   Rate (12-mo rolling) =
       VAR EndDate = MAX('Calendar'[Date])
       RETURN CALCULATE([Readmission Rate],
           DATESINPERIOD('Calendar'[Date], EndDate, -12, MONTH))
   Small cell = IF([Index Admissions] < 11, "n < 11", FORMAT([Readmission Rate], "0.0%"))
   ```
   Format `Readmission Rate` and `Acute Return Rate` as percentages.
4. Pages:
   - **Overview:** KPI cards (Index Admissions, Readmission Rate, Acute Return Rate, Readmission Cost);
     line chart of `Rate (12-mo rolling)` by `Calendar[MonthStart]` with `Readmission Rate` as a second series;
     slicers for year, payer type, hospital.
   - **Who comes back:** three bar charts of `Readmission Rate`, by `condition_group`, `payer_type` and
     `age_group`, sorted descending, with `Index Admissions` in the tooltip. Use the `Small cell` measure as
     the data label so tiny groups are not over-read.
   - **Department outliers:** from `department_outliers` filtered to `level = "service_line"`: bar chart of
     `oe_ratio` by `service_line` with a constant line at 1.0; conditional color by `outlier_flag`. A table below
     with `level = "hospital_service_line"`, filtered to `index_admissions >= 25`, sorted by `z_score`.
   - **Quality & benchmark:** line chart of `rate_pct` by `measurement_year` for each `measure`
     (`payer_type = "All"`); matrix of 2025 rates by payer; `cms_benchmark` table showing
     `our_rate_65plus_pct` next to `cms_national_median_pct` and `cms_illinois_median_pct`.
5. **Publishing:** "Publish to web" needs a work or school account. For a portfolio link, export a PDF
   or screenshots, or use Tableau Public below.

## Tableau (Tableau Public is free and gives a shareable link)

1. Connect → Text file → add each CSV as its own data source (no joins needed).
2. Calculated fields on `readmission_fact_monthly`:
   ```
   Readmission Rate   = SUM([Readmissions]) / SUM([Index Admissions])
   Acute Return Rate  = SUM([Acute Returns]) / SUM([Index Admissions])
   Avg LOS            = SUM([Total Los Days]) / SUM([Index Admissions])
   Rolling 12-mo Rate = WINDOW_SUM(SUM([Readmissions]), -11, 0) / WINDOW_SUM(SUM([Index Admissions]), -11, 0)
   Small Cell         = IF SUM([Index Admissions]) < 11 THEN "n < 11" ELSE STR(ROUND([Readmission Rate]*100,1)) + "%" END
   ```
3. Sheets: KPI text tiles; trend line (`MONTH(Discharge Month)` continuous × `Rolling 12-mo Rate`);
   three sorted bar charts (condition, payer, age group); outlier bar chart (`Oe Ratio` by `Service Line`,
   color = `Outlier Flag`, reference line at 1); quality trend; benchmark table.
4. Dashboard: 1400 × 900, the four sections in the order above, with year/payer/hospital filters
   applied to all sheets using the fact table. Publish to Tableau Public.
