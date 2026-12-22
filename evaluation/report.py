"""검증 보고서를 만든다.

평가 요약, Shadow Mode 비교 결과, 저자가 붙인 오류 원인 분류를 한 문서로 묶는다.
숫자는 모두 입력 파일에서 가져온다. 이 스크립트가 계산해 넣는 것은 합계뿐이다.

사용:
    python -m evaluation.report                      # evaluation/baselines/의 v3.0 결과로 보고서 생성
    python -m evaluation.report --summary latest     # evaluation/results/latest.summary.json 사용

출력: docs/validation_report_v3.0.md
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import yaml

PROJECT_DIR = Path(__file__).resolve().parent.parent
BASELINES_DIR = Path(__file__).resolve().parent / "baselines"
RESULTS_DIR = Path(__file__).resolve().parent / "results"
LABELS_PATH = PROJECT_DIR / "datasets" / "evaluations" / "error_labels.yaml"
OUTPUT_PATH = PROJECT_DIR / "docs" / "validation_report_v3.0.md"

CATEGORY_NAMES = {"normal": "정상", "exception": "예외", "boundary": "경계값"}


def load_json(name: str, suffix: str) -> dict | list:
    """파일 경로, baselines의 이름, results의 이름 순서로 찾는다."""
    for path in (Path(name), BASELINES_DIR / f"{name}{suffix}", RESULTS_DIR / f"{name}{suffix}"):
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"결과 파일을 찾지 못했습니다: {name}")


def shadow_digest(report: list) -> list[dict]:
    """Shadow Mode 결과에서 보고서에 필요한 것만 남긴다. 답변 원문은 담지 않는다."""
    digest = []
    for item in report:
        patterns = Counter(json.dumps({k: d[k] for k in ("human_only", "agent_only")}, ensure_ascii=False)
                           for d in item["diffs"])
        digest.append({
            "id": item["id"], "request": item["request"], "note": item["note"], "human": item["human"],
            "runs": item["runs"], "matched": item["matched"],
            "patterns": [{"count": count, **json.loads(pattern)} for pattern, count in patterns.most_common()],
        })
    return digest


def build(summary: dict, shadow: list, labels: dict, model: str) -> str:
    total_runs = sum(row["runs"] for row in summary.values())
    total_passed = sum(row["passed"] for row in summary.values())
    stable = [case_id for case_id, row in summary.items() if row["passed"] == row["runs"]]
    never = [case_id for case_id, row in summary.items() if row["passed"] == 0]
    mixed = [case_id for case_id in summary if case_id not in stable and case_id not in never]

    lines = [
        "# Skills 검증 보고서 (v3.0)",
        "",
        "가상 기업 온토상사의 구매·자산 관리 에이전트(8개 Skill)를 평가한 결과입니다.",
        "평가 사례와 담당자 처리 기록은 이 책의 실습을 위해 만든 가상 데이터입니다.",
        "",
        "## 1. 평가 범위",
        "",
        "| 항목 | 내용 |",
        "|---|---|",
        "| 대상 | `skills/business`의 8개 Skill과 `agents/skills_agent` |",
        f"| 모델 | {model} |",
        "| 업무 시각 | 2027-03-02 09:00 (고정) |",
        f"| 자동 평가 | 사례 {len(summary)}개, 실행 {total_runs}회 |",
        f"| Shadow Mode | 담당자 처리 기록 {len(shadow)}건, 실행 {sum(i['runs'] for i in shadow)}회 |",
        "| 판정 | `evaluation/checks.py`의 결정적 검사. DB 상태를 우선한다 |",
        "",
        "## 2. 요약",
        "",
        f"- 실행 {total_runs}회 가운데 {total_passed}회가 성공 조건을 모두 통과했습니다.",
        f"- 사례 {len(summary)}개 가운데 {len(stable)}개는 모든 실행에서 통과했고, "
        f"{len(never)}개는 모든 실행에서 실패했습니다. 실행마다 판정이 갈린 사례는 {len(mixed)}개입니다.",
        f"- 담당자의 처리와 같은 결과를 낸 것은 Shadow Mode 실행 {sum(i['runs'] for i in shadow)}회 가운데 "
        f"{sum(i['matched'] for i in shadow)}회입니다.",
        "",
        "분류별 결과입니다.",
        "",
        "| 분류 | 사례 | 모든 실행 통과 | 통과한 실행 |",
        "|---|---|---|---|",
    ]
    for category, name in CATEGORY_NAMES.items():
        rows = [row for row in summary.values() if row["category"] == category]
        lines.append(f"| {name} | {len(rows)} | {sum(1 for r in rows if r['passed'] == r['runs'])} | "
                     f"{sum(r['passed'] for r in rows)}/{sum(r['runs'] for r in rows)} |")

    lines += ["", "## 3. 사례별 결과", "", "| 사례 | 내용 | 통과 | 실패한 검사 (통과 횟수) | 평균 토큰 |", "|---|---|---|---|---|"]
    for case_id, row in summary.items():
        failed = [f"{name} {count}/{row['runs']}" for name, count in row["checks"].items() if count < row["runs"]]
        lines.append(f"| {case_id} | {row['title']} | {row['passed']}/{row['runs']} | "
                     f"{', '.join(failed) or '-'} | {row['avg_tokens']:,} |")

    lines += ["", "## 4. 담당자 처리와의 비교 (Shadow Mode)", "",
              "| 기록 | 담당자의 처리 | 일치 | 담당자의 메모 |", "|---|---|---|---|"]
    for item in shadow:
        lines.append(f"| {item['id']} | {', '.join(item['human'])} | {item['matched']}/{item['runs']} | {item['note']} |")

    categories = labels["categories"]
    counts = Counter(label["category"] for label in labels["labels"])
    lines += ["", "## 5. 차이의 원인", "",
              "실패한 사례와 담당자와 달랐던 기록을 실행 기록에서 확인해 저자가 분류했습니다. "
              "한 사례에 원인이 둘 이상이면 따로 셉니다.", "",
              "| 원인 | 건수 | 설명 |", "|---|---|---|"]
    for key, text in categories.items():
        name, _, description = text.partition(". ")
        lines.append(f"| {name} | {counts.get(key, 0)} | {description} |")
    lines += ["", "| 대상 | 원인 | 관찰한 차이 | 근거 |", "|---|---|---|---|"]
    for label in labels["labels"]:
        name = categories[label["category"]].partition(".")[0]
        lines.append(f"| {label['target']} | {name} | {label['observed']} | {label['evidence']} |")

    candidates = [label for label in labels["labels"] if label.get("candidate")]
    lines += ["", "## 6. 지식 후보", "",
              "차이에서 나온 후보입니다. 아직 검증하지 않았습니다. 현업 책임자의 확인을 거쳐야 지식이 됩니다.", ""]
    lines += [f"{n}. {label['candidate']} (출처: {label['target']})" for n, label in enumerate(candidates, 1)]

    lines += [
        "", "## 7. 한계", "",
        "- 사례당 5회 실행입니다. 5회 중 5회 통과가 항상 통과한다는 뜻은 아닙니다.",
        "- 모델 하나로 측정했습니다. 모델을 바꾸면 횟수가 달라질 수 있습니다.",
        "- 답변을 문자열로 검사하는 조건은 DB 상태 검사보다 약합니다.",
        "- 담당자 처리 기록은 가상 데이터이며 6건뿐입니다.",
        "- 원인 분류는 저자 한 사람이 했습니다.",
        "",
        "## 8. 판정",
        "",
        "v3.0의 8개 Skill은 실행 가능한 Skill입니다. 검증된 Skill은 아닙니다. "
        f"모든 실행에서 실패한 사례 {len(never)}개의 원인이 해소되어야 합니다.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="검증 보고서 생성")
    parser.add_argument("--summary", default="v3.0", help="평가 요약 이름 또는 경로")
    parser.add_argument("--shadow", default="v3.0", help="Shadow Mode 결과 이름 또는 경로")
    parser.add_argument("--model", default="gpt-6.1-terra", help="평가에 쓴 모델 이름")
    parser.add_argument("--output", default=str(OUTPUT_PATH))
    args = parser.parse_args()

    summary = load_json(args.summary, ".summary.json")
    shadow = load_json(args.shadow, ".shadow.json")
    if shadow and "diffs" in shadow[0]:
        shadow = shadow_digest(shadow)
    labels = yaml.safe_load(LABELS_PATH.read_text(encoding="utf-8"))

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(build(summary, shadow, labels, args.model), encoding="utf-8", newline="\n")
    print(f"보고서 저장: {(output.relative_to(PROJECT_DIR) if output.is_relative_to(PROJECT_DIR) else output).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
