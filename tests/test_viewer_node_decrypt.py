"""1.3.9: Viewer/Lite decrypt must use a bundled 32-bit node.exe, not KnoxTeams.exe.

Knox Teams 2.1.96.6+ disabled the ELECTRON_RUN_AS_NODE fuse, so KnoxTeams.exe starts
as the desktop app instead of running decrypt_export.js as Node. These guards keep the
node.exe path wired through refresh, packaging, install and update.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_refresh_bat_prefers_bundled_node_then_lite_then_knox():
    text = _read("viewer/refresh_archive.bat")
    assert 'set "NODEEXE=%WORK%\\node\\node.exe"' in text
    assert '%LOCALAPPDATA%\\teams-record-lite\\app\\node\\node.exe' in text
    # decrypt is launched via NODEEXE when present, KnoxTeams.exe only as fallback
    assert 'if exist "%NODEEXE%" ("%NODEEXE%" "%WORK%\\decrypt_export.js") else ("%KEXE%" "%WORK%\\decrypt_export.js")' in text


def test_install_zip_bundles_node_runtime():
    spec = importlib.util.spec_from_file_location("installer_builder", ROOT / "publish/make_install_zip.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    names = set(builder.WHITELIST)
    assert "publish/work/node/node.exe" in names
    assert "publish/work/node/NODE-VERSION.txt" in names
    assert not any(builder.FORBIDDEN.search(n) for n in ("publish/work/node/node.exe",
                                                         "publish/work/node/NODE-VERSION.txt"))


def test_setup_copies_node_into_workdir():
    text = _read("publish/setup.ps1")
    assert "'node\\node.exe'" in text and "'node\\NODE-VERSION.txt'" in text


def test_update_check_delivers_node_to_workdir():
    text = _read("viewer/update-check.bat")
    assert "%SRCWORK%\\node\\node.exe" in text
    assert "%WORKDIR%\\node\\node.exe" in text


def test_lite_zip_entries_include_node():
    spec = importlib.util.spec_from_file_location("lite_builder", ROOT / "lite/build_lite_zip.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert "app/node/node.exe" in builder.ENTRIES


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("PASS", name)
