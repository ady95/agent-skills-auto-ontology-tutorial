"""Skills Only의 정책 수정본에서 시계만 바로잡아 다시 평가한다 (v6.0).

세 회차 모두 유효 기간을 실제 시계(date.today())로 확인했다. 실습의 업무 시각은 2027-03-02이므로 이 코드는 틀린다.
하지만 업무 시각과 실제 시각이 같은 시스템이라면 드러나지 않을 실패다. 이 부분을 떼어 놓고 보려고
date.today()를 업무 시각으로 바꾼 사본을 따로 평가한다. 유지보수 에이전트가 아니라 저자가 고친 것이다.

사용:
    python -m experiments.change_cost.clock_fix --runs 2
"""

import argparse
import json
import shutil
import sys

from dotenv import load_dotenv

from experiments.change_cost import implementations, run

SCRIPT = "skills/business/approver-selection/scripts/select_approver.py"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    parser = argparse.ArgumentParser(description="시계만 바로잡은 Skills Only")
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    targets = []
    for number in (1, 2, 3):
        folder = run.WORK_DIR / f"skills-only-clock.policy.{number}"
        if folder.exists():
            shutil.rmtree(folder)
        shutil.copytree(implementations.workspace("skills-only", "policy", number), folder)
        path = folder / SCRIPT
        text = path.read_text(encoding="utf-8")
        assert text.count("date.today()") >= 1
        text = text.replace("date.today()", "date.fromisoformat(db.today()[:10])")
        text = text.replace("from business_system import api\n", "from business_system import api, db\n")
        path.write_text(text, encoding="utf-8", newline="\n")
        targets.append((f"clock-fix.{number}", folder, "skills-only", "policy"))
    run.evaluate(targets, args.runs, args.workers)
    summary = {}
    for label, *_ in targets:
        data = json.loads((run.WORK_DIR / f"{label}.eval.json").read_text(encoding="utf-8"))
        summary[label] = {kind: run._score(runs) for kind, runs in data.items()}
        print(label, json.dumps(summary[label], ensure_ascii=False))
    (run.PROJECT_DIR / "evaluation" / "baselines" / "v6.0-change-cost-clock.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
