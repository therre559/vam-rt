@echo off
setlocal
title VaMRT - store the OpenRouter key
echo This stores your OpenRouter key in the Windows variable OPENROUTER_API_KEY, for your Windows account.
echo It is for the VaMRT motion prompter only. Voxta needs the same key too: paste it by hand into
echo Voxta's OpenRouter module. The key is not written to any file and is not shown here.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\set_key.ps1"
echo.
pause
endlocal
