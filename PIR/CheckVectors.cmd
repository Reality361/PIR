@echo off
setlocal
cd /d "%~dp0"
title PIR - CheckVectors
call Run.cmd --benchmark --with-vectors
pause
