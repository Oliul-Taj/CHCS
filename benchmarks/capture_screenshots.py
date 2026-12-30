#!/usr/bin/env python3
"""Capture real headless Chromium screenshots of CHCS v2.1 key screens via Playwright."""
import json, os, subprocess, time
from pathlib import Path
import urllib.request
from playwright.sync_api import sync_playwright
import shutil

# Repository root, resolved from this file so the scripts run from any checkout.
REPO_ROOT = Path(__file__).resolve().parents[1]


# uvicorn binary: override with CHCS_UVICORN, else the active environment's uvicorn.
UVICORN = os.environ.get("CHCS_UVICORN", shutil.which("uvicorn") or "uvicorn")

V21 = REPO_ROOT
ASSETS = V21 / "report_assets"
ASSETS.mkdir(parents=True, exist_ok=True)
FE_DIST = V21 / "v2" / "frontend" / "dist"

nginx_conf = Path("/tmp/chcs_v21_ui_nginx.conf")
nginx_conf.write_text(f"""
worker_processes 1;
pid /tmp/chcs_v21_ui_nginx.pid;
error_log /tmp/chcs_v21_ui_err.log warn;
events {{ worker_connections 256; }}
http {{
    include /etc/nginx/mime.types;
    default_type application/octet-stream;
    access_log off;
    client_body_temp_path /tmp/chcs_ui_body;
    proxy_temp_path /tmp/chcs_ui_proxy;
    fastcgi_temp_path /tmp/chcs_ui_fcgi;
    uwsgi_temp_path /tmp/chcs_ui_uwsgi;
    scgi_temp_path /tmp/chcs_ui_scgi;
    server {{
        listen 127.0.0.1:8290;
        root {FE_DIST};
        index index.html;
        location /api/v1/ambulances/ws {{
            proxy_pass http://127.0.0.1:8210;
            proxy_http_version 1.1;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection "upgrade";
            proxy_set_header Host $host;
        }}
        location /api/ {{
            proxy_pass http://127.0.0.1:8210;
            proxy_http_version 1.1;
            proxy_set_header Host $host;
        }}
        location / {{
            try_files $uri $uri/ /index.html;
        }}
    }}
}}
""")

env = os.environ.copy()
env["DATABASE_URL"] = "postgresql+psycopg2://postgres:chcs_dev@127.0.0.1:5432/chcs_v21"
env["ASYNC_DATABASE_URL"] = "postgresql+asyncpg://postgres:chcs_dev@127.0.0.1:5432/chcs_v21"
env["AUDIT_DATABASE_URL"] = "postgresql+psycopg2://postgres:chcs_dev@127.0.0.1:5432/chcs_v21_audit"
env["REDIS_URL"] = "redis://127.0.0.1:6379/0"
env["CHCS_ENV"] = "test"
env["CHCS_REPLICA_ID"] = "api-1"
env["PYTHONPATH"] = str(V21 / "v2" / "backend")

api_proc = subprocess.Popen(
    [UVICORN, "app.main:app", "--host", "127.0.0.1", "--port", "8210", "--log-level", "warning"],
    cwd=str(V21 / "v2" / "backend"),
    env=env,
)

try:
    for _ in range(40):
        try:
            if urllib.request.urlopen("http://127.0.0.1:8210/healthz", timeout=1.0).status == 200:
                break
        except Exception:
            time.sleep(0.25)

    subprocess.run(["/usr/sbin/nginx", "-c", str(nginx_conf)], check=True)
    time.sleep(0.5)

    # Pre-fetch JWTs for regulator & patient so we can inject sessions cleanly
    def _post(url, body):
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode())
    r_reg = _post("http://127.0.0.1:8290/api/v1/auth/login", {"email": "regulator@chcs.bd", "password": "ChcsV2!2026"})
    r_pat = _post("http://127.0.0.1:8290/api/v1/auth/login", {"email": "patient@chcs.bd", "password": "ChcsV2!2026"})

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--disable-gpu"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 960})
        page = ctx.new_page()

        def set_session(login_resp):
            page.goto("http://127.0.0.1:8290/", wait_until="networkidle")
            page.evaluate(
                """([acc, ref, usr]) => {
                    localStorage.setItem('chcs_v2_access_token', acc);
                    localStorage.setItem('chcs_v2_refresh_token', ref);
                    localStorage.setItem('chcs_v2_user', JSON.stringify(usr));
                }""",
                [login_resp["access_token"], login_resp["refresh_token"], login_resp["user"]],
            )
            page.reload(wait_until="networkidle")

        # 1. Epidemic GIS Map (Regulator Portal)
        set_session(r_reg)
        page.locator("header nav button").nth(5).click()
        page.wait_for_timeout(1800)
        page.screenshot(path=str(ASSETS / "screenshot_epidemic_map.png"), full_page=True)
        print("Saved screenshot_epidemic_map.png")

        # 2. Live Ambulance Tracking & Emergency SOS Portal
        page.locator("header nav button", has_text="Ambulance").click()
        page.wait_for_timeout(1500)
        # Click Blood Donor Match to populate live result too
        page.locator("button:has-text('Match')").first.click()
        page.wait_for_timeout(800)
        page.screenshot(path=str(ASSETS / "screenshot_ambulance_tracking.png"), full_page=True)
        print("Saved screenshot_ambulance_tracking.png")

        # 3. Patient Portal with ABDM Granular Consent & SMS Fallback
        set_session(r_pat)
        page.locator("header nav button").nth(1).click()
        page.wait_for_timeout(1500)
        # Click Grant Consent button to show live SMS fallback preview + hashed OTP notice
        grant_btn = page.locator("button:has-text('Grant')")
        if grant_btn.count() > 0:
            grant_btn.first.click()
            page.wait_for_timeout(1000)
        page.screenshot(path=str(ASSETS / "screenshot_abdm_consent.png"), full_page=True)
        print("Saved screenshot_abdm_consent.png")

        browser.close()
finally:
    subprocess.run(["/usr/sbin/nginx", "-c", str(nginx_conf), "-s", "stop"], check=False)
    api_proc.terminate()
    api_proc.wait(timeout=10)
