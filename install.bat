@echo off
setlocal enabledelayedexpansion
title RC Controller Mapper — Installer
color 0B

echo.
echo  ============================================
echo    RC Controller Mapper — Installer
echo  ============================================
echo.
echo  This will set up everything you need.
echo  Please keep this window open until done.
echo.
pause

:: ── Step 1: Check for Python ─────────────────────────────────────
echo.
echo  [1/5] Checking for Python...

python --version >nul 2>&1
if %errorlevel% == 0 (
    for /f "tokens=2" %%v in ('python --version 2^>^&1') do set PYVER=%%v
    echo        Found Python !PYVER!
    goto :pip_check
)

py --version >nul 2>&1
if %errorlevel% == 0 (
    for /f "tokens=2" %%v in ('py --version 2^>^&1') do set PYVER=%%v
    echo        Found Python !PYVER! (via py launcher)
    set PYTHON=py
    goto :pip_check
)

:: Python not found — download and install it silently
echo        Python not found. Downloading Python 3.12...
echo.

set PYTHON_URL=https://www.python.org/ftp/python/3.12.9/python-3.12.9-amd64.exe
set PYTHON_INSTALLER=%TEMP%\python_installer.exe

curl -L --progress-bar -o "%PYTHON_INSTALLER%" "%PYTHON_URL%"
if %errorlevel% neq 0 (
    echo.
    echo  ERROR: Could not download Python.
    echo  Please install Python 3.12 manually from https://www.python.org/downloads/
    echo  Make sure to tick "Add Python to PATH" during install, then re-run this installer.
    echo.
    pause
    exit /b 1
)

echo        Installing Python (this takes about 30 seconds)...
"%PYTHON_INSTALLER%" /quiet InstallAllUsers=0 PrependPath=1 Include_pip=1 Include_launcher=1
if %errorlevel% neq 0 (
    echo.
    echo  ERROR: Python installation failed.
    echo  Please install Python 3.12 manually from https://www.python.org/downloads/
    echo  then re-run this installer.
    echo.
    pause
    exit /b 1
)
del "%PYTHON_INSTALLER%"

:: Refresh PATH so python is available in this session
for /f "tokens=*" %%p in ('powershell -NoProfile -Command "[System.Environment]::GetEnvironmentVariable(\"PATH\",\"User\")"') do set "PATH=%%p;%PATH%"

echo        Python installed successfully.

:pip_check
if not defined PYTHON set PYTHON=python

:: ── Step 2: Install Python packages ──────────────────────────────
echo.
echo  [2/5] Installing Python packages (pygame, vgamepad)...
echo        This may take a minute on first install.
echo.

%PYTHON% -m pip install --upgrade pip --quiet
%PYTHON% -m pip install pygame vgamepad --quiet

if %errorlevel% neq 0 (
    echo.
    echo  ERROR: Failed to install Python packages.
    echo  Check your internet connection and try again.
    echo.
    pause
    exit /b 1
)
echo        Packages installed.

:: ── Step 3: Install ViGEm Bus Driver ─────────────────────────────
echo.
echo  [3/5] Checking for ViGEm Bus driver...

:: Check multiple registry locations ViGEm uses across versions
set VIGEM_FOUND=0

reg query "HKLM\SOFTWARE\Nefarius Software Solutions e.U.\ViGEmBus" >nul 2>&1
if %errorlevel% == 0 set VIGEM_FOUND=1

reg query "HKLM\SYSTEM\CurrentControlSet\Services\ViGEmBus" >nul 2>&1
if %errorlevel% == 0 set VIGEM_FOUND=1

reg query "HKLM\SOFTWARE\WOW6432Node\Nefarius Software Solutions e.U.\ViGEmBus" >nul 2>&1
if %errorlevel% == 0 set VIGEM_FOUND=1

:: Also check for the actual DLL as a definitive proof it's working
if exist "%SystemRoot%\System32\ViGEmClient.dll"  set VIGEM_FOUND=1
if exist "%ProgramFiles%\Nefarius Software Solutions\ViGEmBus\ViGEmClient.dll" set VIGEM_FOUND=1

