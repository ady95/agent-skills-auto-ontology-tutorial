"""구매·자산 관리 온톨로지 (v4.0).

    domain.yaml     객체, 상태, 관계, 지표, 제약 조건, 행위의 정의
    schema.py       정의 파일의 형식 검증 (Pydantic)
    store.py        정의와 업무 DB를 함께 조회
    constraints.py  제약 조건을 업무 DB에 대 보기
    actions.py      전제 조건을 확인한 뒤 업무 API를 실행
"""
