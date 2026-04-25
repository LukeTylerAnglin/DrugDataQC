from __future__ import annotations

import pandas as pd

from main import REQUIRED_COLUMNS, preprocess_input_data


def _base_row() -> dict[str, object]:
    return {
        "Assay Date": "2025-09-10",
        "Run ID": 1,
        "Sample Label": "LQC_1_60",
        "Sample Kind": "QC",
        "Sample Status": "Active",
        "Replicate Number": 1,
        "Nominal Concentration": 60.0,
        "Mean of Response": 1000.0,
        "Mean of Indiv Conc": 61.2,
        "%CV of Indiv Conc": 2.1,
        "%RE of Mean of Indiv Conc": 2.0,
    }


def test_preprocess_splits_qc_and_std_labels_and_drops_sample_label() -> None:
    qc_row = _base_row()
    std_row = {
        **_base_row(),
        "Run ID": 2,
        "Sample Label": "STD_40",
        "Sample Kind": "STANDARD",
        "Nominal Concentration": 40.0,
        "Mean of Indiv Conc": 40.5,
    }
    raw_df = pd.DataFrame([qc_row, std_row], columns=REQUIRED_COLUMNS)

    preprocessed, invalid_log = preprocess_input_data(raw_df)

    assert invalid_log.empty
    assert "Sample Label" not in preprocessed.columns

    # QC row parsing
    qc = preprocessed.loc[preprocessed["Run ID"] == 1].iloc[0]
    assert qc["label_token_1"] == "LQC"
    assert qc["label_token_2"] == "1"
    assert qc["label_token_3"] == "60"
    assert int(qc["label_set_number"]) == 1
    assert float(qc["label_concentration"]) == 60.0

    # STD row parsing
    std = preprocessed.loc[preprocessed["Run ID"] == 2].iloc[0]
    assert std["label_token_1"] == "STD"
    assert std["label_token_2"] == "40"
    assert pd.isna(std["label_token_3"])
    assert pd.isna(std["label_set_number"])
    assert float(std["label_concentration"]) == 40.0


def test_preprocess_drops_non_empty_invalid_numeric_but_keeps_empty() -> None:
    rows = [
        _base_row(),
        {**_base_row(), "Run ID": 2, "Mean of Indiv Conc": "abc"},  # invalid non-empty
        {**_base_row(), "Run ID": 3, "Mean of Indiv Conc": ""},  # empty allowed
    ]
    raw_df = pd.DataFrame(rows, columns=REQUIRED_COLUMNS)

    preprocessed, invalid_log = preprocess_input_data(raw_df)

    # Row index 1 should be dropped; empty value row should remain.
    assert len(invalid_log) == 1
    assert int(invalid_log.iloc[0]["row_index"]) == 1
    assert "Mean of Indiv Conc" in str(invalid_log.iloc[0]["invalid_columns"])

    remaining_run_ids = set(preprocessed["Run ID"].dropna().astype(int).tolist())
    assert remaining_run_ids == {1, 3}

    run_3_value = preprocessed.loc[preprocessed["Run ID"] == 3, "Mean of Indiv Conc"].iloc[0]
    assert pd.isna(run_3_value)


def test_preprocess_drops_non_integer_values_for_integer_columns() -> None:
    rows = [
        _base_row(),
        {**_base_row(), "Run ID": 1.5},  # invalid for integer schema
    ]
    raw_df = pd.DataFrame(rows, columns=REQUIRED_COLUMNS)

    preprocessed, invalid_log = preprocess_input_data(raw_df)

    assert len(invalid_log) == 1
    assert int(invalid_log.iloc[0]["row_index"]) == 1
    assert "Run ID" in str(invalid_log.iloc[0]["invalid_columns"])
    assert len(preprocessed) == 1


def test_preprocess_drops_non_string_values_for_string_columns() -> None:
    rows = [
        _base_row(),
        {**_base_row(), "Sample Kind": 123},  # invalid for string schema
    ]
    raw_df = pd.DataFrame(rows, columns=REQUIRED_COLUMNS)

    preprocessed, invalid_log = preprocess_input_data(raw_df)

    assert len(invalid_log) == 1
    assert int(invalid_log.iloc[0]["row_index"]) == 1
    assert "Sample Kind" in str(invalid_log.iloc[0]["invalid_columns"])
    assert len(preprocessed) == 1
