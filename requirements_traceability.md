# Requirements Traceability

This file maps `interview.md` requirements to executable tests.

## Input + Preprocessing
- Required schema columns enforced:
  - `tests/test_requirements_full_coverage.py::test_required_columns_are_enforced`
- Invalid non-empty values dropped and empties retained:
  - `tests/test_preprocessing.py::test_preprocess_drops_non_empty_invalid_numeric_but_keeps_empty`
  - `tests/test_preprocessing.py::test_preprocess_drops_non_integer_values_for_integer_columns`
  - `tests/test_preprocessing.py::test_preprocess_drops_non_string_values_for_string_columns`
- Sample label split and original label dropped:
  - `tests/test_preprocessing.py::test_preprocess_splits_qc_and_std_labels_and_drops_sample_label`

## QC_Data
- Filter by `Sample Kind == QC` and `Replicate Number == 1`:
  - `tests/test_requirements_full_coverage.py::test_qc_filter_uses_sample_kind_and_replicate_number`
- Set failure threshold and rounding (1 decimal):
  - `tests/test_requirements_full_coverage.py::test_qc_set_acceptance_uses_rounding_to_one_decimal`
- Failed set marker (`#` in `Result_*`):
  - `tests/test_qc_data.py::test_generate_qc_data_marks_failed_qc_sets_in_result_cells`
- Run failure criteria incl. STD dependency (union policy):
  - `tests/test_qc_data.py::test_generate_qc_data_marks_failed_runs_with_std_dependency_union`
  - `tests/test_requirements_full_coverage.py::test_qc_run_failure_includes_std_dependency`
- QC stats formulas and rejected-data exclusion:
  - `tests/test_requirements_full_coverage.py::test_qc_stats_formulae_on_simple_data`

## STD_Data
- Filter by `Sample Kind == STANDARD` and `Replicate Number == 1`:
  - `tests/test_std_data.py::test_generate_std_data_builds_expected_columns_and_run_markers`
- Ignore concentrations outside `[LLOQ, ULOQ]`:
  - `tests/test_requirements_full_coverage.py::test_std_ignores_out_of_range_concentrations`
- Reverse concentration-to-level mapping:
  - `tests/test_std_data.py::test_generate_std_data_builds_expected_columns_and_run_markers`
  - `tests/test_std_data.py::test_generate_std_data_treats_missing_run_level_as_invalid_set`
- Set invalid rules (`Deactivated` or non-numerical) -> `N/A`:
  - `tests/test_std_data.py::test_generate_std_data_marks_invalid_sets_as_na`
  - `tests/test_requirements_full_coverage.py::test_std_invalid_set_rules_deactivated_or_non_numeric`
- Run failure criteria:
  - `<3/4` valid and/or two consecutive invalid:
    - `tests/test_requirements_full_coverage.py::test_std_run_fails_on_two_consecutive_invalid_sets_even_at_75_percent_ratio`
  - QC dependency:
    - `tests/test_requirements_full_coverage.py::test_std_run_failure_includes_qc_dependency`
- Failed run marker (`*` in `Run ID`):
  - `tests/test_std_data.py::test_generate_std_data_builds_expected_columns_and_run_markers`

## STD stats
- Required row labels:
  - `tests/test_std_data.py::test_generate_std_stats_by_concentration_and_excludes_rejected_data`
- Concentration-based stats columns:
  - `tests/test_std_data.py::test_generate_std_stats_by_concentration_and_excludes_rejected_data`
- Formula correctness:
  - `tests/test_requirements_full_coverage.py::test_std_stats_formulae_on_simple_data`

## Execution
- Run all tests:
```bash
uv run pytest -q
```
