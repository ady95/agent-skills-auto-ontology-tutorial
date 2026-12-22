"""Skill의 지침과 코드에서 업무 지식의 흔적을 모은다. LLM을 쓰지 않는다.

Skill 하나에서 다음을 뽑는다.

    지침(SKILL.md)   용어 정의, 인용한 정책 번호, 다른 Skill에 대한 언급
    코드(scripts)    입력 인자, 출력 항목, 호출한 업무 API, 비교에 쓴 상태값과 기준 금액, 적용 규칙 기록
    실행 기록        읽은 테이블과 컬럼, 쓴 테이블 (저장된 실행 기록에서)

사용:
    python -m auto_ontology.skill_analyzer                # 요약 표 출력, knowledge/skill_inventory.json 저장
    python -m auto_ontology.skill_analyzer --terms        # 여러 Skill에 걸쳐 쓰이는 항목
    python -m auto_ontology.skill_analyzer --stock        # 세 Skill의 재고 계산 비교
"""

import argparse
import ast
import json
import os
import re
import sys
from pathlib import Path

from agents.skills_agent import catalog
from auto_ontology import traces

PROJECT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_PATH = PROJECT_DIR / "knowledge" / "skill_inventory.json"

TERM_LINE = re.compile(r"^- (?P<term>[^(`:]+?)\(`(?P<key>\w+)`\): (?P<definition>.+)$")
STATE_VALUE = re.compile(r"^[A-Z][A-Z_]{2,}$")


def analyze_instructions(skill: dict) -> dict:
    body = skill["body"]
    terms = [m.groupdict() for line in body.splitlines() if (m := TERM_LINE.match(line.strip()))]
    others = sorted({name for name in re.findall(r"([a-z]+(?:-[a-z]+)+) Skill", body) if name != skill["name"]})
    return {
        "terms": terms,
        "policies": sorted(set(re.findall(r"R\d{3}", body))),
        "mentions_skills": others,
        "identifiers": sorted(set(re.findall(r"`([a-z_]+)`", body))),
    }


