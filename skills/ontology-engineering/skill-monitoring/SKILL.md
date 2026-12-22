---
name: skill-monitoring
description: 업무용 Skill 폴더를 지난번 기록과 비교해 새로 생기거나 바뀐 Skill을 찾는다. "새 Skill이 있는지 확인해 주세요", "바뀐 Skill을 알려 주세요" 같은 요청에 사용한다.
metadata:
  author: ontocorp-ontology-admin
  version: "1.0"
---

# Skill 변화 감시

## 절차

1. 지난번 기록과 지금의 Skill 폴더를 비교한다.

   ```
   scripts/scan.py
   ```

2. 결과를 다음과 같이 읽는다.

   - `new`: 지난번 기록에 없던 Skill. knowledge-comparison Skill로 분석한다.
   - `changed`: 파일이 바뀐 Skill과 바뀐 파일. 지침이나 스크립트가 바뀌었으면 다시 분석한다.
   - `removed`: 없어진 Skill.
   - `no_ontology`: 온톨로지를 참조한다고 적지 않은 Skill. 분석 대상이다.

3. 새 Skill도 바뀐 Skill도 없으면 그렇게 보고하고 끝낸다.

기록은 이 Skill이 갱신하지 않는다. 분석과 검토가 끝난 뒤 사람이 `python -m auto_ontology.skill_intake scan --accept <Skill 경로>`로 검토한 Skill만 기록에 올린다.
