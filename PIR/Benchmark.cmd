@echo off
setlocal
cd /d "%~dp0"
title PIR - Benchmark
call Run.cmd --benchmark
pause
