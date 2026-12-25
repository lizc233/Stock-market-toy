from __future__ import annotations

import hashlib
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from quantagent.research.study import HORIZONS, bin_name, digest, joint_name


VERSION = "ndx-rule-effectiveness-v1"
OUTCOME_KEYS = ("return_pct", "mae_pct", "mfe_pct", "max_drawdown_pct")
ESTIMATES = ("mean_return", "median_return", "positive_pct", "mean_mae", "mean_mfe", "mean_mdd")


@dataclass(frozen=True)
class ValidationConfig:
    bootstrap_repetitions: int = 1000
    seed: int = 20261225
    block_multipliers: tuple[int, ...] = (1, 2, 4)
    min_blocks: int = 5
    min_group_days: int = 30
    min_state_episodes: int = 5
    confidence: float = 0.95
    split_proportions: tuple[float, ...] = (0.6, 0.2, 0.2)

    def __post_init__(self):
        if type(self.bootstrap_repetitions) is not int or not 50 <= self.bootstrap_repetitions <= 5000:
            raise ValueError("bootstrap_repetitions_out_of_bounds")
        if self.block_multipliers != (1, 2, 4) or self.confidence != 0.95 or self.split_proportions != (0.6, 0.2, 0.2):
            raise ValueError("fixed_research_method_required")
        if self.min_blocks != 5 or self.min_group_days != 30 or self.min_state_episodes != 5 or type(self.seed) is not int:
            raise ValueError("fixed_research_thresholds_required")


def validate_study(study):
    payload = {key: value for key, value in study.items() if key != "study_id"}
    if digest(payload) != study.get("study_id"):
        raise ValueError("input_study_integrity_failed")
    metadata = study["metadata"]
    manifest = metadata["manifest"]
    if manifest["version"] != "ndx-history-study-v1" or manifest["parameters"]["horizons"] != list(HORIZONS):
        raise ValueError("unsupported_study_contract")
    hashes = {**manifest["algorithms"]["source_sha256"], "study.py": manifest["study_source_sha256"]}
    if any(hashlib.sha256(study["algorithm_sources"][name].encode()).hexdigest() != expected for name, expected in hashes.items()):
        raise ValueError("archived_algorithm_integrity_failed")
    if metadata["quality"]["status"] != "pass" or not metadata.get("parent_batch_id"):
        raise ValueError("qualified_parent_required")
    if metadata["config"].get("input_sessions") != 250 or not metadata.get("source_refs") or any(
        source.get("price_basis") != "price_index" or source.get("provider_symbol") not in {".NDX", "^NDX"}
        for source in metadata["source_refs"]
    ):
        raise ValueError("verified_ndx_price_index_and_250_session_config_required")
    features = study["features"]
    if not features or len(features) > 2751 or len(features) != metadata["feature_count"] or len(features) + 249 != metadata["source_sessions"]:
        raise ValueError("invalid_feature_count")
    dates = pd.DatetimeIndex([feature["date"] for feature in features])
    if dates.tz is not None or dates.has_duplicates or not dates.is_monotonic_increasing:
        raise ValueError("invalid_signal_dates")
    for index, feature in enumerate(features):
        if feature["session_position"] != index + 249:
            raise ValueError("noncontiguous_feature_axis")
        if any(not math.isfinite(feature[key]) or not 0 <= feature[key] <= 100 for key in ("trend", "risk")):
            raise ValueError("invalid_score")
        for horizon in HORIZONS:
            outcome = study["outcomes"][feature["date"]][str(horizon)]
            if not outcome["available"]:
                if index + horizon < len(features):
                    raise ValueError("unexplained_interior_outcome_gap")
                continue
            if index + horizon >= len(features) or outcome["end_date"] != features[index + horizon]["date"]:
                raise ValueError("outcome_end_date_mismatch")
            if any(not math.isfinite(outcome[key]) for key in OUTCOME_KEYS):
                raise ValueError("nonfinite_outcome")
            if outcome["return_pct"] <= -100 or any(outcome[key] < 0 for key in OUTCOME_KEYS[1:]):
                raise ValueError("invalid_outcome_sign")


def episode_count(mask):
    mask = np.asarray(mask, dtype=bool)
    return int(np.sum(mask & ~np.r_[False, mask[:-1]])) if len(mask) else 0


