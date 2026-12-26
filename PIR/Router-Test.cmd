@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
title PIR - Router-Test
call Run.cmd --router-test %*
set "rc=%errorlevel%"
pause
exit /b %rc%
