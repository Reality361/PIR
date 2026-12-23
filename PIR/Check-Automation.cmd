@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
title PIR - Check-Automation
call Run.cmd --check-automation
set "rc=%errorlevel%"
pause
exit /b %rc%
