@echo off
title GramSaathi - Voice-Based Micro-Finance Buddy
echo Starting GramSaathi server...
cd /d "%~dp0"
start "" http://127.0.0.1:8080
python app.py
pause
