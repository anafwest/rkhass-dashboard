@echo off
chcp 65001 >nul
REM تثبيت التشغيل التلقائي: وكيل السحب يعمل مع كل تشغيل للجهاز + سحب احتياطي كل ساعة
REM شغّل هذا الملف مرة واحدة كمسؤول على جهاز السحب الداخلي
cd /d "%~dp0.."
schtasks /create /tn "RkhassAgent" /tr "\"%~dp0run_agent.bat\"" /sc onlogon /delay 0002:00 /rl limited /f
schtasks /create /tn "RkhassHourlyPull" /tr "python \"%CD%\agent\internal_agent.py\" --once" /sc hourly /mo 1 /rl limited /f
echo.
echo تم التثبيت:
echo  - RkhassAgent: يبدأ مع تسجيل الدخول (بعد دقيقتين) ويفتح Chrome تلقائيا ويسحب كل ساعة
echo  - RkhassHourlyPull: سحب احتياطي كل ساعة حتى لو لم يعمل الوكيل
echo.
echo أول تشغيل الآن:
python agent\internal_agent.py --dry-run
pause
