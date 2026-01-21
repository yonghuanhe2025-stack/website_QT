# -*- coding: utf-8 -*-
"""
server.py（web_v07：管理员上传 Excel -> 自动刷新）

路由：
- /            -> static/landing.html（科幻封面）
- /home        -> static/index.html（教程中心）
- /watch       -> static/watch.html（播放页）
- /admin       -> static/admin.html（管理后台，登录后上传）
- /api/admin/* -> 登录/退出/上传Excel
- /data/videos.json -> 由 build_json.py 生成，前端自动轮询更新

重点修复：
- Windows 下 Excel 文件被占用导致 WinError 5：采用“版本化保存”到 data/uploads/，不覆盖正在打开的文件
"""

import os
import time
import json
import sqlite3
import hashlib
import subprocess
from functools import wraps
from pathlib import Path

from flask import Flask, request, jsonify, session, redirect, url_for, send_from_directory, make_response

APP_ROOT = os.path.dirname(os.path.abspath(__file__))

STATIC_DIR = os.path.join(APP_ROOT, "static")
DATA_DIR = os.path.join(APP_ROOT, "data")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
OUT_JSON = os.path.join(DATA_DIR, "videos.json")

DB_PATH = os.path.join(DATA_DIR, "analytics.db")

# 默认 Excel（仅用于回退）
DEFAULT_EXCEL = os.path.join(APP_ROOT, "videos.xlsx")
CURRENT_PTR = os.path.join(DATA_DIR, "current.txt")

# 管理员账号（后端验证，页面不展示）
ADMIN_USER = "何勇寰"
ADMIN_PASS = "930228"

# session密钥（建议改）
SECRET_KEY = "web_v07_change_me_to_a_long_random_secret"

ALLOWED_EXT = {".xlsx"}

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.secret_key = SECRET_KEY


def ensure_dirs():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(UPLOAD_DIR, exist_ok=True)


def db():
    ensure_dirs()
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = db()
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS events (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      ts INTEGER NOT NULL,
      visitor_id TEXT NOT NULL,
      visitor_hash TEXT NOT NULL,
      path TEXT NOT NULL,
      video_id TEXT,
      video_title TEXT,
      event_type TEXT NOT NULL,   -- page_view | heartbeat
      seconds_delta REAL DEFAULT 0,
      current_time REAL DEFAULT 0,
      is_playing INTEGER DEFAULT 0
    );
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_events_visitor ON events(visitor_id);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_events_video ON events(video_id);")
    conn.commit()
    conn.close()


def visitor_hash_from_request(visitor_id: str) -> str:
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "")
    ua = request.headers.get("User-Agent", "")
    raw = f"{visitor_id}|{ip}|{ua}"
    return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()


def get_current_excel_path() -> str:
    try:
        if os.path.exists(CURRENT_PTR):
            p = Path(CURRENT_PTR).read_text(encoding="utf-8").strip()
            if p and os.path.exists(p):
                return p
    except Exception:
        pass
    return DEFAULT_EXCEL


def set_current_excel_path(p: str) -> None:
    ensure_dirs()
    Path(CURRENT_PTR).write_text(p, encoding="utf-8")


def run_build_json(excel_path: str) -> None:
    """
    调用 build_json.py 将 excel 编译为 data/videos.json
    """
    cmd = [
        os.environ.get("PYTHON", "python"),
        os.path.join(APP_ROOT, "build_json.py"),
        "--excel", excel_path,
        "--out", OUT_JSON
    ]
    # Windows 下用 shell=False 更稳
    p = subprocess.run(cmd, cwd=APP_ROOT, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or "").strip() or "build_json.py 执行失败")


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        # 对 API 返回 JSON（避免前端 fetch 被 302/HTML 干扰导致统计失败）
        if session.get("admin") != True:
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "msg": "未登录"}), 401
            return redirect(url_for("admin_page"))
        return f(*args, **kwargs)
    return wrapper


def _period_start(range_name: str) -> int:
    """range_name: today | week"""
    now = int(time.time())
    lt = time.localtime(now)
    start_today = int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, lt.tm_wday, lt.tm_yday, lt.tm_isdst)))
    if (range_name or "").lower() == "week":
        # 周一 00:00（以本机时区为准）
        # tm_wday: Monday=0
        start = start_today - lt.tm_wday * 86400
        return int(start)
    return int(start_today)


from typing import Optional


