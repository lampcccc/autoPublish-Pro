"""
浏览器路径检测模块（跨平台）

Windows：读取注册表 + 默认安装路径。
Linux/macOS：通过 PATH、常见安装路径与 Playwright 缓存定位 Chromium/Chrome。

原项目在模块顶层 `import winreg`，导致 Linux/macOS 一导入即崩溃。
本版本把 winreg 收敛为 Windows 下的惰性导入，并补齐 POSIX 探测逻辑。
"""

import os
import shutil
import sys
from typing import Dict, List, Optional

IS_WINDOWS = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"

# winreg 仅在 Windows 下导入；其余平台不存在该模块
winreg = None
if IS_WINDOWS:
    try:
        import winreg as _winreg  # type: ignore

        winreg = _winreg
    except ImportError:  # pragma: no cover - 极端精简的 Windows 环境
        winreg = None


class BrowserDetector:
    """跨平台浏览器路径检测器。"""

    # Windows 注册表路径和显示名称
    BROWSER_REGISTRY_PATHS = {
        "Chrome": {
            "registry_paths": [
                r"Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe",
                r"SOFTWARE\Clients\StartMenuInternet\Google Chrome\shell\open\command",
            ],
            "default_paths": [
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
            ],
        },
        "Edge": {
            "registry_paths": [
                r"Software\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe",
                r"SOFTWARE\Clients\StartMenuInternet\Microsoft Edge\shell\open\command",
            ],
            "default_paths": [
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            ],
        },
        "Chromium": {
            "registry_paths": [
                r"Software\Microsoft\Windows\CurrentVersion\App Paths\chromium.exe"
            ],
            "default_paths": [
                r"C:\Program Files\Chromium\Application\chromium.exe",
            ],
        },
    }

    # POSIX 平台可执行文件候选名（shutil.which 使用）
    POSIX_BROWSER_BINARIES = {
        "Chromium": ["chromium", "chromium-browser", "google-chrome", "chrome"],
        "Chrome": ["google-chrome", "google-chrome-stable", "chrome"],
        "Edge": ["microsoft-edge", "microsoft-edge-stable"],
    }

    # macOS 应用默认安装路径
    MAC_BROWSER_PATHS = [
        ("Chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        ("Chromium", "/Applications/Chromium.app/Contents/MacOS/Chromium"),
        ("Edge", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
    ]

    @staticmethod
    def _expand_environment_variables(path: str) -> str:
        return os.path.expandvars(path)

    @staticmethod
    def _read_registry_value(key_path: str, value_name: str = "") -> Optional[str]:
        """读取注册表值（仅 Windows）。"""
        if not IS_WINDOWS or winreg is None:
            return None
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, key_path, 0, winreg.KEY_READ) as key:
                    value, _ = winreg.QueryValueEx(key, value_name)
                    if value:
                        value = value.strip('"')
                        if " -" in value:
                            value = value.split(" -")[0]
                        return value
            except OSError:
                continue
        return None

    @staticmethod
    def _check_file_exists(file_path: str) -> bool:
        """检查文件是否存在且可执行（跨平台）。"""
        if not file_path:
            return False
        file_path = BrowserDetector._expand_environment_variables(file_path)
        if not os.path.isfile(file_path):
            return False
        if IS_WINDOWS:
            return file_path.lower().endswith(".exe")
        return os.access(file_path, os.X_OK)

    @staticmethod
    def detect_browser_path(browser_name: str) -> Optional[str]:
        """检测指定浏览器的路径（跨平台）。"""
        if IS_WINDOWS:
            if browser_name not in BrowserDetector.BROWSER_REGISTRY_PATHS:
                return None
            info = BrowserDetector.BROWSER_REGISTRY_PATHS[browser_name]
            for reg_path in info["registry_paths"]:
                path = BrowserDetector._read_registry_value(reg_path, "")
                if path and BrowserDetector._check_file_exists(path):
                    print(f"从注册表找到 {browser_name}: {path}")
                    return path
            for default_path in info["default_paths"]:
                if BrowserDetector._check_file_exists(default_path):
                    print(f"从默认路径找到 {browser_name}: {default_path}")
                    return default_path
            return None

        # Linux / macOS
        names = BrowserDetector.POSIX_BROWSER_BINARIES.get(browser_name, [])
        for binary in names:
            found = shutil.which(binary)
            if found:
                print(f"从 PATH 找到 {browser_name}: {found}")
                return found
        if IS_MAC:
            for mac_name, mac_path in BrowserDetector.MAC_BROWSER_PATHS:
                if mac_name == browser_name and BrowserDetector._check_file_exists(mac_path):
                    print(f"从默认路径找到 {browser_name}: {mac_path}")
                    return mac_path
        # Playwright 自带浏览器缓存（作为兜底）
        pw_paths = BrowserDetector._playwright_chromium_path()
        if pw_paths and browser_name in ("Chromium", "Chrome"):
            print(f"从 Playwright 缓存找到 {browser_name}: {pw_paths}")
            return pw_paths
        return None

    @staticmethod
    def _playwright_chromium_path() -> Optional[str]:
        """定位 playwright install chromium 下载的浏览器可执行文件。"""
        cache_root = os.path.join(os.path.expanduser("~"), ".cache", "ms-playwright")
        if not os.path.isdir(cache_root):
            return None
        for entry in sorted(os.listdir(cache_root)):
            if not entry.startswith("chromium-"):
                continue
            candidates = [
                os.path.join(cache_root, entry, "chrome-linux64", "chrome"),
                os.path.join(cache_root, entry, "chrome-linux", "chrome"),
                os.path.join(cache_root, entry, "chrome-mac", "Chromium.app", "Contents", "MacOS", "Chromium"),
            ]
            for candidate in candidates:
                if BrowserDetector._check_file_exists(candidate):
                    return candidate
        return None

    @staticmethod
    def detect_all_browsers() -> Dict[str, str]:
        """检测所有可用的浏览器。"""
        available: Dict[str, str] = {}
        names = list(BrowserDetector.BROWSER_REGISTRY_PATHS.keys()) if IS_WINDOWS else list(
            BrowserDetector.POSIX_BROWSER_BINARIES.keys()
        )
        print("开始检测可用的浏览器...")
        for name in names:
            path = BrowserDetector.detect_browser_path(name)
            if path:
                available[name] = path
                print(f"✓ 找到 {name}: {path}")
            else:
                print(f"✗ 未找到 {name}")
        return available

    @staticmethod
    def get_recommended_browser() -> Optional[str]:
        """获取推荐的浏览器路径（按优先级）。"""
        priority = ["Edge", "Chrome", "Chromium"] if IS_WINDOWS else ["Chromium", "Chrome", "Edge"]
        available = BrowserDetector.detect_all_browsers()
        for name in priority:
            if name in available:
                print(f"推荐使用 {name}: {available[name]}")
                return available[name]
        print("未找到系统浏览器；可直接留空使用 Playwright 自带 Chromium（需 playwright install chromium）")
        return None

    @staticmethod
    def get_browser_info() -> str:
        available = BrowserDetector.detect_all_browsers()
        if not available:
            return "未检测到系统浏览器\n可留空使用 Playwright 自带 Chromium，或手动配置浏览器路径"
        info = "检测到的浏览器:\n"
        for name, path in available.items():
            info += f"  {name}: {path}\n"
        recommended = BrowserDetector.get_recommended_browser()
        if recommended:
            info += f"\n推荐使用: {recommended}"
        return info


def test_browser_detection():
    print("=== 浏览器路径检测测试 ===")
    print(BrowserDetector.get_browser_info())
    print("=== 测试完成 ===")


if __name__ == "__main__":
    test_browser_detection()
