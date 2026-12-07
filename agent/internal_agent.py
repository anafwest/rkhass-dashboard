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


def preflight(cfg: dict) -> tuple[bool, dict]:
    net = check_intranet(cfg)
    cdp_ok, cdp_msg = check_cdp(cfg)
    net_ok = all(v == "reachable" for v in net.values())
    report = {"intranet": net, "chrome_cdp": cdp_msg, "ready": bool(net_ok and cdp_ok)}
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
    counts = count_rows()
    for k, v in counts.items():
        details.setdefault(k, {}).update(v)
    checks = verify_counts() if ok_all else {}
    bad = [c for grp in checks.values() for c in grp if c["النتيجة"] != "✅"]
    finished = iso()
    status = write_status(
        cfg,
        last_pull_finished_at=finished,
        last_pull_status="done" if ok_all and not bad else ("done_with_warnings" if ok_all else "failed"),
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
    return {"ok": ok_all, "warnings": len(bad), "details": details, "status": status,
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

    ready, report = preflight(cfg)
    log(f"جاهزية {cfg['device_name']}: {json.dumps(report, ensure_ascii=False)}")
    write_status(cfg, readiness=report)
    if args.dry_run:
        rows = count_rows()
        log(f"صفوف حالية: {rows}")
        log("الوكيل جاهز" if ready else "الوكيل غير جاهز — راجع الشبكة الداخلية/جلسة Chrome")
        return 0 if ready else 3
    if not ready:
        log("إلغاء: الشبكة الداخلية أو Chrome غير جاهز")
        return 3
    if not acquire_lock():
        log("وكيل آخر يعمل (agent.lock) — خروج")
        return 0
    try:
        if args.once:
            r = pull_all(cfg, sources, "manual-once")
            return 0 if r["ok"] else 1

        # حلقة: نبض كل دقيقة، سحب كل ساعة، طلبات اللوحة فورًا
        last_hourly = 0.0
        last_hb_commit = 0.0
        handled = (read_json(STATUS_FILE).get("last_trigger_handled") or "")
        log(f"بدأت حلقة الوكيل — نبض {cfg['poll_seconds']}ث، سحب كل ساعة: {cfg['hourly_pull']}")
        while True:
            write_status(cfg)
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
            if cfg["hourly_pull"] and time.time() - last_hourly >= 3600:
                r = pull_all(cfg, sources, "hourly")
                last_hourly = time.time()
                write_status(cfg, next_pull_due=iso(datetime.fromtimestamp(time.time() + 3600, RIYADH)))
            time.sleep(cfg["poll_seconds"])
    except KeyboardInterrupt:
        log("إيقاف الوكيل بطلب المستخدم")
        return 0
    finally:
        release_lock()


if __name__ == "__main__":
    raise SystemExit(main())
