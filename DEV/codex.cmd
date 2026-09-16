@echo off
setlocal DisableDelayedExpansion
set "CODEX_PYTHON="
for %%I in (python.exe) do set "CODEX_PYTHON=%%~$PATH:I"
if not defined CODEX_PYTHON (
    echo Python 3.11+ is required. Add python.exe to PATH. 1>&2
    exit /b 1
)
"%CODEX_PYTHON%" -B "%~dp0launcher.py" %*
exit /b %errorlevel%
