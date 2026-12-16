#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""wxp - 把任意产物按需推进微信输入框。

用法:
    python wxp.py <文件路径> [...]        # 写剪贴板 + 切微信 + 粘贴
    python wxp.py <文件路径> --clip-only  # 只写剪贴板
    python wxp.py <文件路径> --no-paste   # 写剪贴板 + 切微信, 不粘贴
    python wxp.py --status                # 只看微信窗口, 不动任何东西

铁律: 只做到"文件躺在微信输入框里", 绝不自动回车。
每一次发键之前都重新校验前台窗口是不是微信, 校验不过就停手。
"""

import ctypes
import ctypes.wintypes as wt
import json
import os
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

CF_HDROP = 15
GMEM_MOVEABLE = 0x0002
SW_RESTORE = 9
SW_SHOW = 5
VK_CONTROL = 0x11
VK_A = 0x41
VK_V = 0x56
VK_DELETE = 0x2E
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002


class DROPFILES(ctypes.Structure):
    _fields_ = [
        ("pFiles", wt.DWORD),
        ("pt", wt.POINT),
        ("fNC", wt.BOOL),
        ("fWide", wt.BOOL),
    ]


kernel32.GlobalAlloc.restype = wt.HGLOBAL
kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
kernel32.GlobalFree.argtypes = [wt.HGLOBAL]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)
]

user32.OpenClipboard.argtypes = [wt.HWND]
user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
user32.SetClipboardData.restype = wt.HANDLE
user32.GetClipboardData.restype = wt.HANDLE
user32.GetClipboardData.argtypes = [wt.UINT]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.GetForegroundWindow.restype = wt.HWND
user32.IsIconic.argtypes = [wt.HWND]
user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
user32.BringWindowToTop.argtypes = [wt.HWND]

shell32.DragQueryFileW.argtypes = [wt.HANDLE, wt.UINT, wt.LPWSTR, wt.UINT]
shell32.DragQueryFileW.restype = wt.UINT

WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


# ---------------------------------------------------------------- 进程与窗口

def _proc_name(pid):
    h = kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    try:
        b = ctypes.create_unicode_buffer(1024)
        n = wt.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, b, ctypes.byref(n)):
            return b.value
        return ""
    finally:
        kernel32.CloseHandle(h)


def _title(h):
    b = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(h, b, 512)
    return b.value


def _cls(h):
    b = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(h, b, 256)
    return b.value


def _pid(h):
    p = wt.DWORD()
    user32.GetWindowThreadProcessId(h, ctypes.byref(p))
    return p.value


def _rect(h):
    r = wt.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return [r.left, r.top, r.right, r.bottom]


def _is_minimized(h):
    return bool(user32.IsIconic(h)) or _rect(h)[0] <= -20000


def foreground():
    return int(user32.GetForegroundWindow() or 0)


def find_wechat_main():
    """返回候选主窗口列表, 按可信度排序。

    微信 4.0: 进程 weixin.exe, 类名 Qt51514QWindowIcon, 标题"微信"。
    WeChatAppEx.exe 的 Chrome_WidgetWin_0 也叫"微信", 是内置浏览器, 必须排除。
    微信 3.9: 类名 WeChatMainWndForPC。
    """
    cands = []

    def cb(h, l):
        proc = _proc_name(_pid(h)).split("\\")[-1].lower()
        if proc not in ("weixin.exe", "wechat.exe"):
            return True
        if not user32.IsWindowVisible(h):
            return True
        cls, title = _cls(h), _title(h)
        score = 0
        if cls == "WeChatMainWndForPC":
            score = 100
        elif cls.startswith("Qt") and title == "微信":
            score = 90
        elif cls.startswith("Qt") and title:
            score = 50
        if score:
            cands.append({
                "hwnd": int(h), "title": title, "class": cls, "proc": proc,
                "rect": _rect(h), "minimized": _is_minimized(h),
                "foreground": foreground() == int(h), "score": score,
            })
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    cands.sort(key=lambda c: (c["score"], not c["minimized"]), reverse=True)
    return cands


def window_ready(hwnd):
    """前台是它, 而且没被最小化。粘贴能不能落地, 这两个都要成立。"""
    return foreground() == hwnd and not _is_minimized(hwnd)


def _nudge_foreground():
    """轻敲一次 Alt, 解除 Windows 对后台进程抢焦点的限制。

    系统只对"刚有用户输入"的进程放行 SetForegroundWindow, 后台进程调用会被
    静默忽略。空敲一次 Alt 能让系统认为有输入, 且不会触发菜单。
    """
    user32.keybd_event(VK_MENU, 0, 0, 0)
    time.sleep(0.02)
    user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.06)


def activate(hwnd, attempts=3):
    """把微信拉到前台, 返回是否真的到了前台且没最小化。

    后台进程的 SetForegroundWindow 会被系统忽略, 所以每一步都要回读状态,
    不能信返回值。三种手段依次上, 每次退避, 全失败才认输。
    """
    if window_ready(hwnd):
        return True

    for i in range(attempts):
        user32.ShowWindow(hwnd, SW_RESTORE if _is_minimized(hwnd) else SW_SHOW)
        time.sleep(0.15)
        user32.BringWindowToTop(hwnd)
        _nudge_foreground()
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.25)
        if window_ready(hwnd):
            return True

        # 手段二: 挂到当前前台线程的输入队列上再抢
        fg = foreground()
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        me_tid = kernel32.GetCurrentThreadId()
        if fg_tid and fg_tid != me_tid:
            user32.AttachThreadInput(me_tid, fg_tid, True)
            try:
                user32.BringWindowToTop(hwnd)
                _nudge_foreground()
                user32.SetForegroundWindow(hwnd)
            finally:
                user32.AttachThreadInput(me_tid, fg_tid, False)
            time.sleep(0.25)
            if window_ready(hwnd):
                return True

        # 手段三: 最小化再恢复, 强制走一次窗口激活
        if i == attempts - 1:
            user32.ShowWindow(hwnd, 6)   # SW_MINIMIZE
            time.sleep(0.20)
            user32.ShowWindow(hwnd, SW_RESTORE)
            time.sleep(0.25)
            _nudge_foreground()
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.30)
            if window_ready(hwnd):
                return True

        time.sleep(0.30 * (i + 1))
    return False


# ---------------------------------------------------------------- 剪贴板

def set_clipboard_files(paths):
    """把文件列表写进剪贴板, 等价于在资源管理器里 Ctrl+C 一堆文件。"""
    blob = "".join(p + "\0" for p in paths) + "\0"
    data = blob.encode("utf-16-le")

    df = DROPFILES()
    df.pFiles = ctypes.sizeof(DROPFILES)
    df.fWide = True
    header = bytes(df)

    total = len(header) + len(data)
    h = kernel32.GlobalAlloc(GMEM_MOVEABLE, total)
    if not h:
        raise OSError("GlobalAlloc 失败")
    p = kernel32.GlobalLock(h)
    if not p:
        kernel32.GlobalFree(h)
        raise OSError("GlobalLock 失败")
    ctypes.memmove(p, header, len(header))
    ctypes.memmove(p + len(header), data, len(data))
    kernel32.GlobalUnlock(h)

    if not user32.OpenClipboard(None):
        kernel32.GlobalFree(h)
        raise OSError("打不开剪贴板, 可能被别的程序占着")
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_HDROP, h):
            raise OSError("SetClipboardData 失败 err=%d" % ctypes.get_last_error())
    finally:
        user32.CloseClipboard()
    return True


def read_clipboard_files():
    if not user32.OpenClipboard(None):
        return None
    try:
        h = user32.GetClipboardData(CF_HDROP)
        if not h:
            return []
        n = shell32.DragQueryFileW(h, 0xFFFFFFFF, None, 0)
        out = []
        for i in range(n):
            need = shell32.DragQueryFileW(h, i, None, 0) + 1
            b = ctypes.create_unicode_buffer(need)
            shell32.DragQueryFileW(h, i, b, need)
            out.append(b.value)
        return out
    finally:
        user32.CloseClipboard()


# ---------------------------------------------------------------- 按键

def _tap(vk):
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.03)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.03)


def press_ctrl_v():
    user32.keybd_event(VK_CONTROL, 0, 0, 0)
    time.sleep(0.03)
    _tap(VK_V)
    user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)


def clear_input():
    """清空聊天输入框。

    读不到输入框内容，所以是无条件清。input 里残留的草稿或上一个
    文件会被一起发出去，发文件这个场景下清掉比留着安全。
    """
    user32.keybd_event(VK_CONTROL, 0, 0, 0)
    time.sleep(0.03)
    _tap(VK_A)
    user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.08)
    _tap(VK_DELETE)
    time.sleep(0.20)


def screenshot(path):
    """截图。任何失败都只记录，不抛出，避免把 JSON 输出变成 traceback。"""
    try:
        from PIL import ImageGrab
    except ImportError:
        return {"shot": None, "shot_error": "没装 Pillow，--shot 不可用"}
    try:
        im = ImageGrab.grab(all_screens=True)
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        im.save(path)
        return {"shot": path, "size": list(im.size)}
    except Exception as e:
        return {"shot": None, "shot_error": "%s: %s" % (type(e).__name__, e)}


# ---------------------------------------------------------------- CLI

def main(argv):
    args = argv[1:]
    clip_only = "--clip-only" in args
    no_paste = "--no-paste" in args
    shot = None
    if "--shot" in args:
        i = args.index("--shot")
        if i + 1 < len(args) and not args[i + 1].startswith("--"):
            shot = args[i + 1]

    if "--status" in args:
        wins = find_wechat_main()
        out = {"running": bool(wins), "foreground": foreground(), "windows": wins}
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0

    paths = [a for a in args if not a.startswith("--") and a != shot]
    if not paths:
        print("用法: python wxp.py <文件...> [--clip-only|--no-paste] [--shot 路径]")
        return 2

    result = {"ok": False, "files": [], "clipboard": [], "hwnd": None,
              "activated": False, "pasted": False, "step": "start",
              "error": None, "warnings": [],
              "missing": [], "not_files": [], "empty": []}

    # 1. 校验文件: 分别报"不存在"、"不是文件"、"是空文件"
    resolved = []
    for p in paths:
        ap = os.path.abspath(p)
        if os.path.isfile(ap):
            if os.path.getsize(ap) == 0:
                result["empty"].append(ap)
            else:
                resolved.append(ap)
        elif os.path.exists(ap):
            result["not_files"].append(ap)
        else:
            result["missing"].append(ap)

    if result["missing"] or result["not_files"] or result["empty"]:
        result["step"] = "validate"
        reasons = []
        if result["missing"]:
            reasons.append("文件不存在")
        if result["not_files"]:
            reasons.append("不是文件(目录或链接)")
        if result["empty"]:
            reasons.append("文件是空的, 微信不会收 0 字节的文件")
        result["error"] = "; ".join(reasons)
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 2
    result["files"] = resolved

    # 硬门槛: 任何会动微信的操作都必须显式加 --send
    # 只靠文档约束不住调用方, 这里让它物理上跑不起来
    if not clip_only and "--send" not in args:
        result["step"] = "confirm"
        result["error"] = ("这个操作会抢占微信窗口、改剪贴板并往里粘贴。必须显式加 --send 才执行。"
                           "只有用户明确说过要发到微信时才加, 不要自己判断。")
        result["usage"] = "python wxp.py <文件> --send [--shot 路径]"
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 2

    big = [p for p in resolved if os.path.getsize(p) > 100 * 1024 * 1024]
    if big:
        result["warnings"].append(
            "超过 100MB, 微信可能拒收: " + ", ".join(os.path.basename(p) for p in big))

    # 2. 先确认微信在, 免得白改剪贴板
    if not clip_only:
        wins = find_wechat_main()
        if not wins:
            result["step"] = "find_wechat"
            result["error"] = "没找到微信主窗口, 微信可能没启动或没登录"
            print(json.dumps(result, ensure_ascii=False, indent=1))
            return 1
        result["hwnd"] = wins[0]["hwnd"]
        if len(wins) > 1:
            result["warnings"].append(
                "检测到 %d 个微信窗口, 用的是 hwnd=%d" % (len(wins), wins[0]["hwnd"]))

    # 3. 写剪贴板
    try:
        set_clipboard_files(resolved)
    except Exception as e:
        result["step"] = "clipboard"
        result["error"] = str(e)
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 1
    result["clipboard"] = read_clipboard_files()
    result["step"] = "clipboard_written"

    if clip_only:
        result["ok"] = True
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 0

    # 4. 拉微信到前台, 并且必须验到前台真的是它
    hwnd = result["hwnd"]
    result["activated"] = activate(hwnd)
    if not result["activated"]:
        result["step"] = "activate"
        result["error"] = "微信拉不到前台。文件已在剪贴板, 你手动点一下微信再 Ctrl+V 即可"
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 1

    if no_paste:
        result["ok"] = True
        result["step"] = "activated_only"
        if shot:
            result.update(screenshot(shot))
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 0

    # 5. 清掉输入框残留, 不然会和文件一起发出去
    #    清空前先确认窗口能用, 否则 Ctrl+A 会打到别的程序里
    if not window_ready(hwnd):
        result["step"] = "pre_clear_check"
        result["error"] = "清空输入框前微信不在前台或已最小化, 已中止(没按任何键)。文件还在剪贴板"
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 1

    keep_input = "--keep-input" in args
    if not keep_input:
        clear_input()
    result["input_cleared"] = not keep_input

    # 6. 发键前再确认一次, 防焦点漂移打偏
    if not window_ready(hwnd):
        result["step"] = "pre_key_check"
        result["error"] = "发键前微信丢了前台或已最小化, 已中止(没按 Ctrl+V)。文件还在剪贴板"
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 1

    press_ctrl_v()
    time.sleep(0.35)

    # 7. 粘贴后必须还能确认窗口可用, 否则就是假成功
    still = window_ready(hwnd)
    result["foreground_ok"] = still
    result["pasted"] = True
    if still:
        result["step"] = "pasted"
        result["ok"] = True
    else:
        # 按键发出去了但窗口已经不是它, 东西大概率没进输入框
        result["step"] = "pasted_unverified"
        result["ok"] = False
        result["pasted"] = False
        result["error"] = ("粘贴后微信不在前台或已最小化, 文件大概率没贴上。"
                          "文件还在剪贴板, 手动点一下微信输入框再 Ctrl+V")
    if shot:
        result.update(screenshot(shot))
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if still else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
