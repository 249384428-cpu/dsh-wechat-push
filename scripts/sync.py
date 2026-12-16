#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把工作区的改动同步到已安装的 skill 目录，并校验两边 md5 一致。

改完 SKILL.md 或 wxp.py 之后必须跑一次。2026-12-16 的事故就是这么来的：
脚本加了 --send 门槛，全局那份 SKILL.md 没跟着更新，别的会话照着旧文档
的命令跑，每次都被拒，要试错一轮才知道要加参数。

跑法:
    python -X utf8 scripts/sync.py              # 用 DSH_HOME 自动定位
    python -X utf8 scripts/sync.py <目标目录>    # 手动指定
"""

import hashlib
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(HERE)

# 全局目录只需要这两份：契约和可执行代码
FILES = ["SKILL.md", os.path.join("scripts", "wxp.py")]


def resolve_dst():
    """优先命令行参数, 其次 DSH_HOME。不在代码里写死本机路径。"""
    if len(sys.argv) > 1:
        return os.path.abspath(sys.argv[1])
    home = os.environ.get("DSH_HOME")
    if home:
        return os.path.join(home, "skills", "wechat-push")
    return None


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    dst_root = resolve_dst()
    if not dst_root:
        print("找不到目标目录。设 DSH_HOME 环境变量, 或直接指定:")
        print("  python scripts/sync.py <skill 安装目录>")
        return 2
    if not os.path.isdir(dst_root):
        print("目标目录不存在: " + dst_root)
        return 1

    bad = []
    for rel in FILES:
        src = os.path.join(SRC, rel)
        dst = os.path.join(dst_root, rel)
        if not os.path.isfile(src):
            print("源文件缺失: " + src)
            return 1
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        a, b = md5(src), md5(dst)
        ok = a == b
        print("%-22s %s  %s" % (rel, a, "OK" if ok else "MISMATCH"))
        if not ok:
            bad.append(rel)

    if bad:
        print("同步失败: " + ", ".join(bad))
        return 1
    print("同步完成, 两份一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
