# SPDX-FileCopyrightText: 2026 AbuKaram01
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# check-installed.ps1 - checks an installation made by linguvate-<version>-windows-setup.exe, for the manual CI job
# "windows-installer-run" and for a trial installation in a virtual machine.

<#
.SYNOPSIS
    Checks that an installation made by the Linguvate installer looks the way a user's machine should.
.DESCRIPTION
    Stops with an error at the first thing that is wrong. It checks that

      * the GTK runtime is the one the installer carried, and that no second copy was downloaded;
      * the Python environment exists and its libraries came from the wheelhouse inside the installer (nothing
        downloaded, no compiler);
      * GTK and libadwaita load from that folder without being told where it is;
      * The OCR tab in Preferences finds the Tesseract that came with the installer, with and without a console;
      * the llama.cpp of the installation runs on a processor without AVX-512 (it does not need AVX-512 itself, and
        picks the CPU backend that suits this processor);
      * the application stays up for a few seconds, the way the Start menu entry starts it.
.PARAMETER App
    The installation folder. The default is where the installer puts it for the current user.
.PARAMETER SecondsToRun
    How long the application has to stay up.
.PARAMETER ExpectBundledPython
    Also check that Python itself came from the python.org installer inside the installer. Use it where no Python
    is installed yet.
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File packaging\windows\check-installed.ps1 -ExpectBundledPython
#>
param(
    [string]$App = (Join-Path $env:LOCALAPPDATA 'Programs\Linguvate'),
    [int]$SecondsToRun = 15,
    [switch]$ExpectBundledPython
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

function Ok([string]$Text) { Write-Host "OK  $Text" -ForegroundColor Green }

# 1. The runtime the installer carried is beside the application.
$gtk = Join-Path $App 'gtk'
$neededInGtk = 'bin',
               'lib\girepository-1.0\Gtk-4.0.typelib',
               'lib\girepository-1.0\Adw-1.typelib',
               'wheels',
               'gvsbuild-release.txt'
foreach ($needed in $neededInGtk) {
    if (-not (Test-Path (Join-Path $gtk $needed))) { throw "The installer did not put $needed in $gtk." }
}
Get-Content (Join-Path $gtk 'gvsbuild-release.txt') | ForEach-Object { Write-Host "    $_" }
Ok "GTK is in $gtk"

# 2. Nothing was downloaded to the place where the install script puts a runtime of its own.
$downloaded = Join-Path $env:LOCALAPPDATA 'linguvate\gtk'
if (Test-Path $downloaded) { throw "GTK was downloaded into $downloaded although the installer carries it." }
Ok 'no second copy of GTK was downloaded'

# 3. The install script ran to the end.
$python = Join-Path $App '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    throw "The Python environment was not created in $App\.venv: the install script did not finish."
}
Ok 'the Python environment exists'

# 3b. What the install script did about Python and its libraries, from the log it keeps. The installer carries the
# libraries (a wheelhouse), so none may have been downloaded or compiled, and Python itself must not have needed winget.
$wheelhouse = Join-Path $App 'wheelhouse'
$llamaWheels = @(Get-ChildItem $wheelhouse -Filter 'llama_cpp_python*.whl' -ErrorAction SilentlyContinue)
if (-not $llamaWheels) {
    throw "The installer did not put the Python libraries (a wheelhouse with llama-cpp-python) in $wheelhouse."
}
Ok "the Python libraries are in $wheelhouse"
$installLog = Join-Path $env:LOCALAPPDATA 'linguvate\install.log'
if (-not (Test-Path $installLog)) { throw "The install script left no log at $installLog." }
$logText = Get-Content $installLog -Raw
if ($logText -notmatch 'Python libraries installed from the wheelhouse') {
    throw "The libraries were not installed from the wheelhouse; see $installLog."
}
foreach ($forbidden in 'downloading them instead', 'building it from source', 'Installing Python \S+ with winget') {
    if ($logText -match $forbidden) {
        throw ("The installation used the internet or a compiler where it should not have ('$forbidden'); " +
               "see $installLog.")
    }
}
Ok 'the libraries were installed from the wheelhouse, with nothing downloaded or compiled'
if ($ExpectBundledPython) {
    if ($logText -notmatch 'installer that came with Linguvate') {
        throw "Python was not installed from the installer that came with Linguvate; see $installLog."
    }
    $venvHome = Get-Content (Join-Path $App '.venv\pyvenv.cfg') |
        Where-Object { $_ -match '^home\s*=' } |
        Select-Object -First 1
    if (-not $venvHome -or $venvHome -notmatch 'Programs\\Python\\Python\d+') {
        throw "The environment was not made from the Python that the installer installed ($venvHome)."
    }
    Ok "Python came from the installer inside Linguvate ($($venvHome.Trim()))"
}

