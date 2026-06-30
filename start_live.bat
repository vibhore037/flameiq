@echo off
REM ============================================================
REM  start_live.bat -- Windows one-click launcher for the
REM  DHT Flare Intelligence live system
REM ============================================================
REM
REM  Double-clicking this file starts both components in their
REM  own windows:
REM    1. live_monitor.py     -- scores risk every 60 seconds
REM    2. live_dashboard.py   -- web dashboard at localhost:8501
REM
REM  Close the windows individually to stop each component.
REM ============================================================

echo Starting DHT Flare Intelligence live system...
echo.

REM Start the continuous risk monitor in a new console window
start "DHT Live Monitor" cmd /k "cd /d %~dp0 && python live_monitor.py"

REM Give the monitor 5 seconds to produce its first log entry
timeout /t 5 /nobreak >nul

REM Start the Streamlit dashboard in another new console window.
REM Use --server.address 0.0.0.0 to make it accessible from other
REM machines on the plant network (remove for localhost-only).
start "DHT Live Dashboard" cmd /k "cd /d %~dp0 && streamlit run live_dashboard.py --server.address 0.0.0.0"

echo Both components launched.
echo.
echo Monitor window: shows risk score every 60 seconds
echo Dashboard:      open http://localhost:8501 in your browser
echo                  (or http://YOUR-PC-IP:8501 from another machine)
echo.
pause
