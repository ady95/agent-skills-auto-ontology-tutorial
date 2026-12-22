"""온톨로지와 Skill을 함께 관리하는 점검을 한 번에 돌린다 (v5.0).

앞 단계에서 만든 도구를 순서대로 부르고 결과를 한 장으로 모은다. 새로 계산하는 것은 없다.

    1. Skill 변화       새로 생기거나 바뀐 Skill, 온톨로지를 참조하지 않는 Skill   (skill_intake.scan)
    2. 새 Skill 분석    이미 있는 정의를 다시 적은 곳                           (skill_intake.compare)
    3. Skill 재검토     기준 버전이 뒤처진 Skill과 그 사이에 바뀐 정의            (skill_refs.review)
    4. 선언과 실제      참조로 적은 것과 실제로 닿는 것의 차이                    (lineage)
    5. 제안서           제안서마다 정의 대조, 회귀 검사, 평가 사례와의 충돌, 승인 여부  (registry, regression)
    6. 운영 버전        운영 파일이 보관본과 같은가                              (registry.drift)
    7. 인증             유효한 인증과 다시 볼 인증                               (certify)

이 점검은 아무것도 바꾸지 않는다. 사람이 할 일을 마지막에 모아 보여 준다.
--with-llm을 주면 2번 뒤에 LLM 추출(3회)을 실행해 제안서 초안까지 만든다.

사용:
    python -m auto_ontology.pipeline
    python -m auto_ontology.pipeline --with-llm
"""

import argparse
import sys

import yaml

from auto_ontology import skill_intake
from ontology import certify, lineage, registry, regression, skill_refs, store

PROJECT_DIR = skill_intake.PROJECT_DIR


