from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from quantagent.research.effectiveness import ValidationConfig, validate_effectiveness
from quantagent.research.study_store import StudyStore


def display(value):
    return "不可估计" if value is None else f"{value:.3f}"


def markdown(report):
    metadata = report["input_metadata"]
    lines = ["# Trend/Risk金融统计验证结果", "",
             f"结论状态：{report['conclusion_status']}。代码只标注覆盖限制，不自动裁定金融有效或无效。以下是固定规则的实际结果，不是投资建议。", "",
             f"输入研究：`{report['input_study_id']}`；数据{metadata['data_start']}至{metadata['data_end']}；评分{metadata['score_start']}至{metadata['score_end']}，{metadata['feature_count']}日。", "",
             "## 全样本与极端分组", "",
             "收益、MAE/MFE与MDD单位为%；正收益比例不是未来胜率；高桶[80,100]、低桶[0,20)。", "",
             "| 期限 | 分组 | 有效日 | 状态段 | 均值 | 中位数 | 正收益% | 平均MAE | 平均MDD | 减年度匹配均值 |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for horizon, result in report["horizons"].items():
        for label in ("全样本", "trend [80,100]", "trend [0,20)", "risk [80,100]", "risk [0,20)"):
            term = result["all_groups"][label]
            lines.append(f"| {horizon} | {label} | {term['valid_days']} | {term['episodes']} | {display(term['mean_return'])} | {display(term['median_return'])} | {display(term['positive_pct'])} | {display(term['mean_mae'])} | {display(term['mean_mdd'])} | {display(term['minus_year_matched']['mean_return'])} |")
    lines.extend(["", "## 年度对照", "", "年度按观察日T归属，描述窗口可跨年；每组完整结果见annual.csv和JSON。", "",
                  "| 年份 | 期限 | 分组 | n | 首日 | 末日 | 平均收益 | 减同年基准 | 平均MAE |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"])
    for horizon, result in report["horizons"].items():
        for year, groups in result["annual"].items():
            for label in ("全样本", "trend [80,100]", "trend [0,20)", "risk [80,100]", "risk [0,20)"):
                term = groups[label]
                lines.append(f"| {year} | {horizon} | {label} | {term['valid_days']} | {term['valid_date_start'] or '—'} | {term['valid_date_end'] or '—'} | {display(term['mean_return'])} | {display(term['minus_same_year_unconditional']['mean_return'])} | {display(term['mean_mae'])} |")
    lines.extend(["", "## 区块区间可用性", "", "下表计数不是显著结果数；不选取最有利区块长度。", "",
                  "| 期限 | 区块长 | 完整时间块数（非独立样本数） | 可出区间组数 | 状态 |", "| --- | --- | --- | --- | --- |"])
    for horizon, result in report["horizons"].items():
        for length, block in result["bootstrap"].items():
            count = sum(group.get("status") == "exploratory_not_multiplicity_adjusted" for group in block["groups"].values())
            lines.append(f"| {horizon} | {length} | {block['complete_blocks']} | {count} | {block['status']} |")
    lines.extend(["", "## 时间切分与可解释性", "", "采用固定60/20/20时间切分，按期限剔除越过本段末日的后验。所有区间均为回顾性，最后一段已被观察过，不能追认为真正未见留出集。", "",
                  "联合条件对照、全部非重叠偏移、指标/组成Spearman矩阵和年度相关在JSON中。联合差值只是描述，不证明独立增量预测能力。", ""])
    lines.extend(f"- {warning}" for warning in report["warnings"])
    lines.extend(["", f"验证器版本：{report['version']}；报告内容ID：`{report['report_id']}`。",
                  "不使用p值或区间是否越零自动给出有效/无效裁决，多重比较未校正。"])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Offline fixed-rule annual and dependence-aware validation; no database/network/AI")
    parser.add_argument("--study-id", required=True)
    parser.add_argument("--study-root", type=Path, default=None)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    study = StudyStore(args.study_root).load(args.study_id)
    report = validate_effectiveness(study, ValidationConfig())
    with (args.output / "validation.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
    for filename, records in (
        ("annual.csv", [{"horizon": horizon, "year": year, "group": label, **{key: value for key, value in term.items() if not isinstance(value, dict)}}
                        for horizon, result in report["horizons"].items() for year, groups in result["annual"].items() for label, term in groups.items()]),
        ("all-groups.csv", [{"horizon": horizon, "group": label, **{key: value for key, value in term.items() if not isinstance(value, (dict, list))}}
                            for horizon, result in report["horizons"].items() for label, term in result["all_groups"].items()]),
    ):
        with (args.output / filename).open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)
    with (args.output / "results.md").open("x", encoding="utf-8") as stream:
        stream.write(markdown(report))
    with (args.output / "effectiveness.py.snapshot").open("xb") as stream:
        stream.write(Path(__file__).resolve().parents[1].joinpath("quantagent/research/effectiveness.py").read_bytes())
    evidence = {"created_at": datetime.now(timezone.utc).isoformat(), "input_study_id": args.study_id,
                "report_id": report["report_id"], "command_parameters": vars(args),
                "files": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(args.output.iterdir()) if path.is_file()}}
    with (args.output / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(evidence, stream, ensure_ascii=False, indent=2, default=str)
    print(json.dumps({"report_id": report["report_id"], "output": str(args.output), "status": report["conclusion_status"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
