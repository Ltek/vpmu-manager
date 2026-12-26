@echo off
rem Runs VPMU Manager in this window, showing what it does (to troubleshoot).
set "VPMU_MANAGER_CONSOLE=1"
call "%~dp0run_manager.bat" %*
