# Agent Skills 기반 Auto Ontology 따라하기 — 예제 코드

<img src="assets/book-cover.png" alt="Agent Skills 기반 Auto Ontology 따라하기 표지" width="240">

위키독스 도서 『Agent Skills 기반 Auto Ontology 따라하기 — AI 에이전트의 업무 경험을 활용한 기업 온톨로지 자동설계 및 구축 전략』의 예제 코드 저장소입니다.

> 이 저장소는 집필과 함께 채워지고 있습니다. 지금은 `v6.1`까지 들어 있습니다.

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

## 온톨로지와 규칙을 쓰는 Skill과 에이전트 (v4.0)

v3.5와 v3.6에서 찾은 후보를 한곳에 모읍니다. 객체·관계·지표·제약조건·행위를 [ontology/domain.yaml](ontology/domain.yaml)에, 값을 비교하는 판단을 [policies/rules.yaml](policies/rules.yaml)에 적고, Skill 8개를 이 정의를 쓰도록 바꾼 묶음([skills/ontology-based/](skills/ontology-based/))과 온톨로지를 직접 읽는 에이전트([agents/ontology_agent/](agents/ontology_agent/))를 더했습니다. 업무 DB와 업무 API의 쓰기 경로는 그대로입니다.

```bash
python -m ontology.schema                                   # 정의 파일의 형식과 원천(테이블·컬럼) 대조
python -m ontology.constraints                              # 제약조건 C01~C10을 지금의 데이터에 실행
python -m ontology.store describe                           # 객체 종류 목록
python -m ontology.store metric available_stock P-MN-27     # 지표 실행
python -m ontology.store related Employee E015 member_of --date 2027-03-08
python -m policies.engine approver --requester E008 --amount 1000000
python -m policies.engine conflicts                         # 규칙 표의 충돌과 빈틈 점검
python -m ontology.actions assign_asset --actor E012 asset_id=A-MN-013 employee_id=E008
python -m ontology.skill_refs                               # Skill이 참조한 ID가 실제로 있는지 확인
python -m auto_ontology.impact --compare                    # 지식 변경의 영향 범위, 두 Skill 묶음 비교
python -m pytest tests/test_ontology.py -q                  # 여기까지 LLM 불필요
```

에이전트 실행과 평가에는 LLM이 필요합니다. `SKILLS_DIR`로 Skill 묶음을 고릅니다.

```bash
SKILLS_DIR=skills/ontology-based python -m agents.skills_agent "27인치 모니터 재고가 몇 대인가요?"
python -m agents.ontology_agent "올해 예산이 편성되지 않은 부서는 어디인가요?"
python -m evaluation.run_eval --skills-dir skills/ontology-based --label v4.0-skills
python -m evaluation.run_eval --skills-dir skills/ontology-based --agent ontology --label v4.0-ontology
python -m evaluation.run_eval --cases datasets/evaluations/questions.yaml --agent ontology --skills-dir skills/ontology-based --runs 3
```

| 구성 | 위치 | 내용 |
|---|---|---|
| 도메인 정의 | `ontology/domain.yaml` | 객체 10개, 관계 17개, 지표 2개, 제약조건 10개, 행위 3개 |
| 규칙 표 | `policies/rules.yaml`, `policies/engine.py` | 승인권자, 예산, 배정 대상 판단. 정책(`policy`)과 관행(`practice`)을 구분 |
| 행위 | `ontology/actions.py` | 권한과 전제 조건을 확인한 뒤 기존 업무 API를 호출 |
| Skill 묶음 | `skills/ontology-based/` | 기존 `skills/business/`는 비교를 위해 그대로 둠 |
| 온톨로지 에이전트 | `agents/ontology_agent/` | Skills 에이전트에 `retrieve`, `run_sql`, `submit` 도구를 더함 |
| 조회 질문 | `datasets/evaluations/questions.yaml` | 온톨로지 조회 도구의 효과를 재는 질문 12개 |

저자의 측정 결과입니다(모델 gpt-6.1-terra, 평가 사례 21개를 5회씩 105회).

