@echo off
setlocal
pushd "%~dp0"
".venv\Scripts\python.exe" -m tijian %*
set EC=%ERRORLEVEL%
popd
exit /b %EC%
