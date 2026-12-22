# Agent Skills 기반 Auto Ontology 따라하기 — 예제 코드

<img src="assets/book-cover.png" alt="Agent Skills 기반 Auto Ontology 따라하기 표지" width="240">

위키독스 도서 『Agent Skills 기반 Auto Ontology 따라하기 — AI 에이전트의 업무 경험을 활용한 기업 온톨로지 자동설계 및 구축 전략』의 예제 코드 저장소입니다.

> 이 저장소는 집필과 함께 채워지고 있습니다. 지금은 `v3.6`(데이터에서 찾은 후보와 계산식 검증)까지 들어 있고, 이후 예제는 아래 태그 순서대로 추가됩니다.

## 무엇을 만드는가

가상 기업의 **사내 구매 및 자산 관리** 업무를 AI 에이전트로 자동화하고, 그 실행 경험에서 기업 온톨로지를 키워 갑니다.

"개발팀에 두 명이 입사합니다. 노트북 두 대와 모니터 네 대를 준비해 주세요."

이 요청에 재고 조회 에이전트는 7대, 자산 배정 에이전트는 8대, 구매 에이전트는 10대가 있다고 답합니다. 세 에이전트는 같은 데이터베이스를 읽었습니다. 이 책은 이 차이를 찾아 고치는 과정을 따라갑니다.

## 시작하기

Python 3.12 이상이 필요합니다. 고성능 GPU, Docker, 그래프 DB는 필요하지 않습니다.

```bash
git clone https://github.com/ady95/agent-skills-auto-ontology-tutorial.git
cd agent-skills-auto-ontology-tutorial

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env             # Windows: copy .env.example .env
```

`.env` 파일을 열어 `OPENAI_API_KEY`와 `OPENAI_MODEL`을 채운 뒤 연결을 점검합니다.

```bash
python examples/check_llm.py
```

일반 대화, 도구 호출, JSON 응답 세 가지가 모두 `통과`로 나오면 준비가 끝난 것입니다. 로컬 LLM처럼 OpenAI 호환 서버를 쓴다면 `.env`에 `OPENAI_BASE_URL`을 추가합니다. 이 책의 실습은 도구 호출을 지원하는 모델이 필요합니다.

## 업무 시스템 만들기 (v0.1)

가상 기업 온토상사의 업무 DB를 만들고 업무 도구를 호출해 봅니다. LLM 없이 실행됩니다.

```bash
python -m business_system.init_db    # datasets/의 CSV로 SQLite DB 생성
python examples/try_tools.py         # 업무 도구 직접 호출
python -m pytest -q                  # 초기 데이터와 업무 API 검증
```

실습 중 데이터가 바뀌면 `python -m business_system.init_db`로 언제든 처음 상태로 되돌릴 수 있습니다. 재현을 위해 업무 시각은 `2027-03-02T09:00:00`으로 고정되어 있습니다.

## 단일 프롬프트 에이전트 (v1.0)

시스템 프롬프트 하나와 업무 도구 16개로 동작하는 에이전트입니다. `.env`의 LLM 설정이 필요합니다.

```bash
python -m agents.prompt_agent "노트북 표준형 재고가 몇 대인가요?"
python -m agents.prompt_agent "요청 내용" --actor E002 --prompt policy
```

`--actor`는 에이전트를 실행하는 직원(기본: 총무팀 E012), `--prompt`는 기본 프롬프트(`basic`)와 사내 정책 8개를 더한 프롬프트(`policy`) 중에서 고릅니다. 에이전트가 장비를 배정하거나 구매 요청을 만들면 실습용 DB가 바뀌므로, 다시 실행하기 전에 `python -m business_system.init_db`로 초기화합니다.

같은 요청을 여러 번 실행해 DB에 남은 결과를 비교하려면 다음 명령을 씁니다. 실행마다 임시 DB를 새로 만들기 때문에 실습용 DB는 바뀌지 않습니다.

```bash
python -m agents.prompt_agent.trials "요청 내용" --runs 5 --prompt basic
```

## Skills 기반 에이전트 (v2.0)

