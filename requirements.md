# Assignment Requirements Breakdown

## 1) Understanding the assignment
- Build two outputs from a shared input table:
1. `QC_Data` + `QC` inter-assay stats.
2. `STD_Data` + `STD` inter-assay stats.
- Input can contain invalid/null/unexpected types, so parsing and filtering must be defensive.
- Output logic uses both set-level acceptance and run-level acceptance.
- `QC` and `STD` run-level acceptance rules reference each other, which creates a circular dependency that must be resolved by implementation policy.

## 2) Current assumptions (explicit)
- Use Pandas instead of Polars for implementation.
- Keep all filtering rule comparisons case-insensitive after trimming whitespace.
- During preprocessing, rows with non-empty schema-invalid typed values are logged and removed.
- Empty values are allowed and should not cause row removal by themselves.
- Circular QC/STD run-failure dependency is resolved using union policy:
- compute QC base failures and STD base failures independently,
- final failed runs = `qc_base_failed ∪ std_base_failed`,
- apply final failed runs in both outputs.
- Rows with malformed `Sample Label` for QC parsing are dropped from QC output generation.
- If a stats column has fewer than 2 accepted points, `Inter-Assay SD` is `NaN` (sample SD uses `n-1` denominator).

## 3) Input data requirements

### 3.1 Required columns
- `Assay Date`
- `Run ID`
- `Sample Label`
- `Sample Kind`
- `Sample Status`
- `Replicate Number`
- `Nominal Concentration`
- `Mean of Response`
- `Mean of Indiv Conc`
- `%CV of Indiv Conc`
- `%RE of Mean of Indiv Conc`

### 3.2 Shared normalization rules
1. Validate required columns exist.
2. Trim string fields (`Sample Label`, `Sample Kind`, `Sample Status`).
3. Parse `Assay Date` as date with coercion.
4. Coerce numeric fields with `errors="coerce"`.
5. Split `Sample Label` into explicit parsed columns:
- `label_token_1`, `label_token_2`, `label_token_3`
- `label_part_count`
- `label_set_number`
- `label_concentration`
6. Drop the original `Sample Label` column after parsing so downstream logic uses parsed fields.
7. Detect schema-invalid rows where a field is non-empty but fails type parsing (date/int/float).
8. Log schema-invalid rows and drop them from the preprocessed dataset.
9. Keep empty/null values (do not treat empties as schema-invalid).
10. After preprocessing cleanup, output-specific logic may still drop rows if required fields are mandatory for that output.

## 4) QC requirements

### 4.1 QC input interpretation
1. Apply filter:
- `Sample Kind == QC`
- `Replicate Number == 1`
2. Parse `Sample Label` as:
- `{QC Level}_{Set Number}_{QC Concentration}`
3. Extract and store parsed columns:
- `qc_level`
- `qc_set_number`
- `qc_concentration`

### 4.2 QC main output table (`QC_Data`)
1. Output includes:
- `Run ID` (string, with fail prefix when needed)
- `Assay Date` (date)
- For each QC concentration:
  - `Result_<conc>` from `Mean of Indiv Conc` (string)
  - `%CV_<conc>` from `%CV of Indiv Conc` (float)
  - `%RE_<conc>` from `%RE of Mean of Indiv Conc` (float)
2. Build one row per `(Run ID, Assay Date, qc_set_number)`.
3. Set-level failure criteria (after rounding to 1 decimal):
- `abs(%RE) > 20.0` OR `%CV > 20.0`
4. For failed sets:
- Prefix `#` on the corresponding `Result_<conc>` value.
5. Run-level failure criteria:
- Any QC level has `< 1/2` valid sets, OR
- `< 2/3` valid sets across all QC sets, OR
- Run failed in `STD_Data` (resolved via union policy with STD base run failures).
6. For failed runs:
- Prefix `#` on `Run ID`.

### 4.3 QC stats output table
1. First column is `Row Label`.
2. Required rows:
- `Inter-Assay Mean`
- `Inter-Assay SD`
- `Inter-Assay %CV`
- `Inter-Assay %RE`
3. Stats columns correspond to QC result columns (e.g., `Result_60`, `Result_160`, `Result_960`).
4. Ignore rejected sets and rejected runs.
5. Formulas:
- Mean: `sum(x)/n`
- SD: sample SD (`ddof=1`)
- `%CV`: `(SD / Mean) * 100`
- `%RE`: `((Mean - nominal) / nominal) * 100`

