# SPDX-License-Identifier: GPL-3.0-or-later
# Runs the tests and builds the installer into the build folder. Needs 64-bit Python 3.14 from python.org and Inno Setup 6.3 or newer.
# The version is the newest heading in CHANGELOG.md.
param([string]$Inno)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$version = [regex]::Match([IO.File]::ReadAllText("$root\CHANGELOG.md"), '(?m)^## (\d+\.\d+\.\d+)').Groups[1].Value
if (-not $version) { throw 'No version in CHANGELOG.md' }
if (-not $Inno) {
    $Inno = @("$env:ProgramFiles\Inno Setup 7\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe",
        "$env:USERPROFILE\dev-tools\Inno Setup 7\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $Inno) { throw 'Inno Setup was not found. Pass its ISCC.exe with -Inno.' }

# the test files do not touch each other, so they run side by side
$tests = Get-ChildItem "$root\tests\test_*.py" | ForEach-Object {
    $log = [IO.Path]::GetTempFileName()
    $process = Start-Process python -ArgumentList '-B', "`"$($_.FullName)`"" -RedirectStandardError $log -NoNewWindow -PassThru
    $null = $process.Handle                                 # taken now, or the exit code is gone once the process ends
    @{ Name = $_.Name; Log = $log; Process = $process }
}
$failed = $false
foreach ($t in $tests) {
    $t.Process.WaitForExit()
    "$($t.Name): $((Get-Content $t.Log -Tail 1))"
    if ($t.Process.ExitCode -ne 0) { $failed = $true; Get-Content $t.Log }
    Remove-Item $t.Log
}
if ($failed) { throw 'Tests failed, nothing was built.' }

python -B "$PSScriptRoot\make_runtime.py" "$root\build\runtime"
if ($LASTEXITCODE -ne 0) { throw 'The private Python could not be made.' }
# it must be able to run both things the installer asks of it, on its own
foreach ($part in 'locate', 'install') {
    $p = Start-Process "$root\build\runtime\pythonw.exe" -ArgumentList '-c', "`"import sys; sys.path.insert(0, r'$PSScriptRoot'); import $part; $part.locate.check() if '$part' == 'install' else $part.main(r'$root\build\check.ini')`"" -PassThru
    $null = $p.Handle; $p.WaitForExit()
    if ($p.ExitCode -ne 0) { throw "The private Python cannot run $part.py." }
}
if (-not (Select-String -Path "$root\build\check.ini" -Pattern 'done=1' -Encoding unicode -Quiet)) { throw 'The check for Ableton and FL Studio gave no result.' }
Remove-Item "$root\build\check.ini"
& $Inno /Qp "/DVersion=$version" "$PSScriptRoot\installer.iss"
if ($LASTEXITCODE -ne 0) { throw 'Inno Setup failed.' }
$file = "$root\build\AbletonFLBridge-Setup-$version.exe"
$hash = (Get-FileHash $file -Algorithm SHA256).Hash.ToLower()
[IO.File]::WriteAllText("$file.sha256", "$hash  $(Split-Path $file -Leaf)`n")
"built $file ($([math]::Round((Get-Item $file).Length / 1MB, 1)) MB)"
"sha256 $hash"
