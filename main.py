from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

REQUIRED_COLUMNS = [
    "Assay Date",
    "Run ID",
    "Sample Label",
    "Sample Kind",
    "Sample Status",
    "Replicate Number",
    "Nominal Concentration",
    "Mean of Response",
    "Mean of Indiv Conc",
    "%CV of Indiv Conc",
    "%RE of Mean of Indiv Conc",
]

def _format_numeric_label(value: float) -> str:
    """Render concentration labels consistently (e.g. 60.0 -> '60')."""
    value = float(value)
    return str(int(value)) if value.is_integer() else str(value)


def _format_result_value(value: float) -> str:
    """Render result values as strings without unnecessary trailing zeros."""
    if pd.isna(value):
        return ""
    return format(float(value), ".10g")


def _require_columns(input_df: pd.DataFrame) -> None:
    """Fail fast when required assignment columns are missing."""
    missing = [column for column in REQUIRED_COLUMNS if column not in input_df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")


def _normalize_input_df(input_df: pd.DataFrame) -> pd.DataFrame:
    """
    Normalize shared input fields before QC/STD-specific logic.

    Notes:
    - We coerce numeric/date types because the prompt explicitly warns about invalid types.
    - We trim key string fields because leading/trailing whitespace should not break filters.
    """
    _require_columns(input_df)
    df = input_df.copy()

    for column in ("Sample Label", "Sample Kind", "Sample Status"):
        df[column] = df[column].astype("string").str.strip()

    df["Assay Date"] = pd.to_datetime(df["Assay Date"], errors="coerce").dt.date

    numeric_columns = [
        "Run ID",
        "Replicate Number",
        "Nominal Concentration",
        "Mean of Response",
        "Mean of Indiv Conc",
        "%CV of Indiv Conc",
        "%RE of Mean of Indiv Conc",
    ]
    for column in numeric_columns:
        df[column] = pd.to_numeric(df[column], errors="coerce")

    return df


def preprocess_input_data(input_df: pd.DataFrame) -> pd.DataFrame:
    """
    Build a cleaned, label-parsed dataframe for all downstream assignment logic.

    This preprocessing step intentionally:
    - splits `Sample Label` into explicit columns,
    - derives reusable numeric fields from the split tokens,
    - drops the original `Sample Label` column before core table logic runs.
    """
    normalized = _normalize_input_df(input_df)
    df = normalized.copy()

    # Split up to 3 tokens to cover both formats:
    # - QC format:  LEVEL_SET_CONC
    # - STD format: STD_CONC
    split_tokens = df["Sample Label"].str.split("_", n=2, expand=True)
    split_tokens = split_tokens.reindex(columns=[0, 1, 2])

    df["label_token_1"] = split_tokens[0].astype("string")
    df["label_token_2"] = split_tokens[1].astype("string")
    df["label_token_3"] = split_tokens[2].astype("string")

    df["label_part_count"] = df["Sample Label"].str.count("_").add(1)

    # For QC labels, set number lives in token 2; for STD labels token 2 is concentration.
    df["label_set_number"] = pd.to_numeric(
        split_tokens[1].where(df["label_part_count"].eq(3)),
        errors="coerce",
    )

    # Concentration is token 3 for QC labels, token 2 for STD labels.
    concentration_source = split_tokens[2].where(df["label_part_count"].eq(3), split_tokens[1])
    df["label_concentration"] = pd.to_numeric(concentration_source, errors="coerce")

    # We drop raw label text so downstream logic uses explicit parsed columns only.
    df = df.drop(columns=["Sample Label"])
    return df


def _build_inter_assay_stats(
    values_by_column: dict[str, pd.Series],
    nominal_by_column: dict[str, float],
) -> pd.DataFrame:
    """
    Build the 4-row inter-assay stats table for the provided result columns.

    Each column in values_by_column should already contain only accepted numeric values.
    """
    row_labels = ["Inter-Assay Mean", "Inter-Assay SD", "Inter-Assay %CV", "Inter-Assay %RE"]
    stats_payload: dict[str, Sequence[float | str]] = {"Row Label": row_labels}

    for column_name, series in values_by_column.items():
        numeric = pd.to_numeric(series, errors="coerce").dropna()
        nominal = nominal_by_column[column_name]

        mean = numeric.mean() if not numeric.empty else float("nan")
        sd = numeric.std(ddof=1) if len(numeric) > 1 else float("nan")
        cv = (sd / mean * 100.0) if pd.notna(sd) and pd.notna(mean) and mean != 0 else float("nan")
        re = ((mean - nominal) / nominal * 100.0) if pd.notna(mean) and nominal != 0 else float("nan")

        stats_payload[column_name] = [mean, sd, cv, re]

    return pd.DataFrame(stats_payload)


def generate_qc_data(input_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Transform the input data into QC_Data and QC statistics tables.

    Current assumption:
    - Run-level QC failure is computed from QC-only rules in this phase.
    - Cross-table QC<->STD failure propagation will be integrated when STD_Data is implemented.
    """
    preprocessed = preprocess_input_data(input_df)

    # Prompt-defined filter: only QC samples and only replicate #1 are part of QC_Data.
    qc_df = preprocessed[
        preprocessed["Sample Kind"].str.upper().eq("QC") & preprocessed["Replicate Number"].eq(1)
    ].copy()

    # Preprocessing already split labels; here we map generic split columns to QC-specific names.
    qc_df["qc_level"] = qc_df["label_token_1"]
    qc_df["qc_set_number"] = qc_df["label_set_number"]
    qc_df["qc_concentration"] = qc_df["label_concentration"]
    qc_df["Run ID"] = pd.to_numeric(qc_df["Run ID"], errors="coerce").astype("Int64")

    # Remove rows that cannot form a valid QC set row in the output table.
    qc_df = qc_df.dropna(
        subset=[
            "Run ID",
            "Assay Date",
            "qc_level",
            "qc_set_number",
            "qc_concentration",
            "Mean of Indiv Conc",
            "%CV of Indiv Conc",
            "%RE of Mean of Indiv Conc",
        ]
    ).copy()

    # Set-level failure uses values rounded to 1 decimal as required by the prompt.
    qc_df["cv_rounded"] = qc_df["%CV of Indiv Conc"].round(1)
    qc_df["re_rounded_abs"] = qc_df["%RE of Mean of Indiv Conc"].round(1).abs()
    qc_df["set_failed"] = (qc_df["cv_rounded"] > 20.0) | (qc_df["re_rounded_abs"] > 20.0)
    qc_df["set_valid"] = ~qc_df["set_failed"]

    qc_df["result_value"] = qc_df["Mean of Indiv Conc"].map(_format_result_value)
    qc_df.loc[qc_df["set_failed"], "result_value"] = "#" + qc_df.loc[qc_df["set_failed"], "result_value"]

    # Run-level QC failure (QC-only base criteria for phase 1).
    by_level = (
        qc_df.groupby(["Run ID", "qc_level"], dropna=False)["set_valid"]
        .agg(valid_count="sum", total_count="size")
        .reset_index()
    )
    failed_by_level: set[int] = {
        int(run_id)
        for run_id in by_level.loc[
            by_level["valid_count"] < (by_level["total_count"] / 2.0),
            "Run ID",
        ]
        .dropna()
        .tolist()
    }

    by_run = (
        qc_df.groupby("Run ID", dropna=False)["set_valid"]
        .agg(valid_count="sum", total_count="size")
        .reset_index()
    )
    failed_by_total: set[int] = {
        int(run_id)
        for run_id in by_run.loc[
            by_run["valid_count"] < ((2.0 / 3.0) * by_run["total_count"]),
            "Run ID",
        ]
        .dropna()
        .tolist()
    }
    failed_runs = failed_by_level | failed_by_total

    index_columns = ["Run ID", "Assay Date", "qc_set_number"]
    concentrations = sorted(qc_df["qc_concentration"].dropna().unique().tolist())

    result_pivot = qc_df.pivot_table(
        index=index_columns,
        columns="qc_concentration",
        values="result_value",
        aggfunc="first",
    )
    cv_pivot = qc_df.pivot_table(
        index=index_columns,
        columns="qc_concentration",
        values="%CV of Indiv Conc",
        aggfunc="first",
    )
    re_pivot = qc_df.pivot_table(
        index=index_columns,
        columns="qc_concentration",
        values="%RE of Mean of Indiv Conc",
        aggfunc="first",
    )

    result_columns = {conc: f"Result_{_format_numeric_label(conc)}" for conc in concentrations}
    cv_columns = {conc: f"%CV_{_format_numeric_label(conc)}" for conc in concentrations}
    re_columns = {conc: f"%RE_{_format_numeric_label(conc)}" for conc in concentrations}

    result_pivot = result_pivot.rename(columns=result_columns)
    cv_pivot = cv_pivot.rename(columns=cv_columns)
    re_pivot = re_pivot.rename(columns=re_columns)

    qc_data = result_pivot.join(cv_pivot).join(re_pivot).reset_index()
    qc_data.columns.name = None

    ordered_dynamic_columns: list[str] = []
    for concentration in concentrations:
        label = _format_numeric_label(concentration)
        ordered_dynamic_columns.extend([f"Result_{label}", f"%CV_{label}", f"%RE_{label}"])

    qc_data = qc_data[["Run ID", "Assay Date", "qc_set_number", *ordered_dynamic_columns]].copy()
    qc_data = qc_data.sort_values(["Run ID", "Assay Date", "qc_set_number"]).reset_index(drop=True)

    # Prefix failed run IDs after row-level table assembly.
    qc_data["Run ID"] = pd.to_numeric(qc_data["Run ID"], errors="coerce").astype("Int64")
    qc_data = qc_data.dropna(subset=["Run ID"]).copy()
    qc_data["Run ID"] = qc_data["Run ID"].astype("int64").astype(str)

    failed_run_labels = {str(run_id) for run_id in failed_runs}
    failed_mask = qc_data["Run ID"].isin(failed_run_labels)
    qc_data.loc[failed_mask, "Run ID"] = "#" + qc_data.loc[failed_mask, "Run ID"]
    qc_data = qc_data.drop(columns=["qc_set_number"])

    # Stats: ignore failed sets and failed runs.
    accepted_qc = qc_df[qc_df["set_valid"] & ~qc_df["Run ID"].isin(failed_runs)].copy()
    values_by_column: dict[str, pd.Series] = {}
    nominal_by_column: dict[str, float] = {}

    for concentration in concentrations:
        label = f"Result_{_format_numeric_label(concentration)}"
        values_by_column[label] = accepted_qc.loc[
            accepted_qc["qc_concentration"].eq(concentration),
            "Mean of Indiv Conc",
        ]
        nominal_by_column[label] = float(concentration)

    qc_stats = _build_inter_assay_stats(values_by_column, nominal_by_column)

    return qc_data, qc_stats


def generate_std_data(
    input_df: pd.DataFrame,
    lloq: float,
    uloq: float,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Transform the input into STD BCC tables.

    TODO(PHASE2):
    - Build STD main output table with BCC_STD* columns.
    - Build STD stats table.
    - Merge run-failure propagation between QC and STD tables.
    """
    _ = preprocess_input_data(input_df)
    _ = (lloq, uloq)
    return pd.DataFrame(), pd.DataFrame()


def load_input_data() -> pd.DataFrame:
    """Load the assignment input CSV using Pandas."""
    return pd.read_csv("input_data.csv")


if __name__ == "__main__":
    lloq = 15.0
    uloq = 1300.0
    input_df = load_input_data()

    qc_data, qc_stats = generate_qc_data(input_df)
    print("QC_Data")
    print(qc_data)
    print("\nQC_Stats")
    print(qc_stats)

    std_bcc_data, std_bcc_stats = generate_std_data(input_df, lloq, uloq)
    print("\nSTD_Data")
    print(std_bcc_data)
    print("\nSTD_Stats")
    print(std_bcc_stats)
