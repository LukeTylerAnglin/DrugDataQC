from __future__ import annotations

import argparse
import logging
import math
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

LOGGER = logging.getLogger(__name__)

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

STRING_COLUMNS = ["Sample Label", "Sample Kind", "Sample Status"]

PREPROCESSED_ONLY_COLUMNS = [
    "label_token_1",
    "label_token_2",
    "label_token_3",
    "label_part_count",
    "label_set_number",
    "label_concentration",
]

DATE_COLUMNS = ["Assay Date"]
INTEGER_COLUMNS = ["Run ID", "Replicate Number"]
FLOAT_COLUMNS = [
    "Nominal Concentration",
    "Mean of Response",
    "Mean of Indiv Conc",
    "%CV of Indiv Conc",
    "%RE of Mean of Indiv Conc",
]


def _log_step(scope: str, step: str, details: str | None = None) -> None:
    """Emit a consistent, test-friendly step log line."""
    message = f"[{scope}] {step}"
    if details:
        message = f"{message} | {details}"
    LOGGER.info(message)


def _is_non_empty_value(series: pd.Series) -> pd.Series:
    """True when a raw cell contains a meaningful value (empty/null should be allowed)."""
    as_string = series.astype("string")
    return as_string.notna() & as_string.str.strip().ne("")


def _is_preprocessed_df(input_df: pd.DataFrame) -> bool:
    """Detect if label-parsed preprocessing has already been applied."""
    return "Sample Label" not in input_df.columns and set(PREPROCESSED_ONLY_COLUMNS).issubset(input_df.columns)


def _expected_type_for_column(column: str) -> str:
    """Human-readable schema type labels for diagnostics."""
    if column in STRING_COLUMNS:
        return "string"
    if column in DATE_COLUMNS:
        return "date"
    if column in INTEGER_COLUMNS:
        return "integer"
    return "float"


def _format_stats_concentration_label(value: float) -> str:
    """Render concentration labels for STD stats columns (e.g. 20.0, 40.0)."""
    value = float(value)
    return f"{value:.1f}" if value.is_integer() else format(value, ".10g")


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


