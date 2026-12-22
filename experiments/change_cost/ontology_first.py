"""Ontology-First 구현의 에이전트 (v6.0).

온톨로지(domain.yaml, 지표, 규칙 표)를 모두 읽고, 업무 도구로 직접 처리한다. 업무별 Skill은 없다.
실험 A의 에이전트를 그대로 쓰되 지식과 정책을 운영 중인 온톨로지 파일에서 읽는다.
"""

import yaml

from experiments.knowledge_sources import agent, knowledge
from ontology import paths


def _policies() -> str:
    catalog = yaml.safe_load(paths.rules_path().read_text(encoding="utf-8"))["policy_catalog"]
    return "다음 사내 정책을 지킵니다.\n\n" + "\n".join(f"- {key} {item['summary']}" for key, item in catalog.items())


def _knowledge(_condition: str, schema: str) -> str:
    domain = yaml.safe_load(paths.domain_path().read_text(encoding="utf-8"))
    stock = yaml.safe_load((paths.ontology_dir() / "metrics/available_stock.yaml").read_text(encoding="utf-8"))
    rules = yaml.safe_load(paths.rules_path().read_text(encoding="utf-8"))
    parts = {name: domain[name] for name in ("state_types", "object_types", "link_types", "metrics", "action_types")}
    parts["metrics"]["available_stock"] = {
        k: stock[k] for k in ("name", "definition", "inputs", "usage", "applies_to", "sql", "assumptions")}
    parts.update({k: v for k, v in rules.items() if k not in ("version", "policy_catalog")})
    return ("업무 DB의 테이블과 컬럼:\n" + knowledge.table_listing(schema)
            + "\n\n온토상사 구매·자산 관리 온톨로지:\n" + knowledge._dump(parts))


def run_agent(request: str, actor_id: str) -> dict:
    agent.policies, agent.knowledge.build = _policies, _knowledge
    return agent.run_agent(request, actor_id, "A5", "clean")
