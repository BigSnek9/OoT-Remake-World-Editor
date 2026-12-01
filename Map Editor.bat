@echo off
rem Starts the map editor in its own window (a small server on this PC only). Close the editor window to stop it.
rem This console stays minimized; it shows messages if something goes wrong.
rem Uses the Python 3.14 that comes with the game's builder, the first one that has every module the editor needs (zstd for the game's files,
rem texture2ddecoder, numpy, PIL): Hookshot's builder, HeyListen's (v0.4.0's has no texture2ddecoder or PIL, so Hookshot's is tried first), the
rem Longshot Launcher's when installed (its toolchains in %LOCALAPPDATA%\LongshotLauncher), else a portable Longshot Launcher's: its folder is asked
rem for once and the Python found there kept in builder_python.txt beside this file.
rem It is found before the console is minimized, so the question, or "not found", can be seen.
rem Which game the editor works with (its files, its mods folder, Play) is chosen in the editor, beside Play (oot\runner.py).
rem (re-runs itself minimized through "cmd /c call": a plain start "%~f0" breaks on an & in the folder's path. No labels or goto: this file
rem has LF line ends, and cmd misreads labels in those)
setlocal
if "%ZM_MIN%"=="1" if defined PY (
  "%PY%" -X utf8 -I "%~dp0server.py" --app %*
  if errorlevel 1 pause
  exit /b
)
set "PY="
set "NEED=import compression.zstd, texture2ddecoder, numpy, PIL"
for %%B in (HookshotBuilder HeyListenBuilder) do for /d %%V in ("%LOCALAPPDATA%\%%B\versions\*") do if not defined PY if exist "%%V\HookshotBuilder\tools\python\python.exe" ("%%V\HookshotBuilder\tools\python\python.exe" -c "%NEED%" >nul 2>&1 && set "PY=%%V\HookshotBuilder\tools\python\python.exe")
for /d %%V in ("%LOCALAPPDATA%\LongshotLauncher\toolchains\*") do if not defined PY if exist "%%V\LongshotBuilder\tools\python\python.exe" ("%%V\LongshotBuilder\tools\python\python.exe" -c "%NEED%" >nul 2>&1 && set "PY=%%V\LongshotBuilder\tools\python\python.exe")
if not defined PY if exist "%~dp0builder_python.txt" for /f "usebackq delims=" %%P in ("%~dp0builder_python.txt") do if not defined PY if exist "%%~P" ("%%~P" -c "%NEED%" >nul 2>&1 && set "PY=%%~P")
set "ASK=-"
if not defined PY echo The map editor needs the Python that comes with the game's builder (the Longshot Launcher, or Hookshot's or HeyListen's builder).
if not defined PY echo None was found in the usual places. If your Longshot Launcher is a portable one, paste its folder (the one with
if not defined PY echo LongshotLauncher-data in it) and press Enter. To stop, just press Enter.
if not defined PY set /p "ASK=> "
set "ASK=%ASK:"=%"
if not "%ASK%"=="-" for /d %%V in ("%ASK%\LongshotLauncher-data\toolchains\*" "%ASK%\toolchains\*" "%ASK%\versions\*") do if not defined PY for %%N in (LongshotBuilder HookshotBuilder) do if not defined PY if exist "%%V\%%N\tools\python\python.exe" ("%%V\%%N\tools\python\python.exe" -c "%NEED%" >nul 2>&1 && set "PY=%%V\%%N\tools\python\python.exe")
if not "%ASK%"=="-" if defined PY > "%~dp0builder_python.txt" echo "%PY%"
if not defined PY (
  echo.
  echo No builder Python was found. Install the Longshot Launcher and build the game in it once, then start the map editor again.
  pause
  exit /b 1
)
set ZM_MIN=1
start "Map Editor (server)" /min cmd /c call "%~f0" %*
exit /b
