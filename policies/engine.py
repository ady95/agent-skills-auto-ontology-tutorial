"""규칙 표를 평가한다 (v4.0).

규칙은 rules.yaml에 있고, 이 파일은 세 가지만 한다.
  1. 판단에 필요한 사실을 온톨로지를 통해 모은다. (facts_for_*)
  2. 조건이 맞는 규칙 가운데 우선순위가 가장 높은 것을 고른다. (decide)
  3. 같은 우선순위에서 결론이 다른 규칙이 함께 맞으면 충돌로 알린다.

사용:
    python -m policies.engine approver --requester E008 --amount 2100000
    python -m policies.engine budget --department D120 --amount 900000
    python -m policies.engine conflicts
"""

import argparse
import functools
import itertools
import json
import operator
import sys
from pathlib import Path

import yaml

from business_system import db
from ontology import paths, store

RULES_PATH = Path(__file__).resolve().parent / "rules.yaml"
OPERATORS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
             "==": operator.eq, "!=": operator.ne}


class RuleConflict(Exception):
    pass


@functools.lru_cache(maxsize=4)
def _load(path: str) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def load(path: Path | None = None) -> dict:
    return _load(str(path or paths.rules_path()))


def _value(token, facts: dict, parameters: dict):
    if isinstance(token, str) and token.startswith("$"):
        return parameters[token[1:]]
    if isinstance(token, str) and token in facts:
        return facts[token]
    return token


def matches(rule: dict, facts: dict, parameters: dict) -> bool:
    return all(OPERATORS[op](facts[fact], _value(value, facts, parameters)) for fact, op, value in rule["when"])


def decide(table: str, facts: dict, rules: dict | None = None) -> dict:
    """조건이 맞는 규칙 가운데 우선순위가 가장 높은 것의 결론을 돌려준다."""
    rules = rules or load()
    matched = [rule for rule in rules["tables"][table]["rules"] if matches(rule, facts, rules["parameters"])]
    if not matched:
        return {"table": table, "rule": None, "then": {}, "matched": [], "facts": facts}
    top = max(rule["priority"] for rule in matched)
    winners = [rule for rule in matched if rule["priority"] == top]
    if len({json.dumps(rule["then"], sort_keys=True, ensure_ascii=False) for rule in winners}) > 1:
        raise RuleConflict(f"{table}: 우선순위가 같은 규칙의 결론이 다르다: {', '.join(r['id'] for r in winners)}")
    winner = winners[0]
    return {"table": table, "rule": winner["id"], "status": winner["status"], "summary": winner["summary"],
            "then": winner["then"], "matched": [rule["id"] for rule in matched], "facts": facts}


# --- 사실 모으기 -------------------------------------------------------------

def resolve_department(requester_id: str, department_id: str | None = None, conn=None) -> dict:
    """비용 부담 부서를 정한다. 소속이 하나면 그 부서, 둘 이상이면 요청에서 밝힌 부서여야 한다. (K04)"""
    departments = store.related("Employee", requester_id, "member_of", conn=conn)
    ids = [d["department_id"] for d in departments]
    if department_id:
        if department_id not in ids:
            return {"resolved": False, "reason": "요청자가 현재 속하지 않은 부서입니다.", "options": departments}
        return {"resolved": True, "department_id": department_id, "options": departments}
    if len(ids) == 1:
        return {"resolved": True, "department_id": ids[0], "options": departments}
    if not ids:
        return {"resolved": False, "reason": "요청자의 현재 소속 부서가 없습니다.", "options": []}
    return {"resolved": False, "reason": "요청자가 여러 부서에 속해 있습니다. 비용을 부담할 부서를 정해야 합니다.",
            "options": departments}


def select_approver(requester_id: str, amount: int, department_id: str | None = None, conn=None) -> dict:
    """금액과 비용 부담 부서로 승인권자를 정한다."""
    resolved = resolve_department(requester_id, department_id, conn=conn)
    if not resolved["resolved"]:
        return {"needs_review": True, "reason": resolved["reason"], "department_options": resolved["options"],
                "applied": [{"rule_id": "K04", "summary": "겸직자의 구매는 비용을 부담하는 부서를 밝혀야 한다."}]}
    team_id = resolved["department_id"]
    team_manager = store.related("Department", team_id, "managed_by", conn=conn)[0]
    parents = store.related("Department", team_id, "part_of", conn=conn)
    parent_manager = store.related("Department", parents[0]["department_id"], "managed_by", conn=conn)[0] if parents else None
    facts = {
        "amount": amount, "has_parent": bool(parents),
        "requester_is_team_manager": team_manager["employee_id"] == requester_id,
        "requester_is_division_manager": bool(parent_manager) and parent_manager["employee_id"] == requester_id,
    }
    decision = decide("approver_level", facts)
    applied = [{"rule_id": decision["rule"], "summary": decision["summary"]}]
    level = decision["then"].get("level")
    if level == "review" or level is None:
        return {"needs_review": True, "reason": decision.get("summary", "맞는 규칙이 없습니다."),
                "request_department_id": team_id, "applied": applied, "facts": facts}
    approver = team_manager if level == "team" else parent_manager
    department = store.get("Department", team_id if level == "team" else parents[0]["department_id"], conn=conn)
    return {"needs_review": False, "approver_id": approver["employee_id"], "approver_name": approver["name"],
            "approver_title": approver["title"], "rule": decision["rule"],
            "reason": f"{department['name']} 부서장 ({decision['summary']})",
            "request_department_id": team_id, "applied": applied, "facts": facts}


