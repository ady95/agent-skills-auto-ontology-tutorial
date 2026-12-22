"""v1.0 단일 프롬프트 에이전트: LLM을 부르지 않고 확인할 수 있는 부분만 검증한다."""

from agents.prompt_agent.agent import load_prompt


def test_basic_prompt_names_the_actor_and_date():
    prompt = load_prompt("basic", "E012")
    assert "오수아(E012)" in prompt
    assert "2027-03-02" in prompt
    assert "R001" not in prompt


def test_policy_prompt_adds_eight_policies():
    prompt = load_prompt("policy", "E012")
    assert all(f"R00{number}" in prompt for number in range(1, 9))
