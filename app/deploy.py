#!/usr/bin/env python3
"""Build worker.js from worker.template.js + index.html, and deploy to
the maintainer's Cloudflare account (free tier) via the custom.cloudflare
connector credential surrogate. No key is ever read or printed.

Usage:
  python3 deploy.py           # build + deploy + enable workers.dev route
  python3 deploy.py --build   # build only
"""
import base64, datetime, json, os, sys, urllib.request, uuid
from zoneinfo import ZoneInfo

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request

HERE = os.path.dirname(os.path.abspath(__file__))
ACCOUNT = "YOUR_CLOUDFLARE_ACCOUNT_ID"  # the maintainer's account (CONNECTOR.md)
SCRIPT = "fangwire"
OLD_SCRIPT = "bb-crypto-signals"  # pre-rebrand worker; delete via --delete-old after new URL verified
API = "https://api.cloudflare.com/client/v4"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        raise RuntimeError("redirect refused, verify the endpoint")


def refresh_accuracy_snapshot():
    """Fail-soft: refresh chat accuracy chart/best-numbers from the
    grader before building, so deployed numbers are never a stale
    hand copy. Previous snapshot (with its as_of date) ships if the
    grader is unreachable. Skip with FW_SKIP_ACCURACY_REFRESH=1."""
    if os.environ.get("FW_SKIP_ACCURACY_REFRESH"):
        print("accuracy snapshot refresh skipped (env)"); return
    try:
        import subprocess
        r = subprocess.run(
            [sys.executable, os.path.join(HERE, "..", "update_accuracy_snapshot.py")],
            capture_output=True, text=True, timeout=180)
        print((r.stdout or "").strip() or "accuracy snapshot refreshed")
        if r.returncode != 0:
            print("WARN accuracy snapshot refresh failed, shipping previous:",
                  (r.stderr or "")[-400:])
    except Exception as e:
        print("WARN accuracy snapshot refresh skipped:", e)


def build():
    refresh_accuracy_snapshot()
    html = open(os.path.join(HERE, "index.html")).read()
    tpl = open(os.path.join(HERE, "worker.template.js")).read()
    assert "__HTML_JSON__" in tpl and "__ICONS_JSON__" in tpl
    icons = {}
    for s in (32, 180, 192, 512):
        p = os.path.join(HERE, "assets", f"icon-{s}.png")
        icons[f"icon-{s}.png"] = base64.b64encode(open(p, "rb").read()).decode()
    # Header logo: previous no-text art (named icon's text is illegible at 26px)
    p = os.path.join(HERE, "assets", "icon-header.png")
    icons["icon-header.png"] = base64.b64encode(open(p, "rb").read()).decode()
    build_stamp = datetime.datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d %H:%M CT")
    html = html.replace("__FW_BUILD__", build_stamp)
    tpl = tpl.replace("__FW_BUILD__", build_stamp)
    print("build stamp:", build_stamp)
    out = tpl.replace("__HTML_JSON__", json.dumps(html))
    out = out.replace("__ICONS_JSON__", json.dumps(icons))
    path = os.path.join(HERE, "worker.js")
    open(path, "w").write(out)
    print(f"built {path} ({len(out)} bytes)")
    return out


def call(method, path, body=None, content_type="application/json"):
    req = urllib.request.Request(
        API + path, data=body, method=method,
        headers={"Content-Type": content_type, "Accept": "application/json"})
    add_surrogate_to_request(req, "custom.cloudflare",
                             allowed_hosts=["api.cloudflare.com"])
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def deploy(script_src):
    boundary = "----fw" + uuid.uuid4().hex
    metadata = {
        "main_module": "worker.js",
        "compatibility_date": "2026-10-01",
        "bindings": [{"type": "ai", "name": "AI"},  # Workers AI free tier (Ask FANGWIRE AI chat)
                     {"type": "kv_namespace", "name": "PUSH_KV",
                      "namespace_id": "YOUR_KV_NAMESPACE_ID"},
                     {"type": "secret_text", "name": "PUSH_SECRET",
                      "text": open(os.path.join(HERE, "..", ".push_secret")).read().strip()}],
    }
    parts = []
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"metadata\"\r\n"
        f"Content-Type: application/json\r\n\r\n{json.dumps(metadata)}\r\n")
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"worker.js\"; "
        f"filename=\"worker.js\"\r\nContent-Type: application/javascript+module\r\n\r\n"
        f"{script_src}\r\n")
    parts.append(f"--{boundary}--\r\n")
    body = "".join(parts).encode()
    status, resp = call(
        "PUT", f"/accounts/{ACCOUNT}/workers/scripts/{SCRIPT}", body,
        f"multipart/form-data; boundary={boundary}")
    print("deploy status", status, "success", resp.get("success"))
    if not resp.get("success"):
        print(json.dumps(resp.get("errors"), indent=2))
        return False
    # Enable workers.dev subdomain route for this script
    status, resp = call(
        "POST", f"/accounts/{ACCOUNT}/workers/scripts/{SCRIPT}/subdomain",
        json.dumps({"enabled": True}).encode())
    print("subdomain enable status", status, "success", resp.get("success"),
          resp.get("result"))
    if not resp.get("success"):
        print(json.dumps(resp.get("errors"), indent=2))
    # Account workers.dev subdomain name
    status, resp = call("GET", f"/accounts/{ACCOUNT}/workers/subdomain")
    sub = (resp.get("result") or {}).get("subdomain")
    print("account subdomain:", sub)
    if sub:
        print(f"LIVE URL: https://{SCRIPT}.{sub}.workers.dev/")
    return True


def delete_old():
    """Delete the pre-rebrand worker. Only run after the new URL is
    verified live (python3 deploy.py --delete-old)."""
    status, resp = call(
        "DELETE", f"/accounts/{ACCOUNT}/workers/scripts/{OLD_SCRIPT}?force=true")
    print("delete old", OLD_SCRIPT, "status", status, "success", resp.get("success"))
    if not resp.get("success"):
        print(json.dumps(resp.get("errors"), indent=2))
    return bool(resp.get("success"))


if __name__ == "__main__":
    if "--delete-old" in sys.argv:
        sys.exit(0 if delete_old() else 1)
    src = build()
    if "--build" not in sys.argv:
        ok = deploy(src)
        sys.exit(0 if ok else 1)