def check_budget(department_id: str, amount: int, conn=None) -> dict:
    """요청 금액이 부서 예산 잔액 이내인지 본다."""
    result = store.metric("budget_remaining", conn=conn, department_id=department_id,
                          fiscal_year=int(db.today()[:4]))
    remaining = result["value"]
    facts = {"amount": amount, "has_budget": remaining is not None, "remaining_amount": remaining or 0}
    decision = decide("budget", facts)
    return {"department_id": department_id, "requested_amount": amount, "remaining_amount": remaining,
            "outcome": decision["then"]["outcome"], "within_budget": decision["then"]["outcome"] == "proceed",
            "message": decision["then"].get("message", ""), "rule": decision["rule"],
            "applied": [{"rule_id": decision["rule"].split("-")[0], "summary": decision["summary"]}]}


def check_assignee(employee_id: str, conn=None) -> dict:
    employee = store.get("Employee", employee_id, conn=conn)
    decision = decide("assignee", {"employee_status": employee["status"]})
    return {"employee_id": employee_id, "outcome": decision["then"]["outcome"],
            "message": decision["then"].get("message", ""), "rule": decision["rule"],
            "applied": [{"rule_id": decision["rule"].split("-")[0], "summary": decision["summary"]}]}


def find_duplicate(requester_id: str, product_id: str, quantity: int, conn=None) -> dict:
    """같은 요청자의 진행 중인 요청 가운데 같은 제품인 것을 찾는다.

    정책 R007의 "같은 요청"은 요청자, 제품, 수량이 모두 같은 것으로 본다(v2.0의 구현과 같다).
    수량만 다른 요청은 중복으로 막지 않고 related로 알려 준다. 이것을 중복으로 볼지는 정해지지 않았다. (K05)
    """
    statuses = load()["parameters"]["duplicate_statuses"]
    same_product = []
    for request in store.related("Employee", requester_id, "requested_by", conn=conn):
        product = store.related("PurchaseRequest", request["request_id"], "requests_product", conn=conn)[0]
        if request["status"] in statuses and product["product_id"] == product_id:
            same_product.append(request)
    duplicate = next((r for r in same_product if r["quantity"] == quantity), None)
    return {"duplicate": duplicate, "related": [r for r in same_product if r is not duplicate]}


# --- 규칙 표 점검 -------------------------------------------------------------

def _grid(table: dict, parameters: dict) -> list[dict]:
    """사실의 경계값을 모두 조합한 점검용 입력."""
    limit = parameters["approval_limit"]
    choices = {
        "amount": [0, limit - 1, limit, limit + 1], "remaining_amount": [0, limit - 1, limit],
        "has_parent": [True, False], "has_budget": [True, False],
        "requester_is_team_manager": [True, False], "requester_is_division_manager": [True, False],
        "employee_status": ["PREHIRE", "ACTIVE", "LEAVING", "LEFT"],
    }
    names = table["facts"]
    return [dict(zip(names, combo)) for combo in itertools.product(*(choices[name] for name in names))]


def audit(rules: dict | None = None) -> dict:
    """규칙 표마다 빈 곳(맞는 규칙이 없음)과 충돌(같은 우선순위에서 결론이 다름)을 찾는다."""
    rules = rules or load()
    report = {}
    for name, table in rules["tables"].items():
        gaps, conflicts, overrides, cases = [], [], 0, _grid(table, rules["parameters"])
        for facts in cases:
            try:
                decision = decide(name, facts, rules)
            except RuleConflict as error:
                conflicts.append({"facts": facts, "error": str(error)})
                continue
            if decision["rule"] is None:
                gaps.append(facts)
            elif len(decision["matched"]) > 1:
                overrides += 1
        report[name] = {"cases": len(cases), "gaps": gaps, "conflicts": conflicts, "overrides": overrides}
    return report


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="업무 규칙 평가")
    parser.add_argument("command", choices=["approver", "budget", "assignee", "conflicts"])
    parser.add_argument("--requester")
    parser.add_argument("--department")
    parser.add_argument("--employee")
    parser.add_argument("--amount", type=int, default=0)
    args = parser.parse_args()
    if args.command == "approver":
        result = select_approver(args.requester, args.amount, args.department)
    elif args.command == "budget":
        result = check_budget(args.department, args.amount)
    elif args.command == "assignee":
        result = check_assignee(args.employee)
    else:
        report = audit()
        print(f"{'규칙 표':<16}{'점검 입력':<10}{'빈 곳':<8}{'충돌':<8}우선순위로 정해진 경우")
        for name, row in report.items():
            print(f"{name:<18}{row['cases']:<12}{len(row['gaps']):<10}{len(row['conflicts']):<10}{row['overrides']}")
        for name, row in report.items():
            for gap in row["gaps"]:
                print(f"빈 곳 {name}: {gap}")
            for conflict in row["conflicts"]:
                print(f"충돌 {conflict['error']} / {conflict['facts']}")
        return 1 if any(row["gaps"] or row["conflicts"] for row in report.values()) else 0
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
