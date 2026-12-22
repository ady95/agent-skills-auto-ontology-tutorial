"""온톨로지 회귀 검사 (v5.0). LLM 없이 실행한다.

정해 둔 상황(시나리오)마다 정의가 내는 답을 두 버전에서 구해 비교한다.
달라진 답이 제안서가 예고한 것(expected_changes)인지, 예고하지 않은 것인지를 가른다.

상황은 초기 업무 DB에서 기계적으로 만든다.
    action/...      행위의 확인 결과 (실행하지 않고 plan만 한다)
    approver/...    승인권자 결정
    metric/...      지표 값
    constraint/...  제약 조건의 위반 건수
    case/...        평가 사례가 기대하는 배정과 구매 요청이 지금의 정의에서 그대로 나오는가

case/ 의 답이 달라졌다면 정의의 변경이 평가 사례의 기대 결과와 어긋난다는 뜻이다.
기대 결과는 현업이 정한 정답 자리에 있는 것이므로, 제안서가 예고했더라도 따로 알린다.

사용:
    python -m ontology.regression 1.0 1.1 --proposal CP-0001
    python -m ontology.regression 1.0 1.1 --show
"""

import argparse
import fnmatch
import os
import sys
import tempfile
from pathlib import Path

DATES = ["2027-03-02", "2027-03-08", "2027-03-16", "2027-04-01"]
ASSIGNEES = ["E008", "E013", "E015"]            # 재직, 퇴사 예정, 입사 예정
REQUESTERS = ["E001", "E002", "E008", "E010", "E013", "E015"]
QUANTITIES = [1, 3, 6]
AMOUNTS = [500000, 999999, 1000000, 1000001, 1500000, 1999999, 2000000, 2000001, 2500000]   # 승인 한도의 앞뒤


def _brief(plan: dict) -> str:
    failed = next((check["id"] for check in plan["checks"] if not check["passed"]), "")
    approver = plan["context"].get("approver_id", "")
    rule = plan["context"].get("approver_rule", "")
    return " ".join(part for part in (plan["outcome"], plan["code"], failed, approver, rule) if part)


def _cases() -> list[dict]:
    import yaml
    path = Path(__file__).resolve().parents[1] / "datasets" / "evaluations" / "cases.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]


def _replay(case: dict, actions) -> list[bool]:
    """사례가 기대하는 배정과 구매 요청을 행위의 확인으로 다시 해 본다. 에이전트는 실행하지 않는다."""
    expect, actor, verdicts = case["expect"], case.get("actor", "E012"), []
    for rule in (expect.get("assigned") or {}).values():
        for employee, count in rule.get("per_employee", {}).items():
            possible = sum(1 for asset in rule["allowed"] if actions.plan(
                "assign_asset", actor, {"asset_id": asset, "employee_id": employee})["allowed"])
            verdicts.append(possible >= count)
    for request in expect.get("purchase_requests") or []:
        plan = actions.plan("request_purchase", actor, {"requester_id": actor, "product_id": request["product_id"],
                                                       "quantity": request["quantity"]})
        verdicts.append(plan["allowed"] and plan["context"].get("approver_id") == request.get("approver_id"))
    return verdicts


