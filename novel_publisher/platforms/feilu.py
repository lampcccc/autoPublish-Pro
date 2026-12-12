"""飞卢小说平台发布流程（优化版）。

相比原版改进：
- 选择器多候选回退：飞卢作者后台改版后 CSS 路径易变，改用「文本/占位符/多选择器」组合定位。
- 显式等待替代固定 sleep：优先等待元素可见，减少误判。
- 可配置超时与重试：通过 config.ini [Feilu] 段覆盖。
- 更清晰的日志与失败定位；保持与原 FlowState / CLI 完全兼容。
- 跨平台：无 Windows 专有依赖。

逻辑与原版一致：登录态作者后台 -> 找到目标小说 -> 进入新建章节页 ->
选分卷 -> 填标题 -> 填正文 -> 添加小说章节 -> 继续添新。
"""

import datetime
import traceback

from playwright.sync_api import sync_playwright, Page, BrowserContext, TimeoutError as PWTimeout

from novel_publisher.browser import open_browser, assert_logged_in, LoginStateError
from novel_publisher.flow import AUTH_FILE

# 默认参数，可被 config.ini [Feilu] 覆盖（见 _feilu_options）
DEFAULT_TIMEOUT = 8000          # 单元素等待毫秒
DEFAULT_RETRY = 2               # 关键动作重试次数
DEFAULT_SETTLE = 1200           # 提交后稳固等待毫秒

# 分卷下拉候选：原版固定 select_option("2")，改为尽量选“正文卷”等可读项，失败再回退序号 2
VOLUME_SELECTORS = [
    "#nodeForm select",
    "#nodeForm > div.nodeFormRegion select",
    "select[name*='node' i]",
    "select",
]
TITLE_PLACEHOLDERS = ["请填写标题", "章节标题", "标题"]
CONTENT_PLACEHOLDERS = ["注：章节内容里请不要含章节标题", "章节内容", "正文内容", "请输入章节内容"]
ADD_BUTTON_TEXTS = ["添加小说章节", "确认添加", "提交章节", "保存章节"]
CONTINUE_TEXTS = ["继续添新", "继续添加", "添加下一章"]


def _first_visible(page: Page, locators, timeout: int):
    """依次尝试多个定位表达式，返回第一个可见的元素。"""
    last_err = None
    for loc in locators:
        try:
            el = loc.first if hasattr(loc, "first") else loc
            el.wait_for(state="visible", timeout=timeout)
            return el
        except Exception as e:  # noqa: BLE001 - 多候选回退本就是吞异常
            last_err = e
    raise last_err or RuntimeError("未找到任何候选元素")


def _fill_by_placeholder(page: Page, placeholders, value: str, timeout: int):
    locators = [page.get_by_placeholder(p) for p in placeholders]
    el = _first_visible(page, locators, timeout)
    el.fill(value)
    return el


def _click_by_text(page: Page, texts, timeout: int):
    locators = [page.get_by_role("button", name=t) for t in texts]
    locators += [page.get_by_text(t, exact=False) for t in texts]
    el = _first_visible(page, locators, timeout)
    el.click()
    return el


def _feilu_options(state) -> dict:
    """从 FlowState.config 读取 [Feilu] 覆盖项，缺省用默认值。"""
    opts = {"timeout": DEFAULT_TIMEOUT, "retry": DEFAULT_RETRY, "settle": DEFAULT_SETTLE}
    config = getattr(state, "config", None)
    if config is not None and config.has_section("Feilu"):
        opts["timeout"] = config.getint("Feilu", "element_timeout_ms", fallback=DEFAULT_TIMEOUT)
        opts["retry"] = config.getint("Feilu", "action_retry", fallback=DEFAULT_RETRY)
        opts["settle"] = config.getint("Feilu", "settle_ms", fallback=DEFAULT_SETTLE)
    return opts