| 구성 | 통과 | 5회 모두 통과한 사례 | 평균 토큰 |
|---|---|---|---|
| v3.0 Skills | 65 / 105 | 13 | 15,755 |
| v3.5 공통 함수 | 90 / 105 | 18 | 17,146 |
| v4.0 Skills 에이전트 + 새 묶음 | 102 / 105 | 20 | 13,356 |
| v4.0 온톨로지 에이전트 + 새 묶음 | 102 / 105 | 19 | 15,809 |

결과를 읽을 때 알아 둘 점입니다.

- **늘어난 12회는 온톨로지가 꼭 필요했던 개선이 아닙니다.** 중복 확인을 수량 계산과 분리한 것, 지침의 한 구절("있는 만큼은 배정하고"), 겸직자의 비용 부담 부서를 되묻는 절차에서 나왔습니다. 셋 다 승인받지 않은 후보(K04, K11 등)를 따릅니다.
- **온톨로지 조회 도구는 정답을 더 내지 못했습니다.** 조회 질문 44회에서 기존 Skill만 쓴 에이전트 28회, 테이블 이름만 받은 에이전트 44회, 온톨로지 조회 도구를 쓴 에이전트 42회 통과였습니다.
- **모든 정의는 인증 전입니다.** 온토상사는 가상 기업이어서 승인할 현업 책임자가 없습니다. 규칙 표의 관행 항목도 확인받지 않았습니다.
- **Skill의 지침은 줄지 않았습니다.** 8개 지침이 253줄에서 272줄로 늘었고, Skill 밖에 정의와 코드 1,700줄 남짓이 새로 생겼습니다.

`v4.0`에 남아 있는 알려진 문제입니다.

- 배정 행위(`assign_asset`)에 `start_date`를 주면 그 날짜의 가용재고로 확인하지만 배정은 지금 시점에 이루어집니다. 예약된 장비가 예약 기간 중에 배정될 수 있습니다. v5.0에서 변경 절차를 거쳐 고칩니다.
- 전제 조건은 행위에 있습니다. `business_system.api`를 직접 호출하면 거치지 않습니다.
- `policies.engine conflicts`는 승인 한도 주변의 금액(0, 한도-1, 한도, 한도+1)만 점검합니다. 다른 금액대에서 겹치는 규칙은 찾지 못합니다.
- 상태 전이와 입사 전 예약(K06), 여러 날에 걸친 업무의 흐름은 다루지 않습니다. `workflows/`는 비어 있습니다.

## 온톨로지의 변경 관리 (v5.0)

v4.0의 온톨로지를 고치고 관리하는 도구입니다. 정의는 버전별 보관본([ontology/releases/](ontology/releases/))으로 두고, 바꿀 때는 변경 제안서([ontology/proposals/](ontology/proposals/))를 쓰고, LLM 없이 도는 회귀 검사를 거쳐 배포합니다. 새로 들어온 Skill을 온톨로지와 견주어 제안서 초안을 만드는 관리용 Skill 세 개([skills/ontology-engineering/](skills/ontology-engineering/))와 그것을 쓰는 에이전트([agents/ontology_engineer/](agents/ontology_engineer/))를 더했습니다.

```bash
python -m ontology.registry status                           # 운영 버전, 보관본과의 차이, 배포 이력
python -m ontology.registry diff 1.0 1.1 --proposal CP-0001  # 두 버전의 정의 대조
python -m ontology.regression 1.0 1.1 --proposal CP-0001     # 정의가 내는 답이 달라진 상황 (379개 상황)
python -m ontology.skill_refs --review                       # 기준 버전이 뒤처진 Skill 가운데 다시 볼 것
python -m ontology.lineage available_stock                   # 원천 컬럼, 부르는 행위와 스크립트, 평가에서 닿은 사례
python -m ontology.lineage --all                             # Skill이 적은 참조와 실제 호출의 차이
python -m ontology.lineage --rules                           # 평가에서 근거로 적힌 규칙을 정책과 후보로 나누어 센다
python -m ontology.certify status                            # 정의의 인증 기록
python -m auto_ontology.skill_intake scan                    # 새로 생기거나 바뀐 Skill
python -m auto_ontology.skill_intake compare skills/incoming/offboarding-recovery
python -m auto_ontology.pipeline                             # 위의 점검을 한 번에. 사람이 할 일을 모아 보여 준다
python -m pytest -q                                          # 137개. 여기까지 LLM 불필요
```

