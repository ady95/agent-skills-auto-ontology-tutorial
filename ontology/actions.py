"""행위를 실행한다. 권한과 전제 조건을 확인한 뒤에만 업무 API를 부른다.

업무 API(business_system.api)는 그대로 둔다. 이 파일은 API 앞에 서서
domain.yaml의 action_types에 적힌 권한과 전제 조건을 확인한다.

    plan(...)     확인만 하고 실행하지 않는다. 무엇이 걸리는지 미리 본다.
    execute(...)  확인을 모두 통과하면 실행한다.

사용:
    python -m ontology.actions assign_asset --actor E012 asset_id=A-MN-013 employee_id=E015
    python -m ontology.actions request_purchase --actor E010 requester_id=E010 product_id=P-MN-27 quantity=3 --run
"""

import argparse
import json
import sys

from business_system import api, db
from ontology import store
from policies import engine


def _permitted(permission, actor_id: str, params: dict) -> bool:
    if permission.check == "member_of_department":
        departments = store.related("Employee", actor_id, "member_of")
        return permission.department_id in [d["department_id"] for d in departments]
    return actor_id == params.get(permission.parameter)


# --- 전제 조건 ---------------------------------------------------------------
# 각 함수는 (통과 여부, 근거, 다음 단계에 넘길 값)을 돌려준다.

def asset_available(params: dict, context: dict):
    asset = store.get("Asset", params["asset_id"])
    if asset is None:
        return False, "없는 장비입니다.", {}
    product = store.related("Asset", params["asset_id"], "instance_of")[0]
    result = store.metric("available_stock", product_id=product["product_id"],
                          date=params.get("start_date") or db.today(), end_date=params.get("end_date"))
    if params["asset_id"] in result["ids"]:
        return True, f"{result['as_of']} 기준 가용재고에 포함", {}
    holder = store.related("Asset", params["asset_id"], "held_by")
    if holder:
        reason = "이미 다른 직원이 사용 중"
    elif asset["status"] != "NORMAL":
        reason = f"장비 상태 {asset['status']}"
    else:
        reason = f"{result['as_of']}에 걸린 진행 중 예약이 있음"
    return False, reason, {}


def period_valid(params: dict, context: dict):
    start, end = params["start_date"], params["end_date"]
    if start < db.today():
        return False, f"시작일 {start}이 오늘({db.today()})보다 앞", {}
    if not start < end:
        return False, f"종료일 {end}이 시작일 {start}보다 뒤가 아님", {}
    return True, f"{start}부터 {end} 전날까지", {}


def employee_started(params: dict, context: dict):
    """입사일 전인 직원인가. (K06. 운영 중인 정의에서는 쓰지 않는다. CP-0002 참고)"""
    employee = store.get("Employee", params["employee_id"])
    if employee and employee["hire_date"] > db.today():
        return False, f"입사일 {employee['hire_date']}", {}
    return True, "입사한 직원", {}


def employee_not_leaving(params: dict, context: dict):
    decision = engine.check_assignee(params["employee_id"])
    return decision["outcome"] == "proceed", decision["message"] or "배정할 수 있는 직원", {}


def department_resolved(params: dict, context: dict):
    resolved = engine.resolve_department(params["requester_id"], params.get("department_id"))
    if not resolved["resolved"]:
        options = ", ".join(f"{d['name']}({d['department_id']})" for d in resolved["options"])
        return False, resolved["reason"] + (f" 선택할 수 있는 부서: {options}" if options else ""), {}
    return True, f"비용 부담 부서 {resolved['department_id']}", {"department_id": resolved["department_id"]}


def no_duplicate_request(params: dict, context: dict):
    found = engine.find_duplicate(params["requester_id"], params["product_id"], int(params["quantity"]))
    if found["duplicate"]:
        return False, f"진행 중인 {found['duplicate']['request_id']}와 요청자, 제품, 수량이 같음", \
            {"existing_request_id": found["duplicate"]["request_id"]}
    related = ", ".join(r["request_id"] for r in found["related"])
    return True, "같은 요청 없음" + (f" (같은 제품의 진행 중인 요청: {related})" if related else ""), {}


def within_budget(params: dict, context: dict):
    product = store.get("Product", params["product_id"])
    amount = product["unit_price"] * int(params["quantity"])
    result = engine.check_budget(context["department_id"], amount)
    basis = (f"요청 {amount:,}원, 잔액 {result['remaining_amount']:,}원" if result["remaining_amount"] is not None
             else result["message"])
    return result["within_budget"], basis, {"amount": amount}


