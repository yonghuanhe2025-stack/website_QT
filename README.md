# 教程视频站（Excel 驱动 / YouTube 风格）

这是一个“用 Excel 管理内容、网页自动展示”的轻量教程网站。

- Excel 作为内容源（分类/标题/简介/类型/视频URL）
- 运行 `build_json.py` 将 Excel 编译为 `data/videos.json`
- 运行 `server.py` 启动本地站点（默认 http://127.0.0.1:8080 ）
- 前端为 YouTube 风格：首页卡片流 + 搜索 + 分类；点击进入播放页（watch）

> 说明：界面不会显示视频链接；JSON 中也不会保存明文 URL，而是保存 base64（仍可被懂技术的人逆向，这是前端播放的客观限制）。
> 若需要“真正隐藏链接”，需要后端代理/鉴权版本（可再升级）。

---

## 1. 环境准备

建议 Python 3.9+（Windows 10/11）

安装依赖：

```bash
pip install -r requirements.txt
```

> requirements 仅包含 openpyxl（用于读取 Excel）。

---

## 2. Excel 表格格式（必须包含这些表头）

表头请固定为（顺序无所谓）：

- 分类
- 标题
- 简介
- 类型（video / pdf / ppt / link；你现在主要用 video）
- 视频URL（或资源URL）

示例：

| 分类 | 标题 | 简介 | 类型 | 视频URL |
|---|---|---|---|---|
| 试验箱接线说明 | 试验箱接线说明 | 试验箱接线说明 | video | http://...mp4 |

支持多 sheet：默认读取所有 sheet，并合并。

---

## 3. 一键启动（推荐）

Windows PowerShell：

```powershell
python tools\run_all.py --excel "你的表格.xlsx"
```

它会：
1) 编译 Excel -> data/videos.json  
2) 启动网页服务 -> http://127.0.0.1:8080  

---

## 4. 分步启动

### 4.1 编译 Excel

```bash
python build_json.py --excel "你的表格.xlsx"
```

输出：`data/videos.json`

### 4.2 启动服务器

```bash
python server.py --host 127.0.0.1 --port 8080
```

浏览器打开：  
- 首页： http://127.0.0.1:8080  
- 播放页：从首页点进去（watch.html）

---

## 5. 常见问题

### 5.1 网页打不开 / 只有空白
- 确保先运行 build_json.py 生成 data/videos.json
- 确保用 `python server.py` 启动后用浏览器打开（不要双击 html）

### 5.2 视频播放不了
- 可能是 URL 需要鉴权、或防盗链、或 http/https 混用、或跨域策略导致
- 你可先用浏览器直接打开 mp4 链接看是否可播放
- 腾讯云 VOD 如开启防盗链/Referer，建议改为签名 URL 或后端代理版

---

## 6. 自定义
- 页面标题/Logo：修改 `static/index.html` 顶部栏
- 样式：修改 `static/style.css`
- 逻辑：修改 `static/app.js`

