@echo off
setlocal
cd /d "%~dp0"

if "%~1"=="" (
  python "%~dp0gemini_oauth_profiles.py" menu
  echo.
  pause
) else (
  python "%~dp0gemini_oauth_profiles.py" %*
)

endlocal
