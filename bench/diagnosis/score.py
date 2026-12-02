"""Score normalized plausible-cause predictions against adjudicated reason IDs."""
import argparse
import json
from pathlib import Path


def read_rows(path):
    rows = {}
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            key = row.get("id") if isinstance(row, dict) else None
            if not isinstance(key, str) or not key.strip() or key in rows:
                raise ValueError(f"{path}:{line_number}: 缺少题号或题号重复")
            rows[key] = row
    return rows


def valid_text(value):
    return isinstance(value, str) and bool(value.strip())


def metric(hits, total):
    return {"hits": hits, "denominator": total, "rate": hits / total if total else None}


def score(gold, predictions):
    if not gold:
        raise ValueError("参考答案为空")
    extra = predictions.keys() - gold.keys()
    if extra:
        raise ValueError("预测包含参考集之外的题号：" + ", ".join(sorted(extra)))
    any_hits = single_hits = singles = abstentions = 0
    for key, item in gold.items():
        accepted = item.get("accepted")
        if not isinstance(accepted, list) or not accepted:
            raise ValueError(f"{key}: 缺少已裁决的合理原因")
        reasons = set()
        for reason in accepted:
            if not isinstance(reason, dict) or not valid_text(reason.get("reason")) or not valid_text(reason.get("basis")):
                raise ValueError(f"{key}: 每个合理原因须有编号和依据")
            label = reason["reason"].strip()
            if label in reasons:
                raise ValueError(f"{key}: 参考原因重复")
            reasons.add(label)
        raw = predictions[key].get("reasons") if key in predictions else []
        if not isinstance(raw, list) or not all(valid_text(label) for label in raw):
            raise ValueError(f"{key}: reasons 应为原因编号数组")
        labels = {label.strip() for label in raw}
        hit = bool(labels & reasons)
        any_hits += hit
        abstentions += not labels
        if len(labels) == 1:
            singles += 1
            single_hits += hit
    return {"any_reason": metric(any_hits, len(gold)), "single_reason": metric(single_hits, singles),
            "missing_predictions": len(gold.keys() - predictions.keys()), "unanswered": abstentions}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="按题统计合理原因命中与唯一原因正确率")
    parser.add_argument("gold", type=Path)
    parser.add_argument("predictions", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(score(read_rows(args.gold), read_rows(args.predictions)), ensure_ascii=False, indent=2))
    except (ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")
