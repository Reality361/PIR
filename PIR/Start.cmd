@echo off
setlocal
cd /d "%~dp0"
title PIR - Local workspace
call Run.cmd
if errorlevel 1 pause
