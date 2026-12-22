"""새로 들어온 Skill을 찾아 기존 온톨로지와 비교하고, 변경 제안서의 초안을 만든다 (v5.0).

    scan      Skill 폴더의 지문을 지난번 기록과 비교해 새로 생기거나 바뀐 Skill을 찾는다. (LLM 없음)
    compare   Skill의 스크립트를 읽어, 이미 온톨로지에 있는 것을 따로 다시 적은 곳을 찾는다. (LLM 없음)
    extract   Skill의 지침과 스크립트에 든 업무 지식을 LLM으로 뽑아 기존 정의와 견준다. (LLM 사용)
    propose   위의 결과를 모아 제안서 초안(ontology/proposals/)을 쓴다. (LLM 없음. extract의 저장 결과를 읽는다)

이 도구가 쓰는 것은 초안뿐이다. 온톨로지 정의(domain.yaml, rules.yaml)는 건드리지 않는다.
LLM이 낸 후보는 근거 인용문이 원문에 있는지, 가리킨 정의가 실제로 있는지 확인한 뒤에만 초안에 싣는다.

사용:
    python -m auto_ontology.skill_intake scan
    python -m auto_ontology.skill_intake compare skills/incoming/offboarding-recovery
    python -m auto_ontology.skill_intake extract skills/incoming/offboarding-recovery --runs 3
    python -m auto_ontology.skill_intake propose skills/incoming/offboarding-recovery --id CP-0003
"""

import argparse
import ast
import collections
import hashlib
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

import yaml

from auto_ontology.knowledge_extractor import ask, evidence_found, squash
from business_system import db
from ontology import skill_refs, store
from policies import engine

PROJECT_DIR = Path(__file__).resolve().parent.parent
SNAPSHOT_PATH = PROJECT_DIR / "knowledge" / "skill_snapshot.json"
EXTRACT_DIR = PROJECT_DIR / "knowledge" / "intake"
PROPOSALS_DIR = PROJECT_DIR / "ontology" / "proposals"
CANDIDATES_PATH = PROJECT_DIR / "knowledge" / "candidates" / "registry.yaml"
WATCHED = ["skills/ontology-based", "skills/incoming"]
VERDICTS = ["기존 정의로 표현됨", "기존 정의와 비슷함", "기존 정의와 어긋남", "새 지식"]

INSTRUCTION = f"""당신은 기업 온톨로지를 관리하는 분석가입니다.
새로 들어온 업무 Skill의 지침과 스크립트를 읽고, 그 안의 업무 지식을 한 문장씩 뽑아 기존 온톨로지와 견줍니다.

- 판단 기준, 용어의 뜻, 계산 방법, 데이터를 바꾸는 일, 지켜야 할 조건을 뽑습니다. 프로그래밍 세부는 뽑지 않습니다.
- 문장마다 근거가 되는 원문 한 줄을 quote에 그대로 옮깁니다. 고치거나 줄이지 않습니다.
- verdict는 다음 가운데 하나입니다.
  "{VERDICTS[0]}": 기존 정의를 그대로 쓰면 되는 내용
  "{VERDICTS[1]}": 이름은 다르지만 기존 정의와 같은 것일 수 있는 내용. 같은지 확인이 필요함
  "{VERDICTS[2]}": 기존 정의, 규칙, 후보와 함께 성립하지 않을 수 있는 내용
  "{VERDICTS[3]}": 기존 온톨로지에 없는 내용
- related에는 관련된 기존 정의의 ID를 적습니다. 아래 목록에 있는 ID만 씁니다. 없으면 빈 목록입니다.
- 확인이 필요하면 현업에 물을 질문을 question에 적습니다. 없으면 빈 문자열입니다.
- 원문에서 확인할 수 없는 내용은 쓰지 않습니다.

JSON으로만 답합니다. 형식:
{{"statements": [{{"summary": "한 문장", "file": "근거가 있는 파일 이름", "quote": "원문 한 줄",
  "verdict": "위의 넷 가운데 하나", "related": ["ID"], "reason": "그렇게 본 이유 한 문장", "question": ""}}]}}"""


