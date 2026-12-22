# 템플릿

책의 부록 A, C, D, F에서 설명하는 양식입니다. 가상의 업무인 "장비 보증 기간 확인"으로 칸을 채워 두었습니다.

| 파일 | 부록 | 검사 도구 |
|---|---|---|
| `skill/warranty-check/SKILL.md` | A | `agents.skills_agent.catalog.parse_skill` |
| `cases.yaml` | C | `evaluation.checks` |
| `candidates.yaml` | D | `auto_ontology.registry.validate` |
| `domain.yaml` | F | `ontology.schema.load` |

`tests/test_templates.py`가 네 파일이 검사 도구를 통과하는지 확인합니다.
