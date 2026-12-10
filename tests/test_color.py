import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import msi_center_linux.color as color_module
from msi_center_linux.color import ColorController, parse_vcp

VCP_SAMPLE = (
    "VCP code 0x10 (Brightness                    ): "
    "current value =   50, max value =  100\n"
)


def test_parse_vcp():
    v = parse_vcp(VCP_SAMPLE)
    assert v == {"code": "0x10", "name": "Brightness", "cur": 50, "max": 100}
    assert parse_vcp("") is None
    assert parse_vcp("garbage") is None


def test_ddcutil_detect_is_cached(monkeypatch):
    calls = []

    def fake_run(cmd, timeout=5):
        calls.append(cmd)
        return "Display 1:\n  I2C bus: /dev/i2c-14\n  Model: DELL SE2425HG\n"

    monkeypatch.setattr(color_module, "_run", fake_run)
    monkeypatch.setattr(color_module.shutil, "which",
                        lambda name: "/usr/bin/ddcutil" if name == "ddcutil" else None)
    cc = ColorController()
    first = cc.ddcutil_detect()
    second = cc.ddcutil_detect()
    assert len(calls) == 1, "second detect within TTL must hit the cache"
    assert first[0]["model"] == "DELL SE2425HG"
    assert second == first
    # force bypasses the cache
    cc.ddcutil_detect(force=True)
    assert len(calls) == 2


def test_ddc_summary_reads_vcp(monkeypatch):
    def fake_run(cmd, timeout=5):
        if cmd[1:2] == ["detect"] or "detect" in cmd:
            return "Display 1:\n  Model: DELL SE2425HG\n  Mfg id: DEL\n"
        if "getvcp" in cmd:
            return VCP_SAMPLE
        return None

    monkeypatch.setattr(color_module, "_run", fake_run)
    monkeypatch.setattr(color_module.shutil, "which",
                        lambda name: "/usr/bin/ddcutil" if name == "ddcutil" else None)
    cc = ColorController()
    summary = cc.ddc_summary()
    assert summary[0]["model"] == "DELL SE2425HG"
    assert summary[0]["brightness"]["cur"] == 50
    assert summary[0]["contrast"]["cur"] == 50  # same sample reused


def test_ddc_set_brightness_scales_to_max(monkeypatch):
    written = []

    def fake_run(cmd, timeout=5):
        if "getvcp" in cmd:
            return VCP_SAMPLE  # max 100
        return None

    monkeypatch.setattr(color_module, "_run", fake_run)
    monkeypatch.setattr(color_module.shutil, "which",
                        lambda name: "/usr/bin/ddcutil" if name == "ddcutil" else None)
    cc = ColorController()
    monkeypatch.setattr(cc, "ddcutil_set",
                        lambda d, f, v: written.append((d, f, v)) or (True, "ok"))
    ok, _ = cc.ddc_set_brightness(1, 60)
    assert ok and written == [(1, "10", 60)]
    # clamped
    cc.ddc_set_brightness(1, 500)
    assert written[-1][2] == 100
