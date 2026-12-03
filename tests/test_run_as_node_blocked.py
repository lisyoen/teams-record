"""1.3.7: KnoxTeams.exe 가 decrypt 스크립트를 Node 로 실행하지 않고 앱(Chromium)으로 뜬 경우 —
Chromium 로그에 가려진 원인을 보여 주고, 키 문제로 오인해 재캡처를 요구하지 않는다."""
import importlib.util
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_lite import trlite  # noqa: F401 (fixture)

CHROMIUM = ("[35180:1203/134910.075:ERROR:net\\disk_cache\\disk_cache.cc:284] Unable to create cache\n"
            "[35180:1203/134910.075:ERROR:gpu\\ipc\\host\\gpu_disk_cache.cc:737] Gpu Cache Creation failed: -2\n") * 3
SERVER_PATH = Path(__file__).parents[1] / "viewer" / "server.py"
SPEC = importlib.util.spec_from_file_location("teams_record_server_137", SERVER_PATH)
SERVER = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(SERVER)


def test_viewer_error_hides_chromium_noise_and_names_the_cause():
    stdout = "[1/3] snapshot live DB (+wal +shm)...\n[2/3] decrypt snapshot -> teams-decrypted.db...\n  ERROR: decrypt failed with exit code 1\n"
    err = SERVER.refresh_error(2, stdout, CHROMIUM, False)
    assert err.startswith(SERVER.RUN_AS_NODE_BLOCKED) and "exit 2: ERROR: decrypt failed with exit code 1" in err
    assert "disk_cache" not in err and "Gpu Cache" not in err


def test_viewer_error_without_chromium_keeps_plain_reason():
    err = SERVER.refresh_error(2, "  ERROR: dbkey.secret is missing.\n  Run publish\\capture-key.bat once\n", "", False)
    assert err == "exit 2: ERROR: dbkey.secret is missing."
    assert SERVER.refresh_error(0, "refresh done.", "", True) is None
    assert "미갱신" in SERVER.refresh_error(0, "refresh done.", "", False)


def _prep(trlite, monkeypatch):
    trlite.WORK.mkdir(parents=True, exist_ok=True)
    live = trlite.WORK / "live.db"; live.write_bytes(b"enc")
    monkeypatch.setattr(trlite, "find_live_db", lambda: live)
    monkeypatch.setattr(trlite, "find_knox_root", lambda c: trlite.WORK)
    trlite.KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    trlite.KEY_PATH.write_text("x'cur'", encoding="utf-8")
    trlite.remember_key("x'old'", "test")
    calls = []
    def fake_run(cmd, **kw):
        calls.append(cmd)
        return SimpleNamespace(returncode=2, stdout=b"", stderr=CHROMIUM.encode())
    monkeypatch.setattr(trlite.subprocess, "run", fake_run)
    return calls


def test_lite_refresh_stops_at_first_attempt_and_does_not_ask_for_a_new_key(trlite, monkeypatch, capsys):
    calls = _prep(trlite, monkeypatch)
    code = trlite.main(["refresh", "--no-update"])
    out = json.loads(capsys.readouterr().out)
    assert code == trlite.EXIT_REFRESH_FAILED and out["message"] == trlite.RUN_AS_NODE_BLOCKED
    assert "disk_cache" not in out.get("detail", "")
    assert len(calls) == 1                                  # 다른 키로 반복하지 않음
    state = trlite.load_state()
    assert state["last_refresh_needs_key"] is False and state["last_refresh_error_code"] == trlite.EXIT_REFRESH_FAILED


def test_lite_verify_key_reports_blocked_instead_of_stale_key(trlite, monkeypatch, capsys):
    _prep(trlite, monkeypatch)
    trlite.main(["verify-key"])
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and out["message"] == trlite.RUN_AS_NODE_BLOCKED
