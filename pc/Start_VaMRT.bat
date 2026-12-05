@echo off
setlocal EnableExtensions
title VaMRT launcher

rem =====================================================================
rem  Start_VaMRT.bat - one click: the ARDY motion stream + the motion prompter (two windows).
rem  All settings live in config.bat (Install_VaMRT.bat writes it; or copy config.example.bat the first time).
rem  The language-model key is NOT in config.bat: it is read from the Windows user variable OPENROUTER_API_KEY.
rem  Then start VaM and Voxta the way you normally do.
rem =====================================================================
if not exist "%~dp0config.bat" goto :missing_config
call "%~dp0config.bat"
rem  3 Dec: the stream and the prompter write their logs into the "logs" folder next to this file (the scripts' own default is
rem  a fixed folder on the author's PC). Collect_Logs.bat looks here. A VAMRT_LOG_DIR you have set yourself is kept.
if not defined VAMRT_LOG_DIR set "VAMRT_LOG_DIR=%~dp0logs"
set "PROMPT_FILE=%WORK_DIR%\prompt.txt"
if not exist "%WORK_DIR%" mkdir "%WORK_DIR%"
set "VAMRT_PROMPT_FILE=%PROMPT_FILE%"
set "VAMRT_CONVERTER=%CONVERTER%"
set "VAMRT_OUT_DIR=%WORK_DIR%\out"
set "VAMRT_METRICS_FILE=%WORK_DIR%\metrics.tsv"

rem ---------------------------------------------------------------------
rem  Derived paths (no need to edit)
rem ---------------------------------------------------------------------
set "STREAM_OUT=%VAM_DIR%\Saves\Animation\ardy"
set "REQUEST_FILE=%VAM_DIR%\Saves\PluginData\ardy_request.json"
set "WORLD_FILE=%VAM_DIR%\Saves\PluginData\vamrt_world.json"
set "PY=%CONDA_ROOT%\envs\%CONDA_ENV%\python.exe"
set "ACTIVATE=%CONDA_ROOT%\Scripts\activate.bat"

if /i "%~1"=="stream" goto :run_stream
if /i "%~1"=="prompter" goto :run_prompter

:launch
echo ==============================================
echo   VaMRT launcher
echo ==============================================
echo.
if not exist "%ACTIVATE%" goto :missing_conda
if not exist "%PY%" goto :missing_conda
if not exist "%ARDY_DIR%\scripts\ardy_stream.py" goto :missing_ardy
if not exist "%ARDY_DIR%\scripts\motion_prompter.py" goto :missing_ardy
if not exist "%CONVERTER%" goto :missing_converter
if not exist "%VAM_DIR%\Saves" goto :missing_vam
if "%MOTION_LLM_KEY%"=="" goto :missing_key
if /i "%MOTION_LLM_KEY%"=="PASTE-YOUR-KEY-HERE" goto :missing_key

rem  4 Dec: exactly one text encoder. ARDY's own default ("auto") asks a service at 127.0.0.1:9550 first and loads a second
rem  copy when nothing answers in time; on the 16 GB laptop that put two encoders on the card (stream logs of 4 Dec, 12:15:49,
rem  13:39:40 and 14:00:15: "Text encoder service is unreachable, falling back to local"; 15.8 GB in use, VaM at 9 FPS).
rem  So the launcher decides, and the stream never falls back by itself:
rem    TEXT_ENCODER_URL empty in config.bat -> TEXT_ENCODER_MODE=local: the stream loads its own encoder and asks no service.
rem    TEXT_ENCODER_URL set                 -> wait up to about 3 minutes for the service, then TEXT_ENCODER_MODE=api: the
rem                                            stream uses the service only.
set "TEXT_ENCODER_MODE=local"
if "%TEXT_ENCODER_URL%"=="" goto :encoder_ok
echo Checking the text encoder at %TEXT_ENCODER_URL% ...
set /a ENC_TRIES=0
:encoder_wait
"%PY%" -c "import urllib.request;urllib.request.urlopen('%TEXT_ENCODER_URL%',timeout=4)" 2>nul
if not errorlevel 1 goto :encoder_up
set /a ENC_TRIES+=1
if %ENC_TRIES% geq 30 goto :encoder_down
if %ENC_TRIES%==1 echo   No answer yet. Waiting up to 3 minutes: an encoder that was only just started needs a minute or two to load.
timeout /t 4 /nobreak >nul
goto :encoder_wait
:encoder_up
echo   encoder service is up
set "TEXT_ENCODER_MODE=api"
goto :encoder_ok
:encoder_down
echo.
echo   The text encoder at %TEXT_ENCODER_URL% did not answer after 3 minutes.
echo   If it runs on another PC: start Start_Encoder.bat there and wait for
echo   "Running on http://0.0.0.0:9550".
echo   Y = start anyway and load the encoder on THIS PC's graphics card (about 8.5 GB).
echo       Close any encoder window on this PC first, or there will be two copies on
echo       the card and everything slows to a crawl.
echo   N = stop here.
choice /c YN /m "Start anyway"
if errorlevel 2 goto :end
set "TEXT_ENCODER_MODE=local"
:encoder_ok

echo Checking the language model at %LLM_URL% ...
"%PY%" "%ARDY_DIR%\scripts\motion_prompter.py" --url "%LLM_URL%" --ping
if errorlevel 1 goto :llm_down
goto :llm_ok

:llm_down
echo.
echo The language model did not answer. Check the internet connection and the
echo key in the Windows user variable OPENROUTER_API_KEY. Common requests (sit,
echo stand, dance, walk, wave) still work without it, but anything else will not.
choice /c YN /m "Start anyway"
if errorlevel 2 goto :end

:llm_ok
if not "%RESET_PROMPT%"=="1" goto :reset_done
>"%PROMPT_FILE%" echo A person stands upright.
:reset_done

if not defined VOXTA_EXE goto :voxta_done
for %%I in ("%VOXTA_EXE%") do set "VOXTA_DIR=%%~dpI."
echo Starting Voxta ...
start "Voxta" /d "%VOXTA_DIR%" "%VOXTA_EXE%"
:voxta_done

echo.
echo Starting the ARDY stream ...
start "ARDY stream" cmd /k call "%~f0" stream
timeout /t 3 /nobreak >nul
echo Starting the motion prompter ...
start "Motion prompter" cmd /k call "%~f0" prompter

echo.
echo ----------------------------------------------------------------
echo  Two windows have opened. The stream takes about a minute to load:
echo  it is ready when it prints "Type a prompt to change what the
echo  character does". Then start VaM (and Voxta) as usual.
echo  This window can be closed.
echo.
echo  One PC: do NOT also run Start_Encoder.bat. The stream window holds
echo  the text encoder; a second copy fills the graphics card.
echo.
echo  To stop everything, close the two windows.
echo ----------------------------------------------------------------
echo.
pause
goto :end

:run_stream
title ARDY stream
rem  4 Dec: the launcher window sets TEXT_ENCODER_MODE and this window inherits it. Started on its own ("Start_VaMRT.bat stream")
rem  the same rule applies, without the wait: no address in config.bat = the stream's own encoder, an address = the service only.
if defined TEXT_ENCODER_MODE goto :mode_set
set "TEXT_ENCODER_MODE=api"
if "%TEXT_ENCODER_URL%"=="" set "TEXT_ENCODER_MODE=local"
:mode_set
if /i "%TEXT_ENCODER_MODE%"=="local" echo Text encoder: loaded by this window, on this PC's graphics card (about 8.5 GB). Do not run Start_Encoder.bat as well.
if /i "%TEXT_ENCODER_MODE%"=="api" echo Text encoder: the service at %TEXT_ENCODER_URL% (nothing is loaded on this PC for it).
call "%ACTIVATE%" "%CONDA_ENV%"
cd /d "%ARDY_DIR%"
rem  2 Dec: the scripts run on ARDY's Core model. An ARDY from the 1.0 setup defaults to SOMA, and the stream then stops with
rem  "This script only supports the Core skeleton". A config.bat written by 1.0 has no --model, so it is added here.
echo %STREAM_OPTS% | findstr /c:"--model" >nul || set "STREAM_OPTS=%STREAM_OPTS% --model core"
python scripts\ardy_stream.py --prompt-file "%PROMPT_FILE%" %STREAM_OPTS% --world-file "%WORLD_FILE%" --converter "%CONVERTER%" --out-dir "%STREAM_OUT%"
echo.
echo The stream has stopped.
pause
goto :end

:run_prompter
title Motion prompter
call "%ACTIVATE%" "%CONDA_ENV%"
cd /d "%ARDY_DIR%"
python scripts\motion_prompter.py --url "%LLM_URL%" --prompt-file "%PROMPT_FILE%" --watch "%REQUEST_FILE%" --world-file "%WORLD_FILE%" %PROMPTER_OPTS%
echo.
echo The motion prompter has stopped.
pause
goto :end

:missing_key
echo The language-model key was not found: the Windows user variable OPENROUTER_API_KEY is not set (Start menu, type "environment", "Edit environment variables for your account", New; then open a new window). Do not put the key in a file.
goto :fail

:missing_conda
echo Could not find conda or the "%CONDA_ENV%" environment. Looked for:
echo   %ACTIVATE%
echo   %PY%
echo Edit CONDA_ROOT in config.bat (or run Install_VaMRT.bat).
goto :fail

:missing_ardy
echo Could not find ardy_stream.py and motion_prompter.py in:
echo   %ARDY_DIR%\scripts
echo Run Install_VaMRT.bat, or edit ARDY_DIR in config.bat.
goto :fail

:missing_converter
echo Could not find the converter:
echo   %CONVERTER%
echo Run Install_VaMRT.bat, or edit CONVERTER in config.bat.
goto :fail

:missing_vam
echo Could not find your VaM folder (no Saves folder in):
echo   %VAM_DIR%
echo Edit VAM_DIR in config.bat.
goto :fail

:missing_config
echo There is no config.bat next to this file. Run Install_VaMRT.bat once, or copy config.example.bat to config.bat and edit it.
goto :fail

:fail
echo.
pause

:end
endlocal
exit /b
