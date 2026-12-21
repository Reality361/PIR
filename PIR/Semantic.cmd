@echo off
setlocal
cd /d "%~dp0"
title PIR - Semantic
call Run.cmd --semantic-service
pause
