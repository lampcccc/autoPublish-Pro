#!/usr/bin/env python3
"""autoPublish-Pro 跨平台启动入口。

用法：
    python main.py                 # 启动 GUI
    python main.py --headless      # 浏览器无头（仍显示 GUI）
    python -m cli platforms        # CLI 模式

启动前自检：依赖、Playwright 浏览器、显示环境，并给出可操作提示。
"""

import os
import sys


def preflight() -> bool:
    ok = True
    # 1) 核心依赖
    required = ["playwright", "requests", "parsel", "pystray", "PIL"]
    missing = []
    for mod in required:
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        print(f"[自检] 缺少依赖：{', '.join(missing)}")
        print("       请运行：pip install -r requirements.txt")
        ok = False
    else:
        print("[自检] 核心依赖：OK")

    # 2) 显示环境（GUI 模式必需；纯 CLI 可忽略）
    headless_cli = any(a in ("platforms", "publish", "check", "config") for a in sys.argv[1:])
    if not sys.platform.startswith("win") and not os.environ.get("DISPLAY") and not headless_cli:
        print("[自检] 警告：未检测到 DISPLAY，GUI 可能无法启动。")
        print("       Linux 无桌面环境请用：xvfb-run -a python main.py")

    # 3) Playwright 浏览器（提示，不作为硬性失败）
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            p.chromium.executable_path  # 仅检查属性，不启动
        print("[自检] Playwright：OK（若首次运行请执行 playwright install chromium）")
    except Exception as e:  # noqa: BLE001
        print(f"[自检] Playwright 检查提示：{e}")
    return ok


def main() -> int:
    print("=" * 60)
    print(" autoPublish-Pro · 跨平台小说自动发布工具")
    print("=" * 60)
    if not preflight():
        print("\n自检未通过，请先修复上述依赖问题。")
        return 2

    # CLI 子命令透传
    if len(sys.argv) > 1 and sys.argv[1] in (
        "platforms", "publish", "check", "download", "create-book", "export",
        "import", "login", "manual-browser", "detect-browser", "progress-check",
        "plan", "config", "sstory", "sign", "verify", "book-test", "cover-test", "attendance",
    ):
        import cli.main

        return cli.main.main(sys.argv[1:]) or 0

    # GUI
    import runpy

    runpy.run_path(os.path.join(os.path.dirname(__file__), "app.py"), run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main())
