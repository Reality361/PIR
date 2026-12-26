@echo off
setlocal DisableDelayedExpansion
set "PIR_CALLER=%CD%"
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
title PIR - Preview Codex
call Run.cmd --codex preview %*
set "rc=%errorlevel%"
if /i "%PIR_CALLER%\"=="%~dp0" pause
exit /b %rc%