def approver_resolved(params: dict, context: dict):
    result = engine.select_approver(params["requester_id"], context["amount"], context["department_id"])
    if result["needs_review"]:
        return False, result["reason"], {}
    return True, f"{result['approver_id']} {result['reason']}", \
        {"approver_id": result["approver_id"], "approver_rule": result["rule"]}


CHECKS = {f.__name__: f for f in (asset_available, period_valid, employee_started, employee_not_leaving,
                                  department_resolved, no_duplicate_request, within_budget, approver_resolved)}


# --- 실행 -------------------------------------------------------------------

def _effects(name: str, actor_id: str, params: dict, context: dict) -> dict:
    if name == "assign_asset":
        return api.assign_asset(actor_id, params["asset_id"], params["employee_id"])
    if name == "return_asset":
        return api.return_asset(actor_id, params["asset_id"])
    if name == "reserve_asset":
        return api.create_reservation(actor_id, params["asset_id"], params["employee_id"],
                                      f"{params['start_date']}T00:00:00", f"{params['end_date']}T00:00:00",
                                      params.get("purpose") or "")
    draft = api.create_purchase_request(actor_id, params["requester_id"], params["product_id"],
                                        int(params["quantity"]), params.get("reason", ""),
                                        department_id=context["department_id"])
    return api.submit_purchase_request(actor_id, draft["request_id"], context["approver_id"])


def plan(name: str, actor_id: str, params: dict) -> dict:
    """권한과 전제 조건을 확인한다. 아무것도 바꾸지 않는다."""
    action = store.ontology().action_types[name]
    params = {key: value for key, value in params.items() if value not in (None, "")}
    missing = [key for key, param in action.parameters.items() if param.required and key not in params]
    unknown = [key for key in params if key not in action.parameters]
    if missing or unknown:
        message = (f"필요한 값이 없습니다: {', '.join(missing)}" if missing
                   else f"{action.name}에 없는 값입니다: {', '.join(unknown)}")
        return {"action": name, "allowed": False, "outcome": "block", "code": "INVALID",
                "message": message, "checks": [], "context": {}}
    permission = store.ontology().permissions[action.permission]
    if not _permitted(permission, actor_id, params):
        return {"action": name, "allowed": False, "outcome": "block", "code": "FORBIDDEN",
                "message": f"{action.name}은(는) {permission.name}만 실행할 수 있습니다. ({permission.description})",
                "checks": [], "context": {}}
    checks, context = [], {}
    for condition in action.preconditions:
        passed, basis, found = CHECKS[condition.check](params, context)
        context.update(found)
        checks.append({"id": condition.id, "check": condition.check, "rules": condition.rule,
                       "passed": passed, "basis": basis})
        if not passed:
            code = "NEEDS_REVIEW" if condition.on_fail == "review" else "PRECONDITION_FAILED"
            return {"action": name, "allowed": False, "outcome": condition.on_fail, "code": code,
                    "message": condition.message if basis == condition.message else f"{condition.message} ({basis})", "checks": checks, "context": context}
    return {"action": name, "allowed": True, "outcome": "proceed", "code": "OK", "message": "",
            "checks": checks, "context": context}


def execute(name: str, actor_id: str, params: dict) -> dict:
    """확인을 통과하면 실행하고, 통과하지 못하면 BusinessError를 낸다."""
    result = plan(name, actor_id, params)
    if not result["allowed"]:
        error = api.BusinessError(result["code"], result["message"])
        error.plan = result
        raise error
    result["result"] = _effects(name, actor_id, params, result["context"])
    return result


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="행위의 전제 조건 확인과 실행")
    parser.add_argument("action", choices=list(store.ontology().action_types))
    parser.add_argument("params", nargs="*", help="이름=값")
    parser.add_argument("--actor", required=True)
    parser.add_argument("--run", action="store_true", help="확인을 통과하면 실제로 실행한다")
    args = parser.parse_args()
    params = dict(item.split("=", 1) for item in args.params)
    try:
        result = execute(args.action, args.actor, params) if args.run else plan(args.action, args.actor, params)
    except api.BusinessError as error:
        result = error.plan
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["allowed"] else 1


if __name__ == "__main__":
    sys.exit(main())
