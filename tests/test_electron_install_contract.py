from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SETUP = (ROOT / "publish" / "setup.ps1").read_text(encoding="utf-8")
INSTALL = (ROOT / "publish" / "install.ps1").read_text(encoding="utf-8")
UNINSTALL = (ROOT / "publish" / "uninstall.ps1").read_text(encoding="utf-8")
PACK = (ROOT / "publish" / "make-install-zip.ps1").read_text(encoding="utf-8")
ELECTRON_LAUNCHER = (ROOT / "electron" / "teams-viewer-electron.bat").read_text(
    encoding="utf-8"
)


def test_one_click_installs_and_shortcuts_electron():
    assert "Install-NodeLts" in SETUP
    assert "npm.cmd ci --include=dev --no-audit --no-fund" in SETUP
    assert "package-lock.json" in SETUP
    assert "$shortcut.TargetPath = $ElectronExe" in SETUP
    assert "$shortcut.Arguments = \"`\"$ElectronDir`\"\"" in SETUP
    assert "Install-Frida" in INSTALL
    assert "Database key capture" in INSTALL


def test_electron_launcher_passes_app_path_without_trailing_backslash():
    assert 'start "" "%ELECTRON_EXE%" "%~dp0."' in ELECTRON_LAUNCHER
    assert 'start "" "%ELECTRON_EXE%" "%~dp0"' not in ELECTRON_LAUNCHER


def test_uninstall_requires_explicit_data_opt_in():
    assert "[switch]$DeleteData" in UNINSTALL
    opt_in = UNINSTALL.index("if ($DeleteData)")
    data_delete = UNINSTALL.index("Remove-Item -LiteralPath $WorkDir -Recurse -Force")
    preserve = UNINSTALL.index("[PRESERVED]")
    assert opt_in < data_delete < preserve
    assert "teams-archive.db" in UNINSTALL
    assert "dbkey.secret" in UNINSTALL
    assert "work/backup data" in UNINSTALL


def test_install_zip_is_whitelisted_and_rejects_sensitive_entries():
    assert "$electronFiles" in PACK
    assert "node_modules" in PACK
    assert "dbkey\\.secret" in PACK
    assert "secrets|keys|thumbs" in PACK
    assert "\\.(key|sqlcipher-key)" in PACK
    assert "\\.env" in PACK
    assert "(token|cookie|session)" in PACK
    assert "Test-SqliteHeader" in PACK
    assert "git -C $RepoRoot ls-files" in PACK
    assert "Copy-WhiteListedFile" in PACK


def test_electron_install_js_fallback_when_npm_skips_install_scripts():
    """1.4.2: npm(Node 26+) allowScripts 가 electron postinstall 을 건너뛰어도 install.js 를 직접 실행한다."""
    assert "node_modules\\electron\\install.js" in SETUP
    assert "& $script:NodeExe $electronInstallJs" in SETUP
    assert SETUP.index("npm ci failed") < SETUP.index("$electronInstallJs")


def test_electron_direct_download_fallback_and_log_names():
    """1.4.3: install.js 가 실행 파일을 받지 못하면 GitHub zip 을 SHA256 검증 후 직접 푼다. 로그 파일명은 형식 문자 밖에 둔다."""
    assert "function Install-ElectronBinaryDirect" in SETUP
    assert "SHASUMS256.txt" in SETUP and "Expand-Archive -LiteralPath $zip" in SETUP
    assert SETUP.index("$electronInstallJs 2>&1") < SETUP.index("Install-ElectronBinaryDirect (Split-Path")
    install = (ROOT / "publish" / "install.ps1").read_text(encoding="utf-8-sig")
    assert "Get-Date -Format 'install-" not in install and "Get-Date -Format 'setup-" not in install
    assert "('install-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')" in install


def test_installer_prefers_latest_github_release_package():
    """1.4.3: install.bat 은 GitHub 최신 릴리스가 더 새로우면 그 설치 zip 을 받아 대신 설치한다."""
    select = (ROOT / "publish" / "install-select.ps1").read_text(encoding="utf-8-sig")
    assert "[switch]$NoSelfUpdate" in select
    assert "api.github.com/repos/lisyoen/teams-record/releases/latest" in select
    assert 'teams-record-v$latest-install.zip' in select
    assert select.index("Invoke-LatestPackageInstall") < select.index("$ViewerInstaller $viewerArgs")
