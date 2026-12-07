@echo off
chcp 65001 >nul
REM تثبيت مهمة مجدولة: سحب جديد كل ساعة + تشغيل الوكيل عند تسجيل الدخول
REM شغّل هذا الملف مرة واحدة كمسؤول على جهاز السحب الداخلي
cd /d "%~dp0.."
schtasks /create /tn "RkhassAgent" /tr "\"%~dp0run_agent.bat\"" /sc onlogon /rl limited /f
schtasks /create /tn "RkhassHourlyPull" /tr "python \"%CD%\agent\internal_agent.py\" --once" /sc hourly /mo 1 /rl limited /f
echo تم: RkhassAgent عند الدخول + RkhassHourlyPull كل ساعة
pause
