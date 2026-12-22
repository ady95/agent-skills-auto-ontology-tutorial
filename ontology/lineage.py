"""정의 하나가 어디서 와서 어디에 쓰이는지 따라간다 (v5.0). LLM 없이 실행한다.

    원천 컬럼 → 정의(지표, 규칙 표, 행위) → Skill의 스크립트 → 평가에서의 실제 실행

네 구간을 서로 다른 방법으로 확인한다.
    원천 컬럼      지표의 SQL을 SQLite에 준비시켜, 읽겠다고 알려 온 컬럼을 모은다.
    정의 → 정의    회귀 검사의 상황을 실행하면서 행위가 부른 지표, 규칙 표, 관계를 기록한다.
    정의 → Skill   SKILL.md에 적은 참조(선언)와 스크립트의 호출(실제)을 따로 모아 견준다.
    Skill → 실행   평가 결과에서 뽑아 둔 사용 기록(어느 사례에서 어느 스크립트가 몇 번 실행되었는가)을 읽는다.

사용:
    python -m ontology.lineage available_stock
    python -m ontology.lineage approval_limit          # 규칙 표의 매개변수
    python -m ontology.lineage --all                   # 선언과 실제가 어긋나는 곳
    python -m ontology.lineage --rules                 # 평가에서 근거로 적힌 규칙을 정책과 후보로 나누어 센다
    python -m ontology.lineage --export-usage evaluation/results/v5.0-final.json
"""

import argparse
import collections
import json
import re
import sqlite3
import sys
from pathlib import Path

import yaml

from business_system import db
from ontology import paths, registry, regression, skill_refs, store
from policies import engine

PROJECT_DIR = Path(__file__).resolve().parents[1]
SKILLS_DIR = PROJECT_DIR / "skills" / "ontology-based"
USAGE_PATH = PROJECT_DIR / "evaluation" / "baselines" / "v5.0.usage.json"
ENGINE_TABLES = {"select_approver": "approver_level", "check_budget": "budget", "check_assignee": "assignee"}
CALL = re.compile(r"\b(store|actions|engine)\.(\w+)\(\s*(?:\"(\w+)\")?")


class _Anything(dict):
    def __missing__(self, key):
        return None


def source_columns(metric_name: str) -> list[str]:
    """지표의 SQL이 읽는 테이블과 컬럼."""
    item = store.ontology().metrics[metric_name]
    sql = item.sql or yaml.safe_load((paths.ontology_dir() / item.definition_file).read_text(encoding="utf-8"))["sql"]
    seen = set()

    def authorizer(action, table, column, *_):
        if action == sqlite3.SQLITE_READ and table and column:
            seen.add(f"{table}.{column}")
        return sqlite3.SQLITE_OK

    conn = db.connect()
    conn.set_authorizer(authorizer)
    try:
        conn.execute(f"EXPLAIN {sql}", _Anything())
    finally:
        conn.set_authorizer(None)
        conn.close()
    return sorted(seen)


def action_dependencies() -> dict[str, dict[str, set]]:
    """회귀 검사의 상황을 실행하면서 행위마다 실제로 부른 정의를 기록한다."""
    from ontology import actions

    used: dict[str, dict[str, set]] = collections.defaultdict(lambda: collections.defaultdict(set))
    current = []
    originals = {"plan": actions.plan, "metric": store.metric, "related": store.related, "decide": engine.decide}

    def plan(name, *args, **kwargs):
        current.append(name)
        try:
            return originals["plan"](name, *args, **kwargs)
        finally:
            current.pop()

    def metric(name, *args, **kwargs):
        if current:
            used[current[-1]]["metric"].add(name)
        return originals["metric"](name, *args, **kwargs)

    def related(object_type, key, link_name, *args, **kwargs):
        if current:
            used[current[-1]]["link"].add(link_name)
        return originals["related"](object_type, key, link_name, *args, **kwargs)

    def decide(table, *args, **kwargs):
        result = originals["decide"](table, *args, **kwargs)
        if current:
            used[current[-1]]["rule_table"].add(table)
            if result["rule"]:
                used[current[-1]]["rule"].add(result["rule"])
        return result

    actions.plan, store.metric, store.related, engine.decide = plan, metric, related, decide
    try:
        regression.snapshot(registry.load()["active"])
    finally:
        actions.plan, store.metric, store.related, engine.decide = (originals[key] for key in
                                                                    ("plan", "metric", "related", "decide"))
    return {name: {kind: set(values) for kind, values in kinds.items()} for name, kinds in used.items()}


