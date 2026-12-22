"""온톨로지 버전 등록부 (v5.0).

정의 파일(domain.yaml, rules.yaml, metrics/)의 버전별 보관본을 ontology/releases/<버전>/에 두고,
어느 버전이 운영 중인지와 배포·되돌림의 이력을 ontology/registry.yaml에 적는다.

    status                     운영 중인 버전, 운영 파일이 보관본과 같은지
    diff A B                   두 버전의 정의에서 달라진 항목
    deploy VERSION ...         회귀 검사와 승인 기록을 확인한 뒤 운영 파일을 그 버전으로 바꾼다
    rollback VERSION ...       운영 파일을 앞선 버전의 보관본으로 되돌린다

배포는 승인자 이름 없이는 실행되지 않는다. 온토상사는 가상 기업이므로 이 저장소의 승인 기록은
모두 저자가 실습을 위해 적은 것이며 현업 책임자의 승인이 아니다.

사용:
    python -m ontology.registry status
    python -m ontology.registry diff 1.0 1.1
    python -m ontology.registry deploy 1.1 --proposal CP-0001 --approved-by "저자(실습)"
    python -m ontology.registry rollback 1.0 --by "저자(실습)" --reason "되돌림 연습"
"""

import argparse
import hashlib
import shutil
import sys

import yaml

from business_system import db
from ontology import paths

REGISTRY_PATH = paths.ONTOLOGY_DIR / "registry.yaml"
PROPOSALS_DIR = paths.ONTOLOGY_DIR / "proposals"
HEADER = """# 온톨로지 버전 등록부 (v5.0). python -m ontology.registry 가 읽고 쓴다.
# approved_by와 by는 저자가 실습을 위해 적은 값이다. 현업 책임자의 승인이 아니다.
# 시각은 업무 시각(BUSINESS_NOW)이다.

"""


def digest(path) -> str:
    """파일 내용의 지문. 줄바꿈 차이는 무시한다."""
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def load() -> dict:
    return yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8"))


def save(registry: dict) -> None:
    REGISTRY_PATH.write_text(HEADER + yaml.safe_dump(registry, allow_unicode=True, sort_keys=False),
                             encoding="utf-8", newline="\n")


def release_digests(version: str) -> dict:
    return {name: digest(paths.release_dir(version) / name) for name in paths.FILES}


def active_digests() -> dict:
    return {name: digest(paths.active_path(name)) for name in paths.FILES}


def drift(registry: dict) -> list[str]:
    """운영 파일 가운데 운영 버전의 보관본과 내용이 다른 것."""
    kept = release_digests(registry["active"])
    return [name for name, value in active_digests().items() if value != kept[name]]


def load_proposal(proposal_id: str) -> dict:
    return yaml.safe_load((PROPOSALS_DIR / f"{proposal_id}.yaml").read_text(encoding="utf-8"))


# --- 두 버전의 차이 ----------------------------------------------------------

def flatten(value, prefix="") -> dict:
    """중첩된 정의를 '경로: 값'으로 편다. id가 있는 목록은 id를 경로로 쓴다."""
    if isinstance(value, dict):
        rows = {}
        for key, item in value.items():
            rows.update(flatten(item, f"{prefix}.{key}" if prefix else str(key)))
        return rows or {prefix: {}}
    if isinstance(value, list) and value and all(isinstance(item, dict) and "id" in item for item in value):
        rows = {}
        for item in value:
            rows.update(flatten(item, f"{prefix}[{item['id']}]"))
        return rows
    return {prefix: value}


def diff(old: str, new: str) -> list[dict]:
    rows = []
    for name in paths.FILES:
        before = flatten(yaml.safe_load((paths.release_dir(old) / name).read_text(encoding="utf-8")))
        after = flatten(yaml.safe_load((paths.release_dir(new) / name).read_text(encoding="utf-8")))
        for path in sorted(set(before) | set(after)):
            if before.get(path) != after.get(path):
                change = "추가" if path not in before else "삭제" if path not in after else "변경"
                rows.append({"file": name, "path": path, "change": change,
                             "before": before.get(path), "after": after.get(path)})
    return rows


def undeclared(proposal: dict, rows: list[dict]) -> list[dict]:
    """제안서의 changes에 적지 않은 변경. 제안서와 실제 정의가 어긋나는지를 본다."""
    declared = [item["path"] for item in proposal.get("changes", [])]
    return [row for row in rows if not any(row["path"].startswith(path) for path in declared)]


# --- 배포와 되돌림 -----------------------------------------------------------

def _copy_to_active(version: str) -> None:
    for name in paths.FILES:
        shutil.copyfile(paths.release_dir(version) / name, paths.active_path(name))


