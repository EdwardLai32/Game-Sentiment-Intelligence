@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set "V=.venv\Scripts"
if exist "%V%\python.exe" goto setup
where py.exe >nul 2>&1
if errorlevel 1 (
  python.exe -m venv .venv
) else (
  py.exe -3.11 -m venv .venv
)
if errorlevel 1 goto failed
:setup
"%V%\python.exe" -c "import importlib.util as i,sys;sys.exit(not all(i.find_spec(n) for n in ['torch','transformers','numpy','filelock','mcp','uvicorn','fastapi']))"
if not errorlevel 1 goto run
echo Setting up the local environment. The NVIDIA build is several GB.
"%V%\python.exe" -m pip install --disable-pip-version-check uv
if errorlevel 1 goto failed
set "TORCH_INDEX=cpu"
where nvidia-smi.exe >nul 2>&1
if not errorlevel 1 set "TORCH_INDEX=cu128"
"%V%\uv.exe" pip install --python "%V%\python.exe" torch==2.9.1 --index-url "https://download.pytorch.org/whl/%TORCH_INDEX%"
if errorlevel 1 goto failed
"%V%\uv.exe" pip install --python "%V%\python.exe" -r requirements.txt
if errorlevel 1 goto failed
:run
echo Game Sentiment Intelligence at http://127.0.0.1:8765
echo If this window stays open, press Ctrl+C here to stop.
"%V%\python.exe" -m gsi.control start
if errorlevel 1 goto failed
exit /b 0
:failed
echo Setup or launch failed. See README.md for the Python 3.11 setup steps.
pause
exit /b 1
