@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"

rem Double-click this. It opens VPMU Manager in your browser; the app installs or updates VPMU itself.
rem VPMU Manager is updated only with "Check for app update" on the page.
rem run_manager_console.bat does the same in this window, to troubleshoot.

set "PY=%~dp0python\python.exe"
set "PYW=%~dp0python\pythonw.exe"
if not exist "%PY%" (
    set "PY=python"
    set "PYW=pythonw"
)
"%PY%" --version >nul 2>nul
if errorlevel 1 (
    echo Python was not found. Use the portable ZIP, which carries its own.
    pause
    exit /b 1
)

rem a downloaded update is copied in here, before the app starts, so nothing running is replaced
if exist "_update\ready\vpmu_manager.py" (
    if not exist "_previous" mkdir "_previous"
    robocopy "." "_previous" *.py *.html *.md /NFL /NDL /NJH /NJS /NP /R:2 /W:1 >nul
    robocopy "_update\ready" "." /E /XF run_manager.bat /NFL /NDL /NJH /NJS /NP /R:5 /W:2 >nul
    if errorlevel 8 (
        echo The update could not be copied. It will be tried again next time.
    ) else (
        rmdir /s /q "_update"
    )
)

if "%VPMU_MANAGER_CONSOLE%"=="1" (
    "%PY%" "%~dp0vpmu_manager.py" %*
    pause
    exit /b
)
echo Starting VPMU Manager...
start "" /D "%~dp0." "%PYW%" "%~dp0vpmu_manager.py" %*
exit /b 0