def deploy(version: str, proposal_id: str, approved_by: str) -> dict:
    from ontology import regression

    registry = load()
    if drift(registry):
        raise SystemExit(f"운영 파일이 {registry['active']} 보관본과 다릅니다: {drift(registry)}. 먼저 원인을 확인하세요.")
    proposal = load_proposal(proposal_id)
    if proposal["status"] != "approved" or not proposal.get("approved_by"):
        raise SystemExit(f"{proposal_id}는 승인되지 않았습니다: status={proposal['status']}, "
                         f"approved_by={proposal.get('approved_by')}")
    if (proposal["from_version"], proposal["to_version"]) != (registry["active"], version):
        raise SystemExit(f"{proposal_id}는 {proposal['from_version']} → {proposal['to_version']}의 제안입니다.")
    extra = undeclared(proposal, diff(registry["active"], version))
    if extra:
        raise SystemExit("제안서에 없는 변경이 있습니다: " + ", ".join(row["path"] for row in extra))
    report = regression.compare(registry["active"], version, proposal.get("expected_changes", []))
    if report["unexpected"]:
        raise SystemExit(f"예상하지 않은 변화 {len(report['unexpected'])}건. python -m ontology.regression 으로 확인하세요.")
    if report["cases"] and not proposal.get("ground_truth_decision"):
        raise SystemExit("평가 사례의 기대 결과와 어긋납니다: " + ", ".join(item["id"][5:] for item in report["cases"])
                         + ". 기대 결과를 어떻게 할지 정한 기록(ground_truth_decision)이 제안서에 없습니다.")

    _copy_to_active(version)
    again = version in [item["version"] for item in registry["releases"]]
    if not again:
        registry["releases"].append({"version": version, "files": release_digests(version),
                                     "proposals": [proposal_id], "approved_by": approved_by,
                                     "deployed_at": db.now()})
    registry["history"].append({"at": db.now(), "action": "redeploy" if again else "deploy",
                                "from": registry["active"], "to": version,
                                "by": approved_by, "proposal": proposal_id,
                                "regression": {"scenarios": report["total"], "changed": len(report["changed"]),
                                               "unexpected": 0}})
    registry["active"] = version
    save(registry)
    return registry


def rollback(version: str, by: str, reason: str) -> dict:
    registry = load()
    if version not in [item["version"] for item in registry["releases"]]:
        raise SystemExit(f"배포된 적 없는 버전입니다: {version}")
    _copy_to_active(version)
    registry["history"].append({"at": db.now(), "action": "rollback", "from": registry["active"], "to": version,
                                "by": by, "reason": reason})
    registry["active"] = version
    save(registry)
    return registry


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="온톨로지 버전 등록부")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    sub = commands.add_parser("diff")
    sub.add_argument("old")
    sub.add_argument("new")
    sub.add_argument("--proposal", help="제안서의 changes와 대조한다")
    sub = commands.add_parser("deploy")
    sub.add_argument("version")
    sub.add_argument("--proposal", required=True)
    sub.add_argument("--approved-by", required=True)
    sub = commands.add_parser("rollback")
    sub.add_argument("version")
    sub.add_argument("--by", required=True)
    sub.add_argument("--reason", required=True)
    args = parser.parse_args()

    if args.command == "diff":
        rows = diff(args.old, args.new)
        extra = undeclared(load_proposal(args.proposal), rows) if args.proposal else []
        for row in rows:
            mark = "  (제안서에 없음)" if row in extra else ""
            print(f"{row['change']}  {row['file']}  {row['path']}{mark}")
            if row["change"] == "변경":
                print(f"      {row['before']!r} → {row['after']!r}")
        print(f"\n{args.old} → {args.new}: 달라진 항목 {len(rows)}개" +
              (f", 제안서에 없는 변경 {len(extra)}개" if args.proposal else ""))
        return 1 if extra else 0

    if args.command == "deploy":
        registry = deploy(args.version, args.proposal, args.approved_by)
    elif args.command == "rollback":
        registry = rollback(args.version, args.by, args.reason)
    else:
        registry = load()

    changed = drift(registry)
    print(f"운영 중인 버전: {registry['active']}")
    print(f"운영 파일과 보관본: {'같음' if not changed else '다름 ' + str(changed)}")
    for item in registry["releases"]:
        print(f"  {item['version']:<6}{item['deployed_at']}  제안 {', '.join(item['proposals']) or '-':<10}"
              f"승인 {item['approved_by']}")
    print("이력")
    for event in registry["history"]:
        detail = event.get("proposal") or event.get("reason") or ""
        print(f"  {event['at']}  {event['action']:<9}{event['from'] or '-'} → {event['to']}  {event['by']}  {detail}")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
