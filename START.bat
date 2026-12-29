@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo First start: setting up. This downloads about 250 MB once.
  py -3.11 -m venv .venv 2>nul || python -m venv .venv
  if errorlevel 1 (
    echo Python 3.11 or newer is needed: https://www.python.org/downloads/
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
  if errorlevel 1 (
    echo The setup did not finish. Check the internet connection and start this file again.
    rmdir /s /q .venv
    pause
    exit /b 1
  )
)
start "" ".venv\Scripts\pythonw.exe" -m spascadive %*
