@echo off
setlocal
cd /d "%~dp0"
title PIR 0.8.8 Full-Test
if not exist "setup.py" (
    echo Please extract the entire ZIP before running Install.cmd.
    pause
    exit /b 1
)
if exist "C:\Workspace\Python312\python.exe" goto userpython
if exist "D:\PIR\runtime\python.exe" goto bundled
where py.exe >nul 2>nul
if not errorlevel 1 goto launcher
python.exe -I -B -X utf8 "setup.py" --full-test
goto done
:userpython
"C:\Workspace\Python312\python.exe" -I -B -X utf8 "setup.py" --full-test
goto done
:bundled
"D:\PIR\runtime\python.exe" -I -B -X utf8 "setup.py" --full-test
goto done
:launcher
py -3 -I -B -X utf8 "setup.py" --full-test
:done
set "rc=%errorlevel%"
pause
exit /b %rc%