def _stats_payload(start_ts: int, end_ts: Optional[int] = None) -> dict:
    """汇总统计：访客/视频 UV、时长、曲线（按小时桶）"""
    now = int(time.time())
    if end_ts is None:
        end_ts = now

    conn = db()
    cur = conn.cursor()

    # 近 5 分钟活跃（任何事件）
    cur.execute("SELECT COUNT(DISTINCT visitor_id) AS c FROM events WHERE ts >= ?;", (now - 300,))
    active_5m = int(cur.fetchone()["c"] or 0)

    # 区间 UV（任何事件）
    cur.execute("SELECT COUNT(DISTINCT visitor_id) AS c FROM events WHERE ts >= ? AND ts < ?;", (start_ts, end_ts))
    uv = int(cur.fetchone()["c"] or 0)

    # 按访客汇总（播放时长）
    cur.execute(
        """
        SELECT visitor_id, SUM(seconds_delta) AS watch_seconds
        FROM events
        WHERE ts >= ? AND ts < ? AND event_type='heartbeat'
        GROUP BY visitor_id
        ORDER BY watch_seconds DESC
        LIMIT 200;
        """,
        (start_ts, end_ts),
    )
    by_visitor = [
        {"visitor_id": r["visitor_id"], "watch_seconds": float(r["watch_seconds"] or 0)}
        for r in cur.fetchall()
    ]

    # 按视频汇总：时长 + 视频 UV
    cur.execute(
        """
        SELECT COALESCE(video_id,'(unknown)') AS video_id,
               COALESCE(video_title,'') AS video_title,
               COUNT(DISTINCT visitor_id) AS uv,
               SUM(seconds_delta) AS watch_seconds
        FROM events
        WHERE ts >= ? AND ts < ?
          AND event_type='heartbeat'
          AND COALESCE(video_id,'') <> ''
        GROUP BY COALESCE(video_id,'(unknown)'), COALESCE(video_title,'')
        ORDER BY watch_seconds DESC
        LIMIT 400;
        """,
        (start_ts, end_ts),
    )
    by_video = [
        {
            "video_id": r["video_id"],
            "video_title": r["video_title"],
            "video_uv": int(r["uv"] or 0),
            "watch_seconds": float(r["watch_seconds"] or 0),
        }
        for r in cur.fetchall()
    ]

    # 曲线：按小时桶（bucket_start_ts, uv, watch_seconds）
    # SQLite: (ts/3600)*3600 是小时桶起点（以 UTC 秒为基，仍可用于画趋势）
    cur.execute(
        """
        SELECT (ts/3600)*3600 AS bucket,
               COUNT(DISTINCT visitor_id) AS uv,
               SUM(CASE WHEN event_type='heartbeat' THEN seconds_delta ELSE 0 END) AS watch_seconds
        FROM events
        WHERE ts >= ? AND ts < ?
        GROUP BY (ts/3600)*3600
        ORDER BY bucket ASC;
        """,
        (start_ts, end_ts),
    )
    series = [
        {
            "bucket": int(r["bucket"] or 0),
            "uv": int(r["uv"] or 0),
            "watch_seconds": float(r["watch_seconds"] or 0),
        }
        for r in cur.fetchall()
    ]

    conn.close()

    return {
        "active_visitors_5m": active_5m,
        "unique_visitors": uv,
        "top_watchers": by_visitor,
        "by_video": by_video,
        "series_hourly": series,
        "server_time": now,
        "range_start": int(start_ts),
        "range_end": int(end_ts),
    }


@app.after_request
def add_no_cache_headers(resp):
    # 避免缓存导致“上传后不刷新”
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


# -----------------------
# 页面
# -----------------------
@app.route("/")
def landing():
    return send_from_directory(STATIC_DIR, "landing.html")


@app.route("/home")
def home():
    return send_from_directory(STATIC_DIR, "index.html")


@app.route("/watch")
@app.route("/watch.html")
def watch():
    return send_from_directory(STATIC_DIR, "watch.html")


@app.route("/admin")
def admin_page():
    # 未登录显示登录页，已登录显示同一页（前端会切换到上传区）
    return send_from_directory(STATIC_DIR, "admin.html")


@app.route("/favicon.ico")
def favicon():
    # 兼容原工程：logo/清泰logo.ico
    logo_dir = os.path.join(APP_ROOT, "logo")
    return send_from_directory(logo_dir, "清泰logo.ico")