def _collect_schema_invalid_rows(
    raw_df: pd.DataFrame,
    normalized_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Identify rows with non-empty values that do not adhere to schema typing.

    Empty values are intentionally treated as valid per assignment clarification.
    """
    invalid_entries: list[dict[str, object]] = []

    for column in STRING_COLUMNS:
        non_empty_mask = _is_non_empty_value(raw_df[column])
        string_type_invalid = non_empty_mask & ~raw_df[column].map(lambda value: isinstance(value, str))
        for row_index in raw_df.index[string_type_invalid]:
            invalid_entries.append(
                {
                    "row_index": int(row_index),
                    "invalid_columns": column,
                    "reasons": "non-empty value is not a string",
                }
            )

    for column in DATE_COLUMNS:
        non_empty_mask = _is_non_empty_value(raw_df[column])
        invalid_mask = non_empty_mask & normalized_df[column].isna()
        for row_index in raw_df.index[invalid_mask]:
            invalid_entries.append(
                {
                    "row_index": int(row_index),
                    "invalid_columns": column,
                    "reasons": "invalid date value",
                }
            )

    for column in INTEGER_COLUMNS:
        non_empty_mask = _is_non_empty_value(raw_df[column])
        numeric = normalized_df[column]

        parse_invalid = non_empty_mask & numeric.isna()
        for row_index in raw_df.index[parse_invalid]:
            invalid_entries.append(
                {
                    "row_index": int(row_index),
                    "invalid_columns": column,
                    "reasons": "non-empty value is not numeric",
                }
            )

        integer_invalid = non_empty_mask & numeric.notna() & (numeric % 1 != 0)
        for row_index in raw_df.index[integer_invalid]:
            invalid_entries.append(
                {
                    "row_index": int(row_index),
                    "invalid_columns": column,
                    "reasons": "numeric value is not an integer",
                }
            )

    for column in FLOAT_COLUMNS:
        non_empty_mask = _is_non_empty_value(raw_df[column])
        parse_invalid = non_empty_mask & normalized_df[column].isna()
        for row_index in raw_df.index[parse_invalid]:
            invalid_entries.append(
                {
                    "row_index": int(row_index),
                    "invalid_columns": column,
                    "reasons": "non-empty value is not numeric",
                }
            )

    if not invalid_entries:
        return pd.DataFrame(columns=["row_index", "invalid_columns", "reasons"])

    details = pd.DataFrame(invalid_entries).sort_values(["row_index", "invalid_columns"]).reset_index(drop=True)
    summary = (
        details.groupby("row_index", as_index=False)
        .agg(
            invalid_columns=("invalid_columns", lambda s: ", ".join(sorted(set(s)))),
            reasons=("reasons", lambda s: "; ".join(sorted(set(s)))),
        )
        .sort_values("row_index")
        .reset_index(drop=True)
    )
    return summary


def _build_schema_quality_report(
    raw_df: pd.DataFrame,
    normalized_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Summarize empties and non-empty parse failures for schema-typed columns.

    This explicitly shows that empty values are preserved while invalid non-empty
    values are flagged.
    """
    report_rows: list[dict[str, object]] = []
    schema_columns = [*STRING_COLUMNS, *DATE_COLUMNS, *INTEGER_COLUMNS, *FLOAT_COLUMNS]

    for column in schema_columns:
        non_empty_mask = _is_non_empty_value(raw_df[column])
        numeric_or_date = normalized_df[column]
        if column in STRING_COLUMNS:
            parse_failed_non_empty = non_empty_mask & ~raw_df[column].map(lambda value: isinstance(value, str))
        else:
            parse_failed_non_empty = non_empty_mask & numeric_or_date.isna()
        non_integer_numeric = (
            non_empty_mask & numeric_or_date.notna() & (numeric_or_date % 1 != 0)
            if column in INTEGER_COLUMNS
            else pd.Series([False] * len(raw_df), index=raw_df.index)
        )

        report_rows.append(
            {
                "column": column,
                "expected_type": _expected_type_for_column(column),
                "rows_total": int(len(raw_df)),
                "non_empty_values": int(non_empty_mask.sum()),
                "empty_values": int((~non_empty_mask).sum()),
                "parse_failed_non_empty": int(parse_failed_non_empty.sum()),
                "non_integer_numeric": int(non_integer_numeric.sum()),
            }
        )

    return pd.DataFrame(report_rows)


def build_schema_quality_report(input_df: pd.DataFrame) -> pd.DataFrame:
    """Public helper for exploratory analysis of schema adherence."""
    normalized = _normalize_input_df(input_df)
    return _build_schema_quality_report(input_df, normalized)


def preprocess_input_data(input_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Build a cleaned, label-parsed dataframe for all downstream assignment logic.

    This preprocessing step intentionally:
    - splits `Sample Label` into explicit columns,
    - derives reusable numeric fields from the split tokens,
    - drops the original `Sample Label` column before core table logic runs.
    - logs and removes rows where non-empty values do not match schema typing.
    - keeps rows where fields are empty/null.
    """
    _log_step("PREPROCESS", "1/8 Start", f"input_rows={len(input_df)}")
    normalized = _normalize_input_df(input_df)
    _log_step("PREPROCESS", "2/8 Normalized shared schema/types", f"rows={len(normalized)}")

    quality_report = _build_schema_quality_report(input_df, normalized)
    parse_failed_total = int(quality_report["parse_failed_non_empty"].sum())
    empty_total = int(quality_report["empty_values"].sum())
    _log_step(
        "PREPROCESS",
        "3/8 Built schema quality report",
        f"empty_values={empty_total} parse_failed_non_empty={parse_failed_total}",
    )
    LOGGER.info("[PREPROCESS] Schema quality report:\n%s", quality_report.to_string(index=False))

    invalid_row_log = _collect_schema_invalid_rows(input_df, normalized)
    _log_step("PREPROCESS", "4/8 Evaluated schema-invalid rows", f"invalid_rows={len(invalid_row_log)}")
    df = normalized.copy()

    if not invalid_row_log.empty:
        invalid_indices = invalid_row_log["row_index"].tolist()
        df = df.drop(index=invalid_indices).copy()
        _log_step("PREPROCESS", "5/8 Dropped schema-invalid rows", f"remaining_rows={len(df)}")
        LOGGER.warning(
            "Dropped %d schema-invalid row(s). Empty values were retained.",
            len(invalid_row_log),
        )
        preview = invalid_row_log.head(20).to_string(index=False)
        LOGGER.warning("Invalid row log preview (first %d rows):\n%s", min(20, len(invalid_row_log)), preview)
    else:
        _log_step("PREPROCESS", "5/8 No schema-invalid rows dropped", f"remaining_rows={len(df)}")

    # Split up to 3 tokens to cover both formats:
    # - QC format:  LEVEL_SET_CONC
    # - STD format: STD_CONC
    split_tokens = df["Sample Label"].str.split("_", n=2, expand=True)
    split_tokens = split_tokens.reindex(columns=[0, 1, 2])
    _log_step("PREPROCESS", "6/8 Split Sample Label tokens")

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
    _log_step("PREPROCESS", "7/8 Derived parsed label columns")

    # We drop raw label text so downstream logic uses explicit parsed columns only.
    df = df.drop(columns=["Sample Label"])
    _log_step("PREPROCESS", "8/8 Completed preprocessing", f"output_rows={len(df)} output_cols={len(df.columns)}")
    return df, invalid_row_log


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


def _compute_qc_base_failed_runs(qc_df: pd.DataFrame) -> set[int]:
    """
    Compute QC run failures from QC-only rules.

    Rule mapping from assignment:
    - fail if any QC level has < 1/2 valid sets
    - OR fail if overall valid sets < 2/3
    """
    if qc_df.empty:
        return set()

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
    return failed_by_level | failed_by_total


def _compute_qc_base_failed_runs_from_preprocessed(preprocessed: pd.DataFrame) -> set[int]:
    """Build QC set validity from preprocessed input and return QC base failed runs."""
    qc_df = preprocessed[
        preprocessed["Sample Kind"].str.upper().eq("QC") & preprocessed["Replicate Number"].eq(1)
    ].copy()

    if qc_df.empty:
        return set()

    qc_df["qc_level"] = qc_df["label_token_1"]
    qc_df["qc_set_number"] = qc_df["label_set_number"]
    qc_df["qc_concentration"] = qc_df["label_concentration"]
    qc_df["Run ID"] = pd.to_numeric(qc_df["Run ID"], errors="coerce").astype("Int64")

    qc_df = qc_df.dropna(
        subset=[
            "Run ID",
            "qc_level",
            "qc_set_number",
            "qc_concentration",
            "%CV of Indiv Conc",
            "%RE of Mean of Indiv Conc",
        ]
    ).copy()

    if qc_df.empty:
        return set()

    qc_df["cv_rounded"] = qc_df["%CV of Indiv Conc"].round(1)
    qc_df["re_rounded_abs"] = qc_df["%RE of Mean of Indiv Conc"].round(1).abs()
    qc_df["set_valid"] = ~((qc_df["cv_rounded"] > 20.0) | (qc_df["re_rounded_abs"] > 20.0))

    return _compute_qc_base_failed_runs(qc_df)


def _has_two_consecutive_invalid(valid_sequence: Sequence[bool]) -> bool:
    """Return True when at least one adjacent pair of set-valid flags is both False."""
    for index in range(len(valid_sequence) - 1):
        if (not valid_sequence[index]) and (not valid_sequence[index + 1]):
            return True
    return False


def _coerce_scalar_to_int(value: object) -> int | None:
    """Convert scalar-like values (including numpy scalars) to int when safe."""
    if value is None or value is pd.NA:
        return None

    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if math.isnan(value):
            return None
        return int(value) if value.is_integer() else None

    # Handle numpy/pandas scalar wrappers without relying on dynamic attribute typing.
    item_method = getattr(value, "item", None)
    if callable(item_method):
        try:
            unwrapped = item_method()
        except Exception:
            return None
        if unwrapped is value:
            return None
        return _coerce_scalar_to_int(unwrapped)

    return None


def _build_std_base_sets(
    preprocessed: pd.DataFrame,
    lloq: float,
    uloq: float,
) -> tuple[pd.DataFrame, list[float], list[str]]:
    """
    Build normalized STD set rows used for STD output and cross-table run-failure logic.

    The returned dataframe contains one row per (Run ID, concentration) after:
    - STANDARD + replicate #1 filtering,
    - LLOQ/ULOQ concentration filtering,
    - expansion to a full run x concentration grid (missing sets become invalid).
    """
    std_raw = preprocessed[
        preprocessed["Sample Kind"].str.upper().eq("STANDARD") & preprocessed["Replicate Number"].eq(1)
    ].copy()

    std_raw["Run ID"] = pd.to_numeric(std_raw["Run ID"], errors="coerce").astype("Int64")
    std_raw["std_concentration"] = pd.to_numeric(std_raw["Nominal Concentration"], errors="coerce")
    std_raw = std_raw.dropna(subset=["Run ID", "Assay Date", "std_concentration"]).copy()

    std_raw = std_raw[std_raw["std_concentration"].between(lloq, uloq, inclusive="both")].copy()
    concentrations = sorted(std_raw["std_concentration"].dropna().unique().tolist())
    if not concentrations:
        return pd.DataFrame(), [], []

    level_map = {
        concentration: f"STD{len(concentrations) - index}"
        for index, concentration in enumerate(concentrations)
    }
    ordered_levels = [level_map[concentration] for concentration in concentrations]

    status_deactivated = std_raw["Sample Status"].astype("string").str.upper().eq("DEACTIVATED").fillna(False)
    numeric_value_present = std_raw["Mean of Indiv Conc"].notna()
    std_raw["set_valid"] = (~status_deactivated) & numeric_value_present
    std_raw["mean_indiv_conc_numeric"] = std_raw["Mean of Indiv Conc"]

    # In edge-case data, there may be duplicate rows for the same run+concentration.
    # Keep the first deterministic row after sorting.
    std_raw = std_raw.sort_values(["Run ID", "std_concentration", "Assay Date"]).drop_duplicates(
        subset=["Run ID", "std_concentration"],
        keep="first",
    )

    runs_df = std_raw.sort_values(["Run ID", "Assay Date"]).drop_duplicates(
        subset=["Run ID"],
        keep="first",
    )[["Run ID", "Assay Date"]]
    concentration_df = pd.DataFrame({"std_concentration": concentrations})

    # Expand to a complete run x concentration grid so missing sets are treated as invalid.
    std_grid = runs_df.merge(concentration_df, how="cross")
    std_grid = std_grid.merge(
        std_raw[["Run ID", "std_concentration", "set_valid", "mean_indiv_conc_numeric"]],
        on=["Run ID", "std_concentration"],
        how="left",
    )

    std_grid["set_valid"] = std_grid["set_valid"].fillna(False)
    std_grid["set_failed"] = ~std_grid["set_valid"]
    std_grid["std_level"] = std_grid["std_concentration"].map(level_map)
    std_grid["std_value"] = std_grid["mean_indiv_conc_numeric"].map(_format_result_value)
    std_grid.loc[std_grid["set_failed"], "std_value"] = "N/A"

    std_grid = std_grid.sort_values(["Run ID", "std_concentration"]).reset_index(drop=True)
    return std_grid, concentrations, ordered_levels


def _compute_std_base_failed_runs(std_sets: pd.DataFrame) -> set[int]:
    """
    Compute STD run failures from STD-only rules.

    Rule mapping from assignment:
    - fail if valid sets < 3/4
    - OR fail if two consecutive sets are invalid
    """
    if std_sets.empty:
        return set()

    failed_runs: set[int] = set()
    for run_id, run_group in std_sets.groupby("Run ID", dropna=False):
        run_id_int = _coerce_scalar_to_int(run_id)
        if run_id_int is None:
            continue

        run_group = run_group.sort_values("std_concentration")
        valid_sequence = [bool(value) for value in run_group["set_valid"].tolist()]

        total_sets = len(valid_sequence)
        valid_sets = sum(valid_sequence)
        fails_min_ratio = total_sets > 0 and (valid_sets < (0.75 * total_sets))
        fails_consecutive = _has_two_consecutive_invalid(valid_sequence)

        if fails_min_ratio or fails_consecutive:
            failed_runs.add(run_id_int)

    return failed_runs


def _compute_std_base_failed_runs_from_preprocessed(
    preprocessed: pd.DataFrame,
    lloq: float,
    uloq: float,
) -> set[int]:
    """Build STD set validity from preprocessed input and return STD base failed runs."""
    std_sets, _, _ = _build_std_base_sets(preprocessed, lloq, uloq)
    return _compute_std_base_failed_runs(std_sets)


def generate_qc_data(
    input_df: pd.DataFrame,
    lloq: float = 15.0,
    uloq: float = 1300.0,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Transform the input data into QC_Data and QC statistics tables.

    Current assumption:
    - Run-level failure uses union policy for circular dependency:
      final_failed_runs = qc_base_failed_runs ∪ std_base_failed_runs.
    - lloq/uloq are needed here so QC can evaluate the STD side consistently.
    """
    _log_step("QC_Data", "1/10 Start")
    if _is_preprocessed_df(input_df):
        preprocessed = input_df.copy()
        _log_step("QC_Data", "2/10 Using preprocessed input", f"rows={len(preprocessed)}")
    else:
        preprocessed, _ = preprocess_input_data(input_df)
        _log_step("QC_Data", "2/10 Preprocessed raw input", f"rows={len(preprocessed)}")

    # Prompt-defined filter: only QC samples and only replicate #1 are part of QC_Data.
    qc_df = preprocessed[
        preprocessed["Sample Kind"].str.upper().eq("QC") & preprocessed["Replicate Number"].eq(1)
    ].copy()
    _log_step("QC_Data", "3/10 Applied QC filters", f"qc_candidate_rows={len(qc_df)}")

    # Preprocessing already split labels; here we map generic split columns to QC-specific names.
    qc_df["qc_level"] = qc_df["label_token_1"]
    qc_df["qc_set_number"] = qc_df["label_set_number"]
    qc_df["qc_concentration"] = qc_df["label_concentration"]
    qc_df["Run ID"] = pd.to_numeric(qc_df["Run ID"], errors="coerce").astype("Int64")
    _log_step("QC_Data", "4/10 Mapped QC parsed columns")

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
    _log_step("QC_Data", "5/10 Dropped QC rows missing required fields", f"valid_qc_rows={len(qc_df)}")

    # Set-level failure uses values rounded to 1 decimal as required by the prompt.
    qc_df["cv_rounded"] = qc_df["%CV of Indiv Conc"].round(1)
    qc_df["re_rounded_abs"] = qc_df["%RE of Mean of Indiv Conc"].round(1).abs()
    qc_df["set_failed"] = (qc_df["cv_rounded"] > 20.0) | (qc_df["re_rounded_abs"] > 20.0)
    qc_df["set_valid"] = ~qc_df["set_failed"]
    _log_step(
        "QC_Data",
        "6/10 Evaluated QC set acceptance",
        f"failed_sets={int(qc_df['set_failed'].sum())} valid_sets={int(qc_df['set_valid'].sum())}",
    )

    qc_df["result_value"] = qc_df["Mean of Indiv Conc"].map(_format_result_value)
    qc_df.loc[qc_df["set_failed"], "result_value"] = "#" + qc_df.loc[qc_df["set_failed"], "result_value"]

    # Resolve circular QC/STD run dependency via union policy.
    qc_base_failed_runs = _compute_qc_base_failed_runs(qc_df)
    std_base_failed_runs = _compute_std_base_failed_runs_from_preprocessed(preprocessed, lloq, uloq)
    failed_runs = qc_base_failed_runs | std_base_failed_runs
    _log_step(
        "QC_Data",
        "7/10 Evaluated QC run acceptance",
        (
            f"qc_base_failed={sorted(qc_base_failed_runs)} "
            f"std_base_failed={sorted(std_base_failed_runs)} "
            f"final_failed={sorted(failed_runs)}"
        ),
    )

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
    _log_step("QC_Data", "8/10 Built QC wide output table", f"rows={len(qc_data)}")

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
    _log_step("QC_Data", "9/10 Applied failed-run markers to Run ID")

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
    _log_step("QC_Data", "10/10 Built QC stats table", f"shape={qc_stats.shape}")

    return qc_data, qc_stats


def generate_std_data(
    input_df: pd.DataFrame,
    lloq: float,
    uloq: float,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Transform input into STD_Data and STD stats according to assignment rules.

    Assignment mapping:
    - Filter STANDARD + replicate #1.
    - Ignore concentrations outside [LLOQ, ULOQ].
    - Reverse-map concentration order to STD levels.
    - Mark invalid sets as "N/A" when deactivated or non-numeric.
    - Fail runs when:
      1) <3/4 sets valid, OR
      2) two consecutive sets invalid, OR
      3) run failed in QC.
    - Prefix failed run IDs with "*".
    - Stats ignore rejected sets and rejected runs.
    """
    _log_step("STD_Data", "1/10 Start")
    if _is_preprocessed_df(input_df):
        preprocessed = input_df.copy()
        _log_step("STD_Data", "2/10 Using preprocessed input", f"rows={len(preprocessed)}")
    else:
        preprocessed, _ = preprocess_input_data(input_df)
        _log_step("STD_Data", "2/10 Preprocessed raw input", f"rows={len(preprocessed)}")

    # Raw STD candidate count before LLOQ/ULOQ restriction.
    std_candidates = preprocessed[
        preprocessed["Sample Kind"].str.upper().eq("STANDARD") & preprocessed["Replicate Number"].eq(1)
    ]
    _log_step("STD_Data", "3/10 Applied STANDARD+replicate filters", f"std_candidate_rows={len(std_candidates)}")

    std_sets, concentrations, ordered_levels = _build_std_base_sets(preprocessed, lloq, uloq)
    _log_step(
        "STD_Data",
        "4/10 Applied LLOQ/ULOQ and built STD set grid",
        (
            f"grid_rows={len(std_sets)} "
            f"runs={std_sets['Run ID'].nunique() if not std_sets.empty else 0} "
            f"concentrations={len(concentrations)}"
        ),
    )

    if not concentrations or std_sets.empty:
        _log_step("STD_Data", "5/10 No STD concentrations remain after filtering")
        empty_stats = pd.DataFrame(
            {"Row Label": ["Inter-Assay Mean", "Inter-Assay SD", "Inter-Assay %CV", "Inter-Assay %RE"]}
        )
        return pd.DataFrame(columns=["Run ID", "Assay Date"]), empty_stats

    _log_step("STD_Data", "5/10 Mapped concentrations to STD levels", f"levels={ordered_levels}")

    # Set validity is already computed in _build_std_base_sets with assignment rules.
    _log_step(
        "STD_Data",
        "6/10 Evaluated STD set acceptance",
        f"failed_sets={int(std_sets['set_failed'].sum())} valid_sets={int(std_sets['set_valid'].sum())}",
    )

    # Circular QC/STD dependency resolved via union policy.
    std_base_failed_runs = _compute_std_base_failed_runs(std_sets)
    qc_base_failed_runs = _compute_qc_base_failed_runs_from_preprocessed(preprocessed)
    failed_runs = std_base_failed_runs | qc_base_failed_runs
    _log_step(
        "STD_Data",
        "7/10 Evaluated STD run acceptance",
        (
            f"std_base_failed={sorted(std_base_failed_runs)} "
            f"qc_base_failed={sorted(qc_base_failed_runs)} "
            f"final_failed={sorted(failed_runs)}"
        ),
    )

    # Build one output row per run with one BCC cell per STD level.
    std_pivot = std_sets.pivot_table(
        index=["Run ID", "Assay Date"],
        columns="std_level",
        values="std_value",
        aggfunc="first",
    )
    for level in ordered_levels:
        if level not in std_pivot.columns:
            std_pivot[level] = pd.NA

    std_pivot = std_pivot[ordered_levels]
    std_pivot = std_pivot.rename(columns={level: f"BCC_{level}" for level in ordered_levels})
    std_data = std_pivot.reset_index()
    std_data.columns.name = None
    std_data = std_data.sort_values(["Run ID", "Assay Date"]).reset_index(drop=True)
    _log_step("STD_Data", "8/10 Built STD wide output table", f"rows={len(std_data)}")

    std_data["Run ID"] = pd.to_numeric(std_data["Run ID"], errors="coerce").astype("Int64")
    std_data = std_data.dropna(subset=["Run ID"]).copy()
    std_data["Run ID"] = std_data["Run ID"].astype("int64").astype(str)

    failed_run_labels = {str(run_id) for run_id in failed_runs}
    failed_mask = std_data["Run ID"].isin(failed_run_labels)
    std_data.loc[failed_mask, "Run ID"] = "*" + std_data.loc[failed_mask, "Run ID"]
    _log_step("STD_Data", "9/10 Applied failed-run markers to Run ID")

    # Stats table by nominal concentration, excluding rejected sets and rejected runs.
    accepted_std = std_sets[std_sets["set_valid"] & ~std_sets["Run ID"].isin(failed_runs)].copy()
    values_by_column: dict[str, pd.Series] = {}
    nominal_by_column: dict[str, float] = {}
    for concentration in concentrations:
        column_name = _format_stats_concentration_label(concentration)
        values_by_column[column_name] = accepted_std.loc[
            accepted_std["std_concentration"].eq(concentration),
            "mean_indiv_conc_numeric",
        ]
        nominal_by_column[column_name] = float(concentration)

    std_stats = _build_inter_assay_stats(values_by_column, nominal_by_column)
    _log_step("STD_Data", "10/10 Built STD stats table", f"shape={std_stats.shape}")

    return std_data, std_stats


def load_input_data(input_path: str | Path = "input_data.csv") -> pd.DataFrame:
    """Load the assignment input CSV using Pandas."""
    return pd.read_csv(input_path)


def write_output_tables(
    output_dir: Path,
    qc_data: pd.DataFrame,
    qc_stats: pd.DataFrame,
    std_data: pd.DataFrame,
    std_stats: pd.DataFrame,
    invalid_row_log: pd.DataFrame | None = None,
) -> None:
    """
    Persist assignment outputs so reviewers can inspect exact table artifacts.

    Files written:
    - output/qc_data.csv
    - output/qc_stats.csv
    - output/std_data.csv
    - output/std_stats.csv
    - output/invalid_rows.csv (only when non-empty)
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    qc_data.to_csv(output_dir / "qc_data.csv", index=False)
    qc_stats.to_csv(output_dir / "qc_stats.csv", index=False)
    std_data.to_csv(output_dir / "std_data.csv", index=False)
    std_stats.to_csv(output_dir / "std_stats.csv", index=False)

    if invalid_row_log is not None and not invalid_row_log.empty:
        invalid_row_log.to_csv(output_dir / "invalid_rows.csv", index=False)
    else:
        invalid_path = output_dir / "invalid_rows.csv"
        if invalid_path.exists():
            invalid_path.unlink()


