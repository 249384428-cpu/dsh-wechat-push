#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""wxp.py 的边界用例。

这些用例只验证「参数校验」和「JSON 契约」，不碰微信窗口，所以可以在
没有登录微信的机器上跑。真正需要微信的推送行为不在自动测试范围内。

跑法:
    python -X utf8 tests/test_edge_cases.py
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
SCRIPT = os.path.join(SKILL_DIR, "scripts", "wxp.py")
PY = sys.executable


def run_cli(*args):
    """调用命令行，返回 (退出码, 解析后的 JSON 或原始输出)。"""
    proc = subprocess.run(
        [PY, "-X", "utf8", SCRIPT, *args],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    out = (proc.stdout or "").strip()
    data = None
    if out.startswith("{"):
        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            data = None
    return proc.returncode, out, data, proc.stderr or ""


class CliContract(unittest.TestCase):
    """命令行必须始终给出可解析的 JSON，退出码要能区分错误类型。"""

    def test_no_args_prints_usage(self):
        code, out, _, _ = run_cli()
        self.assertEqual(code, 2)
        self.assertIn("用法", out)

    def test_missing_file(self):
        code, _, data, _ = run_cli(os.path.join(tempfile.gettempdir(), "definitely_absent_file.png"))
        self.assertEqual(code, 2)
        self.assertIsNotNone(data, "输出必须是 JSON")
        self.assertEqual(data["step"], "validate")
        self.assertFalse(data["ok"])
        self.assertIn("不存在", data["error"])
        self.assertEqual(len(data["missing"]), 1)

    def test_directory_rejected_as_not_a_file(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, data, _ = run_cli(d)
        self.assertEqual(code, 2)
        self.assertIsNotNone(data)
        self.assertIn("不是文件", data["error"])
        self.assertEqual(len(data["not_files"]), 1)
        self.assertEqual(data["missing"], [])

    def test_zero_byte_file_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            empty = os.path.join(d, "empty.txt")
            open(empty, "wb").close()
            self.assertEqual(os.path.getsize(empty), 0)
            code, _, data, _ = run_cli(empty, "--clip-only")
        self.assertEqual(code, 2)
        self.assertIsNotNone(data)
        self.assertIn("空", data["error"])
        self.assertEqual(len(data["empty"]), 1)

    def test_mixed_inputs_reported_together(self):
        with tempfile.TemporaryDirectory() as d:
            empty = os.path.join(d, "empty.txt")
            open(empty, "wb").close()
            ghost = os.path.join(d, "ghost.png")
            code, _, data, _ = run_cli(empty, ghost, "--clip-only")
        self.assertEqual(code, 2)
        self.assertIn("missing", data)
        self.assertIn("empty", data)
        self.assertTrue(data["missing"] and data["empty"])

    def test_status_returns_machine_readable_json(self):
        code, _, data, _ = run_cli("--status")
        self.assertEqual(code, 0)
        self.assertIsNotNone(data)
        self.assertIn("running", data)
        self.assertIsInstance(data["running"], bool)
        self.assertIn("windows", data)

    def test_stderr_stays_empty_on_rejected_input(self):
        """参数错误也必须是干净的 JSON，不能背后抛 traceback。"""
        code, _, _, err = run_cli(os.path.join(tempfile.gettempdir(), "nope_xyz.png"))
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", err)

    def test_refuses_to_touch_wechat_without_send_flag(self):
        """没有 --send 时必须拒绝, 不能碰微信。"""
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "payload.txt")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write("x")
            code, _, data, _ = run_cli(f)
        self.assertEqual(code, 2)
        self.assertIsNotNone(data)
        self.assertEqual(data["step"], "confirm")
        self.assertFalse(data["ok"])
        self.assertIn("--send", data["error"])
        self.assertIn("--send", data["usage"])


class Internals(unittest.TestCase):
    """直接调函数，验那些命令行不方便构造的分支。"""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.path.join(SKILL_DIR, "scripts"))
        import wxp
        cls.wxp = wxp

    def test_screenshot_returns_error_instead_of_raising(self):
        """截图失败不能抛异常，否则调用方拿不到 JSON。"""
        with tempfile.TemporaryDirectory() as d:
            # 把目录当成文件名传进去，save 必然失败
            result = self.wxp.screenshot(d)
        self.assertIsNone(result["shot"])
        self.assertTrue(result.get("shot_error"))

    def test_find_wechat_returns_list(self):
        wins = self.wxp.find_wechat_main()
        self.assertIsInstance(wins, list)
        for w in wins:
            self.assertIn("hwnd", w)
            self.assertIn("class", w)

    def test_clipboard_roundtrip(self):
        """CF_HDROP 写进去要能原样读回来。无剪贴板的会话里跳过。"""
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "带 空格 的.txt")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write("x")
            try:
                self.wxp.set_clipboard_files([f])
            except OSError as e:
                self.skipTest("剪贴板不可用: %s" % e)
            back = self.wxp.read_clipboard_files()
        if back is None:
            self.skipTest("剪贴板不可读")
        self.assertEqual([os.path.abspath(p).lower() for p in back],
                         [os.path.abspath(f).lower()])


if __name__ == "__main__":
    unittest.main(verbosity=2)
