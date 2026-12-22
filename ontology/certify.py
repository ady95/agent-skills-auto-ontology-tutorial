"""정의의 인증 기록을 관리한다 (v5.0).

인증은 "누가, 어떤 범위에서, 언제까지, 이 정의가 맞다고 확인했는가"의 기록이다.
기록에는 확인한 시점의 정의 지문을 함께 적는다. 정의가 바뀌면 지문이 달라지고 인증은 효력을 잃는다.

    유효          지문이 같고 기한 안이다
    기한 지남     valid_until이 지났다. 다시 확인받아야 한다
    정의가 바뀜   인증한 뒤에 정의가 달라졌다. 다시 확인받아야 한다

이 저장소의 기록 파일(ontology/certifications.yaml)은 비어 있다. 온토상사는 가상 기업이어서
인증할 현업 책임자가 없기 때문이다. 연습할 때는 --file로 다른 파일을 가리킨다.

사용:
    python -m ontology.certify status
    python -m ontology.certify certify available_stock --by "총무팀장(연습)" --scope "개별 장비로 관리하는 제품" \\
        --valid-until 2027-06-30 --review-when "예약 테이블의 구조가 바뀔 때" --file /tmp/cert.yaml
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

from business_system import db
from ontology import paths, skill_refs, store
from policies import engine

RECORDS_PATH = paths.ONTOLOGY_DIR / "certifications.yaml"
HEADER = ("# 정의의 인증 기록 (v5.0). python -m ontology.certify 가 읽고 쓴다.\n"
          "# 온토상사는 가상 기업이어서 인증한 사람이 없다. 이 파일의 목록은 비어 있다.\n\n")


def definition(name: str) -> dict:
    """인증의 대상이 되는 정의의 내용. 이 내용이 바뀌면 인증은 효력을 잃는다."""
    data, kind = store.ontology(), skill_refs.known_ids().get(name)
    if kind is None:
        raise KeyError(f"없는 정의: {name}")
    if kind == "rule_table":
        rules = engine.load()
        table = rules["tables"][name]
        used = sorted({token[1:] for rule in table["rules"] for condition in rule["when"]
                       for token in condition if isinstance(token, str) and token.startswith("$")})
        return {"kind": kind, "table": table, "parameters": {key: rules["parameters"][key] for key in used}}
    group = {"object": data.object_types, "state": data.state_types, "link": data.link_types,
             "metric": data.metrics, "constraint": data.constraints, "action": data.action_types}[kind]
    content = group[name].model_dump(exclude={"certified"})
    if kind == "metric" and group[name].definition_file:
        content["sql"] = " ".join(yaml.safe_load(
            (paths.ontology_dir() / group[name].definition_file).read_text(encoding="utf-8"))["sql"].split())
    return {"kind": kind, **content}


def digest(name: str) -> str:
    text = json.dumps(definition(name), ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def load(path: Path = RECORDS_PATH) -> list[dict]:
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("certifications", []) if path.exists() else []


def certify(name: str, by: str, scope: str, valid_until: str, review_when: list[str], path: Path = RECORDS_PATH) -> dict:
    if not by.strip() or not scope.strip():
        raise ValueError("인증한 사람과 범위를 적어야 한다")
    if valid_until <= db.today():
        raise ValueError("기한은 오늘보다 뒤여야 한다")
    record = {"id": name, "kind": skill_refs.known_ids()[name], "digest": digest(name),
              "ontology_version": store.ontology().version, "certified_by": by, "scope": scope,
              "certified_at": db.today(), "valid_until": valid_until, "review_when": review_when}
    records = [item for item in load(path) if item["id"] != name] + [record]
    path.write_text(HEADER + yaml.safe_dump({"certifications": records}, allow_unicode=True, sort_keys=False),
                    encoding="utf-8", newline="\n")
    return record


def state(record: dict) -> str:
    if record["id"] not in skill_refs.known_ids():
        return "정의가 없어짐"
    if digest(record["id"]) != record["digest"]:
        return "정의가 바뀜"
    if db.today() > record["valid_until"]:
        return "기한 지남"
    return "유효"


def status(path: Path = RECORDS_PATH) -> dict:
    records = [{**record, "state": state(record)} for record in load(path)]
    certified = {record["id"] for record in records if record["state"] == "유효"}
    kinds = skill_refs.known_ids()
    return {"records": records, "total": len(kinds), "valid": len(certified),
            "uncertified": sorted(name for name in kinds if name not in certified)}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="정의의 인증 기록")
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("status")
    sub.add_argument("--file", default=str(RECORDS_PATH))
    sub = commands.add_parser("certify")
    sub.add_argument("id")
    sub.add_argument("--by", required=True)
    sub.add_argument("--scope", required=True)
    sub.add_argument("--valid-until", required=True)
    sub.add_argument("--review-when", action="append", default=[])
    sub.add_argument("--file", default=str(RECORDS_PATH))
    args = parser.parse_args()
    path = Path(args.file)

    if args.command == "certify":
        record = certify(args.id, args.by, args.scope, args.valid_until, args.review_when, path)
        print(f"기록: {record['id']} ({record['kind']}) 지문 {record['digest']}, 온톨로지 {record['ontology_version']}")
    result = status(path)
    print(f"오늘 {db.today()}, 온톨로지 {store.ontology().version}")
    for record in result["records"]:
        print(f"  {record['id']:<20}{record['state']:<10}{record['certified_by']}  범위: {record['scope']}  "
              f"기한: {record['valid_until']}  (인증 때 {record['ontology_version']})")
        for condition in record["review_when"]:
            print(f"  {'':<20}다시 볼 때: {condition}")
    print(f"정의 {result['total']}개 가운데 인증이 유효한 것 {result['valid']}개, 인증 전 {len(result['uncertified'])}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
