# -*- coding: utf-8 -*-
"""sync_control.py — طلب سحب جديد + حالة وكيل الجهاز الداخلي.

آلية العمل (اللوحة على Streamlit Cloud لا تصل للشبكة الداخلية):
1) زر «طلب سحب جديد» يكتب sync_trigger.json في المستودع
   (GitHub API إن وُجد سر GITHUB_TOKEN، وإلا ملف محلي عند تشغيل
   اللوحة على جهاز السحب نفسه).
2) وكيل الجهاز الداخلي (agent/internal_agent.py) يراقب المستودع،
   ينفّذ السحب عند وصول طلب جديد، وإلزاميًا كل ساعة.
3) الوكيل يحدّث agent_status.json — اللوحة تعرضه مباشرة هنا.
"""
from __future__ import annotations

import base64
import json
import os
import uuid
from datetime import datetime

from zoneinfo import ZoneInfo

RIYADH = ZoneInfo("Asia/Riyadh")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRIGGER_FILE = "sync_trigger.json"
STATUS_FILE = "agent_status.json"
DEFAULT_REPO = "anafwest/rkhass-dashboard"
DEFAULT_BRANCH = "main"


def _read_json(name: str) -> dict:
    try:
        with open(os.path.join(BASE, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def read_trigger() -> dict:
    return _read_json(TRIGGER_FILE)


def read_agent_status() -> dict:
    return _read_json(STATUS_FILE)


def _gh_headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
    }


def _github_put_file(repo: str, branch: str, path: str, payload: dict, token: str, message: str) -> tuple[bool, str]:
    import urllib.error
    import urllib.request

    api = f"https://api.github.com/repos/{repo}/contents/{path}"
    sha = None
    try:
        req = urllib.request.Request(f"{api}?ref={branch}", headers=_gh_headers(token))
        with urllib.request.urlopen(req, timeout=20) as r:
            sha = json.loads(r.read()).get("sha")
    except Exception:
        sha = None  # ملف جديد
    body = {
        "message": message,
        "content": base64.b64encode(
            json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8")
        ).decode(),
        "branch": branch,
    }
    if sha:
        body["sha"] = sha
    try:
        req = urllib.request.Request(
            api, data=json.dumps(body).encode("utf-8"),
            headers=_gh_headers(token), method="PUT",
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            commit = json.loads(r.read()).get("commit", {}).get("sha", "")[:8]
        return True, commit
    except urllib.error.HTTPError as e:
        return False, f"GitHub {e.code}: {e.read().decode('utf-8', 'replace')[:200]}"
    except Exception as e:
        return False, str(e)[:200]


def request_new_pull(sources: list[str], secrets: dict | None = None) -> tuple[bool, str, dict]:
    """يكتب طلب سحب جديد. يُعيد (نجاح، رسالة، الطلب)."""
    req = {
        "request_id": uuid.uuid4().hex[:12],
        "requested_at": datetime.now(RIYADH).isoformat(timespec="seconds"),
        "sources": sources,
        "status": "pending",
        "requested_via": "dashboard",
    }
    token = (secrets or {}).get("GITHUB_TOKEN", "")
    repo = (secrets or {}).get("GITHUB_REPO", DEFAULT_REPO)
    branch = (secrets or {}).get("GITHUB_BRANCH", DEFAULT_BRANCH)
    if token:
        ok, info = _github_put_file(repo, branch, TRIGGER_FILE, req, token,
                                    f"طلب سحب جديد من اللوحة {req['request_id']}")
        if ok:
            return True, f"أُرسل الطلب إلى جهاز السحب (commit {info}) — سيُنفّذ خلال دقيقة تقريبًا، ويكتمل السحب خلال دقائق.", req
        return False, f"تعذّر إرسال الطلب إلى GitHub: {info}", req
    # بلا سر: كتابة محلية (مفيدة إذا اللوحة تعمل على جهاز السحب نفسه)
    try:
        with open(os.path.join(BASE, TRIGGER_FILE), "w", encoding="utf-8") as f:
            json.dump(req, f, ensure_ascii=False, indent=1)
        return True, ("حُفظ الطلب محليًا (لا يوجد GITHUB_TOKEN في الأسرار). "
                      "إذا كانت اللوحة على Streamlit Cloud، أضف سر GITHUB_TOKEN "
                      "ليصل الطلب إلى جهاز السحب الداخلي."), req
    except Exception as e:
        return False, f"تعذّرت كتابة طلب السحب: {e}", req


def agent_is_online(status: dict, max_age_min: int = 20) -> bool:
    hb = status.get("heartbeat_at")
    if not hb:
        return False
    try:
        ts = datetime.fromisoformat(str(hb))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=RIYADH)
        return (datetime.now(RIYADH) - ts).total_seconds() <= max_age_min * 60
    except Exception:
        return False
