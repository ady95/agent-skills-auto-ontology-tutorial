"""LLM으로 지식 후보를 뽑고, 뽑은 후보가 근거 문장을 실제로 갖고 있는지 확인한다.

    concepts  Skill 하나의 지침과 코드를 보여 주고 업무 개념 후보를 받는다.
    rules     담당자 처리 기록의 메모를 보여 주고, 정책에 없는 판단 기준 후보를 받는다.

LLM이 돌려준 후보마다 근거로 든 인용문이 원문에 그대로 있는지 검사한다(evidence_found).
인용문이 원문에 없으면 그 후보는 등록부에 올리지 않는다.

사용:
    python -m auto_ontology.knowledge_extractor concepts --runs 3
    python -m auto_ontology.knowledge_extractor rules --runs 3
"""

import argparse
import collections
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from dotenv import load_dotenv
from openai import OpenAI

from agents.skills_agent import catalog

PROJECT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_DIR / "knowledge"
POLICY_PATH = PROJECT_DIR / "agents" / "prompt_agent" / "prompt_policy.md"
DECISIONS_PATH = PROJECT_DIR / "datasets" / "evaluations" / "human_decisions.yaml"

KINDS = ["객체", "속성", "지표", "규칙", "상태", "행위"]

CONCEPT_INSTRUCTION = f"""당신은 업무 시스템의 지식을 정리하는 분석가입니다.
업무 Skill 하나의 지침 문서와 스크립트를 읽고, 그 안에 들어 있는 업무 개념을 뽑습니다.

- 종류는 {", ".join(KINDS)} 가운데 하나입니다.
  객체: 업무에서 다루는 대상. 속성: 객체의 항목. 지표: 계산해서 얻는 값.
  규칙: 판단 기준이나 제약. 상태: 객체가 가질 수 있는 상태값. 행위: 데이터를 바꾸는 일.
- 프로그래밍 개념(인자 파싱, JSON 출력, 예외 처리)은 뽑지 않습니다.
- 개념마다 근거가 되는 원문 한 줄을 quote에 그대로 옮깁니다. 고치거나 줄이지 않습니다.
- 원문에서 확인할 수 없는 내용은 쓰지 않습니다.

JSON으로만 답합니다. 형식:
{{"concepts": [{{"name": "한글 이름", "key": "코드나 문서에 나온 식별자 (없으면 빈 문자열)", "kind": "종류",
  "definition": "한 문장", "file": "근거가 있는 파일 이름", "quote": "원문 한 줄"}}]}}"""

RULE_INSTRUCTION = """당신은 업무 시스템의 지식을 정리하는 분석가입니다.
담당자가 요청을 처리하고 남긴 기록을 읽고, 회사 정책 문서에 적혀 있지 않은 판단 기준을 찾습니다.

- 정책에 이미 있는 내용을 그대로 따른 것은 뽑지 않습니다. 해당하는 정책 번호가 있으면 related_policy에 적습니다.
- 후보마다 근거가 되는 메모의 구절을 quote에 그대로 옮깁니다. 고치거나 줄이지 않습니다.
- 기록 한 건만으로는 일반 규칙인지 그때만의 판단인지 알 수 없습니다. 확인이 필요한 점을 question에 적습니다.
- 정책에 없는 판단이 없으면 빈 목록을 돌려줍니다.

JSON으로만 답합니다. 형식:
{"candidates": [{"statement": "규칙 후보 한 문장", "quote": "메모의 구절", "related_policy": "R00N 또는 빈 문자열",
  "question": "현업에 확인할 질문"}]}"""


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def evidence_found(quote: str, source: str) -> bool:
    """인용문이 원문에 그대로 있는지 본다. 공백 차이만 무시한다."""
    quote = squash(quote).strip("`\"' ")
    return len(quote) >= 4 and quote in squash(source)


def ask(client: OpenAI, model: str, instruction: str, message: str) -> tuple[dict, int]:
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": instruction}, {"role": "user", "content": message}],
        response_format={"type": "json_object"},
    )
    try:
        data = json.loads(response.choices[0].message.content or "{}")
    except json.JSONDecodeError:
        data = {}
    return data, response.usage.total_tokens if response.usage else 0


def skill_sources(skill: dict) -> dict[str, str]:
    sources = {"SKILL.md": (skill["dir"] / "SKILL.md").read_text(encoding="utf-8")}
    for path in sorted((skill["dir"] / "scripts").glob("*.py")):
        sources[path.name] = path.read_text(encoding="utf-8")
    return sources


