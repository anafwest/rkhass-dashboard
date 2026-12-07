# -*- coding: utf-8 -*-
"""internal_agent.py — وكيل السحب على الجهاز المرتبط بالشبكة الداخلية.

يعمل على نفس جهاز السحب الحالي (Chrome مسجّل الدخول على الأنظمة
الداخلية + جلسة CDP على المنفذ 9222). لا يحتاج أي إعداد شبكي جديد.

ماذا يفعل؟
  - نبض كل دقيقة (agent_status.json) لتعرف اللوحة أن الجهاز حي.
  - سحب إلزامي كل ساعة لحالة الطلبات (BLS تزايدي + UPS موثّق).
  - سحب فوري عند وصول طلب من زر اللوحة (sync_trigger.json في GitHub).
  - بعد كل سحب: توليد Parquet سريع + تدقيق أعداد + نشر مقيّد لـ GitHub.

التشغيل:
    python agent/internal_agent.py            # حلقة مستمرة (نبض + ساعة + طلبات)
    python agent/internal_agent.py --once     # سحب واحد الآن ثم خروج
    python agent/internal_agent.py --dry-run  # فحص جاهزية فقط (شبكة/Chrome) بلا سحب
الخروج: 0 نجاح | 2 يحتاج تسجيل دخول | 3 فحص الجاهزية فشل
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
RIYADH = ZoneInfo("Asia/Riyadh")
PY = sys.executable

CONFIG_FILE = os.path.join(BASE, "agent", "agent_config.json")
STATUS_FILE = os.path.join(BASE, "agent_status.json")
TRIGGER_FILE = os.path.join(BASE, "sync_trigger.json")
LOG_FILE = os.path.join(BASE, "agent", "agent_log.txt")
LOCK_FILE = os.path.join(BASE, "agent.lock")

DEFAULTS = {
    "device_name": socket.gethostname(),
    "poll_seconds": 60,
    "hourly_pull": True,
    "sources": ["bls", "ups"],
    "publish_branch": "main",
    "bls_script": "update_bls_delta.py",
    "ups_script": "ups_sync_fast.py",
    "pull_timeout_seconds": 2400,
    "heartbeat_commit_minutes": 15,
    "intranet_hosts": ["app.alriyadh.gov.sa", "ups-backoffice.alriyadh.gov.sa"],
    "cdp_port": 9222,
    # تشغيل تلقائي مع إقلاع الجهاز
    "auto_open_chrome": True,
    "chrome_path": "",
    "profile_dir": "chrome_profile",
    "login_url": "https://app.alriyadh.gov.sa/SSO/faces/login",
    "requests_url": "https://ups-backoffice.alriyadh.gov.sa/ar/building-license-department?activeTab=requests",
    "host_resolver": "MAP ups-backoffice.alriyadh.gov.sa 10.111.111.75",
    "chrome_start_wait_seconds": 45,
    "boot_network_wait_seconds": 120,
    "login_retry_minutes": 10,
}


def now() -> datetime:
    return datetime.now(RIYADH)


def iso(dt: datetime | None = None) -> str:
    return (dt or now()).isoformat(timespec="seconds")


def log(msg: str) -> None:
    line = f"[{iso()}] {msg}"
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    print(line, flush=True)


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


# ------------------------------------------------------------------ git
def git(*args: str, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=BASE, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=timeout)


def git_pull(cfg: dict) -> bool:
    r = git("pull", "--ff-only", "origin", cfg["publish_branch"])
    if r.returncode != 0:
        log(f"git pull فشل: {(r.stderr or '')[:200]}")
        return False
    return True


def publish_files(files: list[str], message: str, cfg: dict) -> tuple[bool, str]:
    """نشر مقيّد: ملفات محددة فقط، بلا force وبلا add -A."""
    existing = [f for f in files if os.path.exists(os.path.join(BASE, f))]
    if not existing:
        return False, "لا ملفات للنشر"
    git("add", "--", *existing)
    staged = [x.strip() for x in git("diff", "--cached", "--name-only").stdout.splitlines() if x.strip()]
    unexpected = [f for f in staged if f not in existing]
    if unexpected:
        git("reset", "--", *unexpected)
        return False, f"ملفات غير متوقعة أُزيلت من النشر: {unexpected}"
    if not staged:
        return True, "لا تغييرات"
    r = git("commit", "-m", message)
    if r.returncode != 0:
        return True, "لا تغييرات (commit)"
    p = git("push", "origin", cfg["publish_branch"])
    if p.returncode != 0:
        return False, f"push فشل: {(p.stderr or '')[:200]}"
    sha = git("rev-parse", "HEAD").stdout.strip()[:12]
    return True, f"نُشر {sha}"


# ------------------------------------------------------------------ حالة
def read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def write_status(cfg: dict, **over) -> dict:
    st = read_json(STATUS_FILE)
    st.update({
        "device": cfg["device_name"],
        "agent_version": "1.0",
        "heartbeat_at": iso(),
        "hourly_pull": cfg["hourly_pull"],
        "poll_seconds": cfg["poll_seconds"],
        "next_pull_due": st.get("next_pull_due"),
    })
    st.update(over)
    tmp = STATUS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATUS_FILE)
    return st


def count_rows() -> dict:
    """عدد صفوف الملفات الحالية كما ستراها اللوحة (Parquet أولًا)."""
    out = {}
    try:
        import pyarrow.parquet as pq
        for key, name in (("bls", "data.parquet"), ("ups", "ups_requests.parquet")):
            p = os.path.join(BASE, name)
            if os.path.exists(p):
                out[key] = {"rows": pq.ParquetFile(p).metadata.num_rows}
    except Exception:
        pass
    if not out:
        try:
            import pandas as pd
            if os.path.exists(os.path.join(BASE, "data.xlsx")):
                out["bls"] = {"rows": len(pd.read_excel(os.path.join(BASE, "data.xlsx"), usecols=[0]))}
            if os.path.exists(os.path.join(BASE, "ups_requests.xlsx")):
                out["ups"] = {"rows": len(pd.read_excel(os.path.join(BASE, "ups_requests.xlsx"), usecols=[0]))}
        except Exception:
            pass
    return out


# ------------------------------------------------------------------ جاهزية
def check_intranet(cfg: dict) -> dict:
    res = {}
    for host in cfg["intranet_hosts"]:
        try:
            s = socket.create_connection((host, 443), timeout=8)
            s.close()
            res[host] = "reachable"
        except Exception as e:
            res[host] = f"unreachable: {e}"
    return res


def check_cdp(cfg: dict) -> tuple[bool, str]:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{cfg['cdp_port']}/json/version", timeout=6) as r:
            data = json.loads(r.read())
        return True, str(data.get("Browser", "CDP ok"))
    except Exception as e:
        return False, f"Chrome CDP غير متاح على المنفذ {cfg['cdp_port']}: {e}"


def find_chrome(cfg: dict) -> str | None:
    import shutil as _sh
    candidates = [
        cfg.get("chrome_path", ""),
        os.environ.get("AGENT_CHROME_PATH", ""),
        os.environ.get("UPS_CHROME_PATH", ""),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        _sh.which("chrome") or "",
        _sh.which("google-chrome") or "",
        _sh.which("google-chrome-stable") or "",
    ]
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return None


def chrome_profile_dir(cfg: dict) -> str:
    p = cfg.get("profile_dir") or "chrome_profile"
    if not os.path.isabs(p):
        p = os.path.join(BASE, p)
    os.makedirs(p, exist_ok=True)
    return p


def start_chrome(cfg: dict) -> tuple[bool, str]:
    """فتح كروم المخصص تلقائيًا (نفس ملف/منفذ المحركات) على صفحة الدخول."""
    chrome = find_chrome(cfg)
    if not chrome:
        return False, "لم يُعثر على chrome.exe — ثبّت Chrome أو حدّد chrome_path في agent_config.json"
    prof = chrome_profile_dir(cfg)
    args = [
        chrome,
        f"--remote-debugging-port={cfg['cdp_port']}",
        "--remote-allow-origins=*",
        "--no-first-run",
        "--disable-popup-blocking",
        f"--user-data-dir={prof}",
    ]
    if cfg.get("host_resolver"):
        args.append(f"--host-resolver-rules={cfg['host_resolver']}")
    args.append(cfg["login_url"])
    log("فتح Chrome تلقائيًا على صفحة الدخول (بانتظار تسجيل الدخول اليدوي عند الحاجة)…")
    try:
        creation = 0x08000000 if os.name == "nt" else 0
        subprocess.Popen(args, creationflags=creation)
    except Exception as e:
        return False, f"تعذر تشغيل Chrome: {e}"
    deadline = time.time() + float(cfg.get("chrome_start_wait_seconds", 45))
    while time.time() < deadline:
        ok, _ = check_cdp(cfg)
        if ok:
            return True, "Chrome فُتح وCDP متاح"
        time.sleep(1)
    return False, "فُتح Chrome لكن CDP لم يستجب — أغلق كل نوافذ Chrome ثم أعد المحاولة"


def ensure_chrome(cfg: dict) -> tuple[bool, str]:
    """CDP متاح؟ وإلا افتح كروم تلقائيًا (إن كان مفعّلًا)."""
    ok, msg = check_cdp(cfg)
    if ok:
        return True, msg
    if not cfg.get("auto_open_chrome", True):
        return False, msg
    return start_chrome(cfg)


def preflight(cfg: dict, ensure: bool = False) -> tuple[bool, dict]:
    net = check_intranet(cfg)
    if ensure:
        cdp_ok, cdp_msg = ensure_chrome(cfg)
    else:
        cdp_ok, cdp_msg = check_cdp(cfg)
    net_ok = all(v == "reachable" for v in net.values())
    report = {"intranet": net, "chrome_cdp": cdp_msg, "chrome_ready": bool(cdp_ok),
              "ready": bool(net_ok and cdp_ok)}
    return report["ready"], report


# ------------------------------------------------------------------ سحب
def run_engine(script: str, cfg: dict) -> tuple[int, str]:
    log(f"تشغيل {script} …")
    t0 = time.time()
    try:
        r = subprocess.run([PY, os.path.join(BASE, script)], cwd=BASE,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=cfg["pull_timeout_seconds"])
        tail = (r.stdout + r.stderr)[-400:]
        log(f"{script} انتهى rc={r.returncode} خلال {int(time.time()-t0)}ث")
        return r.returncode, tail
    except subprocess.TimeoutExpired:
        return -1, "تجاوز مهلة السحب"
    except Exception as e:
        return -1, str(e)[:300]


def verify_counts() -> dict:
    """تدقيق أعداد ما بعد السحب — نفس منطق اللوحة."""
    sys.path.insert(0, BASE)
    from requests_app import model
    import pandas as pd
    report = {}
    try:
        bls = pd.read_excel(os.path.join(BASE, "data.xlsx"), dtype=str)
        bls["تصنيف"] = bls["وصف المرحلة"].map(model.classify_bls_stage)
        shown = bls[~bls["نوع الخدمة"].isin(model.EXCLUDED_SERVICES)]
        report["bls"] = model.verify_bls(bls, shown)
    except Exception as e:
        report["bls"] = [{"البند": "قراءة BLS", "النتيجة": "⚠️", "التفصيل": str(e)[:200]}]
    try:
        ups = pd.read_excel(os.path.join(BASE, "ups_requests.xlsx"), dtype=str, keep_default_na=False)
        report["ups"] = model.verify_ups(ups)
    except Exception as e:
        report["ups"] = [{"البند": "قراءة UPS", "النتيجة": "⚠️", "التفصيل": str(e)[:200]}]
    return report


def pull_all(cfg: dict, sources: list[str], reason: str) -> dict:
    """سحب كامل: محركات + Parquet + تدقيق + نشر."""
    started = iso()
    write_status(cfg, last_pull_started_at=started, last_pull_reason=reason, last_pull_status="running")
    ok_all, details = True, {}
    for src in sources:
        script = cfg["bls_script"] if src == "bls" else cfg["ups_script"]
        rc, tail = run_engine(script, cfg)
        # رموز UPS: 0 نجاح، 2 دخول مطلوب، 3 غير مكتمل — فشل صريح
        # BLS delta: 0 نجاح. أي رمز غير صفري = فشل لهذا المصدر.
        ok = rc == 0
        ok_all = ok_all and ok
        details[src] = {"exit_code": rc, "tail": tail[-200:]}
    # Parquet سريع للوحة
    if ok_all:
        rc, tail = run_engine("make_parquet.py", cfg)
        details["parquet"] = {"exit_code": rc}
        ok_all = ok_all and rc == 0
    login_required = any(v.get("exit_code") == 2 for v in details.values() if isinstance(v, dict))
    counts = count_rows()
    for k, v in counts.items():
        details.setdefault(k, {}).update(v)
    checks = verify_counts() if ok_all else {}
    bad = [c for grp in checks.values() for c in grp if c["النتيجة"] != "✅"]
    finished = iso()
    if login_required:
        log("يلزم تسجيل الدخول: Chrome مفتوح على صفحة الدخول — أكمل الدخول يدويًا وسيعيد الوكيل المحاولة تلقائيًا")
    status = write_status(
        cfg,
        last_pull_finished_at=finished,
        last_pull_status=("login_required" if login_required else
                          "done" if ok_all and not bad else ("done_with_warnings" if ok_all else "failed")),
        session="login_required" if login_required else "ok",
        last_pull_reason=reason,
        sources={k: {"rows": v.get("rows", 0), "finished_at": finished, "exit_code": v.get("exit_code")}
                 for k, v in details.items() if k in ("bls", "ups")},
        count_warnings=len(bad),
    )
    pub_ok, pub_msg = publish_files(
        ["data.parquet", "ups_requests.parquet", "agent_status.json", "sync_trigger.json"],
        f"agent pull {finished} ({reason})", cfg)
    log(f"النشر: {pub_msg}")
    write_status(cfg)  # نبضة بعد النشر
    return {"ok": ok_all, "login_required": login_required, "warnings": len(bad),
            "details": details, "status": status,
            "published": pub_ok, "publish_msg": pub_msg}


def acquire_lock() -> bool:
    if os.path.exists(LOCK_FILE):
        try:
            age = time.time() - os.path.getmtime(LOCK_FILE)
            if age < 3 * 3600:
                return False
        except Exception:
            return False
    with open(LOCK_FILE, "w", encoding="utf-8") as f:
        f.write(f"{os.getpid()} {iso()}")
    return True


def release_lock() -> None:
    try:
        os.remove(LOCK_FILE)
    except Exception:
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="وكيل سحب الجهاز الداخلي")
    ap.add_argument("--once", action="store_true", help="سحب واحد الآن ثم خروج")
    ap.add_argument("--dry-run", action="store_true", help="فحص جاهزية فقط")
    ap.add_argument("--sources", default="", help="bls,ups (افتراضي من الإعدادات)")
    args = ap.parse_args(argv)
    cfg = load_config()
    sources = [s.strip() for s in args.sources.split(",") if s.strip()] or cfg["sources"]

    if args.dry_run:
        ready, report = preflight(cfg, ensure=False)
        chrome = find_chrome(cfg)
        report["chrome_exe"] = chrome or "غير موجود"
        report["auto_open_chrome"] = bool(cfg.get("auto_open_chrome", True))
        log(f"جاهزية {cfg['device_name']}: {json.dumps(report, ensure_ascii=False)}")
        write_status(cfg, readiness=report)
        rows = count_rows()
        log(f"صفوف حالية: {rows}")
        if ready:
            log("الوكيل جاهز: شبكة + Chrome متاحان")
            return 0
        if chrome and cfg.get("auto_open_chrome", True):
            log("الوكيل سيفتح Chrome تلقائيًا عند التشغيل الفعلي (auto_open_chrome)")
            return 0
        log("الوكيل غير جاهز — راجع الشبكة الداخلية/Chrome")
        return 3

    # انتظار شبكة الإقلاع (الجهاز للتو اشتغل): نعيد المحاولة حتى المهلة
    boot_deadline = time.time() + float(cfg.get("boot_network_wait_seconds", 120))
    while True:
        ready, report = preflight(cfg, ensure=True)
        write_status(cfg, readiness=report)
        if ready:
            break
        if args.once or time.time() >= boot_deadline:
            log(f"غير جاهز بعد: {json.dumps(report, ensure_ascii=False)}")
            if args.once:
                return 2 if report.get("chrome_ready") else 3
            break  # وضع الحلقة: لا نموت — نعيد المحاولة كل دورة
        log("بانتظار الشبكة الداخلية/Chrome بعد إقلاع الجهاز…")
        time.sleep(10)
    if not acquire_lock():
        log("وكيل آخر يعمل (agent.lock) — خروج")
        return 0
    try:
        if args.once:
            r = pull_all(cfg, sources, "manual-once")
            if r["ok"]:
                return 0
            return 2 if r.get("login_required") else 1

        # حلقة: نبض كل دقيقة، سحب كل ساعة، طلبات اللوحة فورًا
        # عند الإقلاع: سحب فوري أول ما تكتمل الجاهزية (last_hourly=0)
        last_hourly = 0.0
        last_hb_commit = 0.0
        login_retry_after = 0.0
        handled = (read_json(STATUS_FILE).get("last_trigger_handled") or "")
        log(f"بدأت حلقة الوكيل — نبض {cfg['poll_seconds']}ث، سحب كل ساعة: {cfg['hourly_pull']}، فتح Chrome تلقائي: {cfg.get('auto_open_chrome', True)}")
        while True:
            ready, report = preflight(cfg, ensure=True)
            write_status(cfg, readiness=report)
            if not ready:
                log(f"غير جاهز — إعادة المحاولة بعد {cfg['poll_seconds']}ث: شبكة={report['intranet']} | Chrome={report['chrome_cdp']}")
                if time.time() - last_hb_commit >= cfg["heartbeat_commit_minutes"] * 60:
                    publish_files(["agent_status.json"], f"agent heartbeat {iso()}", cfg)
                    last_hb_commit = time.time()
                time.sleep(cfg["poll_seconds"])
                continue
            if time.time() - last_hb_commit >= cfg["heartbeat_commit_minutes"] * 60:
                publish_files(["agent_status.json"], f"agent heartbeat {iso()}", cfg)
                last_hb_commit = time.time()
            git_pull(cfg)
            trig = read_json(TRIGGER_FILE)
            tid = trig.get("request_id", "")
            if tid and tid != handled and trig.get("status") == "pending":
                log(f"طلب سحب جديد من اللوحة: {tid}")
                handled = tid
                r = pull_all(cfg, trig.get("sources") or sources, f"dashboard:{tid}")
                trig["status"] = "done" if r["ok"] else "failed"
                trig["handled_at"] = iso()
                trig["handled_by"] = cfg["device_name"]
                with open(TRIGGER_FILE, "w", encoding="utf-8") as f:
                    json.dump(trig, f, ensure_ascii=False, indent=1)
                write_status(cfg, last_trigger_handled=tid)
                publish_files(["sync_trigger.json", "agent_status.json", "data.parquet", "ups_requests.parquet"],
                              f"agent handled pull {tid}", cfg)
            due_hourly = cfg["hourly_pull"] and time.time() - last_hourly >= 3600
            due_login_retry = login_retry_after and time.time() >= login_retry_after
            if due_hourly or due_login_retry:
                r = pull_all(cfg, sources, "hourly" if due_hourly else "login-retry")
                last_hourly = time.time()
                if r.get("login_required"):
                    login_retry_after = time.time() + float(cfg.get("login_retry_minutes", 10)) * 60
                    write_status(cfg, next_pull_due=iso(datetime.fromtimestamp(login_retry_after, RIYADH)))
                    log(f"بانتظار إكمال تسجيل الدخول في Chrome — إعادة المحاولة بعد {cfg.get('login_retry_minutes', 10)} دقائق")
                else:
                    login_retry_after = 0.0
                write_status(cfg, next_pull_due=iso(datetime.fromtimestamp(time.time() + 3600, RIYADH)))
            time.sleep(cfg["poll_seconds"])
    except KeyboardInterrupt:
        log("إيقاف الوكيل بطلب المستخدم")
        return 0
    finally:
        release_lock()


if __name__ == "__main__":
    raise SystemExit(main())
