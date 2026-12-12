#!/usr/bin/env python3
"""CDP 接管引导：探测本机可接管的浏览器调试端口，并给出开启命令。

用法：
    python upload_test/cdp_guide.py            # 探测 + 指引
    python upload_test/cdp_guide.py --port 9222  # 探测指定端口

原理：autoPublish-Pro 的 config.ini 里 custom_browser_path 填纯数字（如 9222）
即进入 CDP 接管模式，可复用你已登录的飞卢会话，无需重新扫码。
"""
import sys, json, urllib.request

COMMON_PORTS = [9222, 9223, 9333, 9229, 9221, 9230]


def probe(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
            return data.get("Browser", "unknown")
    except Exception:
        return None


def main():
    ports = [int(sys.argv[2])] if "--port" in sys.argv and len(sys.argv) > 2 else COMMON_PORTS
    found = []
    for p in ports:
        b = probe(p)
        if b:
            found.append((p, b))
            print(f"[可用] 端口 {p}: {b}")
    if not found:
        print("[未发现] 本机没有开启远程调试端口的浏览器。\n")
        print("请在**你已登录飞卢的那台机器/那个浏览器**上，用下面的方式开启：\n")
        print("─" * 60)
        print("① Google Chrome / Chromium（推荐，另开一个独立配置目录）：")
        print('   chrome --remote-debugging-port=9222 \\')
        print('     --user-data-dir="$HOME/.chrome-debug" \\')
        print('     https://author.faloo.com/')
        print("   说明：先在这个新窗口里扫码登录飞卢；登录态会保存在 .chrome-debug。\n")
        print("② Microsoft Edge：")
        print('   msedge --remote-debugging-port=9222 \\')
        print('     --user-data-dir="$HOME/.edge-debug" \\')
        print('     https://author.faloo.com/\n')
        print("③ 如果你已经在用某个浏览器且不想重开：")
        print("   关闭该浏览器后，用上面①的命令带上它原来的 --user-data-dir 重启，")
        print("   登录态仍在；或从 chrome://version 查看“个人资料路径”填给 --user-data-dir。\n")
        print("④ 验证是否开启成功：")
        print("   curl http://127.0.0.1:9222/json/version   # 有 JSON 返回即成功\n")
        print("⑤ 然后在 config.ini 里设置：")
        print("   [Settings]")
        print("   custom_browser_path = 9222")
        print("   publish_plate = 飞卢")
        print("   再执行：python main.py publish\n")
        print("⑥ 本环境若与浏览器不在同一台机器，需 SSH 端口转发：")
        print("   ssh -L 9222:127.0.0.1:9222 user@你的机器\n")
        print("─" * 60)
    else:
        print("\n接管方法：把 config.ini 的 custom_browser_path 设为上面任一端口号，")
        print("然后执行 python main.py publish 即可复用已登录会话。")


if __name__ == "__main__":
    main()
