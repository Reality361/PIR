@echo off
setlocal DisableDelayedExpansion
set "PIR_CALLER=%CD%"
cd /d "%~dp0"
chcp 65001 >nul
title PIR - Automation
call Run.cmd --automation %*
set "rc=%errorlevel%"
pause
exit /b %rc%
