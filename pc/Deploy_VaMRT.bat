@echo off
setlocal EnableExtensions
title VaMRT deploy

rem =====================================================================
rem  Deploy_VaMRT.bat - put the repo's files into the live ARDY / VaM folders, safely.
rem  No arguments (double-click): a DRY RUN of every layer. It shows what would change and writes nothing live.
rem  To copy, from a console of your own:   pc\Deploy_VaMRT.bat --apply --layer face
rem  It asks for a typed yes for every file, every time. Other options: pc\tools\deploy.py --help
rem  First time: copy pc\tools\deploy_targets.example.json to local\deploy_targets.json and fill in the live folders.
rem =====================================================================
cd /d "%~dp0.."
python pc\tools\deploy.py %*
echo.
pause
endlocal
