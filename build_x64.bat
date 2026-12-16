@echo off
setlocal
call "C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvarsall.bat" x64 >nul
cd /d "%~dp0"
cl.exe /nologo /LD /O2 /MT /EHsc /W4 /utf-8 spatial_engine.cpp /Fo"%TEMP%\spatial_engine_x64.obj" /Fe:"addon_root\globalPlugins\myCursor\spatial_engine_x64.dll" /link /NOIMPLIB /NOEXP
exit /b %errorlevel%
