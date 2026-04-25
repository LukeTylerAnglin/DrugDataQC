# Alchemi Data Scientist Interview

The goal of this code challenge is to implement correct, scalable, testable, and maintainable code, according to the given requirements.

## Environment

All you need is a development environment with Python 3.14+ and the [Polars](https://pypi.org/project/polars/) library.

## Goals

Implement the following functions:

    import polars as pl

    def generate_qc_data(input_df: pl.DataFrame)  →  tuple[pl.DataFrame, pl.DataFrame]:
        """Transforms input dataframe into the QC Data table and statistics."""
        return pl.DataFrame(), pl.DataFrame()

    def generate_std_data(input_df: pl.DataFrame, lloq: float, uloq: float)  →  tuple[pl.DataFrame, pl.DataFrame]:
        """Transforms input dataframe into the STD BCC Data table and statistics."""
        return pl.DataFrame(), pl.DataFrame()


Feel free to change the function signatures as needed.

The generated tables will be tested on the given example data, and on additional data with different edge cases.

We recommend commenting and testing your own code thoroughly.

## Human Error

NOTE: it is possible the interview details contain errors. If you think you found one, please contact us to clarify!


# Input Data

The "STD and QC Input Data" table is given, and modeled according to domain knowledge.

## Schema

The following schema is expected:

- Assay Date: DATE
- Run ID: INTEGER
- Sample Label: STRING
- Sample Kind: STRING
- Sample Status: STRING
- Replicate Number: INTEGER
- Nominal Concentration: FLOAT
- Mean of Response: FLOAT
- Mean of Indiv Conc: FLOAT
- %CV of Indiv Conc: FLOAT
- %RE of Mean of Indiv Conc: FLOAT

Data may be invalid (null, or with unexpected types).

## Example

Examplary data is found in `input_data.csv`. Load it with:

	import polars as pl
	lloq = 15
    uloq = 1300
    input_df = pl.read_csv("input_data.csv")

# Output

Given the above input file, build the following Tables:

## QC_Data

Input structure:

- `Sample Label`: the input format is `{QC Level}_{Set Number}_{QC Concentration}` (e.g. `LQC_1_60` = Level LQC, set 1, concentration of 60ng/mL).

Levels and Concentrations have a 1:1 relationship.
Each run has 2 (or more) Set Numbers per level, leading to 2 (or more) output rows per run. 

----

Output structure:

- `Run ID` (str)
- `Assay Date` (date)

Then for each QC Concentration: 

- `Mean of Indiv Conc` → `Result_{QC Concentration}` (str)
- `%CV of Indiv Conc` → `%CV_{QC Concentration}` (float)
- `%RE of Mean of Indiv Conc` → `%RE_{QC Concentration}` (float)

These 3 cells, for each Run, Set Number, and QC Concentration, form a QC set.

----

Data filtered by:

- `Sample Kind` == QC
- `Replicate Number` == 1

----

Evaluate set acceptance criteria: a set fails if

- |%RE| > 20.0, or
- %CV > 20.0

after rounding to 1 decimal place.

For each QC set, prefix an "#" to the `Result` cell value, if that set fails acceptance criteria.

----

Evaluate Run acceptance criteria: a run fails if

- for any QC level, <1/2 QC sets are valid, or
- <2/3 of all QC sets are valid, or
- the run failed in the STD_Data table

For each QC run, prefix an "#" to the `Run ID` cell value, if the run fails acceptance criteria.

----

An example output (from fake data) is here:

    ┌────────┬─────────┬─────────┬────────┬───┬─────────┬────────┬────────┬────────┐
    │ Run ID ┆ Assay   ┆ Result_ ┆ %CV_60 ┆ … ┆ %RE_160 ┆ Result ┆ %CV_96 ┆ %RE_96 │
    │ ---    ┆ Date    ┆ 60      ┆ ---    ┆   ┆ ---     ┆ _960   ┆ 0      ┆ 0      │
    │ str    ┆ ---     ┆ ---     ┆ f64    ┆   ┆ f64     ┆ ---    ┆ ---    ┆ ---    │
    │        ┆ date    ┆ str     ┆        ┆   ┆         ┆ str    ┆ f64    ┆ f64    │
    ╞════════╪═════════╪═════════╪════════╪═══╪═════════╪════════╪════════╪════════╡
    │ 1      ┆ 2025-09 ┆ 68.2108 ┆ 1.9    ┆ … ┆ 15.77   ┆ 1052.8 ┆ 2.4    ┆ 9.67   │
    │        ┆ -10     ┆ 8138    ┆        ┆   ┆         ┆ 49705  ┆        ┆        │
    │ 1      ┆ 2025-09 ┆ 68.1625 ┆ 4.2    ┆ … ┆ 18.93   ┆ 1122.2 ┆ 1.9    ┆ 16.9   │
    │        ┆ -12     ┆ 6632    ┆        ┆   ┆         ┆ 32555  ┆        ┆        │
    └────────┴─────────┴─────────┴────────┴───┴─────────┴────────┴────────┴────────┘

----

Create a secondary table with statistics for each QC `Result` data column.
The first column should be named `Row Label`.
It should contain the following 4 rows:

- `Inter-Assay Mean` = the arithmetic average: Σx / n
- `Inter-Assay SD` = the standard deviation (square root of the sum of squared differences from the mean divided by n-1): √[Σ(x − Mean)² / (n − 1)]
- `Inter-Assay %CV` = (`Inter-Assay SD` ÷ `Inter-Assay Mean`) × 100
- `Inter-Assay %RE` = ((`Inter-Assay Mean` - QC Concentration)/QC Concentration)) x 100

