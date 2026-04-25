from __future__ import annotations

import logging

import pandas as pd

from main import REQUIRED_COLUMNS, build_schema_quality_report, load_input_data, preprocess_input_data


def _print_section(title: str) -> None:
    print(f"\n{'=' * 20} {title} {'=' * 20}")


def _build_demo_rows() -> pd.DataFrame:
    base = {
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
    rows = [
        base,
        {**base, "Run ID": 2, "Mean of Indiv Conc": "abc"},  # invalid non-empty -> should be dropped
        {**base, "Run ID": 3, "Mean of Indiv Conc": ""},  # empty -> should be kept
        {**base, "Run ID": 4, "Sample Label": "STD_40", "Sample Kind": "STANDARD"},  # STD label shape
    ]
    return pd.DataFrame(rows, columns=REQUIRED_COLUMNS)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    _print_section("REAL DATA QUALITY")
    raw_df = load_input_data()
    quality_report = build_schema_quality_report(raw_df)
    print(quality_report.to_string(index=False))

    preprocessed_df, invalid_row_log = preprocess_input_data(raw_df)
    print(f"\npreprocessed rows: {len(preprocessed_df)}")
    print(f"invalid rows dropped: {len(invalid_row_log)}")
    if not invalid_row_log.empty:
        print(invalid_row_log.to_string(index=False))

    _print_section("PARSED LABEL SAMPLE")
    columns = [
        "Sample Kind",
        "label_token_1",
        "label_token_2",
        "label_token_3",
        "label_set_number",
        "label_concentration",
    ]
    print(preprocessed_df[columns].head(12).to_string(index=False))

    _print_section("DEMO: EMPTY VS INVALID NON-EMPTY")
    demo_df = _build_demo_rows()
    demo_quality = build_schema_quality_report(demo_df)
    print(demo_quality.to_string(index=False))

    demo_preprocessed, demo_invalid = preprocess_input_data(demo_df)
    print(f"\ndemo preprocessed rows: {len(demo_preprocessed)}")
    print(f"demo invalid rows dropped: {len(demo_invalid)}")
    if not demo_invalid.empty:
        print(demo_invalid.to_string(index=False))
    print(
        demo_preprocessed[
            [
                "Run ID",
                "Sample Kind",
                "Mean of Indiv Conc",
                "label_token_1",
                "label_token_2",
                "label_token_3",
                "label_set_number",
                "label_concentration",
            ]
        ].to_string(index=False)
    )


if __name__ == "__main__":
    main()