:: Check via sc (service control) — most reliable signal
sc query ViGEmBus >nul 2>&1
if %errorlevel% == 0 set VIGEM_FOUND=1

if %VIGEM_FOUND% == 1 (
    echo        ViGEm Bus already installed — skipping.
    goto :install_files
)

echo        ViGEm Bus not found. Downloading driver...
echo.

set VIGEM_URL=https://github.com/nefarius/ViGEmBus/releases/download/v1.22.0/ViGEmBus_Setup_x64.exe
set VIGEM_INSTALLER=%TEMP%\ViGEmBus_Setup.exe

curl -L --progress-bar -o "%VIGEM_INSTALLER%" "%VIGEM_URL%"
if %errorlevel% neq 0 (
    echo.
    echo  WARNING: Could not download ViGEm Bus driver automatically.
    echo  Please download and install it manually from:
    echo  https://github.com/nefarius/ViGEmBus/releases/latest
    echo.
    echo  Then re-run this installer, or skip and use Test Mode in the app.
    echo.
    pause
    goto :install_files
)

echo.
echo  ──────────────────────────────────────────────────────────────
echo   A driver installer window will now open.
echo   Click INSTALL when prompted. No reboot required.
echo  ──────────────────────────────────────────────────────────────
echo.
pause

"%VIGEM_INSTALLER%"
del "%VIGEM_INSTALLER%"
echo        ViGEm Bus driver installed.

:install_files
:: ── Step 4: Copy app files to install directory ───────────────────
echo.
echo  [4/5] Installing app files...

set INSTALL_DIR=%LOCALAPPDATA%\RCMapper
if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"

:: Copy all app files from the same folder as this installer
set SCRIPT_DIR=%~dp0
copy /Y "%SCRIPT_DIR%app.py"           "%INSTALL_DIR%\" >nul
copy /Y "%SCRIPT_DIR%boxer.py"         "%INSTALL_DIR%\" >nul
copy /Y "%SCRIPT_DIR%emitter.py"       "%INSTALL_DIR%\" >nul

:: Copy profile if present
if exist "%SCRIPT_DIR%boxer_profile.json" (
    copy /Y "%SCRIPT_DIR%boxer_profile.json" "%INSTALL_DIR%\" >nul
    echo        Included boxer_profile.json
)

echo        Files copied to %INSTALL_DIR%

:: ── Step 5: Create launcher and shortcut ─────────────────────────
echo.
echo  [5/5] Creating Desktop shortcut...

:: Write a small launcher .bat that runs without a console window
set LAUNCHER=%INSTALL_DIR%\launch.bat
(
    echo @echo off
    echo cd /d "%INSTALL_DIR%"
    echo start "" pythonw "%INSTALL_DIR%\app.py"
) > "%LAUNCHER%"

:: Use PowerShell to create a proper Desktop shortcut (no console flash)
set SHORTCUT=%USERPROFILE%\Desktop\RC Controller Mapper.lnk
powershell -NoProfile -Command ^
  "$ws = New-Object -ComObject WScript.Shell; ^
   $s  = $ws.CreateShortcut('%SHORTCUT%'); ^
   $s.TargetPath  = 'pythonw.exe'; ^
   $s.Arguments   = '\"%INSTALL_DIR%\app.py\"'; ^
   $s.WorkingDirectory = '%INSTALL_DIR%'; ^
   $s.Description = 'RC Controller Mapper'; ^
   $s.Save()"

if exist "%SHORTCUT%" (
    echo        Shortcut created on Desktop.
) else (
    echo        Note: Shortcut creation failed — you can still run the app from:
    echo        %LAUNCHER%
)

:: ── Done ─────────────────────────────────────────────────────────
echo.
echo  ============================================
echo    Installation complete!
echo  ============================================
echo.
echo    App installed to:  %INSTALL_DIR%
echo    Desktop shortcut:  RC Controller Mapper
echo.
echo    Double-click the shortcut to launch.
echo    Use "Test mode" on the Run tab first to
echo    confirm your controller is detected.
echo.
echo  If the app doesn't open, right-click the shortcut,
echo  choose "Properties", and check the Target path.
echo.
pause
endlocal