def script_calls(skills_dir: Path = SKILLS_DIR) -> dict[str, set]:
    """스크립트가 직접 부르는 정의. 'Skill/스크립트' → 정의 ID."""
    found = {}
    for path in sorted(skills_dir.glob("*/scripts/*.py")):
        ids = set()
        for owner, function, first in CALL.findall(path.read_text(encoding="utf-8")):
            if owner == "engine" and function in ENGINE_TABLES:
                ids.add(ENGINE_TABLES[function])
            elif owner == "actions" and function in ("plan", "execute") and first:
                ids.add(first)
            elif owner == "store" and function in ("metric", "get", "instances") and first:
                ids.add(first)
        found[f"{path.parents[1].name}/{path.name}"] = ids
    return found


def users(definition: str, dependencies: dict, calls: dict) -> dict:
    """이 정의에 닿는 행위, 스크립트, Skill."""
    through = sorted(name for name, kinds in dependencies.items()
                     if any(definition in values for values in kinds.values()))
    direct = sorted(script for script, ids in calls.items() if definition in ids)
    via = {script: sorted(set(ids) & set(through)) for script, ids in calls.items()
           if set(ids) & set(through) and script not in direct}
    actual = sorted({script.split("/")[0] for script in [*direct, *via]})
    declared = skill_refs.used_by(definition, SKILLS_DIR)
    return {"actions": through, "direct": direct, "via_action": via, "actual_skills": actual,
            "declared_skills": declared, "declared_only": sorted(set(declared) - set(actual)),
            "undeclared": sorted(set(actual) - set(declared))}


def usage() -> dict:
    return json.loads(USAGE_PATH.read_text(encoding="utf-8")) if USAGE_PATH.exists() else {"cases": {}}


def export_usage(result_path: Path) -> dict:
    """평가 결과 파일에서 사례별 스크립트 실행 횟수와 적용 규칙만 뽑는다. 답변과 이름은 싣지 않는다."""
    cases = {}
    for item in json.loads(result_path.read_text(encoding="utf-8")):
        scripts, rules = collections.Counter(), collections.Counter()
        for run in item["runs"]:
            scripts.update(run["summary"]["scripts"])
            for rule in run["summary"]["rules"]:
                label = rule["rule_id"] or (re.match(r"\[(.+?)\]", rule["summary"]) or [None, "?"])[1]
                rules[label] += 1
        cases[item["case"]["id"]] = {"runs": len(item["runs"]),
                                     "passed": sum(1 for run in item["runs"] if run["evaluation"]["passed"]),
                                     "scripts": dict(sorted(scripts.items())), "rules": dict(sorted(rules.items()))}
    data = {"source": result_path.name, "ontology": store.ontology().version, "cases": cases}
    USAGE_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return data


def reached_cases(scripts: list[str]) -> dict[str, int]:
    """이 스크립트들이 한 번이라도 실행된 평가 사례와 실행 횟수."""
    return {case: sum(item["scripts"].get(script, 0) for script in scripts)
            for case, item in usage()["cases"].items() if any(item["scripts"].get(script) for script in scripts)}


def rule_usage() -> list[dict]:
    """평가 실행에서 근거로 적힌 규칙을 번호별로 센다. 정책 번호가 아니면 후보 등록부에서 상태를 찾는다."""
    rules = engine.load()
    candidates = {item["id"]: item for item in yaml.safe_load(
        (PROJECT_DIR / "knowledge" / "candidates" / "registry.yaml").read_text(encoding="utf-8"))["candidates"]}
    counts, cases = collections.Counter(), collections.defaultdict(list)
    for case, item in usage()["cases"].items():
        for rule, count in item["rules"].items():
            counts[rule] += count
            cases[rule].append(case)
    rows = []
    for rule in sorted(counts):
        if rule in rules["policy_catalog"]:
            kind, status, approved = "정책", "정책 문서", "-"
        else:
            found = candidates.get(rule, {})
            kind, status = "후보", f"{found.get('origin', '?')}/{found.get('status', '등록부에 없음')}"
            approved = found.get("approved_by") or "없음"
        rows.append({"rule": rule, "kind": kind, "status": status, "approved_by": approved,
                     "cited": counts[rule], "cases": cases[rule]})
    return rows


