"""آزمونِ دودِ نقاشی‌شدهٔ موتورِ اکشن (`gpu/action_fx.py`: ``dust``، ``blast``؛ `gpu/action_art`) و محو شدنِ پایینِ حریف (`action_engine.melt`)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
GPU = Path(__file__).resolve().parents[1] / "instai" / "gpu"
sys.path.insert(0, str(GPU))
import action_engine  # noqa: E402
import action_fx as fx  # noqa: E402


def _sky(v: float = 60.0):
    """قابِ یک‌دستِ کوچک."""
    return np.full((320, 180, 3), v, np.float32)


@pytest.mark.parametrize("name", ["smoke-round", "smoke-round2", "smoke-tall", "smoke-wisp", "smoke-burst", "smoke-burst2", "smoke-bank"])
def test_every_smoke_drawing_is_shipped(name):
    """آزمون: هر تودهٔ دود همراهِ برنامه هست، شفافیت دارد و لبه‌هایش خالی است."""
    p, n = fx.puff(name)
    assert p.shape[2] == 2 and p[..., 1].max() > 0.95 and p[0, 0, 1] < 0.05 and n.shape == p.shape[:2]


def test_dust_covers_the_ground_and_then_goes_away():
    """آزمون: گردوخاک پایینِ قاب را می‌گیرد، بالا را نه؛ پیش از شروع و بعد از پایان هیچ اثری نیست و قابِ ورودی دست نمی‌خورد."""
    a = _sky(); b = fx.dust(a, 0.5, 90, 300, 3, 14, 80, 60, 1.4, (200, 190, 185), (120, 100, 100), 30)
    moved = np.abs(b - a).max(axis=2) > 8
    assert moved[240:].mean() > 0.4 and moved[:100].mean() == 0 and float(a.min()) == float(a.max()) == 60.0
    assert fx.dust(a, -0.1, 90, 300, 3) is a and fx.dust(a, 9, 90, 300, 3) is a


def test_looping_smoke_never_ends_and_is_drawn_on_twelves():
    """آزمون: دودِ پیوسته در هر لحظه هست و مثلِ نقاشیِ دستی ۱۲ بار در ثانیه عوض می‌شود، نه در هر قاب."""
    a = _sky(); draw = lambda t: fx.dust(a, t, 90, 200, 5, 10, 60, 60, 1.9, loop=True)                               # noqa: E731
    assert (np.abs(draw(20.0) - a) > 8).any() and np.array_equal(draw(1.0), draw(1.0 + 1 / 24)) and not np.array_equal(draw(1.0), draw(1.0 + 1 / 12))


def test_the_blast_opens_and_dissolves():
    """آزمون: انفجار در یک‌پنجمِ ثانیه باز می‌شود و آخرش سوراخ‌سوراخ می‌رود."""
    a = _sky(); size = lambda t: float((np.abs(fx.blast(a, t, 90, 280, 200, 1.5) - a).max(axis=2) > 8).mean())         # noqa: E731
    assert size(0.0) < size(0.25) and size(1.45) < size(0.4) * 0.6 and fx.blast(a, 2.0, 90, 280, 200, 1.5) is a


def test_a_rival_cut_by_the_paper_melts_into_smoke():
    """آزمون: پایینِ نقاشیِ بریدهٔ حریف محو می‌شود و بالایش دست‌نخورده می‌ماند."""
    cel = np.zeros((400, 300, 4), np.float32); cel[40:360, 60:240] = 255; out = action_engine.melt(cel)
    assert out[350:360, 60:240, 3].mean() < 60 and np.array_equal(out[40:200], cel[40:200]) and cel[355, 100, 3] == 255
