$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE) { throw 'Install x64 Python 3.12 with the Windows Python launcher.' }
}
& $python -c 'import sys; assert sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32'
if ($LASTEXITCODE) { throw 'Use a 64-bit Python 3.12 virtual environment.' }
& $python -m pip install --disable-pip-version-check -r requirements-build.txt
if ($LASTEXITCODE) { throw 'Build dependency installation failed.' }
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\frontend\Build-Desktop.ps1
if ($LASTEXITCODE) { throw 'Desktop interface build failed.' }
& $python packaging/assets.py
if ($LASTEXITCODE) { throw 'Icon generation failed.' }
$stage = '.local\packaging\staged'
& $python -m PyInstaller --noconfirm --distpath $stage --workpath .local/packaging/build packaging/Aether.spec
if ($LASTEXITCODE) { throw 'Application build failed.' }
$work = (Resolve-Path '.local/packaging').Path
$check = Start-Process -FilePath (Resolve-Path "$stage\Aether.exe").Path -ArgumentList '--self-test' -WorkingDirectory $work -WindowStyle Hidden -PassThru
if (-not $check.WaitForExit(120000)) { throw 'Desktop verification timed out.' }
if ($check.ExitCode -ne 0) { throw "Desktop verification failed ($($check.ExitCode)). See %TEMP%\aether-check-*.log." }
& $python packaging/make_msi.py "$stage\Aether.exe"
if ($LASTEXITCODE) { throw 'Windows Installer packaging failed.' }
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /platform:x64 /optimize+ /win32icon:.local\packaging\Aether.ico /resource:.local\packaging\Aether.msi,Aether.msi "/out:$stage\AetherSetup.exe" /reference:System.Windows.Forms.dll packaging\Setup.cs
if ($LASTEXITCODE) { throw 'Setup compilation failed.' }
$setup = Start-Process -FilePath (Resolve-Path "$stage\AetherSetup.exe").Path -ArgumentList '--verify ".local\packaging\Aether.msi"' -WorkingDirectory $PWD.Path -WindowStyle Hidden -Wait -PassThru
if ($setup.ExitCode -ne 0) { throw 'Embedded installer verification failed.' }
New-Item -ItemType Directory -Force -Path release | Out-Null
Copy-Item -LiteralPath "$stage\Aether.exe","$stage\AetherSetup.exe" -Destination release -Force
Get-FileHash release\Aether.exe,release\AetherSetup.exe | ForEach-Object {
    "$($_.Hash)  $(Split-Path $_.Path -Leaf)"
} | Set-Content release\SHA256SUMS.txt -Encoding ascii
Get-Content release\SHA256SUMS.txt