# -----------------------
# 管理员 API
# -----------------------
@app.route("/api/admin/login", methods=["POST"])
def admin_login():
    data = request.get_json(silent=True) or {}
    user = str(data.get("username") or "").strip()
    pwd = str(data.get("password") or "").strip()
    if user == ADMIN_USER and pwd == ADMIN_PASS:
        session["admin"] = True
        return jsonify({"ok": True})
    return jsonify({"ok": False, "msg": "账号或密码错误"}), 401


@app.route("/api/admin/logout", methods=["POST"])
def admin_logout():
    session.clear()
    return jsonify({"ok": True})


@app.route("/api/admin/upload_excel", methods=["POST"])
@login_required
def upload_excel():
    ensure_dirs()

    if "file" not in request.files:
        return jsonify({"ok": False, "msg": "未找到 file 字段"}), 400

    f = request.files["file"]
    filename = f.filename or ""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXT:
        return jsonify({"ok": False, "msg": "只允许上传 .xlsx 文件"}), 400

    ts = time.strftime("%Y%m%d_%H%M%S")
    ver_path = os.path.join(UPLOAD_DIR, f"videos_{ts}.xlsx")
    tmp_path = ver_path + ".uploading"

    f.save(tmp_path)
    os.replace(tmp_path, ver_path)

    # 切换指针到新版本（避免覆盖被 Excel 打开的旧文件）
    set_current_excel_path(ver_path)

    try:
        run_build_json(ver_path)
    except Exception as e:
        return jsonify({"ok": False, "msg": f"编译失败：{e}"}), 400

    # 读取 json 统计
    count = 0
    generated_at = ""
    try:
        import json
        payload = json.loads(Path(OUT_JSON).read_text(encoding="utf-8"))
        count = int(payload.get("count") or 0)
        generated_at = str(payload.get("generated_at") or "")
    except Exception:
        pass

    return jsonify({
        "ok": True,
        "msg": "上传成功，内容已刷新",
        "count": count,
        "generated_at": generated_at,
        "excel_path": ver_path
    })


# -----------------------
# 直接服务 data/videos.json（可选）
# -----------------------


