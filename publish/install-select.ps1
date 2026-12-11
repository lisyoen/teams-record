[CmdletBinding()]
param(
    [string]$DataBackup,
    [string]$InstallRoot,
    [string]$KnoxRoot,
    [string]$CliInstallDir,
    [switch]$SkipKeyCapture,
    [switch]$SkipDeps,
    [switch]$NoPopup,
    [switch]$NoSelfUpdate
)
# Always installs Teams Viewer (publish\install.ps1, desktop shortcut included)
# and then the CLI (lite\setup\lite-install.ps1) sharing the viewer archive and key.
# No installation-type question: the package can be installed unattended (e.g. by an agent).
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
Add-Type -AssemblyName System.Windows.Forms

$RepoRoot = Split-Path -Parent $PSScriptRoot
$ViewerInstaller = Join-Path $PSScriptRoot 'install.ps1'
$CliInstaller = Join-Path $RepoRoot 'lite\setup\lite-install.ps1'
$MarkerPath = Join-Path $env:USERPROFILE 'teams-record-work\install-root.txt'
if (-not $CliInstallDir) { $CliInstallDir = Join-Path $env:LOCALAPPDATA 'teams-record-lite' }
$CliLauncher = Join-Path $CliInstallDir 'teams-record-lite.bat'

function Show-Box([string]$Text, [string]$Caption, [string]$Icon) {
    if ($NoPopup) { return }
    [void][System.Windows.Forms.MessageBox]::Show($Text, $Caption,
        [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::$Icon)
}

function Invoke-Installer([string]$Script, [string[]]$ScriptArgs) {
    # 자식 출력은 화면으로만 보내고 종료 코드만 돌려준다(출력이 반환값에 섞이지 않게).
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Script @ScriptArgs | Out-Host
    return [int]$LASTEXITCODE
}

# 0) 1.4.3: GitHub Release 에 더 새 버전이 있으면 그 설치 패키지를 내려받아 대신 설치한다.
#    확인·다운로드가 실패하면 지금 패키지로 그대로 설치한다. 내려받은 패키지는 -NoSelfUpdate 로 실행해 반복을 막는다.
$ReleaseApi = 'https://api.github.com/repos/lisyoen/teams-record/releases/latest'

function Get-LocalPackageVersion {
    try { return [version]((Get-Content -LiteralPath (Join-Path $RepoRoot 'VERSION') -Raw).Trim()) } catch { return $null }
}

function Initialize-WebDefaults {
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}
    $proxy = [System.Net.WebRequest]::DefaultWebProxy
    if ($proxy) { $proxy.Credentials = [System.Net.CredentialCache]::DefaultCredentials }
}

function Invoke-LatestPackageInstall {
    if ($NoSelfUpdate) { return $null }
    $local = Get-LocalPackageVersion
    if (-not $local) { Write-Host '[건너뜀] 최신 버전 확인: 이 패키지의 VERSION 을 읽지 못했습니다.'; return $null }
    try {
        Initialize-WebDefaults
        Write-Host "[확인 중] GitHub 최신 버전 (현재 패키지 v$local)"
        $release = Invoke-RestMethod -Uri $ReleaseApi -UseBasicParsing -Headers @{ 'User-Agent' = 'teams-record-installer'; 'Accept' = 'application/vnd.github+json' } -TimeoutSec 20
        $tag = [string]$release.tag_name
        $latest = [version]($tag.TrimStart('v', 'V'))
        if ($latest -le $local) { Write-Host "[확인됨] 최신 버전입니다 (v$local)."; return $null }
        $assetName = "teams-record-v$latest-install.zip"
        $asset = @($release.assets | Where-Object { $_.name -eq $assetName }) | Select-Object -First 1
        if (-not $asset) { Write-Host "[건너뜀] v$latest 릴리스에 $assetName 이 없어 현재 패키지로 설치합니다."; return $null }

        Write-Host "[내려받는 중] v$latest 설치 패키지 ($assetName)"
        $workRoot = Join-Path $env:TEMP ('teams-record-install-v' + $latest + '-' + (Get-Date -Format 'yyyyMMddHHmmss'))
        New-Item -ItemType Directory -Path $workRoot -Force | Out-Null
        $zipPath = Join-Path $workRoot $assetName
        Invoke-WebRequest -Uri ([string]$asset.browser_download_url) -OutFile $zipPath -UseBasicParsing -Headers @{ 'User-Agent' = 'teams-record-installer' } -TimeoutSec 600
        $digest = [string]$asset.digest
        if ($digest -match '^sha256:([0-9a-fA-F]{64})$') {
            $actual = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash
            if ($actual -ne $Matches[1].ToUpperInvariant()) { throw "내려받은 파일의 SHA256 이 릴리스 정보와 다릅니다." }
        }
        $extractDir = Join-Path $workRoot 'package'
        Expand-Archive -LiteralPath $zipPath -DestinationPath $extractDir -Force
        $newSelect = Get-ChildItem -LiteralPath $extractDir -Recurse -Filter 'install-select.ps1' | Select-Object -First 1
        if (-not $newSelect) { throw '내려받은 패키지에 publish\install-select.ps1 이 없습니다.' }
        $newRoot = Split-Path -Parent $newSelect.DirectoryName
        $newVersion = (Get-Content -LiteralPath (Join-Path $newRoot 'VERSION') -Raw).Trim()
        if ([version]$newVersion -ne $latest) { throw "내려받은 패키지 버전($newVersion)이 릴리스 버전(v$latest)과 다릅니다." }
    } catch {
        Write-Host "[건너뜀] 최신 버전 확인·다운로드 실패, 현재 패키지(v$local)로 설치합니다: $($_.Exception.Message)" -ForegroundColor Yellow
        return $null
    }
    Write-Host "[설치] 최신 버전 v$latest 패키지로 설치합니다: $newRoot" -ForegroundColor Green
    $forward = @()
    # 내려받은 스크립트가 -NoSelfUpdate 를 지원할 때만 넘긴다(그보다 옛 버전은 자체 갱신을 하지 않는다).
    if ((Get-Content -LiteralPath $newSelect.FullName -Raw) -match '\[switch\]\$NoSelfUpdate') { $forward += '-NoSelfUpdate' }
    if ($DataBackup) { $forward += @('-DataBackup', $DataBackup) }
    if ($InstallRoot) { $forward += @('-InstallRoot', $InstallRoot) }
    if ($KnoxRoot) { $forward += @('-KnoxRoot', $KnoxRoot) }
    if ($PSBoundParameters.ContainsKey('CliInstallDir') -or $CliInstallDir) { $forward += @('-CliInstallDir', $CliInstallDir) }
    if ($SkipKeyCapture) { $forward += '-SkipKeyCapture' }
    if ($SkipDeps) { $forward += '-SkipDeps' }
    if ($NoPopup) { $forward += '-NoPopup' }
    return (Invoke-Installer $newSelect.FullName $forward)
}

