import copy

import numpy as np
import pytest

from quantagent.research.effectiveness import (
    ValidationConfig, bootstrap_group_differences, describe, difference, episode_count,
    estimate, moving_block_indices, outcome_correlations,
    purged_splits, validate_effectiveness, validate_study, year_matched_reference,
)
from quantagent.research.study import build_study, digest
from tests.test_research_study import fixture_history


def test_year_matching_uses_group_year_composition_not_equal_year_weights():
    values = np.array([[0, 1, 2, 3], [10, 1, 2, 3], [20, 2, 3, 4], [30, 2, 3, 4]], dtype=float)
    years = np.array(["2020", "2020", "2021", "2021"])
    selected = np.array([True, False, True, True])
    actual = year_matched_reference(values, years, selected)
    assert actual["mean_return"] == pytest.approx(5 / 3 + 25 * 2 / 3)
    assert actual["positive_pct"] == pytest.approx(100 * (1 - 1 / 6))
    assert estimate(values)["mean_return"] == 15


def test_block_resampling_keeps_chronology_inside_each_contiguous_block_and_seed():
    first = moving_block_indices(23, 5, 50, np.random.default_rng(123))
    second = moving_block_indices(23, 5, 50, np.random.default_rng(123))
    assert np.array_equal(first, second)
    assert first.shape == (50, 23)
    assert first.min() >= 0 and first.max() < 23
    for start in range(0, 23, 5):
        assert np.all(np.diff(first[:, start:min(start + 5, 23)], axis=1) == 1)


def test_split_purges_outcome_end_past_segment_boundary():
    features = [{"date": f"2020-01-{position + 1:02d}"} for position in range(10)]
    outcomes = {feature["date"]: {"5": {"available": index + 5 < 10, "end_date": features[index + 5]["date"] if index + 5 < 10 else None}} for index, feature in enumerate(features)}
    values = np.ones((10, 4))
    valid = np.array([index < 5 for index in range(10)])
    result = purged_splits(features, values, valid, outcomes, 5, {"all": np.ones(10, dtype=bool)})
    assert result["development_retrospective"]["groups"]["all"]["valid_days"] == 1
    assert result["validation_retrospective"]["groups"]["all"]["valid_days"] == 0
    assert result["last_segment_previously_seen"]["groups"]["all"]["valid_days"] == 0


def test_describe_keeps_zero_in_denominator_empty_and_single_std():
    features = [{"date": "2020-01-02"}, {"date": "2020-01-03"}]
    values = np.array([[0, 1, 2, 3], [2, 4, 5, 6]])
    result = describe(features, values, np.ones(2, dtype=bool), np.ones(2, dtype=bool))
    assert result["positive_pct"] == 50
    assert result["return_std"] == pytest.approx(2 ** .5)
    assert result["p90_mae"] == pytest.approx(3.7)
    assert describe(features, values, np.ones(2, dtype=bool), np.zeros(2, dtype=bool))["mean_return"] is None
    assert episode_count([False, True, True, False, True]) == 2


def test_sparse_groups_and_time_blocks_do_not_get_false_intervals():
    features = [{"date": "2020-01-02"} for position in range(40)]
    mask = np.zeros(40, dtype=bool)
    mask[:2] = True
    result = bootstrap_group_differences(features, np.ones((40, 4)), np.ones(40, dtype=bool), {"all": mask}, 5, ValidationConfig(bootstrap_repetitions=50))
    assert result["5"]["groups"]["all"]["status"] == "insufficient_group_days_or_state_episodes"
    assert result["10"]["status"] == "insufficient_time_blocks"


def test_bootstrap_is_paired_and_does_not_invent_difference_for_identical_values():
    count = 200
    features = [{"date": "2020-01-02"} for position in range(count)]
    mask = np.arange(count) % 4 < 2
    result = bootstrap_group_differences(features, np.ones((count, 4)), np.ones(count, dtype=bool), {"group": mask}, 5, ValidationConfig(bootstrap_repetitions=50))
    group = result["5"]["groups"]["group"]
    assert group["status"] == "exploratory_not_multiplicity_adjusted"
    assert group["minus_year_matched"]["mean_return"] == pytest.approx({"low": 0, "high": 0}, abs=1e-12)


def test_annual_spearman_ranks_only_the_valid_same_year_pairs():
    features = [{"trend": score, "risk": score} for score in (1, 100, 3, 2)]
    values = np.array([[1] * 4, [999] * 4, [2] * 4, [3] * 4])
    result = outcome_correlations(features, values, np.array([True, False, True, True]))
    assert result["trend"]["return_pct"] == pytest.approx(.5)


@pytest.fixture(scope="module")
def study():
    history = fixture_history(315)
    history.provenance["source_refs"][0].update(price_basis="price_index", provider_symbol=".NDX")
    result = build_study(history)
    result["study_id"] = digest(result)
    return result


def test_validation_rejects_tampering_and_misaligned_forward_labels(study):
    broken = copy.deepcopy(study)
    broken["features"][0]["trend"] = 99
    with pytest.raises(ValueError, match="integrity"):
        validate_study(broken)
    broken = copy.deepcopy(study)
    first = broken["features"][0]["date"]
    broken["outcomes"][first]["5"]["end_date"] = first
    broken.pop("study_id")
    broken["study_id"] = digest(broken)
    with pytest.raises(ValueError, match="end_date"):
        validate_study(broken)


def test_full_report_keeps_annual_baselines_all_offsets_and_fixed_heldout_warning(study):
    before = copy.deepcopy(study)
    result = validate_effectiveness(study, ValidationConfig(bootstrap_repetitions=50))
    assert study == before
    assert result["conclusion_status"] == "insufficient_evidence_for_long_term_predictive_validity"
    for horizon, terms in result["horizons"].items():
        assert len(terms["all_groups"]) == 15
        assert len(terms["all_groups"]["全样本"]["nonoverlap_offsets"]) == int(horizon)
        assert sum(groups["全样本"]["valid_days"] for groups in terms["annual"].values()) == terms["all_groups"]["全样本"]["valid_days"]
        assert "last_segment_previously_seen" in terms["chronological_splits"]
        assert len(terms["contrasts"]) == 6
    assert validate_effectiveness(study, ValidationConfig(bootstrap_repetitions=50))["report_id"] == result["report_id"]


def test_method_and_thresholds_cannot_silently_change():
    with pytest.raises(ValueError):
        ValidationConfig(block_multipliers=(1,))
    with pytest.raises(ValueError):
        ValidationConfig(min_group_days=1)


def test_rehashed_wrong_price_basis_cannot_be_mixed_into_validation(study):
    broken = copy.deepcopy(study)
    broken["metadata"]["source_refs"][0]["price_basis"] = "total_return"
    broken.pop("study_id")
    broken["study_id"] = digest(broken)
    with pytest.raises(ValueError, match="price_index"):
        validate_study(broken)


def test_rehashed_wrong_warmup_or_count_is_rejected(study):
    for field, value in (("source_sessions", 999), ("config", {"input_sessions": 120})):
        broken = copy.deepcopy(study)
        broken["metadata"][field] = value
        broken.pop("study_id")
        broken["study_id"] = digest(broken)
        with pytest.raises(ValueError):
            validate_study(broken)
