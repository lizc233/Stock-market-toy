@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -ResearchV2 -HistoryPersistence -MarketAnalysis
if errorlevel 1 pause
