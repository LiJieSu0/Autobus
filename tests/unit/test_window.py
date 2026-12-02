import pytest

from limbus_auto.platform.windows.window import check_supported, plan_fit


def test_exact_16_9_is_supported():
    assert check_supported(1920, 1080).ok


def test_rounding_error_within_half_percent_is_supported():
    assert check_supported(1921, 1080).ok
    assert check_supported(1280, 721).ok


def test_non_16_9_is_rejected():
    r = check_supported(2286, 1252)
    assert not r.ok and "not_16_9" in r.issues


def test_width_below_1280_is_rejected():
    r = check_supported(1264, 711)
    assert "too_narrow" in r.issues


def test_width_exactly_1280_is_supported():
    assert check_supported(1280, 720).ok


def test_minimized_is_rejected():
    r = check_supported(0, 0, minimized=True)
    assert not r.ok and "minimized" in r.issues


def test_zero_height_does_not_crash():
    assert not check_supported(1920, 0).ok


def test_plan_fit_keeps_width_and_computes_height():
    p = plan_fit(2286, 1252, 16, 39, 3000, 2000)
    assert (p.client_w, p.client_h, p.shrunk) == (2286, 1286, False)


def test_plan_fit_shrinks_when_exceeding_work_area():
    p = plan_fit(2286, 1252, 16, 39, 2286, 1300)
    assert p.shrunk
    assert p.client_w + 16 <= 2286 and p.client_h + 39 <= 1300
    assert p.client_w * 9 == p.client_h * 16


def test_plan_fit_height_limits_shrink():
    p = plan_fit(1920, 1080, 0, 100, 3000, 900)
    assert p.client_h <= 800 and p.client_w * 9 == p.client_h * 16


def test_plan_fit_invalid_keep():
    with pytest.raises(ValueError):
        plan_fit(1920, 1080, 0, 0, 3000, 3000, keep="x")