Ignore rejected data (sets and runs).

----

An example output (from fake data) is here:

    ┌─────────┬─────────┬───┬────────┐
    │ Row     ┆ Result_ ┆ … ┆ Result │
    │ Label   ┆ 60      ┆   ┆ _960   │
    │ ---     ┆ ---     ┆   ┆ ---    │
    │ str     ┆ f64     ┆   ┆ f64    │
    ╞═════════╪═════════╪═══╪════════╡
    │ Inter-  ┆ 62.9576 ┆ … ┆ 1057.4 │
    │ Assay   ┆ 41      ┆   ┆ 37415  │
    │ Mean    ┆         ┆   ┆        │
    └─────────┴─────────┴───┴────────┘


## STD_Data

Input structure:

- `Nominal Concentration`: the value here is the `{STD Concentration}` (e.g. `20` = concentration of 20ng/mL).
- After obtaining all the STD concentrations, determine the `{STD Level}` by mapping concentrations in reverse order (e.g. `STD_20` → `STD7` | `STD_40` → `STD6` | `STD_80` → `STD5` | `STD_160` → `STD4` | `STD_320` → `STD3` | `STD_640` → `STD2` | `STD_1280` → `STD1`)

Each run has a single set per level, leading to a single output row per run.

----

Output structure:

- `Run ID` (str)
- `Assay Date` (date)

Then for each STD Level: 

- `Mean of Indiv Conc` → `BCC_{STD Level}` (str)

This single cell, for each run and each STD level, forms an STD set.

----

Data filtered by:

- `Sample Kind` == STANDARD
- `Replicate Number` == 1

----

Evaluate set acceptance criteria: a set fails if

- `Sample Status` == Deactivated, or
- the value is non-numerical.

For each STD set, change its value to "N/A", if that set fails acceptance criteria.

----

Evaluate Run acceptance criteria: a run fails if

- <3/4 STD Sets are valid, or
- two consecutive STD Sets are invalid, or
- the run failed in the QC_Data table

Ignore STD levels whose STD Concentration is < LLOQ or > ULOQ, two given input floats.
For each STD run, prefix an "\*" to the `Run ID` cell value, if the run fails acceptance criteria.

----

An example output (from fake data) is here:

    ┌────────┬─────────┬─────────┬─────────┬───┬────────┬────────┬────────┬────────┐
    │ Run ID ┆ Assay   ┆ STD7    ┆ STD6    ┆ … ┆ STD4   ┆ STD3   ┆ STD2   ┆ STD1   │
    │ ---    ┆ Date    ┆ ---     ┆ ---     ┆   ┆ ---    ┆ ---    ┆ ---    ┆ ---    │
    │ str    ┆ ---     ┆ str     ┆ str     ┆   ┆ str    ┆ str    ┆ str    ┆ str    │
    │        ┆ date    ┆         ┆         ┆   ┆        ┆        ┆        ┆        │
    ╞════════╪═════════╪═════════╪═════════╪═══╪════════╪════════╪════════╪════════╡
    │ 1      ┆ 2025-09 ┆ 19.9156 ┆ 40.8445 ┆ … ┆ 164.11 ┆ 322.44 ┆ N/A    ┆ 1284.8 │
    │        ┆ -10     ┆ 1642    ┆ 7811    ┆   ┆ 9539   ┆ 11904  ┆        ┆ 57257  │
    └────────┴─────────┴─────────┴─────────┴───┴────────┴────────┴────────┴────────┘

----

Create a secondary table with statistics for each STD Level.
The first column should be named `Row Label`.
It should contain the following 4 rows:

- `Inter-Assay Mean` = the arithmetic average: Σx / n
- `Inter-Assay SD` = the standard deviation (square root of the sum of squared differences from the mean divided by n-1): √[Σ(x − Mean)² / (n − 1)]
- `Inter-Assay %CV` = (`Inter-Assay SD` ÷ `Inter-Assay Mean`) × 100
- `Inter-Assay %RE` = ((`Inter-Assay Mean` - QC Concentration)/QC Concentration)) x 100

Ignore rejected data (sets and runs).

----

An example output (from fake data) is here:

    ┌─────────┬─────────┬────────┬───┬────────┬────────┬────────┬────────┐
    │ Row     ┆ 20.0    ┆ 40.0   ┆ … ┆ 160.0  ┆ 320.0  ┆ 640.0  ┆ 1280.0 │
    │ Label   ┆ ---     ┆ ---    ┆   ┆ ---    ┆ ---    ┆ ---    ┆ ---    │
    │ ---     ┆ f64     ┆ f64    ┆   ┆ f64    ┆ f64    ┆ f64    ┆ f64    │
    │ str     ┆         ┆        ┆   ┆        ┆        ┆        ┆        │
    ╞═════════╪═════════╪════════╪═══╪════════╪════════╪════════╪════════╡
    │ Inter-  ┆ 19.8581 ┆ 40.819 ┆ … ┆ 160.99 ┆ 320.57 ┆ 635.01 ┆ 1291.0 │
    │ Assay   ┆ 41      ┆ 691    ┆   ┆ 2627   ┆ 9308   ┆ 1603   ┆ 76846  │
    │ Mean    ┆         ┆        ┆   ┆        ┆        ┆        ┆        │
    └─────────┴─────────┴────────┴───┴────────┴────────┴────────┴────────┘