# --- scan --------------------------------------------------------------------

def fingerprint(skill_dir: Path) -> dict:
    files = {}
    for path in sorted(skill_dir.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
            files[path.relative_to(skill_dir).as_posix()] = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    metadata = skill_refs.read_metadata(skill_dir / "SKILL.md")
    return {"files": files, "ontology": metadata.get("ontology"), "version": str(metadata.get("version", ""))}


def current() -> dict:
    found = {}
    for folder in WATCHED:
        for skill_file in sorted((PROJECT_DIR / folder).glob("*/SKILL.md")):
            found[f"{folder}/{skill_file.parent.name}"] = fingerprint(skill_file.parent)
    return found


def scan() -> dict:
    before = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))["skills"] if SNAPSHOT_PATH.exists() else {}
    now = current()
    changed = {}
    for name in sorted(set(before) & set(now)):
        files = sorted(path for path in set(before[name]["files"]) | set(now[name]["files"])
                       if before[name]["files"].get(path) != now[name]["files"].get(path))
        if files:
            changed[name] = files
    return {"new": sorted(set(now) - set(before)), "changed": changed, "removed": sorted(set(before) - set(now)),
            "unchanged": len(now) - len(set(now) - set(before)) - len(changed),
            "no_ontology": sorted(name for name, item in now.items() if not item["ontology"])}


def save_snapshot(only: str | None = None) -> None:
    """지금 상태를 기록한다. only를 주면 그 Skill 하나만 기록에 올린다. (검토를 마친 Skill만 받아들일 때)"""
    skills = current()
    if only:
        if only not in skills:
            raise KeyError(f"없는 Skill: {only}")
        before = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))["skills"] if SNAPSHOT_PATH.exists() else {}
        skills = dict(sorted({**before, only: skills[only]}.items()))
    SNAPSHOT_PATH.write_text(json.dumps({"taken_at": db.now(), "skills": skills}, ensure_ascii=False, indent=2),
                             encoding="utf-8", newline="\n")


# --- compare -----------------------------------------------------------------

def _columns(conn, sql: str) -> dict[str, set]:
    seen: dict[str, set] = {}

    def authorizer(action, table, column, *_):
        if action == sqlite3.SQLITE_READ and table and column:
            seen.setdefault(table, set()).add(column)
        return sqlite3.SQLITE_OK

    conn.set_authorizer(authorizer)
    try:
        conn.execute(f"EXPLAIN {sql}", (None,) * sql.count("?"))
    except sqlite3.Error:
        pass
    finally:
        conn.set_authorizer(None)
    return seen


def _column_map() -> dict[str, str]:
    """업무 DB의 '테이블.컬럼'이 온톨로지의 어느 정의에 해당하는가. 관계가 있으면 관계를 앞세운다."""
    data, mapping = store.ontology(), {}
    for name, item in data.object_types.items():
        for prop_name, prop in item.properties.items():
            mapping[f"{item.table}.{prop.column}"] = f"{name}.{prop_name}"
    for name, link in data.link_types.items():
        if link.column:
            mapping[link.column] = name
    return mapping


