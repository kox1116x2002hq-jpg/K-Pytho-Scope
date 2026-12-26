"""rules.json に基づくしきい値判定。"""

from __future__ import annotations

import json
import operator
from pathlib import Path

RULES_PATH = Path(__file__).parent / "rules.json"
SEVERITY_ORDER = {"critical": 0, "warn": 1, "info": 2, "ok": 3}
_OPERATORS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge, "==": operator.eq}


def load_rules(path=RULES_PATH):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _matches(condition, metrics):
    name, op, threshold = condition
    value = metrics.get(name)
    return value is not None and _OPERATORS[op](value, threshold)


class _Values(dict):
    """計算できなかった指標を "–" と表示する。"""

    def __missing__(self, key):
        return _Dash()


class _Dash:
    def __format__(self, spec):
        return "–"


def _fill(template, metrics):
    return template.format_map(_Values({k: v for k, v in metrics.items() if v is not None}))


def diagnose(analysis_type, metrics, rules=None):
    # 毎回読み直すので、rules.json の編集は次の解析から反映される
    rules = rules or load_rules()
    issues = []
    for rule in rules["rules"]:
        if analysis_type not in rule["analysis"]:
            continue
        if not all(_matches(c, metrics) for c in rule.get("when", [])):
            continue
        level = next((lv for lv in rule["levels"] if _matches(lv["if"], metrics)), None)
        if level is None:
            continue
        issue = {"severity": level["severity"], "category": analysis_type, "rule_id": rule["id"]}
        issue.update({key: _fill(rule[key], metrics) for key in ("title", "detail", "advice")})
        if rule.get("exclusive"):
            return [issue]
        issues.append(issue)

    if not any(i["severity"] in ("critical", "warn") for i in issues):
        message = rules["ok_messages"].get(analysis_type)
        if message and not issues:
            issues.append({"severity": "ok", "category": analysis_type, "rule_id": "ok",
                           **{key: _fill(text, metrics) for key, text in message.items()}})
    issues.sort(key=lambda i: SEVERITY_ORDER[i["severity"]])
    return issues
