# dsh-wechat-push

把 AI 做好的产物直接推进微信输入框，省掉「打开资源管理器找文件、再拖进微信」这一步。

一个 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) skill，也能脱离 DSH 单独当命令行小工具用。

## 它解决什么问题

AI 把海报、文档、表格做完了，文件躺在某个目录里。要发给别人，得先打开资源管理器，找到文件，再拖到微信窗口。这个动作每天重复很多次。

这个工具把中间那步去掉：产物做好之后，文件直接出现在微信输入框里，你按一下回车就发出去。

## 为什么不是 wxauto

| 方案 | 问题 |
| --- | --- |
| wxauto | 只支持微信 3.9，4.0 上不可用 |
| wxauto4 | 仓库是空的，只有 wiki |
| UI Automation 点控件 | 微信 4.0 主窗口是 Qt 自绘（类名 `Qt51514QWindowIcon`），UIA 树基本是空的，找不到控件 |
| 浏览器里拖出文件 | 微信不认虚拟文件描述符，只认真实路径 |

所以走的是剪贴板：把文件写进 `CF_HDROP`（等价于在资源管理器里 Ctrl+C），然后 Ctrl+V。

## 工作流程

```
文件路径
   ↓  DROPFILES 结构 + UTF-16LE 路径列表
剪贴板 CF_HDROP
   ↓  校验前台窗口 == 微信
Ctrl+V
   ↓
文件躺在微信输入框里（不发送）
```

## 安装

### 作为 DSH skill

```bash
git clone https://github.com/249384428-cpu/dsh-wechat-push.git
```

把它放进 DSH 的 skills 目录，目录名用 `wechat-push`：

```powershell
# Windows
Copy-Item -Recurse dsh-wechat-push "$env:DSH_HOME\skills\wechat-push"
```

```bash
# macOS / Linux
cp -r dsh-wechat-push ~/dsh-home/skills/wechat-push
```

之后在会话里说「发到微信」「传微信」就会触发。

### 单独用命令行

需要 Python 3.9+ 和 Pillow（只有截图功能用到）。

```bash
python wxp.py "D:/某个产物.png"
```

## 用法

```bash
# 写剪贴板 + 切微信 + 粘贴（--send 是必填的硬门槛）
python wxp.py <文件1> [<文件2> ...] --send

# 只写剪贴板，不碰微信
python wxp.py <文件> --clip-only

# 写剪贴板 + 把微信拉到前台，但不按 Ctrl+V
python wxp.py <文件> --send --no-paste

# 粘贴后截全屏，用来核对会话
python wxp.py <文件> --send --shot shot.png

# 只看微信窗口状态，不动任何东西
python wxp.py --status
```

`--send` 不是摆设：不加它，脚本直接退出并返回 `step: confirm`。这个 skill 会抢窗口焦点、覆盖剪贴板，误触发的代价比多打一个参数大得多。

成功时返回 JSON：

```json
{
 "ok": true,
 "step": "pasted",
 "foreground_ok": true,
 "files": ["D:\\产物.png"],
 "hwnd": 67198
}
```

一次给多个文件也行，它们会并排贴在输入框里，按一次回车全部发出去。

粘贴前会先按 `Ctrl+A` 加 `Delete` 把输入框清空，免得上一轮的残留跟着文件一起发出去。如果你正在输入框里写东西，加 `--keep-input` 跳过清空。

## 三条安全设计

**1. 不自动回车。**脚本只做到 Ctrl+V，发送永远留给人。发错人、发错文件都还能撤。省的是找文件那一步，不是最后确认。

**2. 只贴当前会话，不自动搜人。**微信 4.0 主窗口拿不到会话名，没法安全地自动搜索联系人。搜错一个同名人就直接把文件发出去，风险不对等。所以执行前需要先点开目标聊天。

**3. 每次发键前重新校验前台窗口。**Windows 键盘事件发给当前前台窗口，不发给「你以为的窗口」。微信一旦失焦，`Ctrl+V` 就粘进别的程序。脚本在每次按键前回读 `GetForegroundWindow()`，和目标不一致就停手，一个键都不按。

这条是踩出来的：测试时微信失焦，`Ctrl+A` 打进了浏览器，全选了整页文字。

## 已验证

2026-12-14 在 Windows + 微信 4.0 实测：

| 格式 | 微信里的表现 |
| --- | --- |
| PNG | 图片消息，输入框显示缩略图 |
| docx | 文件卡片，Word 图标，36.9K |
| xlsx | 文件卡片，Excel 图标，5.2K |
| pdf | 文件卡片，PDF 图标，109.9K |

四种格式都走同一条 `CF_HDROP` 路径，图片和文档的区别来自微信自己的判断，不是脚本分流的。

## 已知限制

- 不能指定联系人，只能发到当前打开的会话
- 不能自动发送，需要按回车
- 微信必须已登录并有一个可见窗口
- 超过约 100MB 的文件会被微信自己拦下
- 只测过 Windows，macOS 和 Linux 的剪贴板机制完全不同

## 环境

| 项 | 值 |
| --- | --- |
| 系统 | Windows 10/11 |
| 微信 | 4.0（进程 `weixin.exe`，主窗口类名 `Qt51514QWindowIcon`），实测通过。3.9 的 `WeChatMainWndForPC` 类名代码里也认，但没在真机上验证过 |
| Python | 3.9+，截图功能需要 Pillow |

## 欢迎

如果你在微信 3.9 或其他版本上跑通了，或者找到更稳的激活方式，欢迎提 issue 或 PR。

## 测试

```bash
python -X utf8 tests/test_edge_cases.py
```

覆盖参数校验、错误分类和 JSON 契约，不需要登录微信。真实的推送行为（剪贴板、前台校验、微信接收）没法在无头环境里自动测，只能人工跑。

## 维护

改完 `SKILL.md` 或 `scripts/wxp.py` 之后同步到本地安装目录，并校验两边 md5 一致：

```bash
python -X utf8 scripts/sync.py
```

不同步的话，已安装的那份还是旧的。2026-12-16 出过一次：脚本加了 `--send` 门槛，安装目录的 `SKILL.md` 没跟着更新，别的会话按旧文档跑，每次都被拒。

## License

MIT