def publish_single_chapter(state, publish_mode: str, context: BrowserContext, page: Page,
                           chapter_details: tuple, daily_publish_num: int) -> bool:
    """发布单个章节；成功返回 True，任何失败返回 False（不中断外层循环判断）。"""
    opts = _feilu_options(state)
    timeout = opts["timeout"]
    if publish_mode == "定时发布":
        print("飞卢暂不支持定时发布（已按『立刻发布』处理）")
    else:
        print("飞卢发布模式：" + str(publish_mode))

    chapter_num, chapter_title, chapter_content = chapter_details[:3]
    print(f"\n--- 开始发布: 第{chapter_num}章 {chapter_title.strip()} ---")
    if state.stop_publish_sign:
        print("已检测到手动终止发布！！")
        state.stop_publish_sign = False
        return False

    publish_page = page
    try:
        # 1) 选分卷：优先可读选项，回退原版序号 2
        volume_ok = False
        for sel in VOLUME_SELECTORS:
            try:
                dropdown = publish_page.locator(sel).first
                dropdown.wait_for(state="visible", timeout=timeout)
                options = dropdown.locator("option")
                chosen = None
                for i in range(options.count()):
                    label = (options.nth(i).inner_text() or "").strip()
                    if any(k in label for k in ("正文", "作品相关", "第一卷")):
                        chosen = options.nth(i).get_attribute("value") or str(i + 1)
                        break
                dropdown.select_option(chosen or "2")
                print(f"已选择分卷（selector={sel}, value={chosen or '2'}）")
                volume_ok = True
                break
            except Exception:
                continue
        if not volume_ok:
            print("警告：未能定位分卷下拉，继续尝试填写（若飞卢已无需选卷可忽略）")

        # 2) 标题与正文
        fill_by_title = f"第{chapter_num}章 {chapter_title.strip()}"
        _fill_by_placeholder(publish_page, TITLE_PLACEHOLDERS, fill_by_title, timeout)
        print(f"已填写章节标题：{fill_by_title}")
        _fill_by_placeholder(publish_page, CONTENT_PLACEHOLDERS, chapter_content, timeout)
        print(f"已粘贴章节正文（约 {len(chapter_content)} 字符）")

        # 3) 添加章节（带重试）
        added = False
        for attempt in range(1, opts["retry"] + 1):
            try:
                _click_by_text(publish_page, ADD_BUTTON_TEXTS, timeout)
                publish_page.wait_for_timeout(opts["settle"])
                added = True
                break
            except Exception as e:  # noqa: BLE001
                print(f"添加章节第 {attempt} 次尝试失败：{e}")
        if not added:
            raise RuntimeError("点击『添加小说章节』失败（已重试）")
        print(f"--- 第{chapter_num}章发布成功！---")

        # 4) 继续添新（非致命：失败仅影响下一章入口，不判定本章失败）
        try:
            _click_by_text(publish_page, CONTINUE_TEXTS, min(timeout, 3000))
            publish_page.wait_for_timeout(opts["settle"])
        except Exception as e:  # noqa: BLE001
            print(f"提示：未找到『继续添新』入口（{e}），若只发单章可忽略；多章连发可能需要该按钮。")
    except PWTimeout as e:
        print(f"发布第{chapter_num}章超时：{e}")
        traceback.print_exc()
        return False
    except Exception as e:  # noqa: BLE001
        print(f"发布第{chapter_num}章时发生错误: {e}")
        traceback.print_exc()
        return False
    return True


