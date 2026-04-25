from __future__ import annotations

import pandas as pd

from main import REQUIRED_COLUMNS, generate_std_data, load_input_data, preprocess_input_data


def test_generate_std_data_builds_expected_columns_and_run_markers() -> None:
    raw_df = load_input_data()
    preprocessed_df, _ = preprocess_input_data(raw_df)

    std_data, _ = generate_std_data(preprocessed_df, lloq=15.0, uloq=1300.0)

    expected_columns = [
        "Run ID",
        "Assay Date",
        "BCC_STD7",
        "BCC_STD6",
        "BCC_STD5",
        "BCC_STD4",
        "BCC_STD3",
        "BCC_STD2",
        "BCC_STD1",
    ]
    assert list(std_data.columns) == expected_columns
    assert len(std_data) == 5
    assert set(std_data["Run ID"].tolist()) == {"1", "2", "*3", "*4", "*5"}


def test_generate_std_data_marks_invalid_sets_as_na() -> None:
    raw_df = load_input_data()
    preprocessed_df, _ = preprocess_input_data(raw_df)

    std_data, _ = generate_std_data(preprocessed_df, lloq=15.0, uloq=1300.0)

    row_run_1 = std_data.loc[std_data["Run ID"] == "1"].iloc[0]
    assert row_run_1["BCC_STD2"] == "N/A"  # deactivated 640 set

    row_run_4 = std_data.loc[std_data["Run ID"] == "*4"].iloc[0]
    assert row_run_4["BCC_STD6"] == "N/A"  # 40 empty
    assert row_run_4["BCC_STD5"] == "N/A"  # 80 empty
    assert row_run_4["BCC_STD2"] == "N/A"  # 640 empty

    row_run_5 = std_data.loc[std_data["Run ID"] == "*5"].iloc[0]
    assert row_run_5["BCC_STD5"] == "N/A"  # 80 empty
    assert row_run_5["BCC_STD2"] == "N/A"  # 640 empty


def test_generate_std_stats_by_concentration_and_excludes_rejected_data() -> None:
    raw_df = load_input_data()
    preprocessed_df, _ = preprocess_input_data(raw_df)

    _, std_stats = generate_std_data(preprocessed_df, lloq=15.0, uloq=1300.0)

    assert std_stats["Row Label"].tolist() == [
        "Inter-Assay Mean",
        "Inter-Assay SD",
        "Inter-Assay %CV",
        "Inter-Assay %RE",
    ]
    assert list(std_stats.columns) == ["Row Label", "20.0", "40.0", "80.0", "160.0", "320.0", "640.0", "1280.0"]

    # After rejected set/run filtering, only one accepted value remains for 640,
    # so sample SD should be NaN.
    sd_640 = std_stats.loc[std_stats["Row Label"] == "Inter-Assay SD", "640.0"].iloc[0]
    assert pd.isna(sd_640)


def test_generate_std_data_treats_missing_run_level_as_invalid_set() -> None:
    rows = [
        # Run 1 has complete concentration coverage (20, 40, 80)
        {
            "Assay Date": "2025-01-01",
            "Run ID": 1,
            "Sample Label": "STD_20",
            "Sample Kind": "STANDARD",
            "Sample Status": "Active",
            "Replicate Number": 1,
            "Nominal Concentration": 20.0,
            "Mean of Response": 100.0,
            "Mean of Indiv Conc": 19.9,
            "%CV of Indiv Conc": 2.0,
            "%RE of Mean of Indiv Conc": -0.5,
        },
        {
            "Assay Date": "2025-01-01",
            "Run ID": 1,
            "Sample Label": "STD_40",
            "Sample Kind": "STANDARD",
            "Sample Status": "Active",
            "Replicate Number": 1,
            "Nominal Concentration": 40.0,
            "Mean of Response": 200.0,
            "Mean of Indiv Conc": 40.2,
            "%CV of Indiv Conc": 2.0,
            "%RE of Mean of Indiv Conc": 0.5,
        },
        {
            "Assay Date": "2025-01-01",
            "Run ID": 1,
            "Sample Label": "STD_80",
            "Sample Kind": "STANDARD",
            "Sample Status": "Active",
            "Replicate Number": 1,
            "Nominal Concentration": 80.0,
            "Mean of Response": 300.0,
            "Mean of Indiv Conc": 79.8,
            "%CV of Indiv Conc": 2.0,
            "%RE of Mean of Indiv Conc": -0.2,
        },
        # Run 2 intentionally misses 40.0 concentration row.
        {
            "Assay Date": "2025-01-02",
            "Run ID": 2,
            "Sample Label": "STD_20",
            "Sample Kind": "STANDARD",
            "Sample Status": "Active",
            "Replicate Number": 1,
            "Nominal Concentration": 20.0,
            "Mean of Response": 100.0,
            "Mean of Indiv Conc": 20.1,
            "%CV of Indiv Conc": 2.0,
            "%RE of Mean of Indiv Conc": 0.5,
        },
        {
            "Assay Date": "2025-01-02",
            "Run ID": 2,
            "Sample Label": "STD_80",
            "Sample Kind": "STANDARD",
            "Sample Status": "Active",
            "Replicate Number": 1,
            "Nominal Concentration": 80.0,
            "Mean of Response": 300.0,
            "Mean of Indiv Conc": 80.1,
            "%CV of Indiv Conc": 2.0,
            "%RE of Mean of Indiv Conc": 0.1,
        },
    ]
    raw_df = pd.DataFrame(rows, columns=REQUIRED_COLUMNS)
    preprocessed_df, _ = preprocess_input_data(raw_df)

    std_data, _ = generate_std_data(preprocessed_df, lloq=0.0, uloq=100.0)

    # For 3 concentrations, mapping is 20->STD3, 40->STD2, 80->STD1.
    run_2_row = std_data.loc[std_data["Run ID"] == "*2"].iloc[0]
    assert run_2_row["BCC_STD2"] == "N/A"
