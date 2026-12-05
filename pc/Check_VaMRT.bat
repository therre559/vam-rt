@echo off
rem  Check_VaMRT.bat - run it at any time: it tests each piece of a VaMRT install and says in plain words what works, what is
rem  missing, and what to do about it. It installs and changes nothing. It runs the installer's own checks and its self-test,
rem  plus: is Voxta there and running, is the VaM folder found with the plugin in it, is enough graphics card memory free.
rem  The self-test loads the models onto the graphics card for half a minute: on a card below 24 GB, close VaM first.
rem  What it prints is also added to pc\install_log.txt.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" -FullCheck %*
echo.
pause
