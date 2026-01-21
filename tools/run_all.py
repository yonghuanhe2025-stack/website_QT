# -*- coding: utf-8 -*-
"""
一键启动：
- 先把 Excel 编译成 data/videos.json
- 再启动 server.py 的静态站点服务

用法：
  python tools/run_all.py --excel "D:\\path\\你的表格.xlsx"
可选：
  --host 0.0.0.0  --port 8080
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

def run(cmd, cwd: Path):
    print(f"\n[RUN] {' '.join(cmd)}")
    p = subprocess.run(cmd, cwd=str(cwd))
    if p.returncode != 0:
        raise SystemExit(p.returncode)

def main():
    root = Path(__file__).resolve().parents[1]  # 工程根目录
    build_py = root / "build_json.py"
    server_py = root / "server.py"

    ap = argparse.ArgumentParser()
    ap.add_argument("--excel", required=True, help="Excel路径（含 分类/标题/简介/类型/视频URL 表头）")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()

    excel_path = Path(args.excel).expanduser().resolve()
    if not excel_path.exists():
        raise SystemExit(f"[ERROR] Excel 不存在：{excel_path}")

    # 1) 编译 JSON
    run([sys.executable, str(build_py), "--excel", str(excel_path)], cwd=root)

    # 2) 启动服务（前台运行，Ctrl+C 退出）
    print("\n[INFO] 启动网页服务...")
    print(f"[INFO] 打开浏览器访问：http://{args.host}:{args.port}\n")
    run([sys.executable, str(server_py), "--host", args.host, "--port", str(args.port)], cwd=root)

if __name__ == "__main__":
    main()