def run_publish(state) -> bool:
    """完整发布编排：打开登录态浏览器，逐章发布，保存进度。"""
    (custom_browser_path, site_url,
     novel_title, novels_folder,
     publish_mode, start_chapter,
     end_chapter, keep_browser_open,
     novel_files, init_daily_publish_count, init_daily_publish_num,
     daily_publish_count, daily_publish_num,
     _interval_days, _interval_tag) = state.cfg.as_tuple()

    with sync_playwright() as p:
        browser, context = open_browser(p, custom_browser_path, keep_browser_open, AUTH_FILE,
                                        on_browser_not_found=None)
        page = context.new_page()
        try:
            print("导航到飞卢作者后台...")
            page.goto(site_url, timeout=60000, wait_until="domcontentloaded")
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass  # 后台长轮询可能使 networkidle 超时，不影响后续判断

            # 登录态预检：author.faloo.com 未登录会跳转到 u.faloo.com/Regist/Login.aspx。
            # 在此立即识别并中止，避免把选择器作用在登录页上产生误导性失败。
            assert_logged_in(page, "飞卢")

            # 关闭可能的浮窗（多候选，非致命）
            for sel in [
                "body > div.zheZhao.zheZhao2.show > div > div.zz_listen_close",
                ".zz_listen_close",
                "[class*='close'][class*='float']",
            ]:
                try:
                    page.query_selector(sel).click(timeout=1500)
                    break
                except Exception:
                    continue

            # 定位目标小说（多候选）
            title_selectors = [
                "body > div:nth-child(7) > div.mo_opus",
                ".mo_opus",
                "[class*='opus']",
            ]
            write_button = None
            actual_title = ""
            for sel in title_selectors:
                try:
                    node = page.query_selector(sel)
                    if node:
                        actual_title = node.inner_text() or ""
                        if novel_title in actual_title or not novel_title:
                            # 章节管理入口：优先文本，再回退原 CSS
                            try:
                                write_button = page.get_by_text("章节管理", exact=False).first
                                write_button.wait_for(state="visible", timeout=3000)
                            except Exception:
                                write_button = page.locator(
                                    sel + " > div.mo_o_layer2 > div.btnList.clearfix > a:nth-child(3)"
                                )
                            print(f"已找到小说：{actual_title.strip()[:60]}（selector={sel}）")
                            break
                except Exception:
                    continue
            if write_button is None:
                raise RuntimeError(f"未在作者后台找到小说『{novel_title}』，请确认书名完全一致且登录态有效")

            write_button.click(timeout=5000)
            with context.expect_page() as new_page_info:
                publish_page = new_page_info.value
                publish_page.wait_for_load_state("domcontentloaded")
                print("已切换到新的发布页面。")

            list_count = len(novel_files)
            for _i, novel_file in novel_files:
                chapter_details = state.get_chapter_details(novel_file)
                if not publish_single_chapter(state, publish_mode, context, publish_page,
                                              chapter_details, daily_publish_num):
                    print(f"发布章节 {chapter_details[0]} {chapter_details[1]} 失败。")
                    break
                if publish_mode == "定时发布":
                    if init_daily_publish_num == -1:
                        daily_publish_count -= state.count_chinese_characters(chapter_details[2])
                        print(f"本日还差发布{daily_publish_count if daily_publish_count > 0 else 0}字")
                        if daily_publish_count <= 0:
                            daily_publish_count = init_daily_publish_count
                            state.publish_time += datetime.timedelta(days=1)
                    else:
                        daily_publish_num -= 1
                        print(f"本日还差发布{daily_publish_num}章")
                        if daily_publish_num <= 0:
                            daily_publish_num = init_daily_publish_num
                            state.publish_time += datetime.timedelta(days=1)
                list_count -= 1
                if list_count > 0:
                    print(f"本次任务剩余{list_count}章，准备发布下一章...")

            browser.close()
            state.save_history(list_count, daily_publish_num, daily_publish_count, end_chapter, publish_mode)
            if list_count == 0:
                print("\n所有章节发布完毕！")
                return True
            print("\n有章节发布失败，已停止发布后续章节。")
            return False
        except LoginStateError as e:
            print(f"\n[登录态校验失败] {e}")
            try:
                browser.close()
            except Exception:
                pass
            return False
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            state.error_hint()
            try:
                browser.close()
            except Exception:
                pass
            return False
