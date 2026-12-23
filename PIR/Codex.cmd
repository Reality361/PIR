@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
title PIR 0.7 - Codex
call Run.cmd --codex route
set "rc=%errorlevel%"
pause
exit /b %rc%
