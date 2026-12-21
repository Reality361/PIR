@echo off
setlocal
cd /d "%~dp0"
title PIR - Private Ollama
call Run.cmd --serve-model
if errorlevel 1 pause
