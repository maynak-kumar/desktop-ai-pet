from unittest.mock import Mock
from types import SimpleNamespace as NS
import http.client
import pytest
pytest.skip("Legacy auto-voice backend removed in v4.0.0", allow_module_level=True)
from src import auto_voice as av, main
from src.config import AppSettings, save_settings, load_settings


@pytest.mark.parametrize('up,down',[(128,5000),(1200,512),(499,699)])
def test_recovery(up,down):
    policy=av.AutoVoice()
    policy.record(up,down)
    assert policy.low
    policy.record(800,1500)
    policy.record(600,900)
    policy.record(900,2000)
    assert policy.low
    policy.record(800,1200)
    assert not policy.low


def test_speed_probe(monkeypatch):
    c=Mock()
    monkeypatch.setattr(http.client,'HTTPSConnection',lambda *a,**kw:c)
    ticks=iter([0,.5,1,1.1,2,2.6,3,3.35])
    monkeypatch.setattr(av,'time',NS(monotonic=lambda:next(ticks)))
    c.getresponse.side_effect=[NS(status=200,read=lambda _,n=n:bytes(n)) for n in (1,1,0,16384)]
    up,down=av.measure()
    assert (up,down)==pytest.approx((262.144,524.288))
    assert len(c.request.call_args_list[2].kwargs['body'])==16384
    c.close.assert_called_once()


def test_auto_settings(tmp_path):
    app=main.QApplication.instance() or main.QApplication([])
    dlg=main.SettingsDialog(AppSettings())
    try:
        assert dlg.auto_data.isChecked()
        dlg.fallback.setChecked(True)
        assert not dlg.auto_data.isChecked()
        dlg.auto_data.setChecked(True)
        save_settings(dlg.build_updated_settings(),tmp_path)
        s=load_settings(tmp_path)
        assert s.auto_voice_data and not s.prefer_fallback_voice and s.full_duplex
    finally:
        dlg.close()


def test_handoff_guards(monkeypatch):
    app=main.QApplication.instance() or main.QApplication([])
    monkeypatch.setattr(main,'load_settings',lambda:AppSettings(api_key='dummy'))
    monkeypatch.setattr(main,'save_settings',lambda *_:None)
    owner=main.DesktopPetApp(app)
    owner.live.start_session=Mock()
    owner.fallback.start_turn=Mock()
    try:
        owner.speed.record(150,2000)
        owner.toggle_voice()
        owner.fallback.start_turn.assert_called_once()
        owner.speed.record(1200,2000)
        owner.speed.record(1200,2000)
        owner.voice_state('switch')
        owner._resume_voice()
        owner.live.start_session.assert_called_once()
        owner.voice_state('switch')
        owner.toggle_voice()
        owner._resume_voice()
        assert not owner._voice_requested
        owner._locked=True
        owner.voice_state('switch')
        owner._resume_voice()
        owner.live.start_session.assert_called_once()
    finally:
        owner.shutdown()
