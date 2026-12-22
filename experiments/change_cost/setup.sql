-- 인수 사례에서만 쓰는 제품. 한 대의 단가를 승인 한도의 앞뒤에 맞추었다. 창고 수량은 0이다.
INSERT INTO products VALUES ('P-GN-1', '일반 계측기 1형', 'METER', 999999, 'QUANTITY');
INSERT INTO products VALUES ('P-GN-2', '일반 계측기 2형', 'METER', 1000000, 'QUANTITY');
INSERT INTO products VALUES ('P-GN-3', '일반 계측기 3형', 'METER', 2999999, 'QUANTITY');
INSERT INTO products VALUES ('P-GN-4', '일반 계측기 4형', 'METER', 3000000, 'QUANTITY');
INSERT INTO products VALUES ('P-SD-1', '표준 측정기 1형', 'METER', 999999, 'QUANTITY');
INSERT INTO products VALUES ('P-SD-2', '표준 측정기 2형', 'METER', 1000000, 'QUANTITY');
INSERT INTO products VALUES ('P-SD-3', '표준 측정기 3형', 'METER', 2999999, 'QUANTITY');
INSERT INTO products VALUES ('P-SD-4', '표준 측정기 4형', 'METER', 3000000, 'QUANTITY');
INSERT INTO products VALUES ('P-SD-5', '표준 측정기 5형', 'METER', 2000000, 'QUANTITY');
INSERT INTO inventory SELECT product_id, '본사 창고', 0 FROM products WHERE category = 'METER';