$latestExit = Invoke-LatestPackageInstall
if ($null -ne $latestExit) { exit $latestExit }

Write-Host '[설치 유형] Teams Viewer(바탕화면 바로가기 포함) + 명령줄 도구(CLI)'

# 1) Teams Viewer: UAC, dependencies, key capture, desktop shortcut, Knox Teams restart.
$viewerArgs = @()
if ($DataBackup) { $viewerArgs += @('-DataBackup', $DataBackup) }
if ($InstallRoot) { $viewerArgs += @('-InstallRoot', $InstallRoot) }
if ($KnoxRoot) { $viewerArgs += @('-KnoxRoot', $KnoxRoot) }
if ($SkipKeyCapture) { $viewerArgs += '-SkipKeyCapture' }
if ($SkipDeps) { $viewerArgs += '-SkipDeps' }
if ($NoPopup) { $viewerArgs += '-NoPopup' }
$started = Get-Date
$viewerExit = Invoke-Installer $ViewerInstaller $viewerArgs
$viewerDone = (Test-Path -LiteralPath $MarkerPath) -and ((Get-Item -LiteralPath $MarkerPath).LastWriteTime -ge $started.AddSeconds(-2))
if ($viewerExit -ne 0 -or -not $viewerDone) {
    Write-Host '[건너뜀] Teams Viewer 설치가 완료되지 않아 CLI 설치를 진행하지 않습니다.'
    exit $(if ($viewerExit -ne 0) { $viewerExit } else { 1 })
}

# 2) CLI: shares the viewer archive and key, so both always see the same conversations.
$viewerRoot = (Get-Content -LiteralPath $MarkerPath -Raw).Trim()
$cliArgs = @('-InstallDir', $CliInstallDir, '-NoPopup', '-ArchivePath', (Join-Path $viewerRoot 'teams-archive.db'))
if ($SkipKeyCapture) { $cliArgs += '-SkipKeyCapture' }
Write-Host ''
Write-Host '[설치 중] 명령줄 도구(CLI)'
$cliExit = Invoke-Installer $CliInstaller $cliArgs
if ($cliExit -eq 0) {
    Show-Box "명령줄 도구(CLI)도 함께 설치했습니다.`r`n`r`n대화 갱신 명령: `"$CliLauncher`" refresh`r`n`r`nCLI 는 Teams Viewer 와 같은 대화 아카이브를 사용합니다." 'Teams Record CLI 설치 완료' 'Information'
    Write-Host "[설치 완료] CLI: $CliLauncher"
} else {
    Show-Box "Teams Viewer 는 설치되었지만 명령줄 도구(CLI) 설치에 실패했습니다.`r`n`r`n로그: $CliInstallDir\logs" 'Teams Record CLI 설치 실패' 'Warning'
    Write-Host "[실패] CLI 설치 (exit $cliExit). 로그: $CliInstallDir\logs"
}
exit $cliExit
