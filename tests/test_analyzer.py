import pytest

from src import analyzer


class TestRRRatio:
    def test_basic_3_to_1(self):
        # risk=5, reward=15 → 3.0
        assert analyzer.calculate_rr_ratio(100, 95, 115) == 3.0

    def test_rounding_to_2_decimals(self):
        # risk=3, reward=10 → 3.333... → 3.33
        assert analyzer.calculate_rr_ratio(100, 97, 110) == 3.33

    def test_raises_when_stop_ge_buy(self):
        with pytest.raises(ValueError, match="손절가"):
            analyzer.calculate_rr_ratio(100, 100, 115)
        with pytest.raises(ValueError):
            analyzer.calculate_rr_ratio(100, 105, 115)

    def test_raises_when_target_le_buy(self):
        with pytest.raises(ValueError, match="1차 목표가"):
            analyzer.calculate_rr_ratio(100, 95, 100)
        with pytest.raises(ValueError):
            analyzer.calculate_rr_ratio(100, 95, 90)


class TestProximity:
    def test_above_target(self):
        assert analyzer.calculate_proximity(105, 100) == 5.0

    def test_below_target(self):
        assert analyzer.calculate_proximity(95, 100) == -5.0

    def test_exact(self):
        assert analyzer.calculate_proximity(100, 100) == 0.0

    def test_raises_on_zero_target(self):
        with pytest.raises(ValueError):
            analyzer.calculate_proximity(100, 0)


class TestProximityLevel:
    @pytest.mark.parametrize(
        "pct,level",
        [
            (0.0, "RED"),
            (0.5, "RED"),
            (-1.0, "RED"),
            (1.5, "ORANGE"),
            (-3.0, "ORANGE"),
            (3.5, "YELLOW"),
            (5.0, "YELLOW"),
            (-5.0, "YELLOW"),
            (5.5, "GRAY"),
            (10.0, "GRAY"),
            (-12.3, "GRAY"),
        ],
    )
    def test_classify(self, pct, level):
        assert analyzer.classify_proximity_level(pct) == level


class TestRRGate:
    def test_meets(self):
        assert analyzer.meets_rr_gate(3.0) is True
        assert analyzer.meets_rr_gate(3.5) is True
        assert analyzer.meets_rr_gate(10.0) is True

    def test_fails(self):
        assert analyzer.meets_rr_gate(2.99) is False
        assert analyzer.meets_rr_gate(1.0) is False
        assert analyzer.meets_rr_gate(0.5) is False