# -----------------------
# 访问统计：page_view / heartbeat
# -----------------------
@app.route("/api/track/page_view", methods=["POST"])
def track_page_view():
    data = request.get_json(silent=True) or {}
    visitor_id = str(data.get("visitor_id") or "").strip()
    path = str(data.get("path") or "").strip() or "/"
    if not visitor_id:
        return jsonify({"ok": False, "msg": "missing visitor_id"}), 400

    ts = int(time.time())
    vhash = visitor_hash_from_request(visitor_id)

    conn = db()
    conn.execute(
        "INSERT INTO events(ts, visitor_id, visitor_hash, path, event_type) VALUES(?,?,?,?,?)",
        (ts, visitor_id, vhash, path, "page_view")
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/track/heartbeat", methods=["POST"])
def track_heartbeat():
    data = request.get_json(silent=True) or {}
    visitor_id = str(data.get("visitor_id") or "").strip()
    if not visitor_id:
        return jsonify({"ok": False, "msg": "missing visitor_id"}), 400

    ts = int(time.time())
    vhash = visitor_hash_from_request(visitor_id)

    path = str(data.get("path") or "").strip() or "/watch"
    video_id = str(data.get("video_id") or "").strip() or None
    video_title = str(data.get("video_title") or "").strip() or None

    seconds_delta = float(data.get("seconds_delta") or 0)
    current_time = float(data.get("current_time") or 0)
    is_playing = 1 if bool(data.get("is_playing")) else 0

    # 安全裁剪：防止异常累计
    if seconds_delta < 0:
        seconds_delta = 0
    if seconds_delta > 10:
        seconds_delta = 10

    effective_delta = seconds_delta if is_playing else 0

    conn = db()
    conn.execute(
        """INSERT INTO events(ts, visitor_id, visitor_hash, path, video_id, video_title,
                              event_type, seconds_delta, current_time, is_playing)
           VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (ts, visitor_id, vhash, path, video_id, video_title, "heartbeat",
         effective_delta, current_time, is_playing)
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


# -----------------------
# 管理员统计接口
# -----------------------
@app.route("/api/admin/stats", methods=["GET"])
@login_required
def admin_stats():
    start = _period_start("today")
    payload = _stats_payload(start)
    # 兼容旧前端字段名 + 新增 video_uv
    return jsonify({
        "ok": True,
        "active_visitors_5m": payload["active_visitors_5m"],
        "unique_visitors_today": payload["unique_visitors"],
        "top_watchers_today": payload["top_watchers"],
        "watch_by_video_today": [
            {
                "video_id": x["video_id"],
                "video_title": x["video_title"],
                "video_uv": x.get("video_uv", 0),
                "watch_seconds": x["watch_seconds"],
            }
            for x in payload["by_video"]
        ],
        "server_time": payload["server_time"],
        # 新增：曲线（小时桶）
        "series_hourly_today": payload["series_hourly"],
    })


@app.route("/api/admin/stats_detail", methods=["GET"])
@login_required
def admin_stats_detail():
    range_name = str(request.args.get("range") or "today").lower()
    if range_name not in ("today", "week"):
        range_name = "today"
    start = _period_start(range_name)
    payload = _stats_payload(start)
    return jsonify({"ok": True, "range": range_name, **payload})


@app.route("/api/admin/export_csv", methods=["GET"])
@login_required
def admin_export_csv():
    """导出统计 CSV（默认 today；range=today|week）。

    输出为 UTF-8 with BOM，Excel 直接双击可打开。
    以“分区标题 + 表格”的方式把三类统计放到同一个 CSV 文件里：
    1) 小时曲线 2) 按视频 3) 按访客
    """
    range_name = str(request.args.get("range") or "today").lower()
    if range_name not in ("today", "week"):
        range_name = "today"

    start = _period_start(range_name)
    payload = _stats_payload(start)

    import io
    import csv
    from flask import Response

    def _ts_str(ts: int) -> str:
        try:
            return time.strftime("%Y-%m-%d %H:00", time.localtime(ts))
        except Exception:
            return str(ts)

    output = io.StringIO()
    w = csv.writer(output)

    w.writerow([f"统计导出范围：{range_name}"])
    w.writerow(["导出时间", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(payload["server_time"]))])
    w.writerow(["区间UV", payload["unique_visitors"], "近5分钟活跃", payload["active_visitors_5m"]])
    w.writerow([])

    w.writerow(["[曲线] 按小时桶"])
    w.writerow(["小时起点", "UV", "观看时长(秒)"])
    for r in payload.get("series_hourly", []):
        w.writerow([_ts_str(int(r.get("bucket") or 0)), int(r.get("uv") or 0), float(r.get("watch_seconds") or 0)])
    w.writerow([])

    w.writerow(["[视频] UV 与观看时长"])
    w.writerow(["video_id", "video_title", "video_uv", "watch_seconds"])
    for r in payload.get("by_video", []):
        w.writerow([r.get("video_id"), r.get("video_title"), int(r.get("video_uv") or 0), float(r.get("watch_seconds") or 0)])
    w.writerow([])

    w.writerow(["[访客] 观看时长"])
    w.writerow(["visitor_id", "watch_seconds"])
    for r in payload.get("top_watchers", []):
        w.writerow([r.get("visitor_id"), float(r.get("watch_seconds") or 0)])

    csv_text = output.getvalue()
    # Excel 友好：加 BOM
    csv_bytes = ("\ufeff" + csv_text).encode("utf-8", errors="ignore")

    date_tag = time.strftime("%Y%m%d", time.localtime(payload["server_time"]))
    filename = f"stats_{range_name}_{date_tag}.csv"
    resp = Response(csv_bytes, mimetype="text/csv; charset=utf-8")
    resp.headers["Content-Disposition"] = f"attachment; filename={filename}"
    return resp

@app.route("/data/<path:filename>")
def data_files(filename):
    return send_from_directory(DATA_DIR, filename)


# -----------------------
# 静态兜底
# -----------------------
@app.route("/static/<path:filename>")
def static_files(filename):
    return send_from_directory(STATIC_DIR, filename)


@app.route("/<path:path>")
def fallback(path):
    # 兼容 old links
    if path in ("home", "index"):
        return redirect("/home")
    return make_response("Not Found", 404)


def main():
    ensure_dirs()
    # 关键：初始化统计数据库（否则 events 表不存在，前端埋点写入会悄悄失败）
    try:
        init_db()
    except Exception:
        # 不要让初始化失败阻断服务启动（例如只读介质），但管理员统计将不可用
        pass
    # 启动时：如果 json 不存在但有默认 excel，则先编译一次
    try:
        if not os.path.exists(OUT_JSON) and os.path.exists(get_current_excel_path()):
            run_build_json(get_current_excel_path())
    except Exception:
        pass

    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8080"))
    app.run(host=host, port=port, debug=True)


if __name__ == "__main__":
    main()
