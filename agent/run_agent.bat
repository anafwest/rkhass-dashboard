@echo off
chcp 65001 >nul
REM وكيل السحب — الجهاز المرتبط بالشبكة الداخلية (مرتبط سابقًا: Chrome + CDP 9222)
cd /d "%~dp0.."
echo [%date% %time%] بدء وكيل السحب الداخلي >> agent\agent_log.txt
python agent\internal_agent.py >> agent\agent_log.txt 2>&1
