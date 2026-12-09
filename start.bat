@echo off
setlocal EnableExtensions
title Reelmaker
set "DIR=%~dp0"
if "%DIR:~-1%"=="\" set "DIR=%DIR:~0,-1%"

:: Fast path: existing local .venv or preconfigured whisper-venv
if exist "%DIR%\.venv\Scripts\python.exe" if exist "%DIR%\.venv\.installed" (
    set "PY=%DIR%\.venv\Scripts\python.exe"
    goto :check_ffmpeg
)
if exist "%USERPROFILE%\mcp\whisper-venv\Scripts\python.exe" (
    set "PY=%USERPROFILE%\mcp\whisper-venv\Scripts\python.exe"
    goto :check_ffmpeg
)

:: 1. Find or install Python 3.12 on a virgin Windows PC
set "SYS_PY="
call :find_python
if not defined SYS_PY (
    echo Python not found. Installing Python 3.12 ...
    where winget >nul 2>nul
    if not errorlevel 1 (
        winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    )
    call :find_python
)
if not defined SYS_PY (
    echo Downloading official Python 3.12 installer ...
    set "PY_INST=%TEMP%\python-3.12.9-amd64.exe"
    powershell -NoProfile -Command "Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.9/python-3.12.9-amd64.exe' -OutFile '%TEMP%\python-3.12.9-amd64.exe'" || goto :err
    "%TEMP%\python-3.12.9-amd64.exe" /quiet InstallAllUsers=0 PrependPath=1 Include_test=0 || goto :err
    del /q "%TEMP%\python-3.12.9-amd64.exe" >nul 2>nul
    call :find_python
)
if not defined SYS_PY (
    echo ERROR: Could not install Python 3.12 automatically. Install Python 3.10+ from https://www.python.org/downloads/
    goto :err
)

:: 2. Create .venv and install Python dependencies
if not exist "%DIR%\.venv\Scripts\python.exe" (
    echo Creating virtual environment in .venv ...
    "%SYS_PY%" -m venv "%DIR%\.venv" || goto :err
)
set "PY=%DIR%\.venv\Scripts\python.exe"
if not exist "%DIR%\.venv\.installed" (
    echo Installing dependencies ^(first run only^)...
    "%PY%" -m pip install --upgrade pip
    "%PY%" -m pip install -r "%DIR%\requirements.txt" || goto :err
    echo ok > "%DIR%\.venv\.installed"
)

:check_ffmpeg
:: 3. Ensure FFmpeg is available (install via winget if missing)
where ffmpeg >nul 2>nul
if not errorlevel 1 goto :run
for /d %%D in ("%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*") do goto :run
where winget >nul 2>nul
if not errorlevel 1 (
    echo FFmpeg not found. Installing FFmpeg via winget ...
    winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
)

:run
pushd "%DIR%\.."
"%PY%" -m reelmaker web %*
set "RC=%ERRORLEVEL%"
popd
if not "%RC%"=="0" goto :err
exit /b 0

:find_python
for %%P in (
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    "%ProgramFiles%\Python312\python.exe"
    "%ProgramFiles%\Python311\python.exe"
) do (
    if exist %%~P (
        set "SYS_PY=%%~P"
        exit /b 0
    )
)
for /f "delims=" %%P in ('where python 2^>nul') do (
    echo "%%P" | findstr /i "WindowsApps" >nul
    if errorlevel 1 (
        "%%P" --version >nul 2>nul
        if not errorlevel 1 (
            set "SYS_PY=%%P"
            exit /b 0
        )
    )
)
exit /b 0

:err
echo.
echo Reelmaker stopped with an error.
pause
exit /b 1
