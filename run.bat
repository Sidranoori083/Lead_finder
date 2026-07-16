@echo off
REM =====================================================
REM  Business Outreach Lead Finder — One-click launcher
REM  No Python installation needed. Zero dependencies.
REM =====================================================
REM
REM Usage examples:
REM   run.bat                              (uses defaults in script)
REM   run.bat "Birmingham, UK"             (override region)
REM   run.bat "Leeds, UK" 200              (region + limit)
REM   run.bat "Leeds, UK" 200 leads.csv   (region + limit + output file)
REM
REM To permanently change region: open lead_finder_standalone.py
REM in Notepad and edit the REGION = line near the top.
REM =====================================================

cd /d "%~dp0"

echo.
echo ================================================
echo  Business Outreach Lead Finder
echo ================================================

python\python.exe lead_finder_standalone.py %*

echo.
if %errorlevel% == 0 (
    echo Done! Check leads_output.csv for your results.
) else (
    echo Something went wrong. Check the error message above.
)
echo.
pause