LLM이 필요한 명령입니다.

```bash
python -m auto_ontology.skill_intake extract skills/incoming/offboarding-recovery   # 지침의 문장을 기존 정의와 비교 (3회)
python -m auto_ontology.skill_intake propose skills/incoming/offboarding-recovery --id CP-0004
python -m agents.ontology_engineer "새로 들어온 Skill을 확인하고 변경 제안서 초안을 만들어 주세요."
python -m evaluation.run_eval --skills-dir skills/ontology-based --label my-run
python -m evaluation.run_eval --cases datasets/evaluations/offboarding.yaml --skills-dir skills/ontology-based
ONTOLOGY_RELEASE=1.2-limit200 python -m evaluation.run_eval --cases datasets/evaluations/policy_change.yaml --skills-dir skills/ontology-based
```

`ONTOLOGY_RELEASE`에 버전을 주면 운영 파일 대신 그 보관본의 정의로 실행합니다. 배포하지 않은 후보 버전을 시험할 때 씁니다.

저자의 실측 결과입니다. 승인자와 인증자는 모두 저자가 실습을 위해 적은 값이며 현업 책임자의 승인이 아닙니다.

| 변경 | 내용 | 회귀 검사에서 달라진 답 | 결과 |
|---|---|---|---|
| CP-0001 | 배정 행위에서 날짜를 없애고 예약 행위를 더함 (1.0 → 1.1) | 68개. 모두 예고한 것 | 배포. 운영 버전 1.1 |
| CP-0002 | 입사일 전에는 배정하지 않음 (K06) | 13개. 평가 사례 N03, N04, X08의 기대 결과와 어긋남 | 결정 대기. 배포하지 않음 |
| CP-0003 | 새 Skill(퇴사자 장비 회수)의 지식을 온톨로지와 맞춤 | 정의 변경 없음 | 초안. 후보 K13~K15 등록 |
| 실험 | 승인 한도 100만 원 → 200만 원 | 24개 | 후보 버전으로만 실행. 배포하지 않음 |

| 평가 (21개 사례 × 5회) | 통과 | 평균 토큰 |
|---|---|---|
| v4.0, 온톨로지 1.0, Skill 8개 | 102 / 105 | 13,356 |
| 온톨로지 1.1, Skill 8개 | 101 / 105 | 13,748 |
| 온톨로지 1.1, Skill 9개 (회수 Skill 0.2) | 103 / 105 | 14,316 |
| 온톨로지 1.1, Skill 9개 (회수 Skill 0.3) | 102 / 105 | 14,528 |

실패는 네 번 모두 X07에서만 났습니다(2/5, 1/5, 3/5, 2/5).

| 승인 한도를 200만 원으로 올린 뒤 (4개 사례 × 5회) | 고친 곳 | 통과 |
|---|---|---|
| 온톨로지를 쓰지 않는 묶음, 고치지 않음 | 없음 | 10 / 20 |
| 온톨로지를 쓰지 않는 묶음, 고침 | 파일 2개의 5줄 | 20 / 20 |
| 온톨로지를 쓰는 묶음, 값만 고침 | 규칙 표의 1줄 | 20 / 20 |
| 온톨로지를 쓰는 묶음, 값과 설명문을 고침 | 규칙 표의 6줄 | 20 / 20 |

결과를 읽을 때 알아야 할 것입니다.