def _build_cli_parser() -> argparse.ArgumentParser:
    """Create CLI for evaluator-friendly execution."""
    parser = argparse.ArgumentParser(
        description="Generate QC/STD assignment tables and write CSV outputs.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("input_data.csv"),
        help="Path to input CSV (default: input_data.csv).",
    )
    parser.add_argument(
        "--lloq",
        type=float,
        default=15.0,
        help="Lower limit of quantitation (default: 15.0).",
    )
    parser.add_argument(
        "--uloq",
        type=float,
        default=1300.0,
        help="Upper limit of quantitation (default: 1300.0).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Directory to write output CSV files (default: output).",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging verbosity (default: INFO).",
    )
    return parser


if __name__ == "__main__":
    args = _build_cli_parser().parse_args()
    logging.basicConfig(level=getattr(logging, args.log_level), format="%(levelname)s %(message)s")
    lloq = args.lloq
    uloq = args.uloq
    output_dir = args.output_dir
    input_df = load_input_data(args.input)
    preprocessed_df, invalid_row_log = preprocess_input_data(input_df)

    if not invalid_row_log.empty:
        print("\nDropped schema-invalid rows:")
        print(invalid_row_log)

    # Pass the same LLOQ/ULOQ to both generators so cross-table run-failure logic aligns.
    qc_data, qc_stats = generate_qc_data(preprocessed_df, lloq, uloq)
    print("QC_Data")
    print(qc_data)
    print("\nQC_Stats")
    print(qc_stats)

    std_bcc_data, std_bcc_stats = generate_std_data(preprocessed_df, lloq, uloq)
    print("\nSTD_Data")
    print(std_bcc_data)
    print("\nSTD_Stats")
    print(std_bcc_stats)

    write_output_tables(
        output_dir=output_dir,
        qc_data=qc_data,
        qc_stats=qc_stats,
        std_data=std_bcc_data,
        std_stats=std_bcc_stats,
        invalid_row_log=invalid_row_log,
    )
    _log_step("OUTPUT", "1/1 Wrote output tables", f"dir={output_dir.resolve()}")
