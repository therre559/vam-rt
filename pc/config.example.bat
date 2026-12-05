@echo off
rem =====================================================================
rem  VaMRT config - copy this file to config.bat and fill in YOUR paths (Install_VaMRT.bat does both). config.bat is yours
rem  and is never shared; config.example.bat is the template that ships. Your API key does NOT go in here or in any other
rem  file: it lives in the Windows user variable OPENROUTER_API_KEY (see below).
rem =====================================================================

rem Where the install put things (defaults match Install_VaMRT.bat and setup.bat; change only if you moved them)
set "VAMRT_ROOT=%~dp0"
set "CONDA_ROOT=%USERPROFILE%\Miniconda3"
set "CONDA_ENV=ardy"
set "ARDY_DIR=%VAMRT_ROOT%ardy"
set "CONVERTER=%VAMRT_ROOT%ardy2bvh\ardy2bvh.py"
set "WORK_DIR=%VAMRT_ROOT%work"

rem Your VaM folder (the one with VaM.exe and a Saves folder)
set "VAM_DIR=C:\VaM"

rem The language model the motion prompter uses (any OpenAI-compatible endpoint). OpenRouter is the easy route.
rem The key is read from the Windows user variable OPENROUTER_API_KEY and is never written into a file. To set it:
rem Start menu, type "environment", open "Edit environment variables for your account", New, name OPENROUTER_API_KEY,
rem value = your key (the same one you gave Voxta), OK; then open a NEW window. Leave the line below as it is.
rem KoboldCpp / LM Studio / Ollama need no key: put any word after the = sign in the MOTION_LLM_KEY line, for example  local
set "LLM_URL=https://openrouter.ai/api/v1"
set "MOTION_LLM_KEY=%OPENROUTER_API_KEY%"
set "MOTION_LLM_MODEL=deepseek/deepseek-v3.2"

rem The text encoder. SINGLE PC: leave this empty and the stream loads the encoder itself (about 9.6 GB of the card in use with
rem VaM's demo scene: 24 GB and 16 GB are tested, 12 GB is not). Do NOT run Start_Encoder.bat on a single PC.
rem SECOND PC: run Start_Encoder.bat there and put its address here, for example http://192.168.1.50:9550
set "TEXT_ENCODER_URL="

rem Stream settings. --playback-speed must match the BVH Player's Speed (%%) in VaM: 0.9 = 90.
set "STREAM_OPTS=--history 40 --cfg-text 3 --hold-settle 2 --playback-speed 0.9 --steps 6 --move-speed 0.8 --move-accel 0.6 --commit-frames 16 --chunk-seconds 0.8 --model core"
set "PROMPTER_OPTS="

rem 1 = every launch starts with her standing still
set "RESET_PROMPT=1"
rem Optional: full path of Voxta.Server.exe to start it too
set "VOXTA_EXE="
