@echo off
setlocal
title teams-record uninstaller
REM Removes Teams Viewer and the CLI. Keeps conversation archive and DB key unless you choose to delete them.
REM Options: -RemoveData ^| -KeepData ^| -NoPopup ^| -InstallRoot ... ^| -CliInstallDir ...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0publish\uninstall-select.ps1" %*
set "UNINSTALL_EXIT=%ERRORLEVEL%"
if not "%UNINSTALL_EXIT%"=="0" if not "%UNINSTALL_EXIT%"=="10" (
  echo.
  echo Uninstall did not complete. See the window above.
  pause
)
exit /b %UNINSTALL_EXIT%
