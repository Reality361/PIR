@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
title PIR 0.7 - Disconnect-Codex
call Run.cmd --codex remove
set "rc=%errorlevel%"
pause
exit /b %rc%
