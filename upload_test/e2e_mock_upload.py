#!/usr/bin/env python3
"""端到端模拟上传测试（飞卢）——使用真实章节文件 + 真实 config + Mock 浏览器。

目的：在不登录、不联网、不写入任何平台数据的前提下，验证从「读取 config →
加载真实章节 → 逐章调用飞卢适配器 → 录制 DOM 操作序列」的完整链路。

输出：upload_result.json（每章的标题/正文/操作序列/字符数），供页面渲染测试报告。

真实发布前置：本机扫码生成 auth.json + 有效登录态，执行 python main.py publish。
"""
import sys, os, json, types, configparser, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# ---- 注入最小 playwright / tkinter stub，避免真实浏览器 ----
class PWTimeout(Exception):
    pass

fake_pw = types.ModuleType("playwright")
fake_sync = types.ModuleType("playwright.sync_api")
for name in ("sync_playwright", "Page", "BrowserContext"):
    setattr(fake_sync, name, type(name, (), {}))
fake_sync.TimeoutError = PWTimeout
fake_pw.sync_api = fake_sync
sys.modules["playwright"] = fake_pw
sys.modules["playwright.sync_api"] = fake_sync

tk = types.ModuleType("tkinter")
mb = types.ModuleType("tkinter.messagebox")
mb.showerror = lambda *a, **k: None
mb.askyesno = lambda *a, **k: True
tk.messagebox = mb
sys.modules["tkinter"] = tk
sys.modules["tkinter.messagebox"] = mb

from novel_publisher.config import PublishConfig
from novel_publisher.flow import FlowState
from novel_publisher.browser import is_login_redirect
import novel_publisher.platforms.feilu as feilu

HERE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(HERE, "config.ini")
NOVEL_DIR = os.path.join(HERE, "novels", "我在乱世刷海克斯")

# ---- 用真实 config.ini 构造 PublishConfig / FlowState ----
cp = configparser.ConfigParser()
cp.read(CFG_PATH, encoding="utf-8")
s = cp["Settings"]
n = cp["Novel"]
novel_files = sorted(
    os.path.join(NOVEL_DIR, f) for f in os.listdir(NOVEL_DIR) if f.endswith(".md")
)
cfg = PublishConfig(
    custom_browser_path=s.get("custom_browser_path", ""),
    site_url=feilu.get_site_url("飞卢") if hasattr(feilu, "get_site_url") else "https://author.faloo.com/index2020.aspx",
    novel_title=n.get("novel_title", ""),
    novels_folder=NOVEL_DIR,
    publish_mode=s.get("publish_mode", "立刻发布"),
    start_chapter=1,
    end_chapter=len(novel_files),
    keep_browser_open=s.getboolean("close_browser_open", fallback=False),
    novel_files=[(i + 1, f) for i, f in enumerate(novel_files)],
    init_daily_publish_count=s.getint("daily_publish_count", 0),
    init_daily_publish_num=s.getint("daily_publish_num", len(novel_files)),
    daily_publish_count=s.getint("daily_publish_count", 0),
    daily_publish_num=s.getint("daily_publish_num", len(novel_files)),
)
state = FlowState(cfg, config=cp, config_file=CFG_PATH, platform="飞卢", neat_index=True)

# ---- Mock Page：录制每次 DOM 操作，返回可控的伪元素 ----
class CallLog:
    def __init__(self):
        self.calls = []

class El:
    def __init__(self, log, kind, text=""):
        self.log, self.kind, self.text = log, kind, text
    def wait_for(self, **kw):
        self.log.calls.append({"op": "wait_for", "target": self.kind}); return self
    def fill(self, v):
        self.log.calls.append({"op": "fill", "target": self.kind, "value": v[:60]}); return self
    def click(self, **kw):
        self.log.calls.append({"op": "click", "target": self.kind}); return self
    def select_option(self, v):
        self.log.calls.append({"op": "select_option", "target": self.kind, "value": v}); return self
    def inner_text(self):
        return self.text
    def get_attribute(self, k):
        return "2"
    def locator(self, s):
        return Options(self.log)

class Options:
    def __init__(self, log): self.log = log
    def count(self): return 3
    def nth(self, i): return El(self.log, f"option{i}", "正文卷" if i == 0 else f"卷{i}")

class Loc:
    def __init__(self, log, kind): self.log, self.kind = log, kind
    @property
    def first(self): return El(self.log, self.kind, "正文卷")
    def locator(self, s): return Options(self.log)
    def wait_for(self, **kw): return self.first.wait_for(**kw)
    def count(self): return 3
    def nth(self, i): return El(self.log, f"option{i}", "正文卷" if i == 0 else f"卷{i}")
    def select_option(self, v): return self.first.select_option(v)
    def fill(self, v): return self.first.fill(v)
    def click(self, **kw): return self.first.click(**kw)

class Page:
    url = "https://author.faloo.com/index2020.aspx"  # 已登录态（正常页，通过预检）
    def __init__(self, log): self.log = log
    def locator(self, sel): return Loc(self.log, f"selector:{sel[:24]}")
    def get_by_placeholder(self, text):
        kind = "正文占位框" if any(k in text for k in ("内容", "正文")) else "标题输入框"
        return Loc(self.log, kind)
    def get_by_role(self, role, name=None): return Loc(self.log, f"按钮:{name}")
    def get_by_text(self, text, exact=True): return Loc(self.log, f"文本:{text}")
    def wait_for_timeout(self, ms): self.log.calls.append({"op": "wait", "ms": ms})
    def wait_for_load_state(self, *a, **k): self.log.calls.append({"op": "wait_load", "state": a[0] if a else ""})

# ---- 逐章调用真实 publish_single_chapter ----
report = {
    "platform": "飞卢",
    "novel": cfg.novel_title,
    "site_url": cfg.site_url,
    "mode": cfg.publish_mode,
    "chapters": [],
}
all_ok = True
for num, path in cfg.novel_files:
    log = CallLog()
    page = Page(log)
    details = state.get_chapter_details(path)
    ok = feilu.publish_single_chapter(state, cfg.publish_mode, None, page, details, cfg.daily_publish_num)
    all_ok = all_ok and ok
    cn_num, title, content = details[:3]
    report["chapters"].append({
        "chapter": num,
        "detected_title": title,
        "title_filled": f"第{cn_num}章 {title.strip()}",
        "content_chars": len(content),
        "content_preview": content[:80].replace("\n", " "),
        "ops": log.calls,
        "success": ok,
    })

report["all_success"] = all_ok
report["total_chapters"] = len(report["chapters"])
report["login_redirect_check"] = {
    "login_url_detected": is_login_redirect("https://u.faloo.com/Regist/Login.aspx?backUrl=x"),
    "backend_url_accepted": not is_login_redirect("https://author.faloo.com/index2020.aspx"),
}
report["note"] = "本地模拟：真实 publish_single_chapter 逻辑 + 真实章节文件 + Mock DOM；未登录、未联网、未写入平台。"
out = os.path.join(HERE, "upload_result.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

print(f"章节数: {report['total_chapters']} | 全部成功: {all_ok}")
for ch in report["chapters"]:
    ops = [o["op"] for o in ch["ops"]]
    print(f"  第{ch['chapter']}章 {ch['title_filled']} | {ch['content_chars']}字 | ops={ops}")
print("报告:", out)
sys.exit(0 if all_ok else 1)
