"""사용: python -m agents.ontology_agent "예산이 편성되지 않은 부서는 어디인가요?" [--actor E012]"""

import argparse
import sys

from agents.ontology_agent.agent import run_agent

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("request")
    parser.add_argument("--actor", default="E012")
    args = parser.parse_args()
    outcome = run_agent(args.request, actor_id=args.actor)
    for step in outcome["steps"]:
        print(f"[{step['tool']}] {str(step['arguments'])[:160]}")
    print("\n" + outcome["answer"])
    if outcome["trace"].get("basis"):
        print("\n근거:")
        for item in outcome["trace"]["basis"]:
            print(f"  - {item}")
