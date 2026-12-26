@echo off
setlocal DisableDelayedExpansion
set "PIR_CALLER=%CD%"
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
title PIR - Auto Codex
call Run.cmd --codex auto %*
set "rc=%errorlevel%"
if /i "%PIR_CALLER%\"=="%~dp0" pause
exit /b %rc%