- **새 업무는 온톨로지를 바꾸지 않았습니다.** 퇴사자 장비 회수 Skill이 읽는 컬럼 15개가 모두 이미 정의에 있었습니다. 고친 것은 Skill 쪽이었고, 새 판단 기준 셋은 확인받지 않은 후보로 남았습니다.
- **Skill을 온톨로지에 맞추어 고친 효과는 평가 점수로 나오지 않았습니다.** 회수 사례 25회에서 고치기 전과 후가 모두 21회 통과였습니다. 25회 통과가 된 것은 Skill의 설명문을 고친 뒤입니다.
- **값만 고친 온톨로지는 처리는 맞지만 근거 문장이 틀립니다.** 승인권자는 20회 모두 맞았고, 실행 기록의 근거에는 "100만 원 미만"이라는 옛 문장이 그대로 남았습니다. 회귀 검사는 이 차이를 보지 못합니다.
- **한도를 올리자 관행의 적용 범위가 넓어졌습니다.** 팀장 본인의 100만 원대 요청은 근거가 정책 R004에서 확인받지 않은 관행 K09로 바뀝니다. 승인권자는 같습니다.
- **평가 105회에서 근거로 적힌 규칙 319번 가운데 55번이 승인받지 않은 후보(K04, K09)입니다.**
- **LLM의 비교는 준 목록의 범위 안에서만 맞습니다.** 기존 정의의 목록에 권한을 빼고 주었을 때 "권한 제한은 새 지식"이라는 답이 3회 모두 나왔습니다.
- **모든 정의는 여전히 인증 전입니다.** 정의 52개 가운데 인증된 것은 0개입니다.

`v5.0`에 남아 있는 알려진 문제입니다.

- Skill 세 개(purchase-request, budget-check, asset-assignment)가 행위를 거쳐 쓰는 규칙 표와 지표를 참조에 적지 않았습니다. `ontology.lineage --all`이 4건을 보고합니다.
- 예약 행위(`reserve_asset`)는 평가에서 한 번도 쓰이지 않았습니다. 예약을 배정으로 바꾸는 행위는 없습니다.
- 등록부의 되돌리기(`registry rollback`)는 정의 파일만 옮깁니다. 그 정의에 맞춘 Skill은 함께 되돌려야 합니다.
- 회귀 검사의 상황은 초기 데이터에서 만든 379개입니다. 여기에 없는 상황에서 달라지는 답은 찾지 못합니다.
- `policies.engine conflicts`가 승인 한도 주변의 금액만 점검하는 것은 v4.0과 같습니다.

## 비교 실험 (v6.0)

책의 38장과 3-4에서 쓰는 실험입니다. 모두 LLM을 부르며, 전체를 돌리면 에이전트를 2,000회 넘게 실행합니다. 사례 하나로 먼저 시험해 보는 편이 좋습니다.

```bash
# 3-4: 같은 업무를 프롬프트, Skills, 공통 함수를 더한 Skills, 온톨로지를 연결한 Skills로 처리한다
python -m experiments.three_ways --case X08 --runs 1 --show
python -m experiments.three_ways --runs 3

# 실험 A(38-2): 에이전트에게 주는 지식만 바꾼다
python -m experiments.knowledge_sources.knowledge                      # 조건별 분량 (LLM 불필요)
python -m experiments.knowledge_sources.run --set lookup --runs 3
python -m experiments.knowledge_sources.run --set tasks --runs 3

# 실험 B(38-3): 유지보수 에이전트가 구현의 사본을 고친다. 원본은 바뀌지 않는다
python -m experiments.change_cost.run baseline --runs 2
python -m experiments.change_cost.run maintain --repeat 3
python -m experiments.change_cost.run evaluate --runs 2
python -m experiments.change_cost.clock_fix --runs 2
```

저자의 측정 요약은 `evaluation/baselines/v6.0-*.json`에, 유지보수 에이전트가 고친 내용은 `experiments/<구현>/*.diff`에 있습니다.

`v6.0`에 남아 있는 알려진 문제입니다.

- 조회 질문 Q07의 채점기는 쓸 수 없는 장비의 번호가 설명에 나오기만 해도 실패로 셉니다. 저자가 다시 읽고 바로잡은 실행은 `experiments/knowledge_sources/reread.yaml`에 적었습니다.
- 약어 스키마의 이름과 코드는 저자가 만들었고, 온톨로지의 약어 매핑은 기계적으로 옮긴 것입니다. 매핑을 만드는 비용은 재지 않았습니다.
- 정책 변경 1개와 신규 업무 1개를 3회씩 고친 결과입니다. 줄 수와 토큰은 사람의 작업 시간이 아닙니다.

