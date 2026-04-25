from __future__ import annotations

from main import generate_qc_data, load_input_data, preprocess_input_data


def test_generate_qc_data_marks_failed_runs_with_std_dependency_union() -> None:
    raw_df = load_input_data()
    preprocessed_df, _ = preprocess_input_data(raw_df)

    qc_data, _ = generate_qc_data(preprocessed_df, lloq=15.0, uloq=1300.0)

    # With union policy (QC base ∪ STD base), run 4 should also fail via STD rules.
    assert set(qc_data["Run ID"].tolist()) == {"1", "2", "#3", "#4", "#5"}


def test_generate_qc_data_marks_failed_qc_sets_in_result_cells() -> None:
    raw_df = load_input_data()
    preprocessed_df, _ = preprocess_input_data(raw_df)

    qc_data, _ = generate_qc_data(preprocessed_df, lloq=15.0, uloq=1300.0)

    # At least one Result_960 cell should be marked with "#" (run 2 set 2 is known to fail).
    marked_result_960 = qc_data["Result_960"].astype(str).str.startswith("#").sum()
    assert marked_result_960 >= 1