def proposal_gate(proposal: dict, active: str) -> dict:
    """제안서 하나가 배포까지 가려면 무엇이 남았는지 본다."""
    todo = []
    if not proposal.get("to_version"):
        return {"stage": "초안", "todo": ["검토한 사람이 무엇을 바꿀지(changes) 정한다"]}
    if proposal["from_version"] != active:
        if proposal["to_version"] == active:
            return {"stage": "배포됨", "todo": []}
        return {"stage": "지난 제안", "todo": [f"{proposal['from_version']} 기준의 제안이다. 운영 버전은 {active}"]}
    extra = registry.undeclared(proposal, registry.diff(proposal["from_version"], proposal["to_version"]))
    if extra:
        todo.append(f"제안서에 없는 변경 {len(extra)}개")
    report = regression.compare(proposal["from_version"], proposal["to_version"], proposal.get("expected_changes", []))
    if report["unexpected"]:
        todo.append(f"예고하지 않은 변화 {len(report['unexpected'])}건")
    if report["cases"] and not proposal.get("ground_truth_decision"):
        todo.append("평가 사례 " + ", ".join(item["id"][5:] for item in report["cases"]) + "의 기대 결과를 어떻게 할지 정한다")
    todo += [f"질문: {question}" for question in proposal.get("questions", [])]
    if proposal["status"] != "approved":
        todo.append(f"승인 (지금 상태 {proposal['status']})")
    return {"stage": "배포 가능" if not todo else "대기", "todo": todo,
            "changed": len(report["changed"]), "scenarios": report["total"]}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="온톨로지와 Skill의 관리 점검")
    parser.add_argument("--with-llm", action="store_true", help="새 Skill에 LLM 추출을 실행해 제안서 초안을 만든다")
    args = parser.parse_args()
    people: list[str] = []      # 사람이 할 일

    scan = skill_intake.scan()
    fresh = sorted(set(scan["new"]) | set(scan["changed"]) | set(scan["no_ontology"]))
    print(f"1. Skill 변화: 새 Skill {len(scan['new'])}개, 바뀐 Skill {len(scan['changed'])}개, "
          f"온톨로지를 참조하지 않는 Skill {len(scan['no_ontology'])}개")
    for name in fresh:
        print(f"   {name}" + (f"  (바뀐 파일 {', '.join(scan['changed'][name])})" if name in scan["changed"] else ""))

    print("2. 새 Skill 분석")
    for name in fresh:
        result = skill_intake.compare(PROJECT_DIR / name)
        bypass = [call["call"] for call in result["calls"] if call.get("bypasses_action")]
        print(f"   {name}: 읽는 컬럼 {result['columns_read']}개 가운데 정의에 있는 것 {len(result['mapped'])}개, "
              f"직접 적은 상태값 {len(result['state_literals'])}개, 행위를 거치지 않는 호출 {len(bypass)}개, "
              f"숫자 상수 {len(result['constants'])}개")
        if not result["declares_ontology"] or bypass or result["state_literals"]:
            people.append(f"{name}: 제안서 초안을 만들고 Skill을 고친다 (python -m auto_ontology.skill_intake)")
        if args.with_llm:
            import os
            from dotenv import load_dotenv
            from openai import OpenAI

            load_dotenv()
            client, model = OpenAI(timeout=180), os.environ["OPENAI_MODEL"]
            runs = [skill_intake.extract_once(client, model, PROJECT_DIR / name) for _ in range(3)]
            print(f"   LLM 추출 3회: 문장 {[len(run['statements']) for run in runs]}개")
    if not fresh:
        print("   없음")

    rows = skill_refs.review()
    print(f"3. Skill 재검토: 기준 버전이 뒤처진 Skill {len(rows)}개")
    for row in rows:
        print(f"   {row['skill']}: {row['advice']}")
        people.append(f"{row['skill']}: {row['advice']}")

    dependencies, calls = lineage.action_dependencies(), lineage.script_calls()
    gaps = {name: lineage.users(name, dependencies, calls) for name, kind in skill_refs.known_ids().items()
            if kind in ("metric", "action", "rule_table")}
    gaps = {name: row for name, row in gaps.items() if row["declared_only"] or row["undeclared"]}
    print(f"4. 선언과 실제: 어긋나는 정의 {len(gaps)}개")
    for name, row in gaps.items():
        print(f"   {name}: 부르지만 적지 않음 {', '.join(row['undeclared']) or '-'}, "
              f"적었지만 부르지 않음 {', '.join(row['declared_only']) or '-'}")
    if gaps:
        people.append(f"Skill의 참조가 실제 호출과 다른 정의 {len(gaps)}개: {', '.join(gaps)} (python -m ontology.lineage --all)")

    data = registry.load()
    print("5. 제안서")
    for path in sorted(registry.PROPOSALS_DIR.glob("CP-*.yaml")):
        proposal = yaml.safe_load(path.read_text(encoding="utf-8"))
        gate = proposal_gate(proposal, data["active"])
        print(f"   {proposal['id']}  {gate['stage']:<6}{proposal['title']}")
        for item in gate["todo"]:
            print(f"            남은 일: {item}")
        if gate["stage"] in ("대기", "초안"):
            people.append(f"{proposal['id']}: {gate['todo'][0]}" + (f" 외 {len(gate['todo']) - 1}건" if len(gate["todo"]) > 1 else ""))

    changed = registry.drift(data)
    print(f"6. 운영 버전: {data['active']} (운영 파일과 보관본 {'같음' if not changed else '다름 ' + str(changed)})")
    if changed:
        people.append("운영 파일이 보관본과 다르다. 제안서 없이 고친 곳을 찾는다")

    result = certify.status()
    stale = [record for record in result["records"] if record["state"] != "유효"]
    print(f"7. 인증: 정의 {result['total']}개 가운데 유효 {result['valid']}개, 다시 볼 인증 {len(stale)}개")
    for record in stale:
        people.append(f"{record['id']}의 인증을 다시 확인한다 ({record['state']})")

    print(f"\n사람이 할 일 {len(people)}건 (온톨로지 {store.ontology().version})")
    for item in people:
        print(f"  - {item}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
