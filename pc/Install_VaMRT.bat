@echo off
rem  Install_VaMRT.bat - starts install.ps1 (the PC side of VaMRT in one script). Safe to run again: it continues where it stopped.
rem  "-ExecutionPolicy Bypass" applies to this one window only; it changes no Windows setting.
rem  Options are passed on, for example:  Install_VaMRT.bat -CheckOnly      Install_VaMRT.bat -VamDir "D:\VaM"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
echo.
pause
