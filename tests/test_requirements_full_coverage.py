from __future__ import annotations

import math

import pandas as pd

from main import (
    REQUIRED_COLUMNS,
    generate_qc_data,
    generate_std_data,
    preprocess_input_data,
)


def _row(
    *,
    assay_date: str = "2025-01-01",
    run_id: int | float = 1,
    sample_label: str = "LQC_1_60",
    sample_kind: str = "QC",
    sample_status: str = "Active",
    replicate_number: int = 1,
    nominal_concentration: float = 60.0,
    mean_response: float | str = 100.0,
    mean_indiv_conc: float | str = 60.0,
    cv_indiv_conc: float = 1.0,
    re_mean_indiv_conc: float = 0.0,
) -> dict[str, object]:
    return {
        "Assay Date": assay_date,
        "Run ID": run_id,
        "Sample Label": sample_label,
        "Sample Kind": sample_kind,
        "Sample Status": sample_status,
        "Replicate Number": replicate_number,
        "Nominal Concentration": nominal_concentration,
        "Mean of Response": mean_response,
        "Mean of Indiv Conc": mean_indiv_conc,
        "%CV of Indiv Conc": cv_indiv_conc,
        "%RE of Mean of Indiv Conc": re_mean_indiv_conc,
    }


def _df(rows: list[dict[str, object]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=REQUIRED_COLUMNS)


def test_required_columns_are_enforced() -> None:
    df = _df([_row()]).drop(columns=["Sample Status"])
    try:
        preprocess_input_data(df)
    except ValueError as exc:
        assert "Missing required columns" in str(exc)
    else:
        raise AssertionError("Expected ValueError for missing required column")


def test_qc_filter_uses_sample_kind_and_replicate_number() -> None:
    rows = [
        _row(sample_label="LQC_1_60", sample_kind="QC", replicate_number=1),
        _row(sample_label="LQC_1_60", sample_kind="QC", replicate_number=2),
        _row(
            sample_label="STD_20",
            sample_kind="STANDARD",
            nominal_concentration=20.0,
            mean_indiv_conc=20.0,
        ),
    ]
    preprocessed, _ = preprocess_input_data(_df(rows))
    qc_data, _ = generate_qc_data(preprocessed, lloq=0.0, uloq=200.0)
    assert len(qc_data) == 1
    assert qc_data.iloc[0]["Run ID"] == "1"


def test_qc_set_acceptance_uses_rounding_to_one_decimal() -> None:
    rows = [
        _row(sample_label="LQC_1_60", cv_indiv_conc=20.04, re_mean_indiv_conc=0.0),  # rounds to 20.0 -> valid
        _row(sample_label="LQC_2_60", cv_indiv_conc=20.16, re_mean_indiv_conc=0.0),  # rounds to 20.2 -> fail
    ]
    preprocessed, _ = preprocess_input_data(_df(rows))
    qc_data, _ = generate_qc_data(preprocessed, lloq=0.0, uloq=200.0)

    # Sorted by set number, so first row is set 1, second row is set 2.
    assert str(qc_data.iloc[0]["Result_60"]).startswith("#") is False
    assert str(qc_data.iloc[1]["Result_60"]).startswith("#") is True


def test_std_ignores_out_of_range_concentrations() -> None:
    rows = [
        _row(sample_label="STD_5", sample_kind="STANDARD", nominal_concentration=5.0, mean_indiv_conc=5.1),
        _row(sample_label="STD_20", sample_kind="STANDARD", nominal_concentration=20.0, mean_indiv_conc=20.1),
        _row(sample_label="STD_40", sample_kind="STANDARD", nominal_concentration=40.0, mean_indiv_conc=40.1),
        _row(sample_label="STD_2000", sample_kind="STANDARD", nominal_concentration=2000.0, mean_indiv_conc=2000.0),
    ]
    preprocessed, _ = preprocess_input_data(_df(rows))
    std_data, _ = generate_std_data(preprocessed, lloq=15.0, uloq=1300.0)
    assert list(std_data.columns) == ["Run ID", "Assay Date", "BCC_STD2", "BCC_STD1"]


def test_std_invalid_set_rules_deactivated_or_non_numeric() -> None:
    rows = [
        _row(sample_label="STD_20", sample_kind="STANDARD", nominal_concentration=20.0, mean_indiv_conc=20.1),
        _row(
            sample_label="STD_40",
            sample_kind="STANDARD",
            nominal_concentration=40.0,
            sample_status="Deactivated",
            mean_indiv_conc=40.2,
        ),
        _row(sample_label="STD_80", sample_kind="STANDARD", nominal_concentration=80.0, mean_indiv_conc=""),
    ]
    preprocessed, _ = preprocess_input_data(_df(rows))
    std_data, _ = generate_std_data(preprocessed, lloq=0.0, uloq=200.0)
    row = std_data.iloc[0]

    # 20->STD3, 40->STD2, 80->STD1
    assert row["BCC_STD3"] != "N/A"
    assert row["BCC_STD2"] == "N/A"
    assert row["BCC_STD1"] == "N/A"


def test_std_run_fails_on_two_consecutive_invalid_sets_even_at_75_percent_ratio() -> None:
    # 8 concentrations => 6 valid / 8 total = 0.75 (ratio rule should NOT fail),
    # but two consecutive invalid sets should fail the run.
    rows: list[dict[str, object]] = []
    for concentration in [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0]:
        mean_value: float | str = concentration + 0.1
        if concentration in (30.0, 40.0):
            mean_value = ""  # invalid and consecutive
        rows.append(
            _row(
                sample_label=f"STD_{int(concentration)}",
                sample_kind="STANDARD",
                nominal_concentration=concentration,
                mean_indiv_conc=mean_value,
            )
        )

    preprocessed, _ = preprocess_input_data(_df(rows))
    std_data, _ = generate_std_data(preprocessed, lloq=0.0, uloq=100.0)
    assert std_data.iloc[0]["Run ID"] == "*1"


def test_std_run_failure_includes_qc_dependency() -> None:
    rows = [
        # QC run fails (single failed QC set).
        _row(sample_label="LQC_1_60", sample_kind="QC", cv_indiv_conc=30.0),
        # STD sets are otherwise valid.
        _row(sample_label="STD_20", sample_kind="STANDARD", nominal_concentration=20.0, mean_indiv_conc=20.1),
        _row(sample_label="STD_40", sample_kind="STANDARD", nominal_concentration=40.0, mean_indiv_conc=40.1),
        _row(sample_label="STD_80", sample_kind="STANDARD", nominal_concentration=80.0, mean_indiv_conc=80.1),
    ]
    preprocessed, _ = preprocess_input_data(_df(rows))
    std_data, _ = generate_std_data(preprocessed, lloq=0.0, uloq=200.0)
    assert std_data.iloc[0]["Run ID"] == "*1"


def test_qc_run_failure_includes_std_dependency() -> None:
    rows = [
        # QC sets are valid.
        _row(sample_label="LQC_1_60", sample_kind="QC", cv_indiv_conc=1.0, re_mean_indiv_conc=1.0),
        _row(sample_label="LQC_2_60", sample_kind="QC", cv_indiv_conc=1.0, re_mean_indiv_conc=1.0),
        # STD run fails (two invalid consecutive sets).
        _row(sample_label="STD_20", sample_kind="STANDARD", nominal_concentration=20.0, mean_indiv_conc=20.1),
        _row(sample_label="STD_40", sample_kind="STANDARD", nominal_concentration=40.0, mean_indiv_conc=""),
        _row(sample_label="STD_80", sample_kind="STANDARD", nominal_concentration=80.0, mean_indiv_conc=""),
    ]
    preprocessed, _ = preprocess_input_data(_df(rows))
    qc_data, _ = generate_qc_data(preprocessed, lloq=0.0, uloq=200.0)
    assert qc_data["Run ID"].astype(str).str.startswith("#").all()


def test_qc_stats_formulae_on_simple_data() -> None:
    rows = [
        _row(run_id=1, sample_label="LQC_1_60", mean_indiv_conc=60.0, cv_indiv_conc=1.0, re_mean_indiv_conc=0.0),
        _row(
            run_id=2,
            assay_date="2025-01-02",
            sample_label="LQC_1_60",
            mean_indiv_conc=80.0,
            cv_indiv_conc=1.0,
            re_mean_indiv_conc=0.0,
        ),
    ]
    preprocessed, _ = preprocess_input_data(_df(rows))
    _, qc_stats = generate_qc_data(preprocessed, lloq=0.0, uloq=200.0)

    mean = float(qc_stats.loc[qc_stats["Row Label"] == "Inter-Assay Mean", "Result_60"].iloc[0])
    sd = float(qc_stats.loc[qc_stats["Row Label"] == "Inter-Assay SD", "Result_60"].iloc[0])
    cv = float(qc_stats.loc[qc_stats["Row Label"] == "Inter-Assay %CV", "Result_60"].iloc[0])
    re = float(qc_stats.loc[qc_stats["Row Label"] == "Inter-Assay %RE", "Result_60"].iloc[0])

    assert math.isclose(mean, 70.0, rel_tol=1e-9)
    assert math.isclose(sd, math.sqrt(200.0), rel_tol=1e-9)
    assert math.isclose(cv, (sd / mean) * 100.0, rel_tol=1e-9)
    assert math.isclose(re, ((mean - 60.0) / 60.0) * 100.0, rel_tol=1e-9)


def test_std_stats_formulae_on_simple_data() -> None:
    rows = [
        _row(sample_label="STD_20", sample_kind="STANDARD", nominal_concentration=20.0, mean_indiv_conc=20.0),
        _row(sample_label="STD_40", sample_kind="STANDARD", nominal_concentration=40.0, mean_indiv_conc=40.0),
        _row(
            run_id=2,
            assay_date="2025-01-02",
            sample_label="STD_20",
            sample_kind="STANDARD",
            nominal_concentration=20.0,
            mean_indiv_conc=22.0,
        ),
        _row(
            run_id=2,
            assay_date="2025-01-02",
            sample_label="STD_40",
            sample_kind="STANDARD",
            nominal_concentration=40.0,
            mean_indiv_conc=42.0,
        ),
    ]
    preprocessed, _ = preprocess_input_data(_df(rows))
    _, std_stats = generate_std_data(preprocessed, lloq=0.0, uloq=200.0)

    mean_20 = float(std_stats.loc[std_stats["Row Label"] == "Inter-Assay Mean", "20.0"].iloc[0])
    sd_20 = float(std_stats.loc[std_stats["Row Label"] == "Inter-Assay SD", "20.0"].iloc[0])
    cv_20 = float(std_stats.loc[std_stats["Row Label"] == "Inter-Assay %CV", "20.0"].iloc[0])
    re_20 = float(std_stats.loc[std_stats["Row Label"] == "Inter-Assay %RE", "20.0"].iloc[0])

    assert math.isclose(mean_20, 21.0, rel_tol=1e-9)
    assert math.isclose(sd_20, math.sqrt(2.0), rel_tol=1e-9)
    assert math.isclose(cv_20, (sd_20 / mean_20) * 100.0, rel_tol=1e-9)
    assert math.isclose(re_20, 5.0, rel_tol=1e-9)
