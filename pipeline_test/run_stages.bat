@echo off
rem Runs run_stages.py in the ArcGIS Pro Python environment. Arguments are passed through.
call "C:\Program Files\ArcGIS\Pro\bin\Python\scripts\propy.bat" "%~dp0run_stages.py" %*
exit /b %errorlevel%
