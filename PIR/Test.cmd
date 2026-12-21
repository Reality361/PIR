@echo off
setlocal
cd /d "%~dp0"
call Run.cmd --test
pause
