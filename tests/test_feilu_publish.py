"""
飞卢自动发布逻辑测试（Mock / 无网络 / 无登录 / 无真实浏览器）

验证 autoPublish-Pro 飞卢适配器的发布编排逻辑，不接触 author.faloo.com。
所有 Playwright 调用被替换为记录型 Mock，注入伪 playwright / tkinter 模块。

运行： python tests/test_feilu_publish.py
退出码： 0 = 全部通过，非 0 = 有失败
"""
import os
import sys
import types
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + (f" :: {detail}" if detail else ""))


# ---------------------------------------------------------------------------
# 1) 注入伪 playwright / tkinter 模块
# ---------------------------------------------------------------------------
fake_pw = types.ModuleType("playwright")
fake_sync = types.ModuleType("playwright.sync_api")
class FakePage: pass
class FakeBrowserContext: pass
class PWTimeout(Exception): pass
fake_sync.sync_playwright = lambda: None
fake_sync.Page = FakePage
fake_sync.BrowserContext = FakeBrowserContext
fake_sync.TimeoutError = PWTimeout
fake_pw.sync_api = fake_sync
sys.modules["playwright"] = fake_pw
sys.modules["playwright.sync_api"] = fake_sync

try:
    from tkinter import messagebox  # noqa
except Exception:
    tk = types.ModuleType("tkinter"); mb = types.ModuleType("tkinter.messagebox")
    mb.askyesno = lambda *a, **k: False; mb.showerror = lambda *a, **k: None
    tk.messagebox = mb
    sys.modules["tkinter"] = tk; sys.modules["tkinter.messagebox"] = mb

print("\n=== 1. 平台注册与站点映射 ===")
from cli.main import PLATFORM_MODULES, get_platform_module
check("飞卢 已注册为发布平台", "飞卢" in PLATFORM_MODULES,
      f"publish_plate={PLATFORM_MODULES.get('飞卢')}")
check("飞卢 映射到 feilu 适配模块", PLATFORM_MODULES.get("飞卢") == "feilu")
from novel_publisher.navigation import get_site_url
url = get_site_url("飞卢")
check("飞卢作者后台 URL 正确", url == "https://author.faloo.com/index2020.aspx", url)
mod = get_platform_module("飞卢")
check("飞卢适配器可导入", mod is not None and hasattr(mod, "run_publish"),
      mod.__name__ if mod else "None")

print("\n=== 2. 配置加载（临时 config.ini / auth.json / 章节文件）===")
from novel_publisher.flow import load_publish_config
tmp = tempfile.mkdtemp(prefix="feilu_pro_test_")
chap_dir = os.path.join(tmp, "chapters"); os.makedirs(chap_dir)
with open(os.path.join(chap_dir, "测试书_1.md"), "w", encoding="utf-8") as f:
    f.write("第1章 测试标题一\n\n这是第一章正文内容。\n")
with open(os.path.join(chap_dir, "测试书_2.md"), "w", encoding="utf-8") as f:
    f.write("第2章 测试标题二\n\n这是第二章正文内容。\n")
with open(os.path.join(tmp, "auth.json"), "w", encoding="utf-8") as f:
    f.write("{}")
cfg_path = os.path.join(tmp, "config.ini")
with open(cfg_path, "w", encoding="utf-8") as f:
    f.write("[Settings]\npublish_plate = 飞卢\ncustom_browser_path = \nclose_browser_open = False\n")
    f.write("[Novel]\nnovel_title = 测试书\nnovel_writer = 测试作者\n")
    f.write("[Feilu]\nelement_timeout_ms = 100\naction_retry = 1\nsettle_ms = 10\n")
    f.write("[History]\nlast_published_chapter = 0\n")
state = load_publish_config(
    config_file=cfg_path, auth_file=os.path.join(tmp, "auth.json"),
    overrides={"platform": "飞卢", "start_chapter": 1, "end_chapter": 2,
               "novel_title": "测试书", "novels_folder": chap_dir},
)
check("配置解析出平台=飞卢", state.platform == "飞卢", state.platform)
check("站点URL随平台自动切换", state.cfg.site_url == url, state.cfg.site_url)
check("章节范围 1-2 被识别", len(state.cfg.novel_files) == 2,
      f"files={[os.path.basename(x[1]) for x in state.cfg.novel_files]}")
opts = mod._feilu_options(state)
check("飞卢专属参数被读取", opts["timeout"] == 100 and opts["retry"] == 1 and opts["settle"] == 10, str(opts))

