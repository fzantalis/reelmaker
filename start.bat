@echo off
setlocal
set "DIR=%~dp0"
if "%DIR:~-1%"=="\" set "DIR=%DIR:~0,-1%"

if exist "%DIR%\.venv\Scripts\python.exe" (
    set "PY=%DIR%\.venv\Scripts\python.exe"
) else if exist "%USERPROFILE%\mcp\whisper-venv\Scripts\python.exe" (
    set "PY=%USERPROFILE%\mcp\whisper-venv\Scripts\python.exe"
) else (
    echo Creating virtual environment in .venv ...
    python -m venv "%DIR%\.venv" || goto :err
    "%DIR%\.venv\Scripts\python.exe" -m pip install -r "%DIR%\requirements.txt" || goto :err
    set "PY=%DIR%\.venv\Scripts\python.exe"
)

pushd "%DIR%\.."
"%PY%" -m reelmaker web %*
popd
if errorlevel 1 goto :err
exit /b 0

:err
pause
exit /b 1
