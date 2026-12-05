@echo off
rem  Collect_Logs.bat - gathers the logs a bug report needs into one zip on your Desktop.
rem  It searches them for keys first and makes no zip if it finds one. It asks before it includes the Voxta log
rem  (which contains the chat), and tells you what else is in the logs (your Windows user name, in file paths).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\collect_logs.ps1" %*
echo.
pause
