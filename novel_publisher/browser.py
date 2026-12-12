"""浏览器启动与管理"""

import os
import requests
from playwright.sync_api import sync_playwright

# 浏览器启动参数
BROWSER_ARGS = [
    "--disable-popup-blocking",
    "--disable-web-security",
    "--disable-features=IsolateOrigins,site-per-process",
    "--disable-blink-features=AutomationControlled",
]
BROWSER_IGNORE_ARGS = ["--enable-automation"]
# UA 对齐本项目 Playwright 随附的 Chromium 160（降低版本指纹差异带来的风控概率）。
# 经 MCP（REA 浏览器场景）实测 author.faloo.com 当前跳转链：
#   https://author.faloo.com/index2020.aspx
#     -> https://u.faloo.com/Regist/Login.aspx?backUrl=http://author.faloo.com/index2020.aspx
# 因此登录态失效时最终 URL 会落在 u.faloo.com 的登录页，可用 is_login_redirect 识别。
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/160.0.0.0 Safari/537.36"
)

# 各平台「未登录时会被重定向到」的登录页特征（小写子串匹配）。
LOGIN_URL_MARKERS = (
    "/regist/login.aspx",   # 飞卢统一登录域 u.faloo.com
    "/login.aspx",
    "/login",
    "passport",
)


class LoginStateError(RuntimeError):
    """登录态失效：最终 URL 落在登录页，发布前应中止并提示重新扫码登录。"""


def is_login_redirect(url: str) -> bool:
    """判断一个 URL 是否为登录页（说明会话 Cookie 已失效或不存在）。"""
    lowered = (url or "").lower()
    return any(marker in lowered for marker in LOGIN_URL_MARKERS)


def assert_logged_in(page, platform: str = "平台") -> None:
    """发布前校验登录态：若当前页为登录页则抛出 LoginStateError。"""
    final_url = getattr(page, "url", "") or ""
    if is_login_redirect(final_url):
        raise LoginStateError(
            f"[{platform}] 登录态已失效（被重定向到登录页：{final_url}）。"
            "请先执行扫码登录重新生成 auth.json，再进行发布。"
        )


def open_browser(p, custom_browser_path: str, keep_browser_open: bool, auth_file: str,
                 on_browser_not_found=None):
    """打开浏览器，返回 (browser, context)。

    - 如果 custom_browser_path 是纯数字，采用 CDP 接管模式（端口连接）。
    - 否则使用指定路径启动新浏览器实例。
    """
    if custom_browser_path.isdigit():
        # CDP 接管模式
        try:
            requests.get(f"http://localhost:{custom_browser_path}/json/version", timeout=5)
        except Exception:
            print(f"错误：指定浏览器未开启")
            if on_browser_not_found:
                on_browser_not_found()
        print(f"采用浏览器接管模式，端口号：{custom_browser_path}")
        cdp_url = f"http://localhost:{custom_browser_path}/"
        browser = p.chromium.connect_over_cdp(cdp_url)
        return browser, browser.contexts[0]
    else:
        # 空路径必须传 None 才能用 Playwright 自带 Chromium；传 "" 会启动失败。
        # config.example.ini 中 custom_browser_path 默认留空，这是常见用法。
        executable = (custom_browser_path or "").strip() or None
        # 登录态文件不存在时提前给出清晰指引，而不是让 Playwright 抛底层文件错误。
        if executable is None and not os.path.exists(auth_file):
            raise FileNotFoundError(
                f"未找到登录态文件 {auth_file}，请先执行扫码登录（python main.py login）生成该文件。"
            )
        browser = p.chromium.launch(
            headless=keep_browser_open,
            executable_path=executable,
            args=BROWSER_ARGS,
            ignore_default_args=BROWSER_IGNORE_ARGS,
        )
        context = browser.new_context(
            user_agent=DEFAULT_USER_AGENT,
            storage_state=auth_file if os.path.exists(auth_file) else None,
        )
        return browser, context


def launch_browser_for_sstory(p, browser_path: str, auth_file: str):
    """为短故事发布启动浏览器（headless=False，不使用 CDP）。"""
    browser = p.chromium.launch(
        headless=False,
        executable_path=browser_path if browser_path else None,
        args=BROWSER_ARGS,
        ignore_default_args=BROWSER_IGNORE_ARGS,
    )
    if not os.path.exists(auth_file):
        from tkinter import messagebox
        messagebox.showerror("错误", f"未找到认证文件 {auth_file} 请先执行登录操作")
        return None, None
    context = browser.new_context(
        user_agent=DEFAULT_USER_AGENT,
        storage_state=auth_file,
    )
    return browser, context
