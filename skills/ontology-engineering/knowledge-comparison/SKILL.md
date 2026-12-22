---
name: knowledge-comparison
description: 업무용 Skill 하나에 든 지식을 기존 온톨로지와 비교한다. 이미 정의된 것을 따로 다시 적은 곳, 기존 정의와 비슷하거나 어긋나는 내용, 새 지식 후보를 찾는다. "이 Skill을 온톨로지와 비교해 주세요" 같은 요청에 사용한다.
metadata:
  author: ontocorp-ontology-admin
  version: "1.0"
---

# 기존 온톨로지와 비교

Skill의 경로는 skill-monitoring의 결과에 나온 그대로 쓴다. 예: `skills/incoming/offboarding-recovery`

## 절차

1. 스크립트를 읽어 확인할 수 있는 것을 먼저 본다. LLM을 쓰지 않으므로 결과는 실행할 때마다 같다.

   ```
   scripts/compare.py --skill-dir skills/incoming/offboarding-recovery
   ```

   - `mapped`: Skill이 읽는 컬럼 가운데 온톨로지에 이미 정의된 것
   - `unmapped`: 온톨로지에 없는 컬럼. 새 속성이나 관계의 후보다
   - `state_literals`: 스크립트에 직접 적은 상태값. 온톨로지의 상태 종류와 겹친다
   - `calls`의 `bypasses_action`: 온톨로지의 행위를 거치지 않고 업무 API를 직접 부른 곳
   - `constants`: 스크립트에 적힌 숫자. 정책 값일 수 있다
   - `suggested_refs`: 이 Skill이 참조한다고 적어야 할 정의

2. 지침과 스크립트의 업무 지식을 문장으로 뽑아 기존 정의와 견준다. LLM을 세 번 실행하므로 1분쯤 걸린다.

   ```
   scripts/extract.py --skill-dir skills/incoming/offboarding-recovery
   ```

   `stable`은 세 번 가운데 두 번 이상 나온 문장이고 `unstable`은 한 번만 나왔거나 판정이 갈린 문장이다. 판정(`verdict`)은 LLM의 추정이다.

3. 1번은 확인된 사실로, 2번은 추정으로 구분해 보고한다. 제안서가 필요하면 change-proposal Skill을 쓴다.