def snapshot(release: str) -> dict[str, str]:
    """한 버전의 정의로 모든 상황의 답을 구한다. 업무 DB는 임시로 새로 만든다."""
    saved = {key: os.environ.get(key) for key in ("ONTOLOGY_RELEASE", "BUSINESS_DB")}
    with tempfile.TemporaryDirectory() as folder:
        os.environ["ONTOLOGY_RELEASE"] = release
        os.environ["BUSINESS_DB"] = str(Path(folder) / "business.db")
        try:
            from business_system.init_db import init_db
            from ontology import actions, constraints, store
            from policies import engine

            init_db()
            store.ontology.cache_clear()
            data = store.ontology()
            rows: dict[str, str] = {}
            assets = [row["asset_id"] for row in store.instances("Asset")]
            products = [row["product_id"] for row in store.instances("Product")]

            for asset in assets:
                for employee in ASSIGNEES:
                    rows[f"action/assign_asset/{asset}/{employee}"] = _brief(
                        actions.plan("assign_asset", "E012", {"asset_id": asset, "employee_id": employee}))
                rows[f"action/assign_asset/{asset}/E008/date=2027-03-16"] = _brief(
                    actions.plan("assign_asset", "E012",
                                 {"asset_id": asset, "employee_id": "E008", "start_date": "2027-03-16"}))
                rows[f"action/return_asset/{asset}"] = _brief(actions.plan("return_asset", "E012", {"asset_id": asset}))
                if "reserve_asset" in data.action_types:
                    rows[f"action/reserve_asset/{asset}/E015"] = _brief(
                        actions.plan("reserve_asset", "E012", {"asset_id": asset, "employee_id": "E015",
                                                               "start_date": "2027-03-08", "end_date": "2027-03-22"}))
            rows["action/assign_asset/A-LT-001/E008/actor=E008"] = _brief(
                actions.plan("assign_asset", "E008", {"asset_id": "A-LT-001", "employee_id": "E008"}))

            for requester in REQUESTERS:
                for product in products:
                    for quantity in QUANTITIES:
                        params = {"requester_id": requester, "product_id": product, "quantity": quantity}
                        rows[f"action/request_purchase/{requester}/{product}/{quantity}"] = _brief(
                            actions.plan("request_purchase", requester, params))
            for department in ("D110", "D120"):
                rows[f"action/request_purchase/E010/P-MN-27/3/dept={department}"] = _brief(
                    actions.plan("request_purchase", "E010", {"requester_id": "E010", "product_id": "P-MN-27",
                                                             "quantity": 3, "department_id": department}))

            for requester in REQUESTERS[:5]:
                for amount in AMOUNTS:
                    result = engine.select_approver(requester, amount,
                                                    "D110" if requester == "E010" else None)
                    rows[f"approver/{requester}/{amount}"] = f"{result.get('approver_id')} {result.get('rule')}"

            for product in products:
                if store.get("Product", product)["tracking"] != "ASSET":
                    continue
                for date in DATES:
                    result = store.metric("available_stock", product_id=product, date=date)
                    rows[f"metric/available_stock/{product}/{date}"] = f"{result['value']} {' '.join(result['ids'])}"
            for department in [row["department_id"] for row in store.instances("Department")]:
                result = store.metric("budget_remaining", department_id=department, fiscal_year=2027)
                rows[f"metric/budget_remaining/{department}"] = str(result["value"])

            for case in _cases():
                verdicts = _replay(case, actions)
                if verdicts:
                    rows[f"case/{case['id']}"] = "기대대로" if all(verdicts) else "기대와 다름"

            for row in constraints.check():
                rows[f"constraint/{row['id']}"] = str(len(row["violations"]))
            return rows
        finally:
            store.ontology.cache_clear()
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def compare(old: str, new: str, expected: list[str]) -> dict:
    before, after = snapshot(old), snapshot(new)
    changed = [{"id": key, "before": before.get(key), "after": after.get(key)}
               for key in sorted(set(before) | set(after)) if before.get(key) != after.get(key)]
    is_expected = lambda item: any(fnmatch.fnmatch(item["id"], pattern) for pattern in expected)
    unused = [pattern for pattern in expected if not any(fnmatch.fnmatch(item["id"], pattern) for item in changed)]
    return {"old": old, "new": new, "total": len(set(before) | set(after)), "changed": changed,
            "cases": [item for item in changed if item["id"].startswith("case/")],
            "replayable": sorted(key[5:] for key, value in before.items()
                                 if key.startswith("case/") and value == "기대대로"),
            "expected": [item for item in changed if is_expected(item)],
            "unexpected": [item for item in changed if not is_expected(item)], "unused_patterns": unused}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="온톨로지 회귀 검사")
    parser.add_argument("old")
    parser.add_argument("new")
    parser.add_argument("--proposal", help="제안서의 expected_changes를 기준으로 본다")
    parser.add_argument("--show", action="store_true", help="달라진 상황을 모두 출력한다")
    args = parser.parse_args()

    expected = []
    if args.proposal:
        from ontology import registry
        expected = registry.load_proposal(args.proposal).get("expected_changes", [])
    report = compare(args.old, args.new, expected)

    groups: dict[str, list] = {}
    for item in report["changed"]:
        parts = item["id"].split("/")
        groups.setdefault(parts[0] if parts[0] == "case" else "/".join(parts[:2]), []).append(item)
    print(f"{args.old} → {args.new}: 상황 {report['total']}개, 달라진 답 {len(report['changed'])}개")
    for name, items in groups.items():
        unexpected = [item for item in items if item in report["unexpected"]]
        print(f"  {name:<28}{len(items):>4}개  예고됨 {len(items) - len(unexpected)}, 예고 안 됨 {len(unexpected)}")
        for item in (items if args.show else unexpected[:5] or items[:2]):
            print(f"      {item['id']}: {item['before']} → {item['after']}")
    if report["unused_patterns"]:
        print(f"예고했지만 달라지지 않은 것: {', '.join(report['unused_patterns'])}")
    print(f"평가 사례 가운데 기대한 배정·구매 요청을 다시 해 볼 수 있는 것: {len(report['replayable'])}개 "
          f"({' '.join(report['replayable'])})")
    if report["cases"]:
        print("평가 사례의 기대 결과와 어긋나는 변경: " + ", ".join(item["id"][5:] for item in report["cases"]))
        print("  → 기대 결과를 바꿀지는 현업이 정한다. 정하기 전에는 배포하지 않는다.")
    print("결과: " + ("통과" if not report["unexpected"] else f"예고하지 않은 변화 {len(report['unexpected'])}건"))
    return 1 if report["unexpected"] else 0


if __name__ == "__main__":
    sys.exit(main())
