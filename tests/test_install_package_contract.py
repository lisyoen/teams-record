import ast
import importlib.util
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALL = (ROOT / "publish/install.ps1").read_text(encoding="utf-8")
SETUP = (ROOT / "publish/setup.ps1").read_text(encoding="utf-8")
BUILDER_PATH = ROOT / "publish/make_install_zip.py"

spec = importlib.util.spec_from_file_location("installer_builder", BUILDER_PATH)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

def test_root_installer_exists_and_uses_crlf():
    data = (ROOT / "install.bat").read_bytes()
    assert data.startswith(b"@echo off\r\n")
    assert b"\n" not in data.replace(b"\r\n", b"")
    assert b"publish\\install-select.ps1" in data
    assert b"if not \"%INSTALL_EXIT%\"==\"0\"" in data
    assert "Teams Record 설치 완료" in INSTALL
    assert "Teams Record 설치 실패" in INSTALL

def test_whitelist_contains_runtime_and_excludes_forbidden_paths(tmp_path, monkeypatch):
    required = {"install.bat", "VERSION", "viewer/update-check.bat", "electron/assets/icon.ico"}
    assert required <= set(builder.WHITELIST)
    assert not any(builder.FORBIDDEN.search(name) for name in builder.WHITELIST)

def test_install_root_detection_priority_contract():
    body = INSTALL[INSTALL.index("function Resolve-InstallRoot"):INSTALL.index("function Stop-ViewerProcesses")]
    ordered = ["if ($InstallRoot)", "$MarkerPath", "Get-TaskInstallRoot", "Get-ShortcutInstallRoot", "Get-DefaultInstallRoot"]
    positions = [body.index(token) for token in ordered]
    assert positions == sorted(positions)

def test_knox_is_always_restarted_from_finally():
    finally_body = INSTALL[INSTALL.index("} finally {"):]
    assert "Start-KnoxTeams" in finally_body
    assert INSTALL.index("Stop-KnoxTeams") < INSTALL.index("} finally {")

def test_existing_data_preservation_contract():
    assert "existing teams-archive.db preserved" in SETUP
    assert "-not (Test-Path -LiteralPath $destination)" in SETUP
    install_files = SETUP[SETUP.index("function Install-Files"):SETUP.index("function Notice-Key")]
    for name in ("teams-archive.db", "teams-decrypted.db", "dbkey.secret", "my_id.txt"):
        assert name not in install_files

def test_builder_is_valid_python_and_whitelist_unique():
    ast.parse(BUILDER_PATH.read_text(encoding="utf-8"))
    assert len(builder.WHITELIST) == len(set(builder.WHITELIST))

def test_dependency_install_does_not_hardcode_proxy_or_trusted_hosts():
    capture = (ROOT / "publish/capture-key.bat").read_text(encoding="utf-8")
    assert "--proxy" not in INSTALL + SETUP + capture
    assert "--trusted-host" not in INSTALL + SETUP + capture


def test_installer_always_installs_viewer_and_cli_without_question():
    select = (ROOT / "publish/install-select.ps1").read_bytes()
    assert select.startswith(b"\xef\xbb\xbf")
    text = select.decode("utf-8-sig")
    assert "YesNoCancel" not in text and "함께 설치할까요" not in text and "$Mode" not in text
    assert text.index("$ViewerInstaller $viewerArgs") < text.index("$CliInstaller $cliArgs")
    assert "-ArchivePath" in text  # viewer + CLI share one archive
    assert "'-NoPopup'" in text
    install = (ROOT / "publish/install.ps1").read_text(encoding="utf-8-sig")
    assert "[switch]$NoPopup" in install and "if ($NoPopup) { $args += '-NoPopup' }" in install
    setup = (ROOT / "publish/setup.ps1").read_text(encoding="utf-8-sig")
    assert "Teams Viewer.lnk" in setup  # desktop shortcut is always created
    names = set(builder.WHITELIST)
    for required in ("publish/install-select.ps1", "lite/app/trlite.py", "lite/setup/lite-install.ps1",
                     "lite/teams-record-lite.bat", "lite/uninstall.bat", "lite/README.md", "lite/AGENT.md",
                     "lite/setup/lite-uninstall.ps1"):
        assert required in names


def test_key_capture_is_nonfatal_and_capture_bat_deployed():
    """1.4.4: 키 캡처 실패가 설치를 중단하지 않고, capture-key.bat 이 WorkDir 에 배포된다."""
    install = (ROOT / "publish/install.ps1").read_text(encoding="utf-8-sig")
    assert "throw 'database key capture failed'" not in install
    assert "$script:KeyReady" in install and "$script:KeyPending" in install
    assert "if ($script:KeyReady) {" in install  # first refresh only when key is ready
    assert "key_spawn.log" in install            # surface the real reason
    setup = (ROOT / "publish/setup.ps1").read_text(encoding="utf-8-sig")
    assert "Name = 'capture-key.bat'" in setup and "Join-Path $WorkDir 'capture-key.bat'" in setup
    cap = (ROOT / "publish/capture-key.bat").read_text(encoding="utf-8-sig")
    assert "taskkill /IM KnoxTeams.exe /F" in cap  # avoid single-instance handoff


def test_existing_key_skips_frida_and_capture():
    """1.4.5: 키가 이미 있으면 frida 준비·캡처를 건너뛰고(재설치 보호), frida 는 stderr 로 중단되지 않는다."""
    install = (ROOT / "publish/install.ps1").read_text(encoding="utf-8-sig")
    # 4단계 맨 앞에서 무조건 Install-Frida 하던 줄이 사라지고, 키 없을 때만 try 안에서 호출
    assert "if (-not $SkipDeps) { Install-Frida }\n    $key" not in install
    i_key = install.index("elseif (Test-Path -LiteralPath $key) {")
    i_else = install.index("else {\n        # 1.4.5: frida")
    i_frida = install.index("if (-not $SkipDeps) { Install-Frida }")
    assert i_key < i_else < i_frida   # Install-Frida 는 '키 없음' else 블록 안
    # Install-Frida 가 stderr 를 삼키고 ErrorActionPreference 를 복원
    assert "$ErrorActionPreference = 'Continue'" in install
    assert "2>&1 | Out-Null" in install
    assert "$ErrorActionPreference = $prevEap" in install


def test_root_uninstall_bat_present_and_wired():
    """1.4.6: 설치 zip 최상위에 uninstall.bat 이 있고, viewer+CLI 를 모두 제거하며 데이터는 기본 보존."""
    assert "uninstall.bat" in builder.WHITELIST
    assert "publish/uninstall-select.ps1" in builder.WHITELIST
    bat = (ROOT / "uninstall.bat").read_text(encoding="utf-8", errors="ignore")
    assert "publish\\uninstall-select.ps1" in bat
    sel = (ROOT / "publish/uninstall-select.ps1").read_text(encoding="utf-8-sig")
    assert sel.startswith("[CmdletBinding()]")
    assert "lite\\setup\\lite-uninstall.ps1" in sel and "uninstall.ps1" in sel
    # 기본은 데이터 보존: -DeleteData 는 removeData 일 때만 붙는다
    assert "if ($removeData) { $viewerArgs += '-DeleteData' }" in sel
    assert sel.index("Invoke-Uninstaller $CliUninstaller") < sel.index("Invoke-Uninstaller $ViewerUninstaller")
