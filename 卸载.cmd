@echo off
setlocal
"%~dp0..\data\apps\ok-ww\python\python.exe" -X utf8 "%~dp0tools\uninstall.py" %*
pause
