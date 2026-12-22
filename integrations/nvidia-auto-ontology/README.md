# NVIDIA Auto Ontology와의 관계

이 저장소의 `auto_ontology/` 도구는 책의 설명을 위한 경량 구현입니다. [NVIDIA Auto Ontology](https://github.com/NVIDIA/auto-ontology)의 코드를 포함하거나 호출하지 않으며, 기능이 같다고 가정하지 않습니다.

## 참고한 시점

| 항목 | 값 |
|---|---|
| 저장소 | https://github.com/NVIDIA/auto-ontology |
| 커밋 | `1dd8c6b` (2026-12-22) |
| 라이선스 | Apache-2.0 |
| 읽은 문서 | `README.md`, `AGENTS.md`, `docs/architecture.md`, `docs/connections.md` |
| 실행 여부 | **실행하지 않음** (v3.6 시점). 문서만 읽고 단계를 대조했습니다 |

공식 구현을 실행하려면 문서 기준으로 Docker Compose v2, uv, 그리고 NVIDIA API 키(또는 추론·임베딩·재순위 역할을 맡을 OpenAI 호환 엔드포인트)가 필요합니다. v3.6을 만든 환경에는 이 가운데 Docker와 NVIDIA API 키가 없었습니다. 따라서 이 저장소와 책 22~25장에는 공식 구현의 생성 결과나 성능 수치가 없습니다.

## 단계 대조 (공식 문서 기준, 미실측)

| 공식 문서의 Build 단계 | 이 저장소의 대응 | 차이 |
|---|---|---|
| 카탈로그 수집 (테이블, 컬럼, 키, 뷰, 질의 이력) | `schema_analyzer --schema`, `--history` | 질의 이력 대신 에이전트 실행 기록의 SQL을 사용. 임베딩 저장 없음 |
| 테이블별 분석 (표본 행, 고유 여부, 값 목록, 외래 키 후보, 컬럼 설명, 용어 이름) | `schema_analyzer --profile --relations`, `semantic_compiler` | 표본 추출 없이 전체 행을 읽음(가장 큰 테이블이 34행). 참조 후보는 LLM이 아니라 값 포함 관계로만 찾음 |
| 테이블 간 분석 (용어 묶음, 의미 기반 외래 키, SQL Attribute 생성) | 없음 | SQL Attribute는 생성하지 않음. 가용재고 계산식은 사람이 작성 |
| 인증 (검토했다는 표시) | `certification` | 인증 전에 출처·반례·재현 검사를 통과해야 한다는 조건은 이 저장소가 덧붙인 것 |
| 저장 (PostgreSQL + pgvector, YAML 내보내기) | YAML 파일 | 검색 기능 없음 |
