@echo off
setlocal
pushd "%~dp0" || exit /b 1
where node.exe >nul 2>nul || (echo Install Node.js 24 or newer and rerun setup. & goto :failed)
node -e "if (+process.versions.node.split('.')[0] < 24) process.exit(1)" || (echo Node.js 24 or newer is required. & goto :failed)
if /i "%~1"=="--help" goto :preview
if /i "%~1"=="-h" goto :preview
for %%G in (%*) do if /i "%%~G"=="--dry-run" goto :preview
node src/install.ts install --dry-run %* || goto :failed
call npm.cmd ci --ignore-scripts --no-fund --no-audit || goto :failed
node src/install.ts install %* || goto :failed
node src/config.ts codex || goto :failed
popd
exit /b 0
:preview
node src/install.ts install %* || goto :failed
popd
exit /b 0
:failed
popd
exit /b 1
