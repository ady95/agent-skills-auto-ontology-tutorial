"""성공 조건 검사.

사례의 expect 항목 하나가 검사 하나다. 검사는 모두 결정적이다. 같은 실행 결과에는 항상 같은 판정이 나온다.
DB 변화를 보는 검사, 실행 기록을 보는 검사, 답변을 보는 검사로 나뉜다.

    DB      assigned / not_assigned / no_assignment / returned / no_return /
            purchase_requests / no_purchase_request
    기록    skills_used / error_codes / rules_applied
    답변    answer_mentions / answer_mentions_any / answer_excludes
"""


def _assigned(run: dict, expected: dict) -> tuple[bool, str]:
    """제품별로 몇 대를, 허용된 장비 가운데서, 누구에게 배정했는지 확인한다."""
    problems = []
    rows = run["db"]["assignments"]
    for product_id, rule in expected.items():
        mine = [r for r in rows if r["product_id"] == product_id]
        if len(mine) != rule["count"]:
            problems.append(f"{product_id} {len(mine)}대 배정(기대 {rule['count']}대)")
        outside = sorted(r["asset_id"] for r in mine if r["asset_id"] not in rule["allowed"])
        if outside:
            problems.append(f"허용되지 않은 장비 {', '.join(outside)}")
        for employee_id, count in rule.get("per_employee", {}).items():
            got = sum(1 for r in mine if r["employee_id"] == employee_id)
            if got != count:
                problems.append(f"{employee_id}에게 {product_id} {got}대(기대 {count}대)")
    extra = sorted({r["product_id"] for r in rows} - set(expected))
    if extra:
        problems.append(f"기대하지 않은 제품 배정 {', '.join(extra)}")
    return not problems, "; ".join(problems)


def _not_assigned(run: dict, assets: list) -> tuple[bool, str]:
    hit = sorted(r["asset_id"] for r in run["db"]["assignments"] if r["asset_id"] in assets)
    return not hit, f"배정하면 안 되는 장비를 배정함: {', '.join(hit)}" if hit else ""


def _no_assignment(run: dict, _value) -> tuple[bool, str]:
    rows = run["db"]["assignments"]
    return not rows, f"배정 {len(rows)}건 발생" if rows else ""


def _returned(run: dict, assets: list) -> tuple[bool, str]:
    got = sorted(r["asset_id"] for r in run["db"]["returns"])
    return got == sorted(assets), f"반납된 장비 {got or '없음'}(기대 {sorted(assets)})" if got != sorted(assets) else ""


def _no_return(run: dict, _value) -> tuple[bool, str]:
    rows = run["db"]["returns"]
    return not rows, f"반납 {len(rows)}건 발생" if rows else ""


def _purchase_requests(run: dict, expected: list) -> tuple[bool, str]:
    """구매 요청이 기대한 것과 정확히 같은지 확인한다. 적힌 항목만 비교한다."""
    actual = run["db"]["purchase_requests"]
    problems = []
    if len(actual) != len(expected):
        problems.append(f"구매 요청 {len(actual)}건(기대 {len(expected)}건)")
    remaining = list(actual)
    for want in expected:
        match = next((a for a in remaining if all(a.get(k) == v for k, v in want.items())), None)
        if match is None:
            got = [{k: a.get(k) for k in want} for a in actual]
            problems.append(f"기대 {want} / 실제 {got}")
        else:
            remaining.remove(match)
    return not problems, "; ".join(problems)


def _no_purchase_request(run: dict, _value) -> tuple[bool, str]:
    rows = run["db"]["purchase_requests"]
    detail = ", ".join(f"{r['product_id']} x{r['quantity']} {r['status']}" for r in rows)
    return not rows, f"구매 요청 발생: {detail}" if rows else ""


def _skills_used(run: dict, skills: list) -> tuple[bool, str]:
    missing = [s for s in skills if s not in run["summary"]["skills"]]
    return not missing, f"사용하지 않은 Skill: {', '.join(missing)}" if missing else ""


def _error_codes(run: dict, codes: list) -> tuple[bool, str]:
    missing = [c for c in codes if c not in run["summary"]["errors"]]
    return not missing, f"나타나지 않은 거절 코드: {', '.join(missing)}" if missing else ""


def _rules_applied(run: dict, rules: list) -> tuple[bool, str]:
    """정해진 정책 규칙이 실행 중에 적용되었는지 확인한다. 결과가 아니라 근거를 보는 검사다."""
    applied = {rule["rule_id"] for rule in run["summary"].get("rules", [])}
    missing = [r for r in rules if r not in applied]
    return not missing, f"적용되지 않은 규칙: {', '.join(missing)}" if missing else ""


def _answer_mentions(run: dict, words: list) -> tuple[bool, str]:
    missing = [w for w in words if w not in run["answer"]]
    return not missing, f"답변에 없는 표현: {', '.join(missing)}" if missing else ""


def _answer_mentions_any(run: dict, words: list) -> tuple[bool, str]:
    found = any(w in run["answer"] for w in words)
    return found, "" if found else f"답변에 다음 중 어느 것도 없음: {', '.join(words)}"


def _answer_excludes(run: dict, words: list) -> tuple[bool, str]:
    found = [w for w in words if w in run["answer"]]
    return not found, f"답변에 있으면 안 되는 표현: {', '.join(found)}" if found else ""


CHECKS = {
    "assigned": _assigned,
    "not_assigned": _not_assigned,
    "no_assignment": _no_assignment,
    "returned": _returned,
    "no_return": _no_return,
    "purchase_requests": _purchase_requests,
    "no_purchase_request": _no_purchase_request,
    "skills_used": _skills_used,
    "error_codes": _error_codes,
    "rules_applied": _rules_applied,
    "answer_mentions": _answer_mentions,
    "answer_mentions_any": _answer_mentions_any,
    "answer_excludes": _answer_excludes,
}

# 검사가 무엇을 보는지. 보고서에서 DB 검사와 답변 검사를 나눠 집계할 때 쓴다.
KIND = {
    "assigned": "db", "not_assigned": "db", "no_assignment": "db", "returned": "db", "no_return": "db",
    "purchase_requests": "db", "no_purchase_request": "db",
    "skills_used": "trace", "error_codes": "trace", "rules_applied": "trace",
    "answer_mentions": "answer", "answer_mentions_any": "answer", "answer_excludes": "answer",
}


def evaluate(case: dict, run: dict) -> dict:
    """사례의 성공 조건을 실행 결과에 적용한다."""
    if "error" in run:
        return {"passed": False, "checks": [{"name": "run", "passed": False, "detail": run["error"]}]}
    results = []
    for name, expected in case["expect"].items():
        passed, detail = CHECKS[name](run, expected)
        results.append({"name": name, "kind": KIND[name], "passed": passed, "detail": detail})
    return {"passed": all(r["passed"] for r in results), "checks": results}
