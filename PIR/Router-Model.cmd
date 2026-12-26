@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
title PIR - Router-Model
call Run.cmd --router-model %*
set "rc=%errorlevel%"
pause
exit /b %rc%