def compare(skill_dir: Path) -> dict:
    data = store.ontology()
    columns, states = _column_map(), {}
    for type_name, state in data.state_types.items():
        for value in state.values:
            states.setdefault(value, []).append(type_name)
    effects = {action.effect.rsplit(".", 1)[-1]: name for name, action in data.action_types.items()}

    reads, literals, calls, constants = {}, [], [], []
    conn = db.connect()
    try:
        for path in sorted((skill_dir / "scripts").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and "SELECT" in node.value.upper():
                    tables = _columns(conn, node.value)
                    for table, names in tables.items():
                        for column in names:
                            reads.setdefault(f"{table}.{column}", set()).add(path.name)
                    # SQL에 직접 적힌 상태값. 그 SQL이 읽는 테이블의 상태 종류를 우선한다.
                    for value in re.findall(r"'([A-Z_]{3,})'", node.value):
                        here = [name for name in states.get(value, [])
                                if data.state_types[name].column.split(".")[0] in tables]
                        if here or value in states:
                            literals.append({"file": path.name, "value": value, "state_types": here or states[value]})
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                        and isinstance(node.func.value, ast.Name):
                    owner, name = node.func.value.id, node.func.attr
                    first = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else None
                    if owner == "api":
                        calls.append({"file": path.name, "call": f"api.{name}", "bypasses_action": effects.get(name)})
                    elif owner in ("actions", "store", "engine"):
                        calls.append({"file": path.name, "call": f"{owner}.{name}", "id": first})
                if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                        and isinstance(node.value.value, (int, float)) and isinstance(node.targets[0], ast.Name) \
                        and node.targets[0].id.isupper():
                    constants.append({"file": path.name, "name": node.targets[0].id, "value": node.value.value})
    finally:
        conn.close()

    mapped = {key: columns[key] for key in sorted(reads) if key in columns}
    reuse = {value.split(".")[0] for value in mapped.values()} | {item["state_types"][0] for item in literals}
    reuse |= {call["bypasses_action"] for call in calls if call.get("bypasses_action")}
    reuse |= {call["id"] for call in calls if call.get("id")}
    metadata = skill_refs.read_metadata(skill_dir / "SKILL.md")
    return {
        "skill": skill_dir.name,
        "declares_ontology": metadata.get("ontology"),
        "columns_read": len(reads),
        "mapped": mapped,
        "unmapped": sorted(key for key in reads if key not in columns),
        "state_literals": literals,
        "calls": calls,
        "constants": constants,
        "suggested_refs": sorted(name for name in reuse if name in skill_refs.known_ids()),
    }


# --- extract -----------------------------------------------------------------

def catalog_text() -> str:
    """LLM에게 보여 줄 기존 정의의 목록. ID와 한 줄 설명만 싣는다."""
    data, rules, lines = store.ontology(), engine.load(), []
    lines.append("[객체]")
    lines += [f"{name}: {item.name}. {item.description}" for name, item in data.object_types.items()]
    lines.append("[상태 종류]")
    lines += [f"{name}: {state.name} = {', '.join(f'{k}({v})' for k, v in state.values.items())}"
              for name, state in data.state_types.items()]
    lines.append("[관계]")
    lines += [f"{name}: {link.source} → {link.target}. {link.name}" for name, link in data.link_types.items()]
    lines.append("[지표]")
    lines += [f"{name}: {metric.name}. {metric.description}" for name, metric in data.metrics.items()]
    lines.append("[행위]")
    lines += [f"{name}: {action.name}. {action.description} 전제 조건: "
              + ("; ".join(p.message for p in action.preconditions) or "없음") for name, action in data.action_types.items()]
    lines.append("[권한] (행위를 실행할 수 있는 사람)")
    lines += [f"{name}: {item.name}. {item.description} 이 권한이 필요한 행위: "
              + ", ".join(key for key, action in data.action_types.items() if action.permission == name)
              for name, item in data.permissions.items()]
    lines.append("[제약 조건]")
    lines += [f"{name}: {constraint.title}" for name, constraint in data.constraints.items()]
    lines.append("[정책과 규칙] (policy는 정책 문서, practice는 확인받지 않은 관행)")
    lines += [f"{name}: (policy) {item['summary']}" for name, item in rules["policy_catalog"].items()]
    lines += [f"{rule['id']}: ({rule['status']}) {rule['summary']}" for table in rules["tables"].values()
              for rule in table["rules"] if rule["id"] not in rules["policy_catalog"]]
    lines.append("[지식 후보] (등록부에 있는 후보. 승인된 것은 없다)")
    lines += [f"{item['id']}: {item['statement']}"
              for item in yaml.safe_load(CANDIDATES_PATH.read_text(encoding="utf-8"))["candidates"]]
    return "\n".join(lines)


def known_ids() -> set[str]:
    rules = engine.load()
    ids = set(skill_refs.known_ids()) | set(rules["policy_catalog"]) | set(rules["practice_catalog"])
    ids |= set(store.ontology().permissions)
    ids |= {rule["id"] for table in rules["tables"].values() for rule in table["rules"]}
    ids |= {item["id"] for item in yaml.safe_load(CANDIDATES_PATH.read_text(encoding="utf-8"))["candidates"]}
    return ids


def sources(skill_dir: Path) -> dict[str, str]:
    files = {"SKILL.md": (skill_dir / "SKILL.md").read_text(encoding="utf-8")}
    for path in sorted((skill_dir / "scripts").glob("*.py")):
        files[path.name] = path.read_text(encoding="utf-8")
    return files


def extract_once(client, model: str, skill_dir: Path) -> dict:
    files, valid = sources(skill_dir), known_ids()
    message = ("# 기존 온톨로지\n\n" + catalog_text() + "\n\n# 새로 들어온 Skill\n\n"
               + "\n\n".join(f"## {name}\n\n{text}" for name, text in files.items()))
    data, tokens = ask(client, model, INSTRUCTION, message)
    kept, dropped = [], collections.Counter()
    for item in data.get("statements", []):
        if item.get("verdict") not in VERDICTS:
            dropped["verdict 값이 틀림"] += 1
        elif not evidence_found(item.get("quote", ""), "\n".join(files.values())):
            dropped["인용문이 원문에 없음"] += 1
        else:
            unknown = [ref for ref in item.get("related", []) if ref not in valid]
            dropped["없는 ID를 가리킴"] += len(unknown)
            item["related"] = [ref for ref in item.get("related", []) if ref in valid]
            kept.append(item)
    return {"statements": kept, "dropped": dict(dropped), "tokens": tokens}


def stability(runs: list[dict]) -> list[dict]:
    """같은 원문 줄을 근거로 든 문장을 한 묶음으로 보고, 몇 번의 실행에서 나왔는지 센다."""
    groups: dict[str, list] = {}
    for number, run in enumerate(runs, 1):
        for item in run["statements"]:
            groups.setdefault(squash(item["quote"]).strip("`\"' -"), []).append((number, item))
    rows = []
    for quote, items in groups.items():
        verdicts = collections.Counter(item["verdict"] for _, item in items)
        rows.append({"quote": quote, "runs": sorted({number for number, _ in items}),
                     "verdicts": dict(verdicts), "verdict": verdicts.most_common(1)[0][0],
                     "related": sorted({ref for _, item in items for ref in item["related"]}),
                     "summary": items[0][1]["summary"],
                     "questions": sorted({item["question"] for _, item in items if item.get("question")})})
    return sorted(rows, key=lambda row: (-len(row["runs"]), row["quote"]))


# --- propose -----------------------------------------------------------------

def propose(skill_dir: Path, proposal_id: str) -> dict:
    static = compare(skill_dir)
    saved = json.loads((EXTRACT_DIR / f"{skill_dir.name}.json").read_text(encoding="utf-8"))
    total = len(saved["runs"])
    stable = [row for row in saved["stability"] if len(row["runs"]) * 2 > total]
    pick = lambda verdict: [{"statement": row["summary"], "quote": row["quote"], "related": row["related"],
                             "seen_in_runs": f"{len(row['runs'])}/{total}", "questions": row["questions"]}
                            for row in stable if row["verdict"] == verdict]
    proposal = {
        "id": proposal_id,
        "title": f"새 Skill {skill_dir.name}의 지식을 온톨로지와 맞춘다",
        "kind": "addition",
        "written_by": f"auto_ontology.skill_intake (정적 분석 + LLM {saved['model']} {total}회). 사람이 검토하지 않은 초안",
        "from_version": store.ontology().version,
        "to_version": None,
        "source_skill": skill_dir.relative_to(PROJECT_DIR).as_posix(),
        "reuse": {
            "summary": "Skill이 따로 적은 것 가운데 온톨로지에 이미 있는 것",
            "refs_to_declare": static["suggested_refs"],
            "columns": static["mapped"],
            "state_literals": static["state_literals"],
            "direct_api_calls": [call for call in static["calls"] if call.get("bypasses_action")],
        },
        "similar": pick(VERDICTS[1]),
        "conflicts": pick(VERDICTS[2]),
        "new_candidates": pick(VERDICTS[3]) + [
            {"statement": f"Skill의 상수 {item['name']} = {item['value']}", "quote": f"{item['name']} = {item['value']}",
             "related": [], "seen_in_runs": "정적 분석", "questions": ["이 값은 정책인가, 이 Skill을 쓴 사람의 판단인가?"]}
            for item in static["constants"]],
        "unstable": [{"quote": row["quote"], "seen_in_runs": f"{len(row['runs'])}/{total}", "verdicts": row["verdicts"]}
                     for row in saved["stability"] if len(row["runs"]) * 2 <= total or len(row["verdicts"]) > 1],
        "changes": [],
        "expected_changes": [],
        "questions": sorted({question for row in stable for question in row["questions"]}),
        "status": "draft",
        "approved_by": None,
    }
    PROPOSALS_DIR.mkdir(exist_ok=True)
    header = ("# 변경 제안서 초안. python -m auto_ontology.skill_intake propose 가 만들었다.\n"
              "# LLM이 낸 문장이 들어 있다. 근거 인용문이 원문에 있는지와 가리킨 ID가 있는지만 확인했고, 내용은 사람이 검토하지 않았다.\n"
              "# 정의를 바꾸는 changes는 비어 있다. 무엇을 바꿀지는 검토한 사람이 채운다.\n\n")
    (PROPOSALS_DIR / f"{proposal_id}.yaml").write_text(
        header + yaml.safe_dump(proposal, allow_unicode=True, sort_keys=False, width=110), encoding="utf-8", newline="\n")
    return proposal


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="새 Skill의 지식을 온톨로지와 비교")
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("scan")
    sub.add_argument("--update", action="store_true", help="지금 상태를 기록해 둔다")
    sub.add_argument("--accept", metavar="SKILL", help="이 Skill 하나만 기록에 올린다. 예: skills/ontology-based/offboarding-recovery")
    for name in ("compare", "extract", "propose"):
        sub = commands.add_parser(name)
        sub.add_argument("skill_dir")
        if name == "extract":
            sub.add_argument("--runs", type=int, default=3)
        if name == "propose":
            sub.add_argument("--id", required=True)
    args = parser.parse_args()

    if args.command == "scan":
        result = scan()
        if args.update or args.accept:
            save_snapshot(args.accept)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    skill_dir = (PROJECT_DIR / args.skill_dir).resolve()
    if args.command == "compare":
        result = compare(skill_dir)
        result["mapped"] = {key: value for key, value in result["mapped"].items()}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "extract":
        from dotenv import load_dotenv
        from openai import OpenAI

        load_dotenv()
        client, model = OpenAI(timeout=180), os.environ["OPENAI_MODEL"]
        runs = [extract_once(client, model, skill_dir) for _ in range(args.runs)]
        rows = stability(runs)
        EXTRACT_DIR.mkdir(parents=True, exist_ok=True)
        (EXTRACT_DIR / f"{skill_dir.name}.json").write_text(
            json.dumps({"model": model, "runs": runs, "stability": rows}, ensure_ascii=False, indent=2),
            encoding="utf-8", newline="\n")
        for number, run in enumerate(runs, 1):
            verdicts = collections.Counter(item["verdict"] for item in run["statements"])
            print(f"실행 {number}: 문장 {len(run['statements'])}개  " + "  ".join(f"{v} {verdicts.get(v, 0)}" for v in VERDICTS)
                  + f"  버린 것 {run['dropped'] or '없음'}  토큰 {run['tokens']:,}")
        print(f"\n근거 줄 {len(rows)}개. 실행 횟수별: "
              + str(dict(sorted(collections.Counter(len(row['runs'])for row in rows).items(), reverse=True))))
        for row in rows:
            print(f"  {len(row['runs'])}/{len(runs)}  {row['verdict']:<12}{' '.join(row['related']) or '-':<28}{row['quote'][:60]}")
    else:
        proposal = propose(skill_dir, args.id)
        print(f"초안: ontology/proposals/{args.id}.yaml")
        for key in ("similar", "conflicts", "new_candidates", "unstable", "questions"):
            print(f"  {key}: {len(proposal[key])}개")
        print(f"  선언할 참조: {' '.join(proposal['reuse']['refs_to_declare'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