def group_masks(features):
    masks = {"全样本": np.ones(len(features), dtype=bool)}
    for dimension in ("trend", "risk"):
        for lower in (0, 20, 40, 60, 80):
            label = bin_name(lower)
            masks[f"{dimension} {label}"] = np.array([bin_name(feature[dimension]) == label for feature in features])
    for trend in ("低", "高"):
        for risk in ("低", "高"):
            label = f"{trend}Trend / {risk}Risk"
            masks[label] = np.array([joint_name(feature) == label for feature in features])
    return masks


def estimate(values, weights=None):
    if not len(values):
        return {key: None for key in ESTIMATES}
    weights = np.ones(len(values), dtype=float) if weights is None else np.asarray(weights, dtype=float)
    if weights.sum() <= 0:
        return {key: None for key in ESTIMATES}
    weights = weights / weights.sum()
    order = np.argsort(values[:, 0], kind="stable")
    median = values[order[min(int(np.searchsorted(weights[order].cumsum(), 0.5)), len(values) - 1)], 0]
    if np.allclose(weights, np.full(len(values), 1 / len(values)), rtol=0, atol=1e-14):
        median = np.median(values[:, 0])
    means = np.average(values, weights=weights, axis=0)
    return dict(zip(ESTIMATES, (float(means[0]), float(median), float(np.sum(weights * (values[:, 0] > 0)) * 100),
                               float(means[1]), float(means[2]), float(means[3]))))


def year_matched_reference(values, years, selected):
    if not selected.any():
        return estimate(np.empty((0, 4)))
    weights = np.zeros(len(years), dtype=float)
    for year in np.unique(years[selected]):
        within_year = years == year
        weights[within_year] = np.sum(selected & within_year) / np.sum(selected) / np.sum(within_year)
    return estimate(values, weights)


def difference(first, second):
    return {key: first[key] - second[key] if first[key] is not None and second[key] is not None else None for key in ESTIMATES}


def describe(features, values, valid, selected):
    eligible = valid & selected
    records = values[eligible]
    dates = [feature["date"] for feature, keep in zip(features, eligible) if keep]
    result = {"observation_days": int(selected.sum()), "valid_days": int(eligible.sum()),
              "unavailable_days": int(np.sum(selected & ~valid)), "episodes": episode_count(selected),
              "valid_date_start": dates[0] if dates else None, "valid_date_end": dates[-1] if dates else None,
              **estimate(records)}
    if not len(records):
        result.update(return_std=None, return_min=None, return_max=None, return_p10=None, return_p90=None,
                      median_mae=None, p90_mae=None, median_mdd=None, p90_mdd=None, worst_mdd=None)
    else:
        result.update(return_std=float(records[:, 0].std(ddof=1)) if len(records) > 1 else None,
                      return_min=float(records[:, 0].min()), return_max=float(records[:, 0].max()),
                      return_p10=float(np.quantile(records[:, 0], .1)), return_p90=float(np.quantile(records[:, 0], .9)),
                      median_mae=float(np.median(records[:, 1])), p90_mae=float(np.quantile(records[:, 1], .9)),
                      median_mdd=float(np.median(records[:, 3])), p90_mdd=float(np.quantile(records[:, 3], .9)),
                      worst_mdd=float(records[:, 3].max()))
    return result


def moving_block_indices(length, block_length, repetitions, rng):
    if not 1 <= block_length <= length:
        raise ValueError("invalid_block_length")
    starts = rng.integers(0, length - block_length + 1, size=(repetitions, math.ceil(length / block_length)))
    return (starts[:, :, None] + np.arange(block_length)).reshape(repetitions, -1)[:, :length]


