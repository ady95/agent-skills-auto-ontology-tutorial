"""온톨로지 관리 에이전트 (v5.0).

Skills 에이전트의 실행 루프를 그대로 쓰고, 프롬프트와 Skill 묶음만 바꾼다.

사용:
    python -m agents.ontology_engineer "새로 들어온 Skill을 확인하고 변경 제안서 초안을 만들어 주세요."
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ["AGENT_PROMPT"] = str(HERE / "prompt.md")
os.environ["SKILLS_DIR"] = str(HERE.parents[1] / "skills" / "ontology-engineering")

from agents.skills_agent.__main__ import main  # noqa: E402  (환경 변수를 먼저 정해야 한다)

if __name__ == "__main__":
    sys.exit(main())
