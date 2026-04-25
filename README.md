# Assignment Runner

This repository implements the `QC_Data/QC_Stats` and `STD_Data/STD_Stats` tables from `input_data.csv`.

## Quick Usage

1. Install dependencies:
```bash
uv sync
```
2. Run the assignment script:
```bash
uv run main.py
```
or explicitly:
```bash
uv run main.py --input input_data.csv --lloq 15 --uloq 1300 --output-dir output
```
3. Check generated CSV artifacts in `output/`:
- `output/qc_data.csv`
- `output/qc_stats.csv`
- `output/std_data.csv`
- `output/std_stats.csv`
- `output/invalid_rows.csv` (only when non-empty invalid rows were dropped)

## Evaluate Correctness

Run tests:
```bash
uv run pytest -q
```

Current suite validates:
- preprocessing/schema handling
- QC set and run acceptance logic
- STD set and run acceptance logic
- output table structure and key requirements traceability

## Notes

- Empty values are allowed.
- Non-empty schema-invalid values are logged and dropped during preprocessing.
- Script still prints tables to console for quick visual inspection.
- Use `uv run main.py --help` for full CLI options.
