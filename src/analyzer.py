"""R:R 비율, 근접도 계산, R:R 게이트 판정. 순수 함수 모듈."""
from __future__ import annotations

from src import config


def calculate_rr_ratio(buy_target: float, stop_loss: float, target_1: float) -> float:
    """R:R = (target_1 - buy_target) / (buy_target - stop_loss). 소수점 2자리.

    Raises:
        ValueError: buy_target <= stop_loss 이거나 target_1 <= buy_target 일 때.
    """
    risk = buy_target - stop_loss
    if risk <= 0:
        raise ValueError("매수 목표가는 손절가보다 커야 합니다.")
    reward = target_1 - buy_target
    if reward <= 0:
        raise ValueError("1차 목표가는 매수 목표가보다 커야 합니다.")
    return round(reward / risk, 2)


def calculate_proximity(current_price: float, buy_target: float) -> float:
    """(current - buy_target) / buy_target * 100. 양수=위, 음수=아래. 소수점 2자리."""
    if buy_target <= 0:
        raise ValueError("buy_target은 양수여야 합니다.")
    return round((current_price - buy_target) / buy_target * 100, 2)


def classify_proximity_level(proximity_pct: float) -> str:
    """근접도 절대값 기준 색상 등급. 기준값은 config.proximity 에서 로드."""
    abs_pct = abs(proximity_pct)
    red = float(config.get("proximity.red_pct", 1.0))
    orange = float(config.get("proximity.orange_pct", 3.0))
    yellow = float(config.get("proximity.yellow_pct", 5.0))
    if abs_pct <= red:
        return "RED"
    if abs_pct <= orange:
        return "ORANGE"
    if abs_pct <= yellow:
        return "YELLOW"
    return "GRAY"


def meets_rr_gate(rr_ratio: float) -> bool:
    """R:R 게이트 통과 여부. 기준값은 config.watchlist.rr_ratio_min."""
    minimum = float(config.get("watchlist.rr_ratio_min", 3.0))
    return rr_ratio >= minimum
