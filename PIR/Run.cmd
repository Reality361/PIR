@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist "temp" mkdir "temp"
set "TEMP=%CD%\temp"
set "TMP=%CD%\temp"
if exist "C:\Workspace\Python312\python.exe" if not exist "runtime\python.exe" goto workspace
if exist "runtime\python.exe" goto portable
where py.exe >nul 2>nul
if errorlevel 1 goto tryPython
py -3 -I -c "import sys,sqlite3; assert sys.version_info >= (3,10); sqlite3.connect(':memory:').execute('CREATE VIRTUAL TABLE t USING fts5(x)')" >nul 2>nul
if not errorlevel 1 goto pyLauncher
:tryPython
where python.exe 2>nul | findstr /I /V "WindowsApps" >nul
if errorlevel 1 goto install
python -I -c "import sys,sqlite3; assert sys.version_info >= (3,10); sqlite3.connect(':memory:').execute('CREATE VIRTUAL TABLE t USING fts5(x)')" >nul 2>nul
if not errorlevel 1 goto pythonPath
:install
echo PIR needs Python 3.10+ with SQLite FTS5.
echo Optional local runtime: official Python 3.14.11 for Windows x64, 12.1 MB.
echo Source: https://www.python.org/downloads/release/python-31411/
echo This will only add a runtime folder here. No administrator access needed.
choice /c YN /m "Download and verify Python in this folder now"
if errorlevel 2 exit /b 1
if exist runtime goto failed
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $dir=Join-Path (Get-Location) ('setup-'+[guid]::NewGuid().ToString('N')); New-Item -Type Directory -Path $dir | Out-Null; $zip=Join-Path $dir 'python.zip'; $target=Join-Path $dir 'runtime'; try { Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip' -OutFile $zip; if((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'){throw 'Unexpected SHA256'}; Expand-Archive -LiteralPath $zip -DestinationPath $target; [IO.Directory]::Move($target,(Join-Path (Get-Location) 'runtime')) } finally {Remove-Item -LiteralPath $dir -Recurse -Force}"
if errorlevel 1 goto failed
:portable
"runtime\python.exe" -I -B -X pycache_prefix="%~dp0temp\launcher-pycache" -X utf8 app.py %*
exit /b %errorlevel%
:pyLauncher
py -3 -I -B -X pycache_prefix="%~dp0temp\launcher-pycache" -X utf8 app.py %*
exit /b %errorlevel%
:pythonPath
python -I -B -X pycache_prefix="%~dp0temp\launcher-pycache" -X utf8 app.py %*
exit /b %errorlevel%
:failed
echo Setup failed. Check the network, or install Python 3.10+ from python.org.
exit /b 1
:workspace
"C:\Workspace\Python312\python.exe" -I -B -X pycache_prefix="%~dp0temp\launcher-pycache" -X utf8 app.py %*
exit /b %errorlevel%