def extract_concepts(client: OpenAI, model: str, name: str, skill: dict) -> dict:
    sources = skill_sources(skill)
    message = "\n\n".join(f"===== {file} =====\n{text}" for file, text in sources.items())
    data, tokens = ask(client, model, CONCEPT_INSTRUCTION, f"Skill 이름: {name}\n\n{message}")
    concepts = []
    for item in data.get("concepts", []):
        if not isinstance(item, dict) or not item.get("name"):
            continue
        source = sources.get(item.get("file", ""), "")
        item["evidence_found"] = evidence_found(item.get("quote", ""), source)
        item["skill"] = name
        concepts.append(item)
    return {"skill": name, "concepts": concepts, "tokens": tokens}


def extract_rules(client: OpenAI, model: str, decision: dict, policy: str) -> dict:
    record = {key: decision[key] for key in ("request", "actions", "note")}
    message = f"[회사 정책]\n{policy}\n\n[담당자 처리 기록]\n{yaml.safe_dump(record, allow_unicode=True, sort_keys=False)}"
    data, tokens = ask(client, model, RULE_INSTRUCTION, message)
    candidates = []
    for item in data.get("candidates", []):
        if isinstance(item, dict) and item.get("statement"):
            item["evidence_found"] = evidence_found(item.get("quote", ""), decision["note"])
            item["decision"] = decision["id"]
            candidates.append(item)
    return {"decision": decision["id"], "candidates": candidates, "tokens": tokens}


def concept_key(concept: dict) -> str:
    """실행끼리 같은 개념인지 맞춰 볼 때 쓰는 이름. 식별자가 있으면 식별자, 없으면 공백을 뺀 이름."""
    return (concept.get("key") or "").strip().lower() or re.sub(r"\s+", "", concept["name"])


def stability(runs: list[list[dict]]) -> dict:
    """여러 번 실행했을 때 개념이 몇 번의 실행에 나왔는지 센다."""
    seen = collections.Counter()
    for concepts in runs:
        seen.update({(c["skill"], concept_key(c)) for c in concepts})
    by_count = collections.Counter(seen.values())
    return {"distinct": len(seen), "by_run_count": {str(n): by_count[n] for n in range(1, len(runs) + 1)},
            "in_every_run": sorted(f"{skill}:{key}" for (skill, key), n in seen.items() if n == len(runs))}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="LLM 지식 후보 추출")
    parser.add_argument("mode", choices=["concepts", "rules"])
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--skill", help="concepts에서 Skill 하나만 본다")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    load_dotenv()
    client, model = OpenAI(timeout=180), os.environ["OPENAI_MODEL"]
    OUTPUT_DIR.mkdir(exist_ok=True)

    if args.mode == "concepts":
        skills = {n: s for n, s in catalog.discover().items() if not args.skill or n == args.skill}
        runs, tokens = [], 0
        for number in range(1, args.runs + 1):
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                results = list(pool.map(lambda item: extract_concepts(client, model, *item), skills.items()))
            concepts = [c for result in results for c in result["concepts"]]
            tokens += sum(result["tokens"] for result in results)
            found = sum(c["evidence_found"] for c in concepts)
            kinds = collections.Counter(c.get("kind") for c in concepts)
            print(f"실행 {number}: 개념 {len(concepts)}개, 근거 확인 {found}개, 근거 없음 {len(concepts) - found}개  "
                  + "  ".join(f"{kind} {kinds.get(kind, 0)}" for kind in KINDS))
            runs.append(concepts)
        summary = stability([[c for c in concepts if c["evidence_found"]] for concepts in runs])
        print(f"\n근거가 확인된 개념 {summary['distinct']}종, 실행 횟수별: {summary['by_run_count']}")
        print(f"토큰 {tokens:,}")
        output = OUTPUT_DIR / "concept_candidates.json"
        output.write_text(json.dumps({"model": model, "runs": runs, "stability": summary}, ensure_ascii=False, indent=2),
                          encoding="utf-8", newline="\n")
    else:
        policy = "\n".join(line for line in POLICY_PATH.read_text(encoding="utf-8").splitlines() if line.startswith("- R"))
        decisions = yaml.safe_load(DECISIONS_PATH.read_text(encoding="utf-8"))["decisions"]
        runs, tokens = [], 0
        for number in range(1, args.runs + 1):
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                results = list(pool.map(lambda d: extract_rules(client, model, d, policy), decisions))
            tokens += sum(result["tokens"] for result in results)
            candidates = [c for result in results for c in result["candidates"]]
            print(f"실행 {number}: 후보 {len(candidates)}개, 근거 확인 {sum(c['evidence_found'] for c in candidates)}개  "
                  + "  ".join(f"{r['decision']} {len(r['candidates'])}" for r in results))
            runs.append(candidates)
        print(f"토큰 {tokens:,}")
        output = OUTPUT_DIR / "rule_candidates.json"
        output.write_text(json.dumps({"model": model, "runs": runs}, ensure_ascii=False, indent=2),
                          encoding="utf-8", newline="\n")
    print(f"저장: {output.relative_to(PROJECT_DIR).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