## 5) STD requirements

### 5.1 STD input interpretation
1. Apply filter:
- `Sample Kind == STANDARD`
- `Replicate Number == 1`
2. Use `Nominal Concentration` as STD concentration.
3. Ignore STD levels where concentration is outside `[LLOQ, ULOQ]`.
4. Map concentrations to reverse STD levels:
- `20 -> STD7`, `40 -> STD6`, `80 -> STD5`, `160 -> STD4`, `320 -> STD3`, `640 -> STD2`, `1280 -> STD1`

### 5.2 STD main output table (`STD_Data`)
1. Output includes:
- `Run ID` (string, with fail prefix when needed)
- `Assay Date` (date)
- `BCC_<STD Level>` columns (string)
2. Set-level failure:
- `Sample Status == Deactivated`, OR
- `Mean of Indiv Conc` is non-numeric
3. Failed set output value is `"N/A"`.
4. Run-level failure:
- `< 3/4` STD sets are valid, OR
- Two consecutive STD sets are invalid (in concentration order), OR
- Run failed in QC table
5. Failed run ID prefix is `*`.

### 5.3 STD stats output table
1. First column is `Row Label`.
2. Required rows are the same four inter-assay metrics.
3. Ignore rejected sets and rejected runs.
4. Use concentration-based columns for stats (e.g., `20.0`, `40.0`, ..., `1280.0`).

## 6) Cross-table dependency (QC vs STD)
- Documented rules are circular:
1. QC run fail references STD fail.
2. STD run fail references QC fail.
- Recommended resolution policy:
1. Compute QC base fail and STD base fail independently.
2. Final failed runs = union of both sets.
3. Apply final failed runs to both tables (`#` in QC, `*` in STD).

## 7) Execution flow (high level)
```mermaid
flowchart TD
    A["Load CSV Into DataFrame"] --> B["Normalize Types And Strings"]
    B --> C["Build QC Base Tables And Flags"]
    B --> D["Build STD Base Tables And Flags"]
    C --> E["Compute QC Base Failed Runs"]
    D --> F["Compute STD Base Failed Runs"]
    E --> G["Resolve Final Failed Runs (Union Policy)"]
    F --> G
    G --> H["Finalize QC_Data And QC Stats"]
    G --> I["Finalize STD_Data And STD Stats"]
```

## 8) QC flowchart
```mermaid
flowchart TD
    A["Start With Normalized Input"] --> B["Filter: Sample Kind==QC And Replicate==1"]
    B --> C["Parse Sample Label Into Level/Set/Concentration"]
    C --> D["Drop Rows Missing Required QC Fields"]
    D --> E["Compute Rounded %CV/%RE"]
    E --> F["Set Fail If abs(%RE)>20 Or %CV>20"]
    F --> G["Prefix # On Failed Result Cells"]
    G --> H["Pivot To Wide Result/%CV/%RE Columns"]
    H --> I["Compute QC Base Run Fail + STD Base Run Fail, Then Union"]
    I --> J["Prefix # On Failed Run IDs"]
    J --> K["Compute QC Stats Using Accepted Sets/Runs"]
```

## 9) STD flowchart
```mermaid
flowchart TD
    A["Start With Normalized Input"] --> B["Filter: Sample Kind==STANDARD And Replicate==1"]
    B --> C["Filter Concentration To LLOQ/ULOQ Window"]
    C --> D["Map Concentration To Reverse STD Level"]
    D --> E["Set Fail If Deactivated Or Non-numeric Value"]
    E --> F["Write N/A For Failed STD Sets"]
    F --> G["Build One Row Per Run With BCC_STD Columns"]
    G --> H["Compute STD Base Run Fail + QC Base Run Fail, Then Union"]
    H --> I["Prefix * On Failed Run IDs"]
    I --> J["Compute STD Stats Using Accepted Sets/Runs"]
```
