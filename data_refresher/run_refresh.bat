@echo off
REM ---------------------------------------------------------------------------
REM run_refresh.bat  --  wrapper the Windows scheduled task calls every 10 min.
REM Runs one refresh and appends the report to refresh.log next to this file.
REM %~dp0 = the folder this .bat lives in, so paths work no matter where it runs.
REM ---------------------------------------------------------------------------
cd /d "%~dp0"
echo. >> "%~dp0refresh.log"
echo ===== run started %DATE% %TIME% ===== >> "%~dp0refresh.log"
python refresh.py --once >> "%~dp0refresh.log" 2>&1
echo ===== run finished %DATE% %TIME% (exit %ERRORLEVEL%) ===== >> "%~dp0refresh.log"