# ---------------------------------------------------------------------------
# 3) Mock Page：验证单章发布调用序列（新版多候选适配器）
# ---------------------------------------------------------------------------
print("\n=== 3. 单章发布调用序列（Mock Page）===")

class Recorder:
    def __init__(self): self.calls = []

class MockEl:
    """通用元素：wait_for / fill / click / select_option / inner_text / get_attribute。"""
    def __init__(self, rec, kind, text=""): self.rec, self.kind, self.text = rec, kind, text
    def wait_for(self, **kw): self.rec.calls.append(("wait_for", self.kind)); return self
    def fill(self, v): self.rec.calls.append(("fill", self.kind, v)); return self
    def click(self, **kw): self.rec.calls.append(("click", self.kind, kw)); return self
    def select_option(self, v): self.rec.calls.append(("select_option", self.kind, v)); return self
    def inner_text(self): return self.text
    def get_attribute(self, k): return "2"
    def locator(self, s): return MockOptions(self.rec)

class MockOptions:
    def __init__(self, rec): self.rec = rec
    def count(self): return 3
    def nth(self, i): return MockEl(self.rec, f"option{i}", "正文卷" if i == 0 else f"卷{i}")

class MockLocator:
    def __init__(self, rec, kind): self.rec, self.kind = rec, kind
    @property
    def first(self): return MockEl(self.rec, self.kind, "正文卷")
    def locator(self, s): return MockOptions(self.rec)
    def wait_for(self, **kw): return self.first.wait_for(**kw)
    def count(self): return 3
    def nth(self, i): return MockEl(self.rec, f"option{i}", "正文卷" if i == 0 else f"卷{i}")
    def select_option(self, v): return self.first.select_option(v)
    def fill(self, v): return self.first.fill(v)
    def click(self, **kw): return self.first.click(**kw)

class MockPage:
    def __init__(self, rec, title="测试书"):
        self.rec, self.title = rec, title
    def locator(self, selector): return MockLocator(self.rec, f"selector:{selector[:20]}")
    def get_by_placeholder(self, text):
        # 先判正文/内容类占位符，再判标题（原占位文案「注：章节内容里请不要含章节标题」同时含“标题”二字）
        if any(k in text for k in ("内容", "正文")):
            return MockLocator(self.rec, "正文占位")
        return MockLocator(self.rec, "标题占位")
    def get_by_role(self, role, name=None): return MockLocator(self.rec, f"按钮:{name}")
    def get_by_text(self, text, exact=True): return MockLocator(self.rec, f"文本:{text}")
    def wait_for_timeout(self, ms): self.rec.calls.append(("wait", ms))

class DummyState:
    stop_publish_sign = False
    config = None

rec = Recorder()
mock_page = MockPage(rec)
chapter_details = ("1", "测试标题一", "这是第一章正文内容。", "")
ok = mod.publish_single_chapter(DummyState(), "立刻发布", None, mock_page, chapter_details, 2)
check("单章发布返回成功", ok is True)
check("选分卷发生", any(c[0] == "select_option" for c in rec.calls), str(rec.calls[:3]))
check("标题格式『第N章 标题』", any(c[0] == "fill" and c[1] == "标题占位" and c[2] == "第1章 测试标题一" for c in rec.calls))
check("正文原样填入", any(c[0] == "fill" and c[1] == "正文占位" and c[2] == "这是第一章正文内容。" for c in rec.calls))
check("点击添加小说章节", any(c[0] == "click" and c[1] == "按钮:添加小说章节" for c in rec.calls))
check("点击继续添新", any(c[0] == "click" and c[1] in ("文本:继续添新", "按钮:继续添新") for c in rec.calls),
      str([c for c in rec.calls if c[0] == "click"]))

print("\n=== 4. 失败 / 终止路径 ===")
stopped = DummyState(); stopped.stop_publish_sign = True
r2 = Recorder()
ok2 = mod.publish_single_chapter(stopped, "立刻发布", None, MockPage(r2), chapter_details, 2)
check("手动终止标志生效", ok2 is False and len(r2.calls) == 0)
class BrokenPage(MockPage):
    def locator(self, selector): raise RuntimeError("模拟页面元素缺失")
    def get_by_placeholder(self, text): raise RuntimeError("模拟页面元素缺失")
r3 = Recorder()
ok3 = mod.publish_single_chapter(DummyState(), "立刻发布", None, BrokenPage(r3), chapter_details, 2)
check("页面异常被捕获并返回失败", ok3 is False)

