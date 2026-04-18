"""config/config.yaml 로더. 모든 운영 값은 여기서 읽는다."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "config.yaml"


@lru_cache(maxsize=1)
def load() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(f"config 파일이 없습니다: {CONFIG_PATH}")
    with open(CONFIG_PATH, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"config.yaml 루트가 dict 가 아닙니다: {type(data)}")
    return data


def get(path: str, default: Any = None) -> Any:
    """dot-path 조회. 예: get('proximity.red_pct')"""
    node: Any = load()
    for part in path.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return default
    return node


def reload() -> None:
    """테스트/수동 편집 후 재로드용."""
    load.cache_clear()
