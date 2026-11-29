@echo off
REM Windows build script for EstiSketch conda package

python packaging\build_native_3d.py
if errorlevel 1 exit 1

python -m pip install . --no-deps --no-build-isolation --ignore-installed -vv
if errorlevel 1 exit 1

if not exist "%PREFIX%\Menu" mkdir "%PREFIX%\Menu"
if errorlevel 1 exit 1

copy /Y "menu\estisketch-menu.json" "%PREFIX%\Menu\estisketch-menu.json"
if errorlevel 1 exit 1

copy /Y "packaging\estisketch_128.png" "%PREFIX%\Menu\estisketch.png"
if errorlevel 1 exit 1

python "packaging\make_ico.py" "packaging\estisketch_128.png" "%PREFIX%\Menu\estisketch.ico"
if errorlevel 1 exit 1

if not exist "%PREFIX%\share\estisketch\examples\demo_houses" mkdir "%PREFIX%\share\estisketch\examples\demo_houses"
if errorlevel 1 exit 1
copy /Y "examples\demo_houses\*.xml" "%PREFIX%\share\estisketch\examples\demo_houses\"
if errorlevel 1 exit 1

if not exist "%PREFIX%\share\estisketch\examples\bathroom_remodel" mkdir "%PREFIX%\share\estisketch\examples\bathroom_remodel"
if errorlevel 1 exit 1
copy /Y "examples\bathroom_remodel\*.xml" "%PREFIX%\share\estisketch\examples\bathroom_remodel\"
if errorlevel 1 exit 1
