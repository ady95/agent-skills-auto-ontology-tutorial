"""업무 지식 하나를 바꾸려면 저장소의 어디를 고쳐야 하는지 센다.

지식마다 그것을 가리키는 표현을 정해 두고, 그 표현이 나오는 파일과 줄을 영역별로 모은다.
표현이 나온다고 모두 고쳐야 하는 것은 아니다. 검토해야 할 곳의 상한으로 읽는다.

사용:
    python -m auto_ontology.impact                    # 시나리오별 요약
    python -m auto_ontology.impact approval-limit     # 한 시나리오의 파일 목록
    python -m auto_ontology.impact available-stock --lines
    python -m auto_ontology.impact --compare --lines  # v2.0과 v4.0의 Skill 묶음 비교 (v4.0)
"""

import argparse
import re
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent

SCENARIOS = {
    "approval-limit": ("팀장 승인 한도 100만 원을 바꾼다", r"1_000_000|(?<!\d)1000000(?!\d)|100만"),
    "available-stock": ("가용재고의 정의를 바꾼다",
                        r"가용재고|available_quantity|assignable_quantity|stock_quantity|quantity_on_hand"),
    "asset-status": ("자산 상태값을 하나 추가한다", r"\b(NORMAL|BROKEN|REPAIR)\b"),
    "employee-status": ("직원 상태값을 하나 추가한다", r"\b(ACTIVE|LEAVING|PREHIRE|LEFT)\b"),
    "duplicate-request": ("중복 구매 요청의 판단 기준을 바꾼다", r"R007|중복|duplicate"),
}

AREAS = [
    ("Skill 지침", lambda p: p.parts[0] == "skills" and p.name == "SKILL.md"),
    ("Skill 코드", lambda p: p.parts[0] == "skills" and p.suffix == ".py"),
    ("온톨로지", lambda p: p.parts[0] == "ontology"),
    ("규칙 표", lambda p: p.parts[0] == "policies"),
    ("단일 프롬프트 에이전트", lambda p: p.parts[:2] == ("agents", "prompt_agent")),
    ("Skills 에이전트", lambda p: p.parts[:2] == ("agents", "skills_agent")),
    ("업무 시스템", lambda p: p.parts[0] == "business_system"),
    ("실습 데이터", lambda p: p.parts[0] == "datasets" and p.parts[1] != "evaluations"),
    ("평가", lambda p: p.parts[0] == "evaluation" or p.parts[:2] == ("datasets", "evaluations")),
    ("테스트", lambda p: p.parts[0] == "tests"),
    ("문서", lambda p: True),
]
SKIP_DIRS = {".venv", ".git", "__pycache__", "results", "traces", "knowledge", "auto_ontology", ".pytest_cache"}
SUFFIXES = {".py", ".md", ".yaml", ".yml", ".sql", ".csv", ".json"}


def files():
    for path in sorted(PROJECT_DIR.rglob("*")):
        relative = path.relative_to(PROJECT_DIR)
        if path.is_file() and path.suffix in SUFFIXES and not SKIP_DIRS & set(relative.parts) \
                and not any(part.startswith("_variant_") for part in relative.parts):
            yield relative


def area_of(relative: Path) -> str:
    return next(name for name, belongs in AREAS if belongs(relative))


def scan(pattern: str) -> list[dict]:
    """표현이 나온 줄을 {area, file, line, text}로 돌려준다."""
    expression = re.compile(pattern)
    hits = []
    for relative in files():
        text = (PROJECT_DIR / relative).read_text(encoding="utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), start=1):
            if expression.search(line):
                hits.append({"area": area_of(relative), "file": relative.as_posix(), "line": number,
                             "text": line.strip()[:100]})
    return hits


def summarize(hits: list[dict]) -> dict[str, dict]:
    summary: dict[str, dict] = {}
    for hit in hits:
        entry = summary.setdefault(hit["area"], {"files": set(), "lines": 0})
        entry["files"].add(hit["file"])
        entry["lines"] += 1
    return summary


# 에이전트가 업무를 처리할 때 거치는 지식의 자리. 전환 전(v2.0)과 전환 후(v4.0)를 비교한다.
BUNDLES = {
    "v2.0": ("skills/business/",),
    "v4.0": ("skills/ontology-based/", "ontology/domain.yaml", "ontology/metrics/", "policies/"),
}


def compare() -> list[dict]:
    """시나리오마다 두 묶음에서 표현이 나오는 파일과 줄을 센다. Skill 지침과 그 밖의 자리를 나누어 센다."""
    rows = []
    for name, (title, pattern) in SCENARIOS.items():
        hits = scan(pattern)
        row = {"scenario": name, "title": title}
        for bundle, prefixes in BUNDLES.items():
            mine = [h for h in hits if h["file"].startswith(prefixes)]
            row[bundle] = {"files": len({h["file"] for h in mine}), "lines": len(mine),
                           "skill_files": len({h["file"] for h in mine if h["file"].startswith("skills/")}),
                           "where": sorted({h["file"] for h in mine})}
        rows.append(row)
    return rows


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="변경 영향 범위")
    parser.add_argument("scenario", nargs="?", choices=sorted(SCENARIOS))
    parser.add_argument("--lines", action="store_true", help="줄 단위로 출력한다")
    parser.add_argument("--compare", action="store_true", help="v2.0의 Skill 묶음과 v4.0의 묶음을 비교한다")
    args = parser.parse_args()

    if args.compare:
        print(f"{'시나리오':<20}{'v2.0 파일':<10}{'줄':<5}{'v4.0 파일':<10}{'줄':<5}{'그중 Skill 파일':<14}변경 내용")
        for row in compare():
            old, new = row["v2.0"], row["v4.0"]
            print(f"{row['scenario']:<24}{old['files']:<12}{old['lines']:<6}{new['files']:<12}{new['lines']:<6}"
                  f"{new['skill_files']:<16}{row['title']}")
        if args.lines:
            for row in compare():
                print(f"\n[{row['scenario']}]")
                for bundle in BUNDLES:
                    print(f"  {bundle}: {', '.join(row[bundle]['where']) or '-'}")
        return 0

    if not args.scenario:
        print(f"{'시나리오':<20}{'파일':<6}{'줄':<6}{'영역':<6}변경 내용")
        for name, (title, pattern) in SCENARIOS.items():
            hits = scan(pattern)
            print(f"{name:<24}{len({h['file'] for h in hits}):<8}{len(hits):<7}{len(summarize(hits)):<8}{title}")
        return 0

    title, pattern = SCENARIOS[args.scenario]
    hits = scan(pattern)
    print(f"{title}: 파일 {len({h['file'] for h in hits})}개, {len(hits)}줄\n")
    for area, entry in summarize(hits).items():
        print(f"[{area}] 파일 {len(entry['files'])}개, {entry['lines']}줄")
        for name in sorted(entry["files"]):
            print(f"  {name}")
            if args.lines:
                for hit in hits:
                    if hit["file"] == name:
                        print(f"    {hit['line']:>4}  {hit['text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
