[CmdletBinding()]
param(
    [string]$InstallRoot,
    [string]$CliInstallDir,
    [switch]$RemoveData,
    [switch]$KeepData,
    [switch]$NoPopup,
    [switch]$Elevated
)
# Removes both components that install-select.ps1 installs: Teams Viewer (publish\uninstall.ps1)
# and the CLI (lite\setup\lite-uninstall.ps1). Data (archive + DB key) is preserved by default.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
Add-Type -AssemblyName System.Windows.Forms

$RepoRoot = Split-Path -Parent $PSScriptRoot
$ViewerUninstaller = Join-Path $PSScriptRoot 'uninstall.ps1'
$CliUninstaller = Join-Path $RepoRoot 'lite\setup\lite-uninstall.ps1'
if (-not $CliInstallDir) { $CliInstallDir = Join-Path $env:LOCALAPPDATA 'teams-record-lite' }

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]::new($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# 1) 데이터 삭제 여부 결정 (기본: 프로그램만 제거, 대화 아카이브와 DB 키는 보존)
$removeData = $false
if ($RemoveData) { $removeData = $true }
elseif ($KeepData) { $removeData = $false }
elseif (-not $NoPopup) {
    $answer = [System.Windows.Forms.MessageBox]::Show(
        "Teams Record 를 제거합니다.`r`n`r`n보관된 대화 아카이브와 DB 키도 함께 삭제할까요?`r`n`r`n예: 모두 삭제`r`n아니오: 대화 아카이브와 DB 키는 남기고 프로그램만 삭제`r`n취소: 제거하지 않음",
        'Teams Record 제거',
        [System.Windows.Forms.MessageBoxButtons]::YesNoCancel,
        [System.Windows.Forms.MessageBoxIcon]::Question).ToString()
    if ($answer -eq 'Cancel') { Write-Host '제거를 취소했습니다. 변경된 항목이 없습니다.'; exit 10 }
    $removeData = ($answer -eq 'Yes')
}

# 2) 관리자 승격 (예약 작업 삭제 등은 관리자 권한 필요). 결정값을 넘겨 재질문을 막는다.
if (-not $Elevated -and -not (Test-Admin)) {
    $a = @('-NoProfile','-ExecutionPolicy','Bypass','-File',"`"$PSCommandPath`"",'-Elevated')
    if ($InstallRoot) { $a += @('-InstallRoot',"`"$InstallRoot`"") }
    if ($CliInstallDir) { $a += @('-CliInstallDir',"`"$CliInstallDir`"") }
    $a += $(if ($removeData) { '-RemoveData' } else { '-KeepData' })
    if ($NoPopup) { $a += '-NoPopup' }
    $p = Start-Process powershell.exe -ArgumentList $a -Verb RunAs -Wait -PassThru
    exit $p.ExitCode
}

function Invoke-Uninstaller([string]$Script, [string[]]$ScriptArgs) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Script @ScriptArgs | Out-Host
    return [int]$LASTEXITCODE
}

# 3) CLI 제거 (설치되어 있을 때만)
if (Test-Path -LiteralPath (Join-Path $CliInstallDir 'teams-record-lite.bat')) {
    Write-Host '[제거] 명령줄 도구(CLI)'
    $cliArgs = @('-InstallDir', $CliInstallDir, '-NoPopup')
    $cliArgs += $(if ($removeData) { '-RemoveData' } else { '-KeepData' })
    [void](Invoke-Uninstaller $CliUninstaller $cliArgs)
} else {
    Write-Host '[건너뜀] 설치된 명령줄 도구(CLI)가 없습니다.'
}

# 4) Teams Viewer 제거
Write-Host '[제거] Teams Viewer'
$viewerArgs = @()
if ($InstallRoot) { $viewerArgs += @('-InstallRoot', $InstallRoot) }
if ($removeData) { $viewerArgs += '-DeleteData' }
$viewerExit = Invoke-Uninstaller $ViewerUninstaller $viewerArgs

$msg = if ($removeData) {
    'Teams Record 를 모두 제거했습니다(대화 아카이브와 DB 키 포함).'
} else {
    "Teams Record 프로그램을 제거했습니다.`r`n대화 아카이브와 DB 키는 남겨 두었습니다. 다시 설치하면 그대로 사용됩니다."
}
Write-Host $msg
if (-not $NoPopup) {
    [void][System.Windows.Forms.MessageBox]::Show($msg, 'Teams Record 제거 완료',
        [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Information)
}
exit $viewerExit
