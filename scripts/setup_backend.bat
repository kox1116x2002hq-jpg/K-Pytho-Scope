@echo off
rem Creates backend\.venv for the analysis backend (Windows)
cd /d "%~dp0..\backend" || goto fail
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" || (
  echo Python 3.10 or later is required: https://www.python.org/downloads/
  goto fail
)
py -3 -m venv .venv || goto fail
.venv\Scripts\python.exe -m pip install --upgrade pip || goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto fail
echo Done. Open K-Pytho Scope in your DAW.
pause
exit /b 0
:fail
echo Setup failed.
pause
exit /b 1
