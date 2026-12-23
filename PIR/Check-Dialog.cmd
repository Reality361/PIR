@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
title PIR - Check-Dialog
call Run.cmd --check-dialog
set "rc=%errorlevel%"
pause
exit /b %rc%
