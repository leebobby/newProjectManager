@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\bootstrap.ps1" upgrade
exit /b %ERRORLEVEL%
