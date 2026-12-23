@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
title PIR - Check-MCP
call Run.cmd --check-mcp
set "rc=%errorlevel%"
pause
exit /b %rc%
