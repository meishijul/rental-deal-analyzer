import pytest

from deal_analyzer.rent import RentError, estimate_rent, hud_rents


def test_data_matches_hud_workbook():
    # Copied by hand from HUD's FY2027 workbook.
    assert hud_rents()["84106"] == (1140, 1320, 1580, 2100, 2400)
    assert hud_rents()["84092"] == (1670, 1870, 2240, 2980, 3410)
    assert all(list(rents) == sorted(rents) for rents in hud_rents().values())


def test_house():
    estimate = estimate_rent("84106", 3)
    assert (estimate.low, estimate.middle, estimate.high) == pytest.approx((1890, 2100, 2310))


def test_duplex_adds_up_both_units():
    estimate = estimate_rent("84115", 4, units=2)
    assert estimate.middle == 2 * 1580
    assert "2 units" in estimate.notes[1]


def test_five_bedrooms_adds_fifteen_percent():
    assert estimate_rent("84106", 5).middle == pytest.approx(2400 * 1.15)


def test_zip_plus_four():
    assert estimate_rent("84106-1234", 2).middle == 1580


@pytest.mark.parametrize(
    "args", [(None, 3), ("84106", None), ("90210", 3), ("84106", 5, 2), ("84106", 2.5)]
)
def test_not_enough_information(args):
    with pytest.raises(RentError):
        estimate_rent(*args)
