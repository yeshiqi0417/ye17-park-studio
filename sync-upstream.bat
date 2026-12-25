@echo off
chcp 65001 >nul
rem Sync upstream (zinan92/park-studio) into main, then rebase the ye17 brand branch.
rem Run from anywhere: the script cd's into its own folder (the repo root).
cd /d "%~dp0"
git fetch upstream
if errorlevel 1 goto err
git switch main || goto err
git merge --ff-only upstream/main || goto err
git push origin main || goto err
git switch ye17 || goto err
git rebase main || goto conflict
if errorlevel 1 goto conflict
git push --force-with-lease origin ye17 || goto err
echo.
echo Upstream synced. Now on ye17 branch.
echo If you edited files, commit and push as usual: git add -A ^&^& git commit -m "..." ^&^& git push
if "%SKILL_SYNC_NO_PAUSE%"=="1" exit /b 0
pause
exit /b 0

:conflict
echo.
echo Rebase hit a conflict. Resolve the files, then run:
echo   git add .
echo   git rebase --continue
echo   git push --force-with-lease origin ye17
echo To abort the sync: git rebase --abort
if "%SKILL_SYNC_NO_PAUSE%"=="1" exit /b 1
pause
exit /b 1

:err
echo.
echo Sync failed. Common causes:
echo   1. Your proxy client is not running, or the port changed.
echo      Check: git config --global --get http.https://github.com.proxy
echo   2. Remote 'upstream' or branch 'main' does not exist.
echo      Check: git remote -v  and  git branch -a
git switch ye17 >nul 2>nul
if "%SKILL_SYNC_NO_PAUSE%"=="1" exit /b 1
pause
exit /b 1
