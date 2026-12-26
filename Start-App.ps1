$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$localDirectory = Join-Path $projectRoot '.local'
$statePath = Join-Path $localDirectory 'app-processes.json'
$requirementsPath = Join-Path $projectRoot 'requirements.txt'
$requirementsStampPath = Join-Path $localDirectory 'requirements.sha256'
$venvDirectory = Join-Path $projectRoot '.venv'
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$desktopBuilder = Join-Path $projectRoot 'frontend\Build-Desktop.ps1'
$powershellPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
if (-not (Test-Path -LiteralPath $desktopBuilder)) {
    throw "The desktop build script was not found: $desktopBuilder"
}
New-Item -ItemType Directory -Path $localDirectory -Force | Out-Null

function Test-PythonCandidate {
    param([string]$Executable, [string[]]$PrefixArguments = @())
    try {
        $details = & $Executable @PrefixArguments -c 'import sys, sysconfig; print(sys.version_info.major, sys.version_info.minor, sysconfig.get_platform())' 2>$null
        if ($LASTEXITCODE -ne 0) { return $false }
        $parts = $details -split ' '
        return $parts.Count -eq 3 -and $parts[0] -eq '3' -and [int]$parts[1] -ge 12 -and $parts[2].StartsWith('win-')
    } catch {
        return $false
    }
}

function Find-Python {
    $commands = @('python3.12.exe', 'python.exe', 'python3.13.exe', 'python3.14.exe')
    foreach ($name in $commands) {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        if ($command -and (Test-PythonCandidate $command.Source)) {
            return [pscustomobject]@{ executable = $command.Source; arguments = @() }
        }
    }
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        foreach ($version in @('-3.12', '-3')) {
            if (Test-PythonCandidate $launcher.Source @($version)) {
                return [pscustomobject]@{ executable = $launcher.Source; arguments = @($version) }
            }
        }
    }
    $bundledPython = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
    if ((Test-Path -LiteralPath $bundledPython) -and (Test-PythonCandidate $bundledPython)) {
        return [pscustomobject]@{ executable = $bundledPython; arguments = @() }
    }
    throw 'Python 3.12 or newer is required. Install the Windows version of Python, reopen this window, and start Aether again.'
}

function Ensure-BackendEnvironment {
    $created = $false
    if (-not (Test-Path -LiteralPath $pythonPath)) {
        $python = Find-Python
        Write-Host 'Creating the Python environment...'
        & $python.executable @($python.arguments) -m venv $venvDirectory
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $pythonPath)) {
            throw 'Could not create the Python environment. Check the Python error above.'
        }
        $created = $true
    }

    $hashAlgorithm = [System.Security.Cryptography.SHA256]::Create()
    try {
        $requirementsHash = [BitConverter]::ToString(
            $hashAlgorithm.ComputeHash([System.IO.File]::ReadAllBytes($requirementsPath))
        ).Replace('-', '')
    } finally {
        $hashAlgorithm.Dispose()
    }
    $installedHash = if (Test-Path -LiteralPath $requirementsStampPath) {
        (Get-Content -LiteralPath $requirementsStampPath -Raw).Trim()
    } else { '' }
    if ($created -or $installedHash -ne $requirementsHash) {
        Write-Host 'Installing the backend dependencies...'
        & $pythonPath -m pip install -r $requirementsPath
        if ($LASTEXITCODE -ne 0) {
            throw 'Backend dependency installation failed. Check the error above, then run Aether Desktop.cmd again.'
        }
        Set-Content -LiteralPath $requirementsStampPath -Value $requirementsHash -Encoding Ascii
    }
}

# Keep previous launch records so running Start-App twice does not lose ownership.
$script:ownedProcesses = @()
if (Test-Path -LiteralPath $statePath) {
    try {
        $savedState = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
        if ($savedState.projectRoot -ne $projectRoot) {
            throw 'The launch record belongs to another project directory.'
        }
        $script:ownedProcesses = @($savedState.processes)
    } catch {
        throw "Unable to read $statePath. Preserve this file and inspect it before starting another instance."
    }
}

function Save-LaunchRecord {
    param([string]$Name, [System.Diagnostics.Process]$Process)
    $details = Get-CimInstance Win32_Process -Filter "ProcessId = $($Process.Id)"
    if (-not $details) {
        throw "$Name exited during startup. Check its logs in $localDirectory."
    }
    $record = [pscustomobject]@{
        name = $Name
        pid = $Process.Id
        startedUtcTicks = $details.CreationDate.ToUniversalTime().Ticks
        executablePath = $details.ExecutablePath
        commandLine = $details.CommandLine
    }
    $script:ownedProcesses = @($script:ownedProcesses | Where-Object {
        $_.pid -ne $Process.Id -and ($_.name -ne 'desktop' -or
            (Get-Process -Id $_.pid -ErrorAction SilentlyContinue))
    }) + $record
    [pscustomobject]@{
        projectRoot = $projectRoot
        processes = @($script:ownedProcesses)
    } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $statePath -Encoding UTF8
}

function Open-AetherDesktop {
    Ensure-BackendEnvironment
    $desktopRequirements = Join-Path $projectRoot 'requirements-desktop.txt'
    $stamp = Join-Path $localDirectory 'desktop-requirements.sha256'
    $hash = (Get-FileHash -LiteralPath $desktopRequirements -Algorithm SHA256).Hash
    $webview = Join-Path $venvDirectory 'Lib\site-packages\webview\__init__.py'
    if (-not (Test-Path -LiteralPath $webview) -or -not (Test-Path -LiteralPath $stamp) -or
        (Get-Content -LiteralPath $stamp -Raw).Trim() -ne $hash) {
        & $pythonPath -m pip install --disable-pip-version-check -r $desktopRequirements
        if ($LASTEXITCODE -ne 0) { throw 'Could not install the Aether desktop dependencies.' }
        Set-Content -LiteralPath $stamp -Value $hash -Encoding Ascii
    }
    $pythonWindow = Join-Path $venvDirectory 'Scripts\pythonw.exe'
    $desktopProcess = Start-Process -FilePath $pythonWindow -ArgumentList 'desktop.py' `
        -WorkingDirectory $projectRoot -PassThru
    Save-LaunchRecord 'desktop' $desktopProcess
}

function Initialize-DesktopBundle {
    $root = Join-Path $projectRoot 'frontend'
    $index = Join-Path $root 'dist-desktop\index.html'
    $inputs = @('src', 'public', 'index.html', 'package.json', 'package-lock.json',
        'vite.config.ts', 'tsconfig.json', 'Build-Desktop.ps1')
    if (Test-Path -LiteralPath $index) {
        $built = (Get-Item -LiteralPath $index).LastWriteTimeUtc
        $changed = foreach ($inputPath in $inputs) {
            Get-ChildItem -LiteralPath (Join-Path $root $inputPath) -Recurse -File |
                Where-Object { $_.LastWriteTimeUtc -gt $built } | Select-Object -First 1
        }
        $html = Get-Content -LiteralPath $index -Raw
        $assets = [regex]::Matches($html, '/app/(assets/[\w.-]+)')
        $missing = foreach ($asset in $assets) {
            $file = Join-Path $root ('dist-desktop\' + $asset.Groups[1].Value)
            if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { $file }
        }
        if (-not $changed -and $assets.Count -gt 0 -and -not $missing) { return }
    }
    Write-Host 'Building the desktop interface...'
    & $powershellPath -NoProfile -ExecutionPolicy Bypass -File $desktopBuilder
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $index)) {
        throw 'Desktop build failed. Check the build output above.'
    }
}

Initialize-DesktopBundle
Open-AetherDesktop
