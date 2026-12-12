"""Renew the VPS web session once after Minekuai rejects it."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

APP = Path("/data/minekuai-login")
WEB = APP / "web"
AUTH = Path("/etc/minekuai-stop/auth.json")
LOGIN = AUTH.with_name("login.json")
STATE = Path("/var/lib/minekuai-stop")
ATTEMPT = STATE / "auto-login-last-attempt"
LOGIN_URL = "https://minekuai.com/login"
NETWORK_FAILURE = 4
CHECK_PROFILE = 5


def browser_login():
    from playwright.sync_api import Error, TimeoutError, sync_playwright

    request = json.load(sys.stdin)
    credentials = request.get("credentials")
    stage = "打开浏览器"
    try:
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                WEB / "profile", headless=True, channel="chromium",
            )
            stage = "读取已有浏览器会话"
            token = next((row["value"] for row in context.cookies("https://minekuai.com")
                          if row["name"] == "Admin-Token"), None)
            if token and unquote(token).removeprefix("Bearer ").strip() != request.get("rejected_token"):
                print(json.dumps(token))
                context.close()
                return 0
            if not credentials:
                return 2
            if token:
                context.clear_cookies(name="Admin-Token", domain=re.compile(r"^\.?minekuai\.com$"))
            stage = "打开手机号登录表单"
            page = context.pages[0]
            try:
                response = page.goto(LOGIN_URL, wait_until="commit", timeout=20000)
            except Error as exc:
                if isinstance(exc, TimeoutError) or re.search(
                    r"net::ERR_(CONNECTION_|TIMED_OUT|NETWORK_CHANGED|NAME_NOT_RESOLVED|INTERNET_DISCONNECTED)", str(exc)
                ):
                    return NETWORK_FAILURE
                raise
            if response is None or response.status >= 400:
                print("麦块网页自动登录未获得可用登录页。", file=sys.stderr)
                return 2
            if urlsplit(page.url).hostname != "minekuai.com":
                print("麦块网页自动登录未进入麦块登录页。", file=sys.stderr)
                return 2
            phone = page.locator("#mkl-phone:visible, input[name=phone]:visible").first
            password = page.locator("#mkl-phone-password:visible, input[type=password]:visible").first
            if not password.count():
                page.get_by_role("tab", name="手机登录", exact=True).click(timeout=8000)
            password.wait_for(timeout=12000)
            challenge = page.locator("input[name=captcha]:visible, input[placeholder*='图形验证码']:visible, "
                                     "input[placeholder*='图片验证码']:visible, iframe[title*=captcha i]:visible")
            if challenge.count():
                return 3
            stage = "填写手机号和密码"
            phone.fill(credentials["account"], timeout=5000)
            password.fill(credentials["password"], timeout=5000)
            stage = "等待密码登录响应"
            with page.expect_response(is_password_login_response, timeout=16000) as submitted:
                page.get_by_role("button", name=re.compile(r"^(立即)?登录$")).click(timeout=6000)
            response = submitted.value
            if response.status != 200:
                print(f"麦块网页自动登录请求返回 HTTP {response.status}。", file=sys.stderr)
                return 2
            stage = "等待网页保存登录会话"
            # The login page handles the encrypted response and saves the resulting cookie.
            try:
                page.wait_for_function(
                    """() => location.hostname === 'minekuai.com' &&
                        document.cookie.split('; ').some(row => row.startsWith('Admin-Token='))""",
                    timeout=12000,
                )
            except TimeoutError:
                prompt = page.get_by_text(
                    re.compile(r"短信验证|人机验证|图形验证码|非常用地点|请.{0,8}验证码"),
                ).first
                if challenge.count() or prompt.is_visible():
                    return 3
                if page.get_by_text(re.compile(r"密码错误|密码不正确|登录失败")).first.is_visible():
                    print("麦块网页自动登录失败，页面提示检查账号或密码。", file=sys.stderr)
                    return 2
                raise
            token = next(row["value"] for row in context.cookies("https://minekuai.com")
                         if row["name"] == "Admin-Token")
            print(json.dumps(token))
            context.close()
            return 0
    except (Error, ValueError, TypeError, AttributeError, StopIteration) as exc:
        print(f"麦块网页自动登录未完成，停在“{stage}”。", file=sys.stderr)
        if isinstance(exc, TimeoutError) and stage in {"等待密码登录响应", "等待网页保存登录会话"}:
            return CHECK_PROFILE
        return 2


def is_password_login_response(response):
    url = urlsplit(response.url)
    return (url.hostname == "api.minekuai.cn" and response.request.method == "POST"
            and url.path in {"/auth/pterodactylLogin", "/auth/pterodactylSMSLogin"})


def write_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
        try:
            json.dump(data, stream)
            stream.close()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def run_browser(request):
    command = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--browser"],
        input=json.dumps(request), text=True, capture_output=True, timeout=80,
        cwd=WEB, env={"HOME": str(WEB), "PATH": "/usr/bin:/bin",
                        "PLAYWRIGHT_BROWSERS_PATH": str(APP / "browsers")},
        user="minekuai-web", group="minekuai-web", extra_groups=[],
    )
    if command.returncode == 3:
        print("麦块要求人工验证，请在浏览器手动重新授权。", file=sys.stderr)
        return 3, None
    if command.returncode in (NETWORK_FAILURE, CHECK_PROFILE):
        return command.returncode, None
    if command.returncode != 0:
        for line in command.stderr.splitlines():
            if line.startswith("麦块网页自动登录"):
                print(line, file=sys.stderr)
                break
        else:
            print("麦块网页未完成自动登录，请在浏览器手动重新授权。", file=sys.stderr)
        return 2, None
    return 0, json.loads(command.stdout)


def validate_session(token, old, *, install):
    from authorize import parse_session
    from minekuai import APIError, Minekuai

    session = parse_session(token)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=AUTH.parent, delete=False) as stream:
        staged = Path(stream.name)
        try:
            json.dump(session, stream)
            stream.close()
            api = Minekuai(None, staged, state_directory=STATE)
            rows = api.billing_instances(strict=True)
            known = json.loads((STATE / "instances.json").read_bytes())
            if not rows.keys() & known.keys():
                raise APIError("自动登录结果与 VPS 监控的麦块账号不匹配")
            if install:
                if AUTH.read_bytes() != old:
                    raise APIError("已有其他授权更新，保留当时安装的会话")
                staged.replace(AUTH)
        finally:
            staged.unlink(missing_ok=True)
    if install:
        subprocess.run(["systemctl", "try-restart", "minekuai-stop.service"], check=True)
    print(f"麦块会话通过只读验证，共 {len(rows)} 台实例。")
    return 0


def renew():
    from minekuai import AuthError, Minekuai

    if not (WEB / "profile").is_dir():
        return 0
    try:
        Minekuai(None, AUTH, state_directory=STATE).ensure_session_usable()
        return 0
    except AuthError:
        pass
    old = AUTH.read_bytes()
    fingerprint = hashlib.sha256(old).hexdigest()
    marker = ATTEMPT.read_text(encoding="ascii") if ATTEMPT.is_file() else ""
    if marker == fingerprint:
        return 0
    retry = marker == fingerprint + ":network"
    if retry and time.time() - ATTEMPT.stat().st_mtime < 1800:
        return 0
    profile_only = marker == fingerprint + ":profile"
    credentials = json.loads(LOGIN.read_bytes()) if not profile_only and LOGIN.is_file() else None
    ATTEMPT.write_text(fingerprint, encoding="ascii")
    request = {"rejected_token": json.loads(old).get("token")}
    code, token = run_browser({**request, "credentials": credentials})
    if code == NETWORK_FAILURE:
        if not retry:
            ATTEMPT.write_text(fingerprint + ":network", encoding="ascii")
            print("登录页网络故障，30 分钟后允许再试一次。", file=sys.stderr)
        else:
            print("登录页仍不可达，已停止重试。", file=sys.stderr)
    elif code == CHECK_PROFILE and not profile_only:
        ATTEMPT.write_text(fingerprint + ":profile", encoding="ascii")
        print("登录响应超时，下次仅复核浏览器会话。", file=sys.stderr)
    return validate_session(token, old, install=True) if code == 0 else code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--browser", action="store_true")
    mode.add_argument("--accept-profile", action="store_true")
    mode.add_argument("--verify-profile", action="store_true")
    mode.add_argument("--save-login", action="store_true")
    args = parser.parse_args()
    if args.browser:
        return browser_login()
    from minekuai import APIError, AuthError

    try:
        if args.accept_profile:
            candidate = WEB / "session-candidate.json"
            result = validate_session(json.loads(candidate.read_bytes()), AUTH.read_bytes(), install=True)
            candidate.unlink(missing_ok=True)
            return result
        if args.verify_profile:
            code, token = run_browser({})
            return validate_session(token, AUTH.read_bytes(), install=False) if code == 0 else code
        if args.save_login:
            credentials = json.load(sys.stdin)
            if not all(isinstance(credentials.get(key), str) and credentials[key] for key in ("account", "password")):
                raise ValueError("登录凭据不完整")
            write_json(LOGIN, credentials)
            return 0
        return renew()
    except AuthError:
        print("麦块未接受新会话的计时卡查询。", file=sys.stderr)
        return 1
    except (APIError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print("无法完成麦块自动授权，请在浏览器手动重新授权。", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