def bootstrap_group_differences(features, values, valid, masks, horizon, config):
    years = np.array([feature["date"][:4] for feature in features])
    result = {}
    for multiplier in config.block_multipliers:
        block_length = horizon * multiplier
        block_result = {"block_length": block_length, "complete_blocks": len(features) // block_length,
                        "repetitions": config.bootstrap_repetitions, "seed": config.seed + horizon * 100 + block_length,
                        "method": "noncircular_moving_blocks_on_full_signal_axis", "groups": {}}
        if len(features) < config.min_blocks * block_length:
            block_result["status"] = "insufficient_time_blocks"
            result[str(block_length)] = block_result
            continue
        block_result["status"] = "exploratory_intervals_available_for_eligible_groups"
        indices = moving_block_indices(len(features), block_length, config.bootstrap_repetitions,
                                       np.random.default_rng(block_result["seed"]))
        for label, mask in masks.items():
            if label == "全样本":
                continue
            group = {"valid_days": int(np.sum(mask & valid)), "episodes": episode_count(mask)}
            if group["valid_days"] < config.min_group_days or group["episodes"] < config.min_state_episodes:
                group["status"] = "insufficient_group_days_or_state_episodes"
                block_result["groups"][label] = group
                continue
            ordinary, matched = [], []
            for sample in indices:
                sample = sample[valid[sample]]
                selected = mask[sample]
                if not selected.any():
                    continue
                observed = estimate(values[sample][selected])
                ordinary.append(list(difference(observed, estimate(values[sample])).values()))
                matched.append(list(difference(observed, year_matched_reference(values[sample], years[sample], selected)).values()))
            group["estimable_repetitions"] = len(ordinary)
            if len(ordinary) < config.bootstrap_repetitions * 0.95:
                group["status"] = "too_many_unestimable_resamples"
            else:
                group["status"] = "exploratory_not_multiplicity_adjusted"
                for key, samples in (("minus_unconditional", ordinary), ("minus_year_matched", matched)):
                    bounds = np.quantile(np.asarray(samples), [0.025, 0.975], axis=0)
                    group[key] = {name: {"low": float(bounds[0, index]), "high": float(bounds[1, index])} for index, name in enumerate(ESTIMATES)}
            block_result["groups"][label] = group
        result[str(block_length)] = block_result
    return result


def purged_splits(features, values, valid, outcomes, horizon, masks):
    size = len(features)
    cuts = (0, int(size * .6), int(size * .8), size)
    result = {}
    for label, start, end in zip(("development_retrospective", "validation_retrospective", "last_segment_previously_seen"), cuts[:-1], cuts[1:]):
        selected = np.zeros(size, dtype=bool)
        selected[start:end] = True
        segment_valid = valid.copy()
        end_date = features[end - 1]["date"] if end > start else None
        for index in range(start, end):
            outcome = outcomes[features[index]["date"]][str(horizon)]
            if not outcome["available"] or outcome["end_date"] > end_date:
                segment_valid[index] = False
        result[label] = {"signal_start": features[start]["date"] if end > start else None,
                         "signal_end": end_date, "purged_or_unmatured": int(np.sum(selected & ~segment_valid)),
                         "groups": {name: describe(features, values, segment_valid, mask & selected) for name, mask in masks.items()}}
    return result


def feature_correlations(features):
    columns = {"Trend": [feature["trend"] for feature in features], "Risk": [feature["risk"] for feature in features]}
    for key in ("ma20", "ma60", "ma120", "return5_pct", "return20_pct", "return60_pct", "macd_dif", "rsi14_wilder", "atr14_pct", "hv20_pct", "deviation_ma20_pct", "drawdown120_pct"):
        if all(key in feature["metrics"] for feature in features):
            columns[key] = [feature["metrics"][key]["value"] for feature in features]
    for dimension in ("trend", "risk"):
        for index, term in enumerate(features[0]["components"][dimension]):
            columns[f"{dimension}.{term['name']}"] = [feature["components"][dimension][index]["contribution_points"] for feature in features]
    frame = pd.DataFrame(columns)
    correlation = frame.rank().corr(method="pearson", min_periods=3)
    return {str(column): {str(other): float(value) if pd.notna(value) and math.isfinite(value) else None
                          for other, value in correlation[column].items()} for column in correlation.columns}


def outcome_correlations(features, values, valid):
    frame = pd.DataFrame({"trend": [feature["trend"] for feature in features], "risk": [feature["risk"] for feature in features],
                          **{key: np.where(valid, values[:, index], np.nan) for index, key in enumerate(OUTCOME_KEYS)}})
    matrix = frame.loc[valid].rank().corr(min_periods=3)
    return {dimension: {key: float(matrix.at[dimension, key]) if pd.notna(matrix.at[dimension, key]) else None for key in OUTCOME_KEYS} for dimension in ("trend", "risk")}


