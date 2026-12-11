# autoPublish-Pro

> 跨平台优化版小说自动发布工具。基于 [zwq0429/autoPublish](https://github.com/zwq0429/autoPublish) 二次开发，保留原作者 MIT 授权与署名，聚焦 **跨平台兼容、现代化依赖、飞卢平台适配、完整文档配置**。

> 声明：本工具仅用于学习和研究，不涉及任何商业用途。使用自动发布请遵守各平台用户协议与当地法规，作者不对账号风控或内容合规承担责任。

## 与原版相比的改进（v2.4.0-pro）

| 方面 | 原版 v2.3.1 | 本版 v2.4.0-pro |
|---|---|---|
| 跨平台 | `import winreg` 顶层崩溃、`pywin32` 硬依赖，仅 Windows | `winreg` 惰性导入 + Linux/macOS 浏览器探测；`pywin32` 改为 Windows 条件依赖；`pip install -r` 全平台可过 |
| 启动 | 仅 `python app.py`，Linux 需手动垫片 | `python main.py` 统一入口，含启动自检；CLI/GUI 一致 |
| 飞卢适配 | 固定 CSS 路径 + 固定 `select_option("2")` + sleep | 多候选选择器回退、显式等待、超时/重试可配（`config.ini [Feilu]`）、失败定位日志 |
| 依赖 | 无版本上下界 | 合理版本区间，避免未来破坏性升级 |
| 更新源 | 指向原作者仓库 | 指向本 fork，避免被“更新”回上游 |
| 文档 | 简略 | 跨平台安装、配置样例、Docker、CI、测试、风控说明 |
| 测试 | 无 | 20 项 Mock 单元测试（无网络/无登录） |

## 支持平台

番茄小说、起点中文网、Q阅、七猫、纵横、飞卢、微信读书、书旗、晋江、息壤、咪咕（切换平台需重新登录对应作者后台）。

## 安装

### 通用（Windows / macOS / Linux）

```bash
# Python 3.10+ 建议
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt    # Linux/macOS 会自动跳过 pywin32
playwright install chromium
```

### Linux 无桌面环境（可用 xvfb 提供虚拟显示）

```bash
sudo apt-get install -y xvfb       # 若已有真实桌面可跳过
xvfb-run -a python main.py
```

### Docker

```bash
docker build -t autopublish-pro .
docker run -it --rm \
  -v "$PWD/auth.json:/app/auth.json:ro" \
  -v "$PWD/config.ini:/app/config.ini:ro" \
  -v "$PWD/小说章节:/app/小说章节" \
  autopublish-pro python main.py --headless
```

## 使用

### 图形界面

```bash
python main.py
```

首次需在界面中扫码登录目标平台（生成 `auth.json`，**敏感文件，切勿外传或提交到 Git**）。

### 命令行

```bash
python main.py platforms                       # 列出平台
python main.py login                           # 扫码登录保存 auth.json
python main.py publish -p 飞卢 --start 1 --end 2 --json
python main.py check                           # 章节查重 / 字数检查
python main.py config get Settings.publish_plate Novel.novel_title
```

飞卢发布示例（先复制并编辑配置）：

```bash
cp config.example.ini config.ini
# 编辑 config.ini：publish_plate=飞卢、novel_title 与后台完全一致、novels_folder 指向章节目录
python main.py publish -p 飞卢 --start 1 --end 2
```

章节文件命名：`小说名_序号.md`（如 `测试书_1.md`），首行为标题（含“第X章”），正文建议 ≥1000 中文字。

### 飞卢专属优化项

在 `config.ini` 增加可选段，适配平台改版导致的加载慢/元素变化：

```ini
[Feilu]
element_timeout_ms = 8000    ; 单元素等待毫秒，网络慢可调大
action_retry = 2             ; 关键动作重试次数
settle_ms = 1200             ; 提交后稳固等待毫秒
```

适配器会用多组候选定位分卷、标题框、正文框、添加按钮与“继续添新”，单一 CSS 路径失效时自动回退。

## 测试

```bash
python tests/test_feilu_publish.py    # 20 项，全通过应输出 结果：通过 20 / 失败 0
```

测试通过注入伪 Playwright 页面对象验证发布编排逻辑，**不登录、不联网、不向平台写入任何数据**。

## 目录结构

```
main.py                 跨平台统一入口（自检 + GUI/CLI 分发）
app.py                  GUI 主程序
browser_detector.py     跨平台浏览器路径检测（Windows 注册表 / POSIX PATH / Playwright 缓存）
cli/                    CLI 子命令
novel_publisher/
  browser.py            浏览器连接（含 CDP 接管）
  flow.py               发布状态与配置加载
  platforms/feilu.py    飞卢适配器（优化版，多候选选择器 + 重试）
  updater.py            更新检查（指向本 fork）
tests/test_feilu_publish.py   Mock 单元测试
config.example.ini      配置样例
Dockerfile              容器化运行
```

## 合规与风控

- 自动化发布可能触发平台风控，**请控制频率、使用本人账号、遵守平台规则**。
- 飞卢适配器**不支持定时发布**（源码与平台限制），请按需手动触发。
- `auth.json` 含登录态，等同于账号凭证：勿外传、勿提交 Git、勿在公用机器留存。
- 本项目为学习研究用途的二次开发，原作者版权归 [zwq0429](https://github.com/zwq0429/autoPublish) 所有（MIT）。

## License

MIT（继承原项目）。
