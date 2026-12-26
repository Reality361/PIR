@echo off
setlocal DisableDelayedExpansion
set "PIR_CALLER=%CD%"
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
title PIR - Dialog Codex
set "PIR_CENTER=1"
call Run.cmd --codex dialog %*
set "rc=%errorlevel%"
if /i "%PIR_CALLER%\"=="%~dp0" pause
exit /b %rc%