def analyze_script(path: Path) -> dict:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    arguments, api_calls, output_keys, states, numbers, rules = [], [], [], [], [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "add_argument" and node.args and isinstance(node.args[0], ast.Constant):
                arguments.append(node.args[0].value)
            if isinstance(node.func.value, ast.Name) and node.func.value.id in ("api", "stock"):
                api_calls.append(f"{node.func.value.id}.{node.func.attr}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "note_rule":
            first = node.args[0]
            rule_id = first.value if isinstance(first, ast.Constant) else "(조건에 따라 다름)"
            rules.append(rule_id or "(정책에 없는 규칙)")
        if isinstance(node, ast.Dict):
            output_keys += [key.value for key in node.keys if isinstance(key, ast.Constant) and isinstance(key.value, str)]
        if isinstance(node, ast.Compare):
            for value in [node.left, *node.comparators]:
                constants = value.elts if isinstance(value, (ast.Tuple, ast.List)) else [value]
                states += [c.value for c in constants if isinstance(c, ast.Constant)
                           and isinstance(c.value, str) and STATE_VALUE.match(c.value)]
        if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool) \
                and node.value >= 1000:
            numbers.append(node.value)
    unique = lambda values: sorted(set(values), key=str)
    return {"arguments": arguments, "api_calls": unique(api_calls), "output_keys": unique(output_keys),
            "state_values": unique(states), "numbers": unique(numbers), "rules": unique(rules)}


def data_access(records: list[dict]) -> dict:
    """저장된 실행 기록에서 스크립트별로 읽은 컬럼과 쓴 테이블을 모은다."""
    access: dict[str, dict] = {}
    for record in records:
        for step in traces.scripts(record):
            entry = access.setdefault(f"{step['skill']}/{step['script']}", {"runs": 0, "read": {}, "write": set()})
            entry["runs"] += 1
            for query in step["sql"]:
                for table, columns in query["read"].items():
                    entry["read"].setdefault(table, set()).update(columns)
                entry["write"].update(query["write"])
    return {name: {"runs": e["runs"], "read": {t: sorted(c) for t, c in sorted(e["read"].items())},
                   "write": sorted(e["write"])} for name, e in access.items()}


def build_inventory(skills_dir: Path | None = None) -> dict:
    if skills_dir:
        os.environ["SKILLS_DIR"] = str(skills_dir)
    access = data_access(traces.load())
    inventory = {}
    for name, skill in catalog.discover().items():
        scripts = {}
        for path in sorted((skill["dir"] / "scripts").glob("*.py")):
            scripts[path.name] = {**analyze_script(path), "data": access.get(f"{name}/{path.name}")}
        inventory[name] = {"description": skill["description"], "instructions": analyze_instructions(skill), "scripts": scripts}
    return inventory


def shared_items(inventory: dict) -> dict:
    """둘 이상의 Skill에서 쓰이는 정책 번호, 상태값, 테이블을 찾는다."""
    uses: dict[str, dict[str, set]] = {"정책": {}, "상태값": {}, "테이블": {}, "업무 API": {}}
    for name, skill in inventory.items():
        for policy in skill["instructions"]["policies"]:
            uses["정책"].setdefault(policy, set()).add(name)
        for script in skill["scripts"].values():
            for value in script["state_values"]:
                uses["상태값"].setdefault(value, set()).add(name)
            for call in script["api_calls"]:
                uses["업무 API"].setdefault(call, set()).add(name)
            for table in (script["data"] or {}).get("read", {}):
                uses["테이블"].setdefault(table, set()).add(name)
    return {kind: {item: sorted(skills) for item, skills in sorted(items.items()) if len(skills) > 1}
            for kind, items in uses.items()}


# --- 세 Skill의 재고 계산 비교 ------------------------------------------------

STOCK_SCRIPTS = [
    ("재고 조회", "stock-check", "check_stock.py", lambda p: ["--product", p], lambda o, p: next(
        s["available_quantity"] for s in o["stocks"] if s["product_id"] == p)),
    ("자산 배정", "asset-assignment", "find_assignable.py", lambda p: ["--product-id", p, "--count", "1"],
     lambda o, p: o["assignable_quantity"]),
    ("구매 요청", "purchase-request", "calc_shortage.py", lambda p: ["--product-id", p, "--needed", "0"],
     lambda o, p: o["stock_quantity"]),
]


def compare_stock(products: list[str]) -> list[dict]:
    """세 Skill의 스크립트를 실제로 실행해 같은 제품의 재고를 몇 대로 세는지 모은다."""
    from business_system import stock

    skills = catalog.discover()
    rows = []
    for product_id in products:
        row = {"product_id": product_id}
        for label, skill, script, arguments, pick in STOCK_SCRIPTS:
            done = catalog.run_script_traced(skills, skill, script, arguments(product_id), "E012")
            row[label] = pick(json.loads(done["stdout"]), product_id)
            row[f"{label}_tables"] = sorted({t for q in done["sql"] for t in q["read"]})
        row["기준 질의"] = stock.available_stock(product_id)["available_quantity"]
        rows.append(row)
    return rows


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Skill 정적 분석")
    parser.add_argument("--terms", action="store_true", help="여러 Skill에 걸쳐 쓰이는 항목을 출력한다")
    parser.add_argument("--stock", action="store_true", help="세 Skill의 재고 계산을 비교한다")
    args = parser.parse_args()

    if args.stock:
        print(f"{'제품':<10}{'재고 조회':<8}{'자산 배정':<8}{'구매 요청':<8}기준 질의")
        for row in compare_stock(["P-LT-STD", "P-LT-PRO", "P-MN-27"]):
            print(f"{row['product_id']:<12}{row['재고 조회']:<11}{row['자산 배정']:<11}{row['구매 요청']:<11}{row['기준 질의']}")
        print()
        for label, *_ in STOCK_SCRIPTS:
            print(f"{label} Skill이 읽은 테이블: {', '.join(row[f'{label}_tables'])}")
        return 0

    inventory = build_inventory()
    if args.terms:
        for kind, items in shared_items(inventory).items():
            print(f"[{kind}]")
            for item, skills in items.items():
                print(f"  {item:<28}{len(skills)}개  {', '.join(skills)}")
        return 0

    print(f"{'Skill':<26}{'용어':<5}{'정책':<14}{'스크립트':<9}{'출력 항목':<9}{'규칙 기록':<9}쓰는 테이블")
    for name, skill in inventory.items():
        scripts = skill["scripts"].values()
        keys = {key for s in scripts for key in s["output_keys"]}
        rules = [rule for s in scripts for rule in s["rules"]]
        written = sorted({t for s in scripts for t in (s["data"] or {}).get("write", [])})
        print(f"{name:<26}{len(skill['instructions']['terms']):<7}"
              f"{','.join(skill['instructions']['policies']) or '-':<16}{len(skill['scripts']):<13}"
              f"{len(keys):<13}{len(rules):<13}{', '.join(written) or '-'}")
    OUTPUT_PATH.parent.mkdir(exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"\n저장: {OUTPUT_PATH.relative_to(PROJECT_DIR).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
