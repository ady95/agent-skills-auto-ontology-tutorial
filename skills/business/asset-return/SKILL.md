---
name: asset-return
description: 직원이 사용하던 장비를 반납 처리해 창고로 돌려놓는다. "장비를 반납합니다", "반납 처리해 주세요", 또는 직원이 어떤 장비를 쓰고 있는지 묻는 요청에 사용한다.
metadata:
  author: ontocorp-general-affairs
  version: "1.0"
---

# 자산 반납

자산 반납은 총무팀 담당자만 실행할 수 있다.

## 절차

1. 직원이 사용 중인 장비를 조회한다.

   ```
   scripts/list_assigned.py --employee-id E013
   ```

2. 반납할 장비가 분명하면 반납 처리한다. 어떤 장비인지 분명하지 않으면 목록을 보여 주고 묻는다.

   ```
   scripts/return_asset.py --asset-id A-MN-007
   ```

3. 반납한 장비 ID와 반납 시각을 보고한다.

## 주의

- 반납 처리는 장비를 창고로 돌려놓을 뿐이다. 장비의 고장 여부는 바꾸지 않는다.
