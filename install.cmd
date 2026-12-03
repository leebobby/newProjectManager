@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\bootstrap.ps1" install
exit /b %ERRORLEVEL%