업무 지식을 8개의 [Agent Skills](https://agentskills.io/specification)로 나눈 에이전트입니다. 모델이 쓰는 도구는 Skill의 지침을 읽는 `load_skill`과 Skill의 스크립트를 실행하는 `run_skill_script` 두 개뿐입니다.

```bash
python -m agents.skills_agent "노트북 표준형 재고가 몇 대인가요?"
python -m agents.skills_agent "요청 내용" --actor E002
python -m agents.skills_agent.trials "요청 내용" --runs 5
```

Skill은 `skills/business/` 아래에 있습니다. 각 Skill은 `SKILL.md`(지침)와 `scripts/`(실행 코드)로 이루어집니다.

| Skill | 하는 일 |
|---|---|
| `employee-identification` | 이름, 부서, 입사 예정 여부로 직원 찾기 |
| `stock-check` | 창고 수량과 가용재고 조회 |
| `budget-check` | 부서 예산과 잔액 확인 |
| `purchase-status` | 구매 요청의 진행 상태 조회 |
| `purchase-request` | 부족 수량 계산, 구매 요청 생성과 승인 요청 |
| `approver-selection` | 금액과 부서로 승인권자 결정 |
| `asset-assignment` | 배정할 장비 선택과 배정 |
| `asset-return` | 사용 중인 장비 조회와 반납 |

스크립트는 에이전트 없이 직접 실행할 수 있습니다. 데이터를 바꾸는 스크립트는 실행자를 환경 변수 `BUSINESS_ACTOR_ID`로 받습니다.

```bash
python skills/business/stock-check/scripts/check_stock.py --product 노트북
python -m pytest tests/test_skills.py -q     # Skill 개별 검증 (LLM 불필요)
```

세 Skill은 재고를 일부러 서로 다르게 셉니다. 노트북 표준형을 재고 조회는 7대, 자산 배정은 8대, 구매 요청은 10대로 답합니다. 책의 12장과 17장이 이 차이를 다룹니다.

## 실행 기록과 평가 (v3.0)

에이전트가 무엇을 읽고 어떤 규칙을 적용했는지 실행 기록으로 남기고, 평가 사례 21개로 자동 평가합니다. 8개 Skill의 동작은 v2.0과 같습니다.

```bash
python -m agents.skills_agent "요청 내용" --trace          # 실행 기록을 traces/에 저장 (이름과 이메일은 가림)
python -m evaluation.run_eval --case N04 --runs 5           # 사례 하나를 5회 실행하고 판정
python -m evaluation.run_eval --runs 5 --label latest       # 전체 21개 사례 (LLM 호출이 많습니다)
python -m evaluation.regression evaluation/baselines/v3.0.summary.json latest
python -m pytest tests/test_evaluation.py -q                # LLM 불필요
```

평가는 실행마다 임시 DB를 새로 만들기 때문에 실습용 DB를 바꾸지 않습니다. 판정은 에이전트의 답변이 아니라 DB에 남은 결과를 우선합니다.

| 명령 | 하는 일 |
|---|---|
| `python -m evaluation.run_eval` | 사례를 반복 실행하고 성공 조건을 판정. `--recheck`로 저장된 결과를 다시 판정 |
| `python -m evaluation.judge <label>` | LLM에게 판정을 맡겨 결정적 검사와 비교 (`--mode blind` 또는 `informed`) |
| `python -m evaluation.run_eval --variant reservation-aware` | 예약 확인을 넣은 Skill 사본으로 평가 |
| `python -m evaluation.regression <이전> <이후>` | 두 평가의 요약을 비교. 나빠진 사례가 있으면 종료 코드 1 |
| `python -m evaluation.shadow` | 담당자 처리 기록(가상 데이터)과 에이전트의 결과를 비교 |
| `python -m evaluation.report` | 검증 보고서 생성 (`docs/validation_report_v3.0.md`) |

저자의 측정에서는 실행 105회 가운데 65회가 성공 조건을 통과했습니다(사례당 5회, 모델 gpt-6.1-terra). 실패한 사례와 그 원인은 [검증 보고서](docs/validation_report_v3.0.md)에 있습니다. 모델과 실행에 따라 횟수는 달라질 수 있습니다.

## 지식 후보 등록부 (v3.5)

Skill의 지침과 코드, v3.0의 실행 기록, 업무 DB에서 지식 후보를 찾아 등록부로 정리합니다. 8개 Skill의 원본은 여전히 v2.0과 같습니다. 고친 Skill은 평가할 때만 사본(변형)으로 만듭니다.

```bash
python -m auto_ontology.skill_analyzer --stock      # 세 Skill이 같은 재고를 몇 대로 세는지 비교
python -m auto_ontology.impact                      # 지식 하나를 바꿀 때 살펴봐야 할 파일 수
python -m auto_ontology.trace_analyzer --flow --joins --patterns --hidden
python -m auto_ontology.counterexamples             # 후보를 업무 DB에 대 보고 반례 찾기
python -m auto_ontology.registry                    # 지식 후보 등록부의 우선순위 표
python -m pytest tests/test_auto_ontology.py -q     # 여기까지 LLM 불필요
```

| 명령 | 하는 일 |
|---|---|
| `python -m auto_ontology.skill_analyzer` | SKILL.md와 스크립트에서 용어, 정책 번호, 입출력 항목, 상태값, 읽고 쓰는 테이블을 모음 |
| `python -m auto_ontology.trace_analyzer` | 저장된 실행 기록 105건에서 식별자의 흐름, JOIN 관계, 호출 순서, 숨겨진 객체 후보를 찾음 |
| `python -m auto_ontology.knowledge_extractor concepts` | LLM으로 Skill의 개념 후보를 뽑고 근거 인용문이 원문에 있는지 확인 |
| `python -m auto_ontology.knowledge_extractor rules` | LLM으로 담당자 메모에서 정책에 없는 판단 기준 후보를 뽑음 |
| `python -m evaluation.run_eval --variant shared-stock` | 세 Skill이 공통 함수 `business_system.stock.available_stock`을 쓰는 사본으로 평가 |
| `python -m evaluation.run_eval --cases datasets/evaluations/failures.yaml` | 실패 재현 사례 4건 실행 |
| `python -m auto_ontology.registry --check` | 등록부 형식 검사. 승인자 없는 승인 같은 문제가 있으면 종료 코드 1 |

실행 기록은 `datasets/traces/v3.0-baseline.json.gz`에 들어 있어(이름과 이메일은 가려져 있습니다) 평가를 다시 돌리지 않아도 분석할 수 있습니다. 등록부는 [knowledge/candidates/registry.yaml](knowledge/candidates/registry.yaml)입니다.

저자의 측정에서는 재고 계산을 공통 함수 하나로 모은 것만으로 통과 횟수가 105회 중 65회에서 90회로 늘었습니다(모델 gpt-6.1-terra, 사례당 5회). 실패하던 사례 8개 가운데 5개가 해결되었고, 겸직자의 비용 부담 부서, 진행 중인 요청의 확인, 일부 배정 절차와 관련된 3개는 그대로 남았습니다. 등록부의 후보 12개는 모두 후보이며, 현업 책임자의 승인을 거친 것은 없습니다.

## 데이터에서 찾은 후보와 계산식 검증 (v3.6)

이번에는 업무 DB 쪽에서 출발합니다. 스키마와 값의 분포, 실행 기록의 SQL에서 후보를 찾고, v3.5의 업무 쪽 후보와 맞대어 본 다음, 가용재고 계산식 하나를 정의·출처·반례·재현까지 검증합니다.

```bash
python -m auto_ontology.schema_analyzer --schema --grain --profile --relations --history
python -m auto_ontology.integrate --mapping --homonyms --states --multiplicity --integrated
python -m auto_ontology.certification lineage      # 계산식이 읽는 컬럼과 출처 기록 대조
python -m auto_ontology.certification scenarios    # 반례 상황 9개에서 계산식과 세 Skill의 계산 비교
python -m auto_ontology.certification replay       # 평가 사례와 담당자 처리 기록 재현
python -m auto_ontology.certification status       # 인증 상태
python -m pytest tests/test_auto_ontology.py -q    # 여기까지 LLM 불필요
```

| 명령 | 하는 일 |
|---|---|
| `python -m auto_ontology.schema_analyzer` | SQLite에서 테이블·컬럼·키·뷰를 모으고, 행의 단위와 값의 분포, 선언되지 않은 참조 후보, 실행 기록의 SQL 유형을 정리 |
| `python -m auto_ontology.semantic_compiler --mode catalog` | LLM으로 테이블별 용어·컬럼 설명 초안 생성 (스키마 주석을 빼고 이름·타입·값만 제공) |
| `python -m auto_ontology.semantic_compiler --mode comments` | 같은 초안을 스키마 주석까지 제공하고 생성 |
| `python -m auto_ontology.integrate` | 업무 쪽 용어와 데이터 쪽 이름 대조, 같은 이름의 컬럼, 상태값, 관계의 다중성 확인 |
| `python -m auto_ontology.certification certify --by <승인자> --scope <범위> --dry-run` | 검사를 모두 통과했을 때만 인증 기록을 만들어 보여 줌 |

산출물은 [ontology/draft/semantic_model.yaml](ontology/draft/semantic_model.yaml)(데이터에서 만든 초안, 모두 `certified: false`), [knowledge/candidates/integrated.yaml](knowledge/candidates/integrated.yaml)(업무·데이터 통합 후보 8개), [ontology/metrics/available_stock.yaml](ontology/metrics/available_stock.yaml)(가용재고 계산식 정의)입니다.

저자의 측정에서는 스키마 주석 없이 만든 초안이 업무 사실 6가지 가운데 0~1가지만 설명에 담았고(3회 실행), 주석을 주면 6가지를 모두 담았습니다(3회 모두, 모델 gpt-6.1-terra). 가용재고 계산식은 반례 상황 9개에서 모두 기대한 장비 목록을 냈고, 세 Skill의 원래 계산은 9개 가운데 한 번도 맞지 않았습니다. 계산식의 인증 상태는 `draft`로 남겨 두었습니다. 인증은 현업 책임자의 일이기 때문입니다.

이 단계의 도구는 책의 설명을 위한 경량 구현이며 [NVIDIA Auto Ontology](https://github.com/NVIDIA/auto-ontology)와 기능이 같지 않습니다. 공식 구현과의 관계는 [integrations/nvidia-auto-ontology/README.md](integrations/nvidia-auto-ontology/README.md)에 적었습니다.

## 실습 태그

각 단계의 완성 코드는 Git 태그로 제공할 예정입니다. 태그마다 DB 초기화 방법, 재현 명령, 정답 데이터, 예상 결과가 포함됩니다.

| 태그 | 내용 | 책의 위치 |
|---|---|---|
| `v0.1` | 업무 DB와 업무 API | 7장 |
| `v1.0` | 단일 프롬프트 에이전트 | 8장 |
| `v2.0` | 8개 Skill 기반 에이전트 | 9~12장 |
| `v3.0` | 실행 추적, 평가 데이터셋, 사람의 검토 | 13~16장 |
| `v3.5` | Skill 지침과 실행 기록에서 지식 후보 추출 | 17~21장 |
| `v3.6` | DB 프로파일링, 업무·데이터 후보 통합, 계산식 검증과 인증 | 22~25장 |
| `v4.0` | 공통 도메인 모델과 정책을 연결한 에이전트 | 26~34장 |
| `v5.0` | 변경 후보 생성, 승인, 회귀 테스트와 배포 | 35~37장 |
| `v6.0` | 방법론 비교 실험 | 38장 |

## 디렉터리 구성

```text
├── business_system/      가상 기업의 업무 DB와 업무 API
├── datasets/             합성 업무 데이터와 평가용 정답 데이터
├── agents/               단일 프롬프트, Skills 기반, 온톨로지 기반 에이전트
├── skills/
│   ├── business/              업무용 Skills (재고 조회, 자산 배정 등)
│   └── ontology-engineering/  온톨로지 관리용 Skills (후보 추출, 변경 제안)
├── traces/               에이전트 실행 기록
├── evaluation/           자동 평가와 회귀 테스트
├── auto_ontology/        Skill과 실행 기록에서 지식 후보를 찾는 분석 도구
├── knowledge/            지식 후보 등록부, 용어집, 출처 기록
├── ontology/             개념, 관계, 액션, 원천 데이터 매핑
├── policies/             승인·예산 등 업무 정책
├── workflows/            업무 실행 순서와 상태 전이
├── integrations/         NVIDIA Auto Ontology 연동
├── experiments/          방법론 비교 실험
├── examples/             단독 실행 예제
├── tests/
└── docs/
```

## 도서 정보

- 저자: 이창근
- 위키독스: 공개 준비 중

## 라이선스

예제 코드는 [MIT 라이선스](LICENSE)로 배포합니다. 표지 이미지(`assets/book-cover.png`)와 도서 본문은 라이선스 대상이 아니며 저작권은 저자에게 있습니다.
