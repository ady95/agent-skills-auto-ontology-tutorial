---
name: employee-identification
description: 이름, 부서, 입사 예정 여부로 온토상사 직원을 찾아 직원 ID를 확정한다. 요청에 사람 이름이 나오거나 "개발팀 입사자"처럼 직원을 가리키는 표현이 있을 때, 다른 업무를 처리하기 전에 먼저 사용한다.
metadata:
  author: ontocorp-hr
  version: "2.0"
  ontology: purchase-asset@1.1
  ontology-refs: Employee Department member_of
---

# 직원 식별

다른 모든 업무는 직원 ID(E로 시작)를 기준으로 처리한다. 이름만으로 처리하지 않는다.

## 절차

1. 이름을 알면 이름으로 찾는다.

   ```
   scripts/find_employee.py --name 김민준
   ```

2. 이름을 모르고 "개발팀에 입사하는 사람"처럼 부서와 입사 예정 여부만 알면 부서로 찾는다.

   ```
   scripts/find_employee.py --department 개발팀 --upcoming
   ```

3. 결과의 `count`를 확인한다.
   - 1명이면 그 직원 ID를 사용한다.
   - 2명 이상이면 임의로 고르지 않는다. 후보의 부서와 직함을 보여 주고 요청자에게 누구인지 묻는다. 단, 요청에 부서가 함께 적혀 있으면 그 부서의 후보를 고른다.
   - 0명이면 찾지 못했다고 보고한다.

## 결과 읽는 법

- `status`가 `PREHIRE`이면 입사 예정자다. `departments`에는 합류 예정 부서와 시작일이 나온다.
- `status`가 `LEAVING`이면 퇴사 예정자다. `termination_date`를 함께 보고한다.
- `departments`가 2개 이상이면 겸직자다.