def validate_effectiveness(study, config=None):
    config = config or ValidationConfig()
    validate_study(study)
    features = study["features"]
    masks = group_masks(features)
    years = np.array([feature["date"][:4] for feature in features])
    limited_coverage = len(set(years)) < 5 or len(features) < 1000
    report = {"version": VERSION, "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "dependencies": {"numpy": np.__version__, "pandas": pd.__version__},
              "input_study_id": study["study_id"], "input_metadata": study["metadata"], "parameters": asdict(config),
              "hypotheses": {"high_bucket": "[80,100]", "low_bucket": "[0,20)", "joint_cut": 50,
                             "confidence_scope": "exploratory_pointwise_not_simultaneous_or_prediction_intervals"},
              "horizons": {}, "feature_spearman_correlations": feature_correlations(features),
              "conclusion_status": "insufficient_evidence_for_long_term_predictive_validity" if limited_coverage else "descriptive_report_requires_statistical_review",
              "coverage_screen": {"score_years": sorted(set(years)), "feature_days": len(features),
                                  "limited_coverage": limited_coverage,
                                  "note": "少于5个评分年份或1000评分日只作覆盖警示；达标不等于样本充分或规则有效。"},
              "warnings": ["结果为事后整批质量筛选后的描述性研究；不是实际当时可见的数据版本。",
                           "时间切分已清除跨边界后验，但规则和近期数据已被观察过，不是真正未见样本外。",
                           "移动区块区间依赖弱平稳及区块选择，全部起点/长度都需查看；多重比较未校正。",
                           "年度匹配只减少年份组成影响，不是匹配宏观状态或因果识别。",
                           "短样本、少状态段或少时间块时不出推断区间；大样本也不自动保证独立性。",
                           "NDX价格指数的T收盘观察收益不等于T+1可交易ETF含费收益。"]}
    for horizon in HORIZONS:
        outcomes = [study["outcomes"][feature["date"]][str(horizon)] for feature in features]
        valid = np.array([outcome["available"] for outcome in outcomes])
        values = np.array([[outcome[key] for key in OUTCOME_KEYS] if outcome["available"] else [np.nan] * 4 for outcome in outcomes], dtype=float)
        terms, annual = {}, {}
        for label, mask in masks.items():
            selected = mask[valid]
            record = describe(features, values, valid, mask)
            matched = year_matched_reference(values[valid], years[valid], selected)
            record.update(year_matched_reference=matched,
                          minus_unconditional=difference(estimate(values[valid & mask]), estimate(values[valid])),
                          minus_year_matched=difference(estimate(values[valid & mask]), matched))
            offsets = []
            for offset in range(horizon):
                offset_mask = np.arange(len(features)) % horizon == offset
                group_estimate = estimate(values[valid & mask & offset_mask])
                reference = estimate(values[valid & offset_mask])
                offsets.append({"offset": offset, "valid_days": int(np.sum(valid & mask & offset_mask)),
                                "baseline_days": int(np.sum(valid & offset_mask)), **group_estimate,
                                "minus_offset_unconditional": difference(group_estimate, reference)})
            record["nonoverlap_offsets"] = offsets
            terms[label] = record
        for year in sorted(set(years)):
            within_year = years == year
            annual[year] = {}
            for label, mask in masks.items():
                record = describe(features, values, valid, within_year & mask)
                record["minus_same_year_unconditional"] = difference(estimate(values[valid & within_year & mask]), estimate(values[valid & within_year]))
                annual[year][label] = record
        contrasts = {}
        pairs = [("trend_extreme_high_minus_low", "trend [80,100]", "trend [0,20)"),
                 ("risk_extreme_high_minus_low", "risk [80,100]", "risk [0,20)"),
                 ("risk_within_high_trend", "高Trend / 高Risk", "高Trend / 低Risk"),
                 ("risk_within_low_trend", "低Trend / 高Risk", "低Trend / 低Risk"),
                 ("trend_within_high_risk", "高Trend / 高Risk", "低Trend / 高Risk"),
                 ("trend_within_low_risk", "高Trend / 低Risk", "低Trend / 低Risk")]
        for label, first, second in pairs:
            contrasts[label] = {"first": first, "second": second, "first_days": terms[first]["valid_days"],
                                "second_days": terms[second]["valid_days"],
                                "difference": difference(estimate(values[valid & masks[first]]), estimate(values[valid & masks[second]])),
                                "inference": "descriptive_contrast_no_independent_incremental_prediction_claim"}
        report["horizons"][str(horizon)] = {"all_groups": terms, "annual": annual, "contrasts": contrasts,
                                           "bootstrap": bootstrap_group_differences(features, values, valid, masks, horizon, config),
                                           "chronological_splits": purged_splits(features, values, valid, study["outcomes"], horizon, masks),
                                           "score_outcome_spearman": outcome_correlations(features, values, valid),
                                           "annual_score_outcome_spearman": {year: outcome_correlations(features, values, valid & (years == year)) for year in sorted(set(years))}}
    report["report_id"] = digest(report)
    return report
