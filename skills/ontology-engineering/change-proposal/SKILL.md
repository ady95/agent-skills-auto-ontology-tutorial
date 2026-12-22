---
name: change-proposal
description: 비교 결과를 모아 온톨로지 변경 제안서의 초안을 만든다. "변경 제안서를 만들어 주세요", "제안서 초안을 써 주세요" 같은 요청에 사용한다. knowledge-comparison Skill의 두 스크립트를 먼저 실행해야 한다.
metadata:
  author: ontocorp-ontology-admin
  version: "1.0"
---

# 변경 제안서 초안

## 절차

1. 지금 있는 제안서를 확인해 새 번호를 정한다. 가장 큰 번호의 다음 번호를 쓴다.

   ```
   scripts/list_proposals.py
   ```

2. 초안을 만든다.

   ```
   scripts/propose.py --skill-dir skills/incoming/offboarding-recovery --id CP-0004
   ```

   초안은 `ontology/proposals/`에 저장된다. 상태는 `draft`이고 정의를 바꾸는 `changes`는 비어 있다.

3. 다음을 보고한다.

   - 이미 있는 정의로 바꿔 쓸 수 있는 것 (`reuse`)
   - 기존 정의와 비슷한 것과 어긋나는 것 (`similar`, `conflicts`)
   - 새 지식 후보 (`new_candidates`)
   - 사람이 답해야 할 질문 (`questions`)

초안을 승인하거나 정의에 반영하는 스크립트는 없다. 그 일은 사람이 `python -m ontology.registry`로 한다.