print("\n=== 5. 完整发布编排（Mock 浏览器）===")
final_calls = []
pub_rec = Recorder()
class FullPage(MockPage):
    def goto(self, *a, **k): final_calls.append(("goto", a[0] if a else None))
    def wait_for_load_state(self, *a, **k): final_calls.append(("wait_for_load_state", a))
    def query_selector(self, selector):
        class Q:
            def __init__(self, sel, title): self.sel, self.title = sel, title
            def click(self, **kw): final_calls.append(("float_click", self.sel))
            def inner_text(self): return self.title
        return Q(selector, self.title)
home_page = FullPage(Recorder(), title="测试书")
pub_page = FullPage(pub_rec, title="")
class MockCtx:
    def new_page(self): return home_page
    def expect_page(self):
        class PI: value = pub_page
        class CM:
            def __enter__(self): return PI()
            def __exit__(self, *a): return False
        return CM()
class MockBrowser:
    def close(self): final_calls.append(("browser_close",))
orig_sync = mod.sync_playwright; orig_open = mod.open_browser
class PWCM:
    def __enter__(self): return object()
    def __exit__(self, *a): return False
mod.sync_playwright = lambda: PWCM()
mod.open_browser = lambda *a, **k: (MockBrowser(), MockCtx())
result = mod.run_publish(state)
mod.sync_playwright, mod.open_browser = orig_sync, orig_open
check("完整发布流程返回成功", result is True, f"result={result}")
check("导航到飞卢后台", any(c[0] == "goto" and c[1] == url for c in final_calls))
check("两章均执行添加（x2）", sum(1 for c in pub_rec.calls if c[0] == "click" and c[1] == "按钮:添加小说章节") == 2)
check("发布结束关闭浏览器", ("browser_close",) in final_calls)

# ---------------------------------------------------------------------------
# 6) 登录态预检与当前平台环境适配（MCP 实测发现）
#    author.faloo.com 未登录 -> u.faloo.com/Regist/Login.aspx?backUrl=...
# ---------------------------------------------------------------------------
print("\n=== 6. 登录态预检与平台适配 ===")
# 6a) 直接测 browser 模块纯函数（无需 Playwright）
import novel_publisher.browser as browser_mod
check("识别飞卢统一登录域为登录跳转",
      browser_mod.is_login_redirect("https://u.faloo.com/Regist/Login.aspx?backUrl=http%3a%2f%2fauthor.faloo.com"))
check("识别带 /login 的登录页", browser_mod.is_login_redirect("https://example.com/login?next=/x"))
check("后台正常页不被误判为登录页",
      not browser_mod.is_login_redirect("https://author.faloo.com/index2020.aspx"))
# 6b) assert_logged_in 在登录页抛错、在正常页通过
class _LoginPage:
    url = "https://u.faloo.com/Regist/Login.aspx?backUrl=http%3a%2f%2fauthor.faloo.com/index2020.aspx"
class _NormalPage:
    url = "https://author.faloo.com/index2020.aspx"
try:
    browser_mod.assert_logged_in(_LoginPage(), "飞卢")
    raised = False
except browser_mod.LoginStateError as e:
    raised = "auth.json" in str(e)
check("登录页触发 LoginStateError 并提示重新登录", raised)
try:
    browser_mod.assert_logged_in(_NormalPage(), "飞卢")
    check("后台正常页通过登录校验", True)
except Exception:
    check("后台正常页通过登录校验", False)
# 6c) UA 已对齐当前 Chromium 160
check("UA 对齐 Chromium 160", "Chrome/160" in browser_mod.DEFAULT_USER_AGENT)
# 6d) 飞卢 run_publish 在登录跳转时中止（不继续操作选择器）
class LoginRedirectPage(FullPage):
    url = "https://u.faloo.com/Regist/Login.aspx"
final_calls2 = []
class _LCtx(MockCtx):
    def new_page(self): return LoginRedirectPage(Recorder(), title="测试书")
orig_open2 = mod.open_browser
orig_sync2 = mod.sync_playwright
mod.open_browser = lambda *a, **k: (MockBrowser(), _LCtx())
mod.sync_playwright = lambda: PWCM()
result2 = mod.run_publish(state)
mod.open_browser, mod.sync_playwright = orig_open2, orig_sync2
check("登录跳转时发布中止返回失败", result2 is False)

print("\n" + "=" * 56)
print(f"结果：通过 {len(PASS)} / 失败 {len(FAIL)}")
if FAIL: print("失败项：", FAIL)
print("=" * 56)
sys.exit(0 if not FAIL else 1)
