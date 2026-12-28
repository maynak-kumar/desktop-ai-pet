"""Wi-Fi and Bluetooth report what Windows really did."""
import pytest

from src import quick_controls as controls


@pytest.fixture
def windows(monkeypatch):
    """A fake radio. `answers` maps a wanted state to (exit code, output)."""
    answers = {"Status": (0, "On"), "Off": (0, "Off"), "On": (0, "On")}
    ran, failures = [], []

    def powershell(script, timeout=12.0):
        wanted = next((s for s in ("Off", "On") if f"RadioState]::{s})" in script), "Status")
        ran.append(wanted)
        return (*answers[wanted], "")

    class InstantTimer:
        def __init__(self, _delay, call):
            self.start = call

    monkeypatch.setattr(controls.sys, "platform", "win32")
    monkeypatch.setattr(controls, "_run_powershell", powershell)
    monkeypatch.setattr(controls.threading, "Timer", InstantTimer)
    monkeypatch.setattr(controls, "on_delayed_failure", failures.append)
    return answers, ran, failures


def test_wifi_off_is_checked_first_then_done(windows):
    _answers, ran, failures = windows
    result = controls.control_wifi("off")
    assert result["ok"] and result["state"] == "turning_off"
    assert ran == ["Status", "Off"] and not failures


def test_wifi_off_without_an_adapter_is_an_error(windows):
    answers, ran, _failures = windows
    answers["Status"] = (2, "NOT_FOUND")
    result = controls.control_wifi("off")
    assert not result["ok"] and "adapter" in result["error"]
    assert ran == ["Status"]


def test_wifi_already_off_is_left_alone(windows):
    answers, ran, _failures = windows
    answers["Status"] = (0, "Off")
    assert controls.control_wifi("off")["state"] == "off"
    assert ran == ["Status"]


def test_user_is_told_when_the_delayed_switch_fails(windows):
    answers, _ran, failures = windows
    answers["Off"] = (3, "DENIED")
    controls.control_wifi("off")
    assert failures == ["Could not turn WiFi off. Windows did not allow changing WiFi."]


@pytest.mark.parametrize("switch", [controls.control_bluetooth, controls.control_wifi])
def test_refusal_by_windows_is_an_error(windows, switch):
    answers, _ran, _failures = windows
    answers["On"] = (3, "DENIED")
    assert not switch("on")["ok"]


def test_script_reads_the_answer_from_windows():
    script = controls._winrt_radio_script("WiFi", "Off")
    assert "-ne 'Allowed'" in script and "exit 3" in script
