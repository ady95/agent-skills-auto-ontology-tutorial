"""조건마다 에이전트에게 주는 지식을 만든다 (v6.0).

    A1   테이블과 컬럼의 이름만
    A2   A1 + 공통 함수(업무 API의 조회 함수와 가용재고 함수)
    A3   A1 + DB의 구조와 값에서 LLM이 만든 의미 모델 (3.6의 semantic_compiler, 주석 없이)
    A4   A1 + 업무 쪽에서 찾은 지식 후보 K01~K15의 문장
    A34  A1 + A3 + A4를 그대로 이어 붙인 것. 사람이 대조하지 않았다
    A5   A1 + 데이터와 업무 후보를 저자가 대조해 만든 온톨로지 1.1. 현업의 인증은 받지 않았다

사내 정책 R001~R008과 업무 절차 지침은 모든 조건에 똑같이 준다. 지식은 검색 없이 시스템 프롬프트에 모두 넣는다.

사용:
    python -m experiments.knowledge_sources.knowledge            # 조건별 분량
    python -m experiments.knowledge_sources.knowledge --compile  # 약어 스키마의 의미 모델을 LLM으로 만든다
"""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from auto_ontology import schema_analyzer, semantic_compiler
from business_system import db
from experiments.knowledge_sources import legacy

PROJECT_DIR = Path(__file__).resolve().parents[2]
MODELS_DIR = Path(__file__).resolve().parent / "models"
CONDITIONS = ["A1", "A2", "A3", "A4", "A34", "A5"]
SCHEMAS = ["clean", "legacy"]


def connect(schema: str):
    return legacy.connect() if schema == "legacy" else db.connect()


def table_listing(schema: str) -> str:
    conn = connect(schema)
    try:
        return "\n".join(
            f"- {name}({', '.join(row[1] for row in conn.execute(f'PRAGMA table_info({name})'))})"
            for name in schema_analyzer.tables(conn) if name != "audit_logs")
    finally:
        conn.close()


class _Dumper(yaml.SafeDumper):
    pass


# 여러 줄인 SQL은 줄바꿈을 살려 적는다. 모델이 읽는 글이기 때문이다.
_Dumper.add_representer(str, lambda dumper, text: dumper.represent_scalar(
    "tag:yaml.org,2002:str", text, style="|" if "\n" in text else None))


def _dump(data) -> str:
    return yaml.dump(data, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=200)


def compiled_model(schema: str) -> str:
    data = yaml.safe_load((MODELS_DIR / f"{schema}.yaml").read_text(encoding="utf-8"))
    terms = [term for term in data["terms"] if term["source_table"] != "audit_logs"]
    return "DB의 구조와 값에서 LLM이 만든 의미 모델 (인증되지 않은 초안):\n" + _dump(
        {"terms": terms, "relationships": data["relationships"]})


def candidates() -> str:
    data = yaml.safe_load((PROJECT_DIR / "knowledge" / "candidates" / "registry.yaml").read_text(encoding="utf-8"))
    lines = [f"- {c['id']} ({c['kind']}, 출처 {c['origin']}): {c['statement']}" for c in data["candidates"]]
    return "업무 기록에서 찾은 지식 후보 (현업의 승인을 받지 않음):\n" + "\n".join(lines)


def _translate(node, key: str = ""):
    """온톨로지에서 물리 이름이 적힌 값만 옮긴다. 객체와 속성의 논리 이름은 그대로 둔다."""
    if isinstance(node, dict):
        if key == "values":
            return {legacy.CODES[code]: meaning for code, meaning in node.items()}
        return {name: _translate(value, name) for name, value in node.items()}
    if isinstance(node, list):
        return [_translate(item, key) for item in node]
    if isinstance(node, str) and key in {"table", "column", "from_column", "to_column", "start", "end", "sql",
                                         "applies_to"}:
        return legacy.translate(node)
    return node


def ontology(schema: str) -> str:
    domain = yaml.safe_load((PROJECT_DIR / "ontology/releases/1.1/domain.yaml").read_text(encoding="utf-8"))
    stock = yaml.safe_load((PROJECT_DIR / "ontology/releases/1.1/metrics/available_stock.yaml").read_text(encoding="utf-8"))
    rules = yaml.safe_load((PROJECT_DIR / "ontology/releases/1.1/rules.yaml").read_text(encoding="utf-8"))
    parts = {name: domain[name] for name in ("state_types", "object_types", "link_types", "metrics")}
    parts["metrics"]["available_stock"] = {
        **{k: stock[k] for k in ("name", "definition", "inputs", "usage", "applies_to", "sql", "assumptions")}}
    if schema == "legacy":
        parts = _translate(parts)
    parts["rules"] = rules["tables"]
    parts["parameters"] = rules["parameters"]
    parts["practices"] = rules["practice_catalog"]
    return "온토상사 구매·자산 관리 온톨로지 1.1 (현업의 인증을 받지 않음):\n" + _dump(parts)


def build(condition: str, schema: str) -> str:
    parts = ["업무 DB의 테이블과 컬럼:\n" + table_listing(schema)]
    if condition in ("A3", "A34"):
        parts.append(compiled_model(schema))
    if condition in ("A4", "A34"):
        parts.append(candidates())
    if condition == "A5":
        parts.append(ontology(schema))
    return "\n\n".join(parts)


def compile_model(schema: str) -> int:
    """두 스키마의 의미 모델을 같은 절차로 만든다. 주석은 주지 않는다. 사용한 토큰을 돌려준다."""
    from dotenv import load_dotenv
    from openai import OpenAI

    load_dotenv()
    client, model = OpenAI(timeout=180), os.environ["OPENAI_MODEL"]
    conn = connect(schema)
    info = schema_analyzer.collect(conn)
    profiles = schema_analyzer.profile(conn, info)
    references = schema_analyzer.reference_candidates(conn, info)
    conn.close()
    for columns in profiles.values():            # 사람의 이름과 이메일은 모델에게 보내지 않는다
        for name in ("NM", "EML"):
            if name in columns:
                columns[name].update(min=None, max=None)
                columns[name].pop("values", None)

    def work(table):
        names = [column["name"] for column in info["tables"][table]["columns"]]
        message = semantic_compiler.describe_table(table, info, profiles, "catalog")
        return semantic_compiler.compile_table(client, model, table, message, names)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = {result["table"]: result for result in pool.map(work, info["tables"])}
    MODELS_DIR.mkdir(exist_ok=True)
    (MODELS_DIR / f"{schema}.yaml").write_text(
        _dump(semantic_compiler.build_draft(results, info, references)), encoding="utf-8", newline="\n")
    return sum(result["tokens"] for result in results.values())


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="실험 A의 조건별 지식")
    parser.add_argument("--compile", action="store_true")
    parser.add_argument("--show", nargs=2, metavar=("CONDITION", "SCHEMA"))
    args = parser.parse_args()
    if args.compile:
        for schema in SCHEMAS:
            print(f"{schema}: 토큰 {compile_model(schema):,}")
        return 0
    if args.show:
        print(build(*args.show))
        return 0
    print(f"{'조건':<6}{'스키마':<10}글자 수")
    for condition in CONDITIONS:
        for schema in SCHEMAS:
            print(f"{condition:<8}{schema:<12}{len(build(condition, schema)):,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