# 4. GTK loads from that folder, with nothing telling the application where it is.
Remove-Item Env:LINGUVATE_GTK_DIR -ErrorAction SilentlyContinue
$probe = Join-Path ([IO.Path]::GetTempPath()) 'linguvate-check-installed.py'
Set-Content -LiteralPath $probe -Encoding UTF8 -Value @'
import sys
from pathlib import Path

import linguvate.gui  # prepares the runtime before GTK is imported
from linguvate import winsupport
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

found = winsupport.find_gtk_runtime()
print("runtime found:", found)
print(
    "GTK %d.%d, libadwaita %d.%d"
    % (Gtk.get_major_version(), Gtk.get_minor_version(), Adw.get_major_version(), Adw.get_minor_version())
)
beside = Path(sys.prefix).parent / "gtk"
assert found is not None and found.resolve() == beside.resolve(), (
    f"expected the runtime beside the application: {beside}"
)
'@
& $python $probe
if ($LASTEXITCODE -ne 0) { throw "GTK did not load from the installer's folder (exit code $LASTEXITCODE)." }
Ok 'GTK and libadwaita load from the installer''s folder'

# 4b. What the OCR tab's "Tesseract is installed" row shows. The row asks linguvate.core.ocr.check_engine(), and OCR
# itself uses the same lookup, so the installed program must find the Tesseract that came with the installer and get
# its version, both from a console program (python.exe) and from one that has no console, as the Start menu entry
# runs it (pythonw.exe: where a program started without a window of its own behaves differently).
$engineProbeSource = @'
import json
import sys
import time

from linguvate.core import ocr

started = time.monotonic()
status = ocr.check_engine()
answer = {
    "found": ocr.find_tesseract(),
    "path": status.path,
    "version": status.version,
    "problem": status.problem,
    "searched": list(status.searched),
    "seconds": round(time.monotonic() - started, 2),
}
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    json.dump(answer, handle)
'@

# Runs the probe with one interpreter of the installed environment and returns what it wrote.
function Get-EngineAnswer([string]$Interpreter, [string]$ProbeScript) {
    $answerFile = Join-Path ([IO.Path]::GetTempPath()) "linguvate-engine-$Interpreter.json"
    Remove-Item -LiteralPath $answerFile -ErrorAction SilentlyContinue
    $arguments = "`"$ProbeScript`"", "`"$answerFile`""
    Start-Process -FilePath (Join-Path $App ".venv\Scripts\$Interpreter") -ArgumentList $arguments `
                  -WorkingDirectory $App -WindowStyle Hidden
    # pythonw.exe hands over to the real interpreter and may end before it does: wait for the answer itself.
    $deadline = (Get-Date).AddSeconds(120)
    while (-not (Test-Path -LiteralPath $answerFile) -and (Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 500
    }
    if (-not (Test-Path -LiteralPath $answerFile)) {
        throw "$Interpreter gave no answer about Tesseract within two minutes."
    }
    Start-Sleep -Milliseconds 300
    return (Get-Content -LiteralPath $answerFile -Raw | ConvertFrom-Json)
}

# Stops unless the answer names the Tesseract that came with the installer and says which version it is.
function Assert-FindsBundledTesseract([string]$Interpreter, $Engine, [string]$Bundled) {
    Write-Host ("    $Interpreter asked: found=$($Engine.found) version=$($Engine.version) " +
                "problem=$($Engine.problem) ($($Engine.seconds) s)")
    $foundBundled = $Engine.found -and
        ((Resolve-Path -LiteralPath $Engine.found).Path -eq (Resolve-Path -LiteralPath $Bundled).Path)
    if (-not $foundBundled) {
        throw ("The installed program ($Interpreter) does not find the Tesseract that came with the installer " +
               "($Bundled); it found '$($Engine.found)'. It looked in: $($Engine.searched -join '; ').")
    }
    if (-not $Engine.version) {
        throw "The installed program ($Interpreter) found Tesseract but cannot use it: $($Engine.problem)."
    }
}

$bundledTesseract = Join-Path $App 'tesseract\tesseract.exe'
if (Test-Path -LiteralPath $bundledTesseract) {
    $engineProbe = Join-Path ([IO.Path]::GetTempPath()) 'linguvate-check-engine.py'
    Set-Content -LiteralPath $engineProbe -Encoding UTF8 -Value $engineProbeSource
    foreach ($interpreter in 'python.exe', 'pythonw.exe') {
        Assert-FindsBundledTesseract $interpreter (Get-EngineAnswer $interpreter $engineProbe) $bundledTesseract
    }
    Ok ('The OCR tab finds the Tesseract that came with the installer and gets its version ' +
        '(with and without a console)')
} else {
    Write-Host 'NOTE the installer carries no Tesseract; what the OCR tab shows was not checked.' `
        -ForegroundColor Yellow
}

