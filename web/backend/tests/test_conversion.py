import pytest

from app.conversion import convert, level_mm, litres_per_mm, total_capacity_l, volume_l


def test_capacity_and_litres_per_mm():
    assert total_capacity_l(4, 2000) == 8000
    assert litres_per_mm(4, 2000, 1300) == pytest.approx(8000 / 1300)


def test_level_formula():
    # full: the sensor sees exactly the gap
    assert level_mm(60, 1300, 60) == 1300
    # empty: gap + height
    assert level_mm(1360, 1300, 60) == 0
    # half
    assert level_mm(710, 1300, 60) == 650


def test_level_is_clipped():
    assert level_mm(10, 1300, 60) == 1300       # closer than the gap (splash / overfill)
    assert level_mm(4000, 1300, 60) == 0        # further than the bottom


def test_volume():
    lpm = litres_per_mm(2, 1500, 1250)
    assert volume_l(1250, lpm) == pytest.approx(3000)
    lvl, vol = convert(685, 1250, 60, lpm)      # 60 + 1250 - 685 = 625 mm = half
    assert lvl == 625 and vol == pytest.approx(1500)


def test_db_computed_columns(factory, db):
    u = factory.user()
    g = factory.group(factory.household(u), n_tanks=3, cap=1000, height=1100, gap=50)
    assert g.total_capacity_l == 3000
    assert g.litres_per_mm == pytest.approx(3000 / 1100)