## 부록 실습과 템플릿 (v6.1)

부록에서 쓰는 양식과 연동 실습입니다. 연동 실습은 패키지를 더 설치합니다.

```bash
pip install -r requirements-appendix.txt
python -m integrations.rdf.export --out build/rdf      # 온톨로지와 업무 데이터를 Turtle로 내보내기
python -m integrations.rdf.query                       # 가용재고를 SPARQL로 묻고 SQL과 비교
python -m integrations.mcp_server.check                # 읽기 전용 MCP 서버의 결과와 권한 경계 확인
python -m integrations.mcp_server.ask --evaluate       # LLM이 MCP 도구만으로 조회 질문에 답하기 (LLM 필요)
python -m pytest tests/test_templates.py tests/test_mcp_server.py -q
```

- [templates/](templates/)에는 Skill, 평가 사례, 지식 후보, 최소 온톨로지의 양식이 있습니다. 네 양식 모두 이 저장소의 검사 도구를 통과합니다.
- MCP 서버의 측정 결과는 `evaluation/baselines/v6.1-mcp-questions.json`에 있습니다(모델 gpt-6.1-terra). 조회 질문 12개를 3회씩 실행해 처음에는 36회 중 31회, 지표의 적용 범위를 확인하도록 서버를 고친 뒤에는 34회 통과했습니다.
- NVIDIA Auto Ontology와 Apache Ossie는 실행하지 않았습니다. 책의 부록 L, M, O, P는 공식 문서와 소스를 읽고 쓴 것입니다.

## 실습 태그

각 단계의 완성 코드는 Git 태그로 제공합니다. 단계마다 DB 초기화 방법과 재현 명령은 위의 절에 있습니다.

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
| `v6.1` | 부록 템플릿, RDF 내보내기, 읽기 전용 MCP 서버 | 부록 A~P |

## 디렉터리 구성

```text
├── business_system/      가상 기업의 업무 DB와 업무 API
├── datasets/             합성 업무 데이터와 평가용 정답 데이터
├── agents/               단일 프롬프트, Skills 기반, 온톨로지 기반 에이전트
├── skills/
│   ├── business/              업무용 Skills (재고 조회, 자산 배정 등)
│   ├── ontology-based/        온톨로지와 규칙 표를 쓰도록 바꾼 업무용 Skills (v4.0, v5.0에서 9개)
│   ├── incoming/              새로 들어온 Skill. 온톨로지와 비교하기 전의 모습 (v5.0)
│   └── ontology-engineering/  온톨로지 관리용 Skills (Skill 감시, 비교, 변경 제안서 초안)
├── traces/               에이전트 실행 기록
├── evaluation/           자동 평가와 회귀 테스트
├── auto_ontology/        Skill과 실행 기록에서 지식 후보를 찾는 분석 도구
├── knowledge/            지식 후보 등록부, 용어집, 출처 기록
├── ontology/             개념, 관계, 액션, 원천 데이터 매핑
│   ├── releases/              버전별 정의의 보관본과 후보 버전 (v5.0)
│   └── proposals/             변경 제안서 (v5.0)
├── policies/             승인·예산 등 업무 정책
├── workflows/            업무 실행 순서와 상태 전이
├── integrations/         RDF 내보내기, 읽기 전용 MCP 서버, NVIDIA 구현과의 대조 (v6.1)
├── templates/            Skill, 평가 사례, 지식 후보, 온톨로지 양식 (v6.1)
├── experiments/          방법론 비교 실험 (v6.0)
│   ├── knowledge_sources/     실험 A. 지식의 종류를 바꾸어 비교
│   ├── change_cost/           실험 B. 정책 변경과 신규 업무의 수정 비용
│   └── skills-only/ 등         구현별로 고친 내용(diff)
├── examples/             단독 실행 예제
├── tests/
└── docs/
```

## 도서 정보

- 저자: 이창근
- 위키독스: 공개 준비 중

## 라이선스

예제 코드는 [MIT 라이선스](LICENSE)로 배포합니다. 표지 이미지(`assets/book-cover.png`)와 도서 본문은 라이선스 대상이 아니며 저작권은 저자에게 있습니다.
