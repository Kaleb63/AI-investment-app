param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$localDirectory = Join-Path $projectRoot '.local'
$statePath = Join-Path $localDirectory 'app-processes.json'
$requirementsPath = Join-Path $projectRoot 'requirements.txt'
$requirementsStampPath = Join-Path $localDirectory 'requirements.sha256'
$environmentPath = Join-Path $projectRoot '.env'
$venvDirectory = Join-Path $projectRoot '.venv'
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$frontendLauncher = Join-Path $projectRoot 'frontend\Start-Frontend.ps1'
$powershellPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$backendUrl = 'http://127.0.0.1:8000'
$frontendUrl = 'http://127.0.0.1:3000'

if (-not (Test-Path -LiteralPath $frontendLauncher)) {
    throw "The frontend launcher was not found: $frontendLauncher"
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
            throw 'Backend dependency installation failed. Check the error above, then run Start-Aether again.'
        }
        Set-Content -LiteralPath $requirementsStampPath -Value $requirementsHash -Encoding Ascii
    }

    if (-not (Test-Path -LiteralPath $environmentPath)) {
        $secretBytes = New-Object byte[] 48
        $encryptionBytes = New-Object byte[] 32
        $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try {
            $random.GetBytes($secretBytes)
            $random.GetBytes($encryptionBytes)
        } finally {
            $random.Dispose()
        }
        $secret = [Convert]::ToBase64String($secretBytes)
        $encryptionKey = [Convert]::ToBase64String($encryptionBytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
        $encryptionKey += '=' * ((4 - $encryptionKey.Length % 4) % 4)
        @(
            'APP_ENV=development'
            "SECRET_KEY=$secret"
            "PLAID_ENCRYPTION_KEY=$encryptionKey"
            'DEMO_MODE=true'
            'AUTO_CREATE_DATABASE=true'
        ) | Set-Content -LiteralPath $environmentPath -Encoding Ascii
        Write-Host 'Created local settings in .env. Add provider keys there when you want live features.'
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
    $script:ownedProcesses = @($script:ownedProcesses | Where-Object { $_.pid -ne $Process.Id }) + $record
    [pscustomobject]@{
        projectRoot = $projectRoot
        processes = @($script:ownedProcesses)
    } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $statePath -Encoding UTF8
}

function Test-PortInUse {
    param([int]$Port)
    return [bool](Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
}

function Test-Backend {
    try {
        $health = Invoke-RestMethod -Uri "$backendUrl/health" -TimeoutSec 2
        if ($health.status -ne 'healthy') { return $false }
        $schema = Invoke-RestMethod -Uri "$backendUrl/openapi.json" -TimeoutSec 2
        $requiredRoutes = @{
            '/auth/login' = 'post'
            '/auth/register' = 'post'
            '/auth/me' = 'get'
            '/analysis/{ticker}' = 'get'
            '/screen' = 'post'
            '/ai_screen' = 'post'
            '/stock_universe' = 'get'
            '/demo/portfolio_analysis' = 'get'
            '/portfolio_analysis' = 'get'
            '/plaid/connections' = 'get'
            '/watchlist' = 'get'
            '/saved_screens' = 'get'
            '/scan_history' = 'get'
        }
        foreach ($route in $requiredRoutes.Keys) {
            $path = $schema.paths.PSObject.Properties[$route]
            if (-not $path -or -not $path.Value.PSObject.Properties[$requiredRoutes[$route]]) {
                return $false
            }
        }
        return $true
    } catch {
        return $false
    }
}

function Test-Frontend {
    try {
        $response = Invoke-WebRequest -Uri $frontendUrl -UseBasicParsing -TimeoutSec 2
        return $response.StatusCode -eq 200 -and
            $response.Content -match '<title>Aether \| Investment Intelligence</title>' -and
            $response.Content -match '/src/main.tsx'
    } catch {
        return $false
    }
}

function Wait-ForService {
    param([string]$Name, [scriptblock]$Check, [System.Diagnostics.Process]$Process, [int]$TimeoutSeconds = 60)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $nextUpdate = (Get-Date).AddSeconds(15)
    while ((Get-Date) -lt $deadline) {
        if (& $Check) { return }
        $Process.Refresh()
        if ($Process.HasExited) {
            throw "$Name exited during startup. Check its logs in $localDirectory."
        }
        if ((Get-Date) -ge $nextUpdate) {
            Write-Host "Still preparing $Name..."
            $nextUpdate = (Get-Date).AddSeconds(15)
        }
        Start-Sleep -Milliseconds 400
    }
    throw "$Name did not become ready within $TimeoutSeconds seconds. Check its logs in $localDirectory. Run .\Stop-App.ps1 to stop processes started by this launcher."
}

if (Test-PortInUse 8000) {
    if (-not (Test-Backend)) {
        throw 'Port 8000 is occupied by a server that does not expose this app''s current API. Stop that server from its own terminal, then run Start-App.ps1 again.'
    }
    Write-Host "Reusing the compatible backend at $backendUrl"
} else {
    Ensure-BackendEnvironment
    Write-Host 'Starting the backend...'
    $backend = Start-Process -FilePath $pythonPath -ArgumentList @(
        '-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', '8000'
    ) -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $localDirectory 'backend.stdout.log') `
        -RedirectStandardError (Join-Path $localDirectory 'backend.stderr.log')
    Save-LaunchRecord 'backend' $backend
    Wait-ForService 'Backend' { Test-Backend } $backend
}

if (Test-PortInUse 3000) {
    if (-not (Test-Frontend)) {
        throw 'Port 3000 is occupied by a different application. Stop it from its own terminal, then run Start-App.ps1 again. The backend remains available.'
    }
    Write-Host "Reusing the Aether frontend at $frontendUrl"
} else {
    Write-Host 'Starting the frontend...'
    $frontend = Start-Process -FilePath $powershellPath -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"' + $frontendLauncher + '"')
    ) -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $localDirectory 'frontend.stdout.log') `
        -RedirectStandardError (Join-Path $localDirectory 'frontend.stderr.log')
    Save-LaunchRecord 'frontend' $frontend
    Wait-ForService 'Frontend' { Test-Frontend } $frontend 300
}

Write-Host "Aether is ready: $frontendUrl"
Write-Host "Backend documentation: $backendUrl/docs"
Write-Host "Logs: $localDirectory"
Write-Host 'Run Stop-Aether.cmd to stop services started by this launcher.'
if (-not $NoBrowser) {
    try { Start-Process $frontendUrl } catch {
        Write-Warning "Could not open a browser automatically. Open $frontendUrl yourself."
    }
}