def resolve(name: str) -> tuple[str, list[str]]:
    """이름이 규칙 표의 매개변수이면 그것을 쓰는 규칙 표로 바꾼다."""
    rules = engine.load()
    if name in rules["parameters"]:
        tables = [table for table, item in rules["tables"].items()
                  if any(f"${name}" in str(rule["when"]) for rule in item["rules"])]
        return "parameter", tables
    return skill_refs.known_ids().get(name, "?"), [name]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="정의의 계보와 영향 범위")
    parser.add_argument("definition", nargs="?")
    parser.add_argument("--all", action="store_true", help="지표, 행위, 규칙 표 전체에서 선언과 실제를 견준다")
    parser.add_argument("--rules", action="store_true", help="평가에서 근거로 적힌 규칙을 정책과 후보로 나누어 센다")
    parser.add_argument("--export-usage", metavar="RESULT_JSON")
    args = parser.parse_args()

    if args.rules:
        rows = rule_usage()
        total = sum(item["runs"] for item in usage()["cases"].values())
        print(f"{'규칙':<6}{'구분':<5}{'출처/상태':<22}{'승인':<6}{'적힌 횟수':<8}사례")
        for row in rows:
            print(f"{row['rule']:<8}{row['kind']:<6}{row['status']:<24}{row['approved_by']:<7}{row['cited']:<10}"
                  f"{len(row['cases'])}개 ({' '.join(row['cases'])})")
        by_kind = collections.Counter()
        for row in rows:
            by_kind[row["kind"]] += row["cited"]
        print(f"\n전체 실행 {total}회. 근거로 적힌 횟수: 정책 {by_kind['정책']}번, 승인받지 않은 후보 {by_kind['후보']}번")
        return 0

    if args.export_usage:
        data = export_usage(Path(args.export_usage))
        print(f"저장: {USAGE_PATH.relative_to(PROJECT_DIR).as_posix()} (사례 {len(data['cases'])}개)")
        return 0

    dependencies, calls = action_dependencies(), script_calls()
    if args.all:
        kinds = skill_refs.known_ids()
        print(f"{'정의':<20}{'종류':<12}{'행위':<5}{'선언':<5}{'실제':<5}{'사례':<5}어긋남")
        for name, kind in kinds.items():
            if kind not in ("metric", "action", "rule_table"):
                continue
            row = users(name, dependencies, calls)
            cases = reached_cases([*row["direct"], *row["via_action"]])
            gap = "; ".join(part for part in (
                f"적었지만 부르지 않음 {', '.join(row['declared_only'])}" if row["declared_only"] else "",
                f"부르지만 적지 않음 {', '.join(row['undeclared'])}" if row["undeclared"] else "") if part)
            print(f"{name:<20}{kind:<12}{len(row['actions']):<7}{len(row['declared_skills']):<7}"
                  f"{len(row['actual_skills']):<7}{len(cases):<7}{gap or '-'}")
        return 0

    kind, targets = resolve(args.definition)
    print(f"{args.definition} ({kind})" + (f" → 이 값을 쓰는 규칙 표: {', '.join(targets)}" if kind == "parameter" else ""))
    for target in targets:
        row = users(target, dependencies, calls)
        scripts = [*row["direct"], *row["via_action"]]
        cases = reached_cases(scripts)
        if target != args.definition:
            print(f"\n[{target}]")
        if skill_refs.known_ids().get(target) == "metric":
            print(f"원천 컬럼: {', '.join(source_columns(target))}")
        if skill_refs.known_ids().get(target) == "action":
            mine = dependencies.get(target, {})
            print("이 행위가 확인하면서 부른 정의: " + "; ".join(
                f"{label} {', '.join(sorted(mine.get(key, [])))}" for key, label in
                (("metric", "지표"), ("rule_table", "규칙 표"), ("link", "관계")) if mine.get(key)) or "없음")
        print(f"이 정의를 부르는 행위: {', '.join(row['actions']) or '없음'}")
        print(f"직접 부르는 스크립트: {', '.join(row['direct']) or '없음'}")
        for script, through in row["via_action"].items():
            print(f"행위를 거쳐 닿는 스크립트: {script} ({', '.join(through)})")
        print(f"참조한다고 적은 Skill: {', '.join(row['declared_skills']) or '없음'}")
        print(f"실제로 닿는 Skill: {', '.join(row['actual_skills']) or '없음'}")
        if row["declared_only"] or row["undeclared"]:
            print(f"  어긋남: 적었지만 부르지 않음 {row['declared_only'] or '-'}, 부르지만 적지 않음 {row['undeclared'] or '-'}")
        total = sum(item["runs"] for item in usage()["cases"].values())
        print(f"평가에서 닿은 사례: {len(cases)}개 / {len(usage()['cases'])}개 "
              f"(스크립트 실행 {sum(cases.values())}번, 전체 실행 {total}회)")
        print(f"  {' '.join(f'{case}({count})' for case, count in cases.items())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