# 4c. llama.cpp. A processor without AVX-512 (an Intel Core i7-6820HQ) stopped with Windows error 0xC000001D (illegal
# instruction) when a model was loaded, because the library inside the installer was compiled for AVX-512. The
# installer's own build is a family of CPU backends (ggml-cpu-haswell.dll ...) of which llama.cpp loads the best one
# for the processor. The first step reads the libraries (without running them): none may need AVX-512 unless it is an
# AVX-512 level of the family. The second asks the installed program to load its backends, and says which one it got.
$llamaFolder = Join-Path $App '.venv\Lib\site-packages\llama_cpp\lib'
$llamaCheck = Join-Path $App 'scripts\llama_cpu_check.py'
if (-not (Test-Path -LiteralPath $llamaCheck)) { throw "The installer did not put llama_cpu_check.py in $App\scripts." }
& $python -I $llamaCheck $llamaFolder
if ($LASTEXITCODE -ne 0) {
    throw ("The llama.cpp of the installation needs AVX-512 (or could not be read): on a processor without it, loading " +
           "the translation model stops with Windows error 0xC000001D. See above.")
}
Ok 'the llama.cpp of the installation does not need AVX-512'

$llamaProbe = Join-Path ([IO.Path]::GetTempPath()) 'linguvate-check-llama.py'
Set-Content -LiteralPath $llamaProbe -Encoding UTF8 -Value @'
import llama_cpp
from linguvate.core import native_backend

folder = native_backend.library_folder()
names = [native_backend.variant_name(path) for path in native_backend.cpu_variants(folder)]
print("CPU backends in the installation:", ", ".join(names) if names else "(a single build)")
loaded = native_backend.prepare()
print("variants:", loaded)
print("this processor:", native_backend.describe_processor())
print("llama.cpp uses:", llama_cpp.llama_print_system_info().decode().strip())
'@
& $python $llamaProbe
if ($LASTEXITCODE -ne 0) { throw "llama.cpp could not load a CPU backend (exit code $LASTEXITCODE); see above." }
Ok 'llama.cpp loads the CPU backend that suits this processor'

# 5. The application starts and keeps running.
$pythonw = Join-Path $App '.venv\Scripts\pythonw.exe'
$process = Start-Process -FilePath $pythonw -ArgumentList '-m', 'linguvate.gui' -WorkingDirectory $App -PassThru
Start-Sleep -Seconds $SecondsToRun
$exited = $process.HasExited
# pythonw starts the real interpreter as a child, so the whole tree has to be stopped. taskkill fails when part of
# that tree is already gone, and a script that ends right after it would exit with taskkill's code: so it is run by
# cmd and its code forgotten.
if (-not $exited) { cmd /c "taskkill /PID $($process.Id) /T /F >nul 2>&1"; $global:LASTEXITCODE = 0 }
$log = Join-Path $env:LOCALAPPDATA 'linguvate\linguvate.log'
if (Test-Path $log) { Write-Host '--- linguvate.log'; Get-Content $log }
if ($exited) { throw "The application exited early with code $($process.ExitCode)." }
Ok "the application was still running after $SecondsToRun seconds"
