"""정의 파일의 위치를 정한다 (v5.0).

평소에는 운영 중인 정의를 읽는다.
    ontology/domain.yaml, ontology/metrics/, policies/rules.yaml

환경 변수 ONTOLOGY_RELEASE에 버전을 주면 그 버전의 보관본을 읽는다.
    ontology/releases/<버전>/domain.yaml, metrics/, rules.yaml

운영 중인 정의를 건드리지 않고 다른 버전으로 검사와 평가를 돌리기 위한 장치다.
"""

import os
from pathlib import Path

ONTOLOGY_DIR = Path(__file__).resolve().parent
PROJECT_DIR = ONTOLOGY_DIR.parent
RELEASES_DIR = ONTOLOGY_DIR / "releases"
FILES = ["domain.yaml", "rules.yaml", "metrics/available_stock.yaml"]


def release() -> str | None:
    return os.getenv("ONTOLOGY_RELEASE") or None


def release_dir(version: str) -> Path:
    return RELEASES_DIR / version


def ontology_dir() -> Path:
    """domain.yaml과 metrics/가 있는 폴더."""
    return release_dir(release()) if release() else ONTOLOGY_DIR


def domain_path() -> Path:
    return ontology_dir() / "domain.yaml"


def rules_path() -> Path:
    return release_dir(release()) / "rules.yaml" if release() else PROJECT_DIR / "policies" / "rules.yaml"


def active_path(name: str) -> Path:
    """보관본의 파일 이름에 해당하는 운영 파일."""
    return PROJECT_DIR / "policies" / "rules.yaml" if name == "rules.yaml" else ONTOLOGY_DIR / name
