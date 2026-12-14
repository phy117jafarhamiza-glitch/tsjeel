@echo off
rem Copy your college data to the online database (Neon). See DEPLOY.md.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\migrate-online.ps1"
