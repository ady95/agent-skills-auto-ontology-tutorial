"""지식 후보 등록부를 검사하고 우선순위를 매긴다.

사용:
    python -m auto_ontology.registry              # 우선순위 표
    python -m auto_ontology.registry --check      # 형식 검사. 문제가 있으면 종료 코드 1
    python -m auto_ontology.registry --placement  # 배치별 묶음
"""

import argparse
import sys
from pathlib import Path

import yaml

PROJECT_DIR = Path(__file__).resolve().parent.parent
REGISTRY_PATH = PROJECT_DIR / "knowledge" / "candidates" / "registry.yaml"

KINDS = {"metric", "rule", "relation", "action", "constraint", "procedure"}
ORIGINS = {"policy", "practice", "code", "inference"}
SOURCE_TYPES = {"evaluation", "shadow", "skill", "trace", "db", "llm"}
PLACEMENTS = {"common_function": "공통 함수", "api_constraint": "업무 API 전제 조건", "rule_table": "규칙 표",
              "ontology": "객체·관계 모델", "skill_instruction": "Skill 지침", "hold": "보류"}
STATUSES = {"candidate", "verified", "approved", "rejected"}
REQUIRED = ["id", "statement", "kind", "origin", "sources", "evidence", "counterexamples", "questions",
            "scores", "placement", "verification", "status", "approved_by"]


def load(path: Path = REGISTRY_PATH) -> list[dict]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["candidates"]


def priority(candidate: dict) -> int:
    """재사용 범위 + 위험도 + (구현이 서로 어긋나면 2). 저자가 정한 단순한 기준이다."""
    scores = candidate["scores"]
    return scores["reuse"] + scores["risk"] + (2 if scores["conflict"] else 0)


def validate(candidates: list[dict]) -> list[str]:
    problems = []
    seen = set()
    for candidate in candidates:
        name = candidate.get("id", "(id 없음)")
        missing = [key for key in REQUIRED if key not in candidate]
        if missing:
            problems.append(f"{name}: 빠진 항목 {missing}")
            continue
        if name in seen:
            problems.append(f"{name}: id가 겹친다")
        seen.add(name)
        for key, allowed in (("kind", KINDS), ("origin", ORIGINS), ("placement", PLACEMENTS), ("status", STATUSES)):
            if candidate[key] not in allowed:
                problems.append(f"{name}: {key} 값 '{candidate[key]}'은 쓸 수 없다")
        if not candidate["sources"]:
            problems.append(f"{name}: 출처가 없다")
        if any(source.get("type") not in SOURCE_TYPES for source in candidate["sources"]):
            problems.append(f"{name}: 출처의 type이 잘못되었다")
        if not candidate["evidence"]:
            problems.append(f"{name}: 근거가 없다")
        if not candidate["questions"] and candidate["status"] != "approved":
            problems.append(f"{name}: 승인 전인데 검토 질문이 없다")
        if candidate["status"] == "verified" and not candidate["verification"].get("result"):
            problems.append(f"{name}: verified인데 검증 결과가 없다")
        if candidate["status"] == "approved" and not candidate["approved_by"]:
            problems.append(f"{name}: approved인데 승인자가 없다")
        if candidate["status"] != "approved" and candidate["approved_by"]:
            problems.append(f"{name}: 승인자가 있는데 status가 approved가 아니다")
    return problems


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="지식 후보 등록부")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--placement", action="store_true")
    args = parser.parse_args()
    candidates = load()

    if args.check:
        problems = validate(candidates)
        for problem in problems:
            print(problem)
        print(f"후보 {len(candidates)}개, 문제 {len(problems)}건")
        return 1 if problems else 0

    if args.placement:
        for key, title in PLACEMENTS.items():
            members = [c for c in candidates if c["placement"] == key]
            print(f"[{title}] {len(members)}개")
            for candidate in members:
                print(f"  {candidate['id']} {candidate['statement'][:60]}")
        return 0

    print(f"{'ID':<5}{'점수':<5}{'재사용':<5}{'불일치':<5}{'위험':<5}{'반례':<5}{'질문':<5}{'상태':<11}{'배치':<16}후보")
    for candidate in sorted(candidates, key=lambda c: (-priority(c), c["id"])):
        scores = candidate["scores"]
        print(f"{candidate['id']:<5}{priority(candidate):<7}{scores['reuse']:<8}"
              f"{'있음' if scores['conflict'] else '-':<7}{scores['risk']:<7}{len(candidate['counterexamples']):<7}"
              f"{len(candidate['questions']):<7}{candidate['status']:<11}{PLACEMENTS[candidate['placement']]:<14}"
              f"{candidate['statement'][:34]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
