@echo off
rem SPDX-FileCopyrightText: 2026 puppi3-music
rem SPDX-License-Identifier: AGPL-3.0-or-later
rem
rem Runs tools\probe.py in its own virtual environment (tools\venv-midi),
rem making it on the first run. Every argument goes to the probe, e.g.
rem   run_probe.bat --list
rem Reinstalls the packages whenever requirements.txt changes.
setlocal

set "HERE=%~dp0"
if "%HERE:~0,2%"=="\\" goto unc

set "VENV=%HERE%venv-midi"
set "VPY=%VENV%\Scripts\python.exe"
set "REQ=%HERE%requirements.txt"
set "STAMP=%VENV%\requirements.installed.txt"

if exist "%VPY%" goto check_stamp
if exist "%VENV%" rmdir /s /q "%VENV%"
echo First run: making a Python environment in %VENV% ...
py -3 -m venv "%VENV%" >nul 2>&1
if exist "%VPY%" goto install
if exist "%VENV%" rmdir /s /q "%VENV%"
python -m venv "%VENV%" >nul 2>&1
if exist "%VPY%" goto install
if exist "%VENV%" rmdir /s /q "%VENV%"
goto no_python

:check_stamp
if not exist "%STAMP%" goto install
fc /b "%REQ%" "%STAMP%" >nul 2>&1
if errorlevel 1 goto install
goto run

:install
if exist "%STAMP%" del "%STAMP%"
echo Installing the MIDI packages ...
"%VPY%" -m pip install --upgrade pip
if errorlevel 1 goto download_failed
"%VPY%" -m pip install -r "%REQ%"
if errorlevel 1 goto download_failed
"%VPY%" -c "import mido, rtmidi"
if errorlevel 1 goto broken_backend
copy /y "%REQ%" "%STAMP%" >nul
echo Ready.

:run
"%VPY%" "%HERE%probe.py" %*
set "CODE=%ERRORLEVEL%"
if "%CODE%"=="0" exit /b 0
echo.
echo The probe exited with code %CODE%.
pause
exit /b %CODE%

:unc
echo This folder is on a network path (%HERE%), which Windows can't run
echo batch files from. Map it to a drive letter (File Explorer: Map network
echo drive) and run run_probe.bat from there.
pause
exit /b 1

:no_python
echo Couldn't find a Python that can make a virtual environment.
echo Check what these print:   py -3 --version   and   python --version
echo You need Python 3.8 or later from python.org. The "python" that opens
echo the Microsoft Store is only a placeholder and can't be used.
pause
exit /b 1

:download_failed
echo Installing the packages failed. Either the download didn't work (check
echo the network) or there is no ready-made package for this Python version:
"%VPY%" --version
echo Running this again retries the install.
pause
exit /b 1

:broken_backend
echo The packages installed but won't import, so the MIDI backend itself is
echo broken on this machine. Delete the venv-midi folder and run this again;
echo if that doesn't help, try a different Python version.
pause
exit /b 1
