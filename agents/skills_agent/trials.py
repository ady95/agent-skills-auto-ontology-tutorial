"""Skills 기반 에이전트를 여러 번 실행하고 DB에 남은 결과를 모아 본다.

사용:
    python -m agents.skills_agent.trials "요청 내용" --runs 5
"""

import sys

from agents.prompt_agent.trials import main

if __name__ == "__main__":
    sys.exit(main(agent="skills"))
