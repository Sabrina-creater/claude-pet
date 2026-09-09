#!/usr/bin/env python3
"""Claude Pet — 桌面宠物:统一看 Claude Code / Codex 会话、追进度、跳回原渠道。

数据来源(全部只读):
  ~/.claude/projects/*/*.jsonl   会话 transcript
  ~/.claude/sessions/<pid>.json  活着的 claude 进程 → 会话映射
  ~/.codex/state_*.sqlite         Codex 会话索引(只读连接)
  ~/.codex/sessions/**/*.jsonl    Codex rollout / 对话历史
"""
import json
import os
import random
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import quote, urlencode

from PySide6.QtCore import (Property, QFileSystemWatcher, QObject, QProcess,
                            QSettings, QTimer, QUrl, Signal, Slot)
from PySide6.QtGui import QAction, QCursor, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
# 必须显式导入 QtQuick:否则 engine.rootObjects()[0] 只包成 QWindow 基类,
# 拿不到 QQuickWindow.grabWindow()(白影检测器要用)
from PySide6.QtQuick import QQuickWindow  # noqa: F401
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
from wake_service import WakeService

try:  # 3D 宠物需要 PySide6-Addons;缺了就退回 2D 小猫
    from PySide6.QtWebEngineQuick import QtWebEngineQuick
    HAS_WEBENGINE = True
except ImportError:
    HAS_WEBENGINE = False

try:  # 本地 AI 抠图(Vision 框架,macOS 14+);缺依赖时照片/视频退回原样导入
    import matting
    HAS_MATTING = matting.available()
except Exception:
    HAS_MATTING = False


def resource_dir():
    """qml/ 与 web/ 的所在目录。PyInstaller 打包后资源解包到 sys._MEIPASS,
    开发直跑时就是脚本目录。"""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


CLAUDE_DIR = Path.home() / ".claude"
PROJECTS_DIR = CLAUDE_DIR / "projects"
SESSIONS_DIR = CLAUDE_DIR / "sessions"
CLAUDE_APP_CODE_SESSIONS_DIR = (Path.home() / "Library" / "Application Support"
                                / "Claude" / "claude-code-sessions")
CODEX_DIR = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
CODEX_SESSIONS_DIR = CODEX_DIR / "sessions"
WINDOW_HOURS = 48          # 列表收录最近多少小时的会话
RUNNING_SECS = 15          # transcript 多新算"正在干活"
STALL_ALERT_SECS = 45      # 工具待执行卡这么久 → 多半在等你批准(短工具会先于此返回,故不误报)
ATTENTION_SECS = 2 * 3600  # 等待/中断超过这个岁数降级为"空闲"
TAIL_BYTES = 256 * 1024
HEAD_BYTES = 96 * 1024
HISTORY_BYTES = 1024 * 1024
MAX_SESSIONS = 50

META_PAT = re.compile(
    r"<command-name>|<command-message>|<local-command|<system-reminder>|^Caveat:")


# ──────────────────────────── 宠物养成 ────────────────────────────

# 只保留高级真模型;18 个初级程序化形象已下架(cat 仍作 JS 端 fallback 保留在 SPECIES_CFG)
SPECIES = ["realcat", "realfox", "realbird",  # 官方高级模型(不可删)
           "realdog"]  # 个人模型(我的狗),归入"我的模型"区

# 用户自己上传的 3D 模型放这里(可写目录,打包后也能加);索引存 models.json
USER_MODELS_DIR = (Path.home() / "Library" / "Application Support"
                   / "claude-pet" / "models")

# 残影排查日志:记录唤醒检测/表面重建,方便定位"锁屏一夜后又出现"这类难复现场景
GHOST_LOG = USER_MODELS_DIR.parent / "ghost.log"


def ghost_log(msg):
    try:
        GHOST_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(GHOST_LOG, "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except Exception:
        pass

APP_VERSION = "1.5.1"           # 打包时 build-mac.sh 会把日期写进包名/Info.plist

# ── 应用内自动更新:查 GitHub Releases,有新版弹框问一声,确认后下载 DMG 换包重启
UPDATE_REPO = "Sabrina-creater/claude-pet"
UPDATE_API = f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest"
UPDATE_PAGE = f"https://github.com/{UPDATE_REPO}/releases/latest"


def _ver_tuple(s):
    """'v1.4.12' / '1.4.12' → (1,4,12),鲁棒解析,比较用。"""
    nums = re.findall(r"\d+", s or "")
    return tuple(int(x) for x in nums[:3]) if nums else (0,)
DEFAULT_SPECIES = "realcat"    # 系统默认形象(高级猫),不可删除

# 受保护的内置"个人"模型:显示在"我的模型"区,但不可删除/改名(如我的狗)
PERSONAL_BUILTIN = {
    "realdog": {"name": "我的狗", "emoji": "🐕"},
}
# 不可删除/不可编辑的形象(官方内置 + 个人内置)
PROTECTED_SPECIES = {"realcat", "realfox", "realbird"} | set(PERSONAL_BUILTIN)

# 动画宠物("我的模型"里 type=anim)的活动槽:固定词表,QML 槽位编辑器 / JS 状态机共用。
# idle 必传,其余缺省按 JS 端 SLOT_CHAIN 回退(最终回退 idle)
ANIM_SLOTS = [
    {"key": "idle",  "name": "待机", "desc": "必传 · 平时循环播放"},
    {"key": "walk",  "name": "走路", "desc": "桌面遛弯时播放"},
    {"key": "eat",   "name": "吃饭", "desc": "投喂时播放"},
    {"key": "sleep", "name": "睡觉", "desc": "睡觉时循环播放"},
    {"key": "play",  "name": "玩耍", "desc": "玩球时播放"},
    {"key": "happy", "name": "开心", "desc": "干完活 / 升级 / 摸摸时播放"},
]
ANIM_SLOT_KEYS = {s["key"] for s in ANIM_SLOTS}
ANIM_SLOT_NAMES = {s["key"]: s["name"] for s in ANIM_SLOTS}
# 素材路由:
#   照片(jpg/heic 等)与系统视频(mp4/mov/m4v)→ 本地 AI 抠图(matting.py,Vision 提主体)
#     转成透明动画 WebP —— 顺带绕开 QtWebEngine 没有 H.264 解码器的问题
#   GIF/WebP/APNG/WebM → 原样进 JS:自带 alpha 直用,纯色背景端上色键
#   png 特殊:带 alpha 直用,不带 → 抠图
MATTE_PHOTO_EXTS = {".jpg", ".jpeg", ".heic", ".heif"}
MATTE_VIDEO_EXTS = {".mp4", ".mov", ".m4v"}
ANIM_EXTS = ({".gif", ".png", ".apng", ".webp", ".webm"}
             | MATTE_PHOTO_EXTS | MATTE_VIDEO_EXTS)
WANDER_SPEED_PX = 2       # 遛弯速度:每 33ms 走 2px ≈ 60px/s

FOODS = {  # 各食物的效果
    "fish":   {"name": "小鱼干", "hunger": 25, "happiness": 5,  "energy": 0},
    "apple":  {"name": "苹果",   "hunger": 15, "happiness": 3,  "energy": 0},
    "cake":   {"name": "蛋糕",   "hunger": 20, "happiness": 12, "energy": 0},
    "coffee": {"name": "咖啡",   "hunger": 2,  "happiness": 2,  "energy": 30},
}

DECAY_PER_HOUR = {"hunger": 7.0, "energy": 2.0, "happiness": 3.0}  # 精力放慢:~50h 才耗尽
ENERGY_SLEEP_PER_HOUR = 65.0      # 睡觉回精力
HUNGRY_SAD_PER_HOUR = 4.0         # 饿着的时候额外掉心情
DECAY_CAP_HOURS = 24              # 离线衰减封顶,别把宠物饿死

BUBBLES = {
    "eat":       ["咔嚓咔嚓…好吃!", "唔姆,谢谢投喂~", "这个我喜欢!"],
    "eat_full":  ["吃不下啦,肚子圆了…", "饱饱的,下次再喂我吧"],
    "stroke":    ["呼噜呼噜~", "再摸一下嘛", "好舒服…"],
    "play":      ["接住啦!", "再来再来!", "哈哈,好好玩!"],
    "play_tired": ["太累了,玩不动了…", "让我喘口气…"],
    "sleep":     ["困了…我眯一会", "晚安~"],
    "wake":      ["唔…醒了!", "睡得真香~"],
    "workDone":  ["活干完啦,快看看!", "AI 收工,撒花!"],
    "workStart": ["AI 开工了,我盯着呢", "有活儿在跑,放心~"],
    "attention": ["有会话在等你回话!", "喂——这边需要你!"],
    "hungry":    ["肚子咕咕叫了…", "饿…投喂一下嘛"],
    "species":   ["变身成功!", "新形象,好看吗?"],
}


def _clamp100(v):
    return max(0.0, min(100.0, v))


def pet_level(xp):
    return 1 + int(xp) // 100


# ──────────────────────────── transcript 解析 ────────────────────────────

def read_jsonl(path, head=None, tail=None):
    """读 jsonl 的头部或尾部若干字节,丢掉被截断的半行。"""
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            if tail is not None and size > tail:
                f.seek(size - tail)
                data = f.read()
                nl = data.find(b"\n")
                data = data[nl + 1:] if nl >= 0 else b""
            elif head is not None:
                data = f.read(head)
                if size > head:
                    data = data.rsplit(b"\n", 1)[0]
            else:
                data = f.read()
    except OSError:
        return []
    out = []
    for raw in data.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            e = json.loads(raw)
        except Exception:
            continue
        if isinstance(e, dict):
            out.append(e)
    return out


def block_text(message):
    c = (message or {}).get("content")
    if isinstance(c, str):
        return c.strip()
    if isinstance(c, list):
        return "\n".join(b.get("text", "") for b in c
                         if isinstance(b, dict) and b.get("type") == "text").strip()
    return ""


def tool_uses(message):
    c = (message or {}).get("content")
    if not isinstance(c, list):
        return []
    return [b for b in c if isinstance(b, dict) and b.get("type") == "tool_use"]


def has_tool_result(message):
    c = (message or {}).get("content")
    return isinstance(c, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in c)


def squash(text, limit):
    return re.sub(r"\s+", " ", text).strip()[:limit]


def ago_str(secs):
    if secs < 60:
        return "刚刚"
    if secs < 3600:
        return f"{int(secs // 60)} 分钟前"
    if secs < 86400:
        return f"{int(secs // 3600)} 小时前"
    return f"{int(secs // 86400)} 天前"


def tool_label(block):
    name = block.get("name", "?")
    inp = block.get("input") or {}
    hint = ""
    if isinstance(inp, dict):
        if inp.get("file_path"):
            hint = Path(str(inp["file_path"])).name
        elif inp.get("command"):
            hint = squash(str(inp["command"]), 24)
        elif inp.get("pattern"):
            hint = squash(str(inp["pattern"]), 20)
        elif inp.get("description"):
            hint = squash(str(inp["description"]), 20)
    return f"{name} · {hint}" if hint else name


def latest_todo(tail):
    """从尾部往前找最近一次 TodoWrite,得到进度。"""
    for e in reversed(tail):
        if e.get("type") != "assistant":
            continue
        for b in tool_uses(e.get("message")):
            if b.get("name") != "TodoWrite":
                continue
            todos = (b.get("input") or {}).get("todos") or []
            if not todos:
                return None
            done = sum(1 for t in todos if t.get("status") == "completed")
            active = next((t.get("activeForm") or t.get("content", "")
                           for t in todos if t.get("status") == "in_progress"), "")
            return {"done": done, "total": len(todos), "active": squash(active, 50)}
    return None


def parse_session_base(path):
    """解析与"现在几点"无关的会话信息(可按 mtime 缓存)。"""
    tail = read_jsonl(path, tail=TAIL_BYTES)
    if not tail:
        return None
    convo = [e for e in tail
             if not e.get("isSidechain") and e.get("type") in ("user", "assistant")]
    if not convo:
        return None
    head = read_jsonl(path, head=HEAD_BYTES)

    cwd = next((e["cwd"] for e in reversed(convo) if e.get("cwd")), "") or \
        next((e["cwd"] for e in head if e.get("cwd")), "")
    branch = next((e["gitBranch"] for e in reversed(convo) if e.get("gitBranch")), "")

    title = ""
    for e in reversed(tail):
        if e.get("type") == "ai-title" and e.get("aiTitle"):
            title = e["aiTitle"]
            break
        if e.get("type") == "summary" and e.get("summary"):
            title = e["summary"]
            break
    if not title:
        for e in head:
            if e.get("type") == "user" and not e.get("isSidechain"):
                txt = block_text(e.get("message"))
                if txt and not META_PAT.search(txt):
                    title = squash(txt, 60)
                    break

    # 最后一条对话决定停在什么姿势 / 状态:
    #   assistant 纯文本 → 等你回复(waiting);assistant 带 tool_use → 工具待执行(tool_pending,可能在等你批准);
    #   user(含 tool_result)→ Claude 收到结果还在处理(working,不是在等你)
    last_kind = "waiting"
    for e in reversed(convo):
        if e["type"] == "assistant":
            last_kind = "tool_pending" if tool_uses(e.get("message")) else "waiting"
        else:
            last_kind = "working"
        break

    preview = ""
    for e in reversed(convo):
        if e["type"] == "assistant":
            t = block_text(e.get("message"))
            if t:
                preview = squash(t, 110)
                break

    model = next((str((e.get("message") or {}).get("model", ""))
                  for e in reversed(tail)
                  if e.get("type") == "assistant"
                  and (e.get("message") or {}).get("model")
                  and (e.get("message") or {}).get("model") != "<synthetic>"), "")
    project = Path(cwd).name if cwd else path.parent.name
    return {
        "id": path.stem, "path": str(path),
        "cwd": cwd or str(Path.home()),
        "project": project, "branch": branch or "",
        "title": title or project, "preview": preview,
        "todo": latest_todo(tail), "model": model, "_last": last_kind,
    }


# ──────────────────────────── 会话扫描 ────────────────────────────

def live_sessions():
    """~/.claude/sessions/<pid>.json → 活着的 claude 进程持有的会话 {sessionId: entry}。"""
    out = {}
    if not SESSIONS_DIR.is_dir():
        return out
    entries = []
    for f in SESSIONS_DIR.glob("*.json"):
        try:
            e = json.loads(f.read_text())
        except Exception:
            continue
        pid, sid = e.get("pid"), e.get("sessionId")
        if isinstance(pid, int) and sid:
            entries.append((pid, sid, e))
    if not entries:
        return out
    try:
        pids = ",".join(str(p) for p, _, _ in entries)
        r = subprocess.run(["ps", "-o", "pid=", "-p", pids],
                           capture_output=True, text=True, timeout=3)
        alive = {int(x) for x in r.stdout.split()}
    except Exception:
        alive = {p for p, _, _ in entries}
    for pid, sid, e in entries:
        if pid in alive:
            out[sid] = e
    return out


def list_transcripts():
    files = []
    if PROJECTS_DIR.is_dir():
        for proj in PROJECTS_DIR.iterdir():
            if not proj.is_dir():
                continue
            for f in proj.glob("*.jsonl"):
                if f.name.startswith("agent-"):
                    continue
                try:
                    files.append((f.stat().st_mtime, f))
                except OSError:
                    pass
    files.sort(key=lambda x: -x[0])
    return files


def _safe_mtime(p):
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def session_key(provider, sid):
    """不同 AI 的 session id 可能撞名;UI/隐藏记录统一用 provider:id。"""
    return f"{provider}:{sid}"


def session_hidden(hidden, provider, sid):
    """兼容旧版只存 Claude sid 的隐藏记录。"""
    return session_key(provider, sid) in hidden or sid in hidden


_claude_app_session_index = {"stamp": None, "sessions": {}}


def claude_app_session_map():
    """Claude App 的 UI 会话 id 与内嵌 Claude Code CLI id 并不相同。

    App 自己会写一份很小的会话索引；按目录时间戳缓存，避免面板轮询时重复解析。
    """
    try:
        paths = list(CLAUDE_APP_CODE_SESSIONS_DIR.glob("*/*/*.json"))
    except OSError:
        return {}
    stamp = (len(paths), max((_safe_mtime(p) for p in paths), default=0.0))
    if _claude_app_session_index["stamp"] == stamp:
        return _claude_app_session_index["sessions"]

    sessions = {}
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        cli_sid = str(data.get("cliSessionId") or "")
        app_sid = str(data.get("sessionId") or path.stem)
        if cli_sid and app_sid:
            sessions[cli_sid] = app_sid
    _claude_app_session_index.update(stamp=stamp, sessions=sessions)
    return sessions


def claude_channel(entrypoint, session_id):
    """把 Claude 的进程入口转换为 UI 可显示、可执行的渠道信息。"""
    entrypoint = (entrypoint or "").lower()
    if "desktop" in entrypoint:
        app_sid = claude_app_session_map().get(session_id, "")
        return {
            "channel": "app", "channelName": "Claude App",
            "channelSessionId": app_sid, "channelExact": bool(app_sid),
            "channelHint": "打开原会话" if app_sid else "打开 Claude App",
        }
    if "vscode" in entrypoint:
        return {
            "channel": "vscode", "channelName": "VS Code",
            "channelSessionId": session_id, "channelExact": True,
            "channelHint": "在 VS Code 打开原会话",
        }
    return {
        "channel": "terminal", "channelName": "终端",
        "channelSessionId": session_id, "channelExact": True,
        "channelHint": "在终端恢复原会话",
    }


def build_claude_sessions(cache, hidden=None):
    """Claude 真·同步:只收录当前开着的会话(活进程持有)。"""
    now = time.time()
    hidden = hidden or set()
    live = {k: v for k, v in live_sessions().items()
            if not session_hidden(hidden, "claude", k)}

    sessions = []
    for sid, ent in live.items():
        ep = ent.get("entrypoint", "")
        channel = claude_channel(ep, sid)
        host = channel["channelName"]
        # 定位该会话的 transcript(可能在任一 project 目录下);直接按文件名 glob,不扫全盘
        matches = sorted(PROJECTS_DIR.glob(f"*/{sid}.jsonl"),
                         key=lambda p: -_safe_mtime(p))
        if not matches:
            # Claude VS Code 会为每个窗口启动空白后台进程；没有 transcript 就不算用户会话。
            # 展示这类占位进程会让同工作空间里的 Codex 对话看起来像被归进 Claude。
            continue
        f = matches[0]
        mt = _safe_mtime(f)
        if mt <= 0:
            continue
        key = str(f)
        hit = cache.get(key)
        if hit and hit[0] == mt:
            base = hit[1]
        else:
            base = parse_session_base(f)
            cache[key] = (mt, base)
        if base is None:
            continue
        age = now - mt
        if age < RUNNING_SECS:
            status = "running"
        elif base["_last"] == "waiting":
            status = "open_waiting"
        else:                                  # tool_pending / working 都归 open_stalled
            status = "open_stalled"
        s = {k: v for k, v in base.items() if not k.startswith("_")}
        s.update(status=status, ago=ago_str(age), lastActive=int(mt), live=True, host=host,
                 provider="claude", providerName="Claude",
                 sessionKey=session_key("claude", sid), canChat=True, closable=True,
                 **channel)
        # transcript cwd 可能是会话中的子目录；进程记录 cwd 才是启动扩展的 VS Code 工作空间。
        s["workspaceCwd"] = str(ent.get("cwd") or s.get("cwd") or Path.home())
        s["awaitingTool"] = (base["_last"] == "tool_pending")   # 仅"工具待执行"才可能是在等你批准
        sessions.append(s)

    return sessions


def codex_state_db():
    """Codex 的会话目录索引。优先当前 state_5,也兼容未来 state_N。"""
    fixed = CODEX_DIR / "state_5.sqlite"
    if fixed.is_file():
        return fixed
    candidates = list(CODEX_DIR.glob("state_*.sqlite"))
    if not candidates:
        return None

    def version(p):
        m = re.search(r"state_(\d+)\.sqlite$", p.name)
        return int(m.group(1)) if m else 0
    return max(candidates, key=version)


def parse_codex_rollout(path):
    """读取 Codex rollout 的状态/预览;只依赖稳定的外层 type + payload.type。"""
    # session_meta 在首行;生命周期/最终回复在尾部。大文件两端都读,不扫整段工具输出。
    entries = read_jsonl(path, head=HEAD_BYTES) + read_jsonl(path, tail=HISTORY_BYTES)
    lifecycle = ""
    preview = ""
    model = ""
    originator = ""
    source = ""
    pending_tools = {}
    for e in entries:
        outer = e.get("type")
        payload = e.get("payload") or {}
        inner = payload.get("type", "")
        if outer == "session_meta":
            originator = str(payload.get("originator") or originator)
            source = str(payload.get("source") or source)
        elif outer == "turn_context":
            model = str(payload.get("model") or model)
        elif outer == "event_msg":
            if inner in ("task_started", "task_complete", "task_cancelled"):
                lifecycle = inner
            elif inner == "agent_message" and payload.get("message"):
                preview = squash(str(payload["message"]), 110)
        elif outer == "response_item":
            call_id = str(payload.get("call_id") or payload.get("id") or "")
            if inner in ("function_call", "custom_tool_call", "local_shell_call"):
                pending_tools[call_id or f"anon-{len(pending_tools)}"] = str(
                    payload.get("name") or payload.get("status") or inner)
            elif inner in ("function_call_output", "custom_tool_call_output", "local_shell_call_output"):
                pending_tools.pop(call_id, None)
    return {
        "active": lifecycle == "task_started",
        "preview": preview,
        "model": model,
        "originator": originator,
        "source": source,
        "awaitingTool": bool(pending_tools),
    }


def codex_channel(parsed, db_source, session_id=""):
    """Codex Desktop 的 DB source 也可能写 vscode，优先相信 originator。"""
    originator = (parsed.get("originator") or "").lower()
    source = (parsed.get("source") or db_source or "").lower()
    if "desktop" in originator:
        channel, name = "app", "Codex App"
    elif "vscode" in originator or source == "vscode":
        channel, name = "vscode", "VS Code"
    elif source in ("cli", "exec") or "terminal" in originator:
        channel, name = "terminal", "终端"
    else:
        channel, name = "terminal", "终端"
    hint = {
        "app": "在 Codex App 打开原会话",
        "vscode": "在 VS Code 打开原会话",
        "terminal": "在终端恢复原会话",
    }[channel]
    return {
        "channel": channel, "channelName": name,
        "channelSessionId": session_id, "channelExact": True,
        "channelHint": hint,
    }


def codex_host(parsed, db_source):
    """旧调用兼容：host 仍返回人类可读的渠道名。"""
    return codex_channel(parsed, db_source)["channelName"]


def build_codex_sessions(cache, hidden=None):
    """从 Codex 自己的只读 SQLite 索引取最近主会话,状态再由 rollout 尾部判定。"""
    db = codex_state_db()
    if db is None:
        return []
    hidden = hidden or set()
    now = time.time()
    cutoff = now - WINDOW_HOURS * 3600
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=0.15)
        con.row_factory = sqlite3.Row
        cols = {r[1] for r in con.execute("PRAGMA table_info(threads)")}
        order_col = "recency_at" if "recency_at" in cols else "updated_at"
        rows = con.execute(
            f"SELECT * FROM threads WHERE archived=0 ORDER BY {order_col} DESC LIMIT 120"
        ).fetchall()
        con.close()
    except (OSError, sqlite3.Error):
        return []

    sessions = []
    for row in rows:
        r = dict(row)
        sid = str(r.get("id") or "")
        if not sid or session_hidden(hidden, "codex", sid):
            continue
        # 子代理/语音瞬时线程不进主会话管理器。
        if r.get("agent_role") or r.get("thread_source") in ("realtime_voice", "subagent"):
            continue
        updated = float(r.get("recency_at") or r.get("updated_at") or 0)
        if updated < cutoff:
            continue
        path = Path(str(r.get("rollout_path") or ""))
        if not path.is_file():
            continue
        mt = _safe_mtime(path)
        key = "codex:" + str(path)
        hit = cache.get(key)
        if hit and hit[0] == mt:
            parsed = hit[1]
        else:
            parsed = parse_codex_rollout(path)
            cache[key] = (mt, parsed)
        # 运行中的任务持续追加 rollout,文件 mtime 最灵敏;已结束的旧会话可能被迁移任务
        # 批量 touch,必须回到索引 recency,否则会把整批历史误报成“刚完成”。
        last_active = max(updated, mt) if parsed["active"] else (updated if updated > 0 else mt)
        age = max(0, now - last_active)
        if parsed["active"]:
            status = ("running" if age < RUNNING_SECS else
                      "open_stalled" if age < ATTENTION_SECS else "idle")
        elif age < ATTENTION_SECS:
            status = "open_waiting"
        else:
            status = "idle"
        cwd = str(r.get("cwd") or Path.home())
        project = Path(cwd).name or "Codex"
        title = squash(str(r.get("name") or r.get("title") or project), 80)
        preview = parsed.get("preview") or squash(str(r.get("preview") or ""), 110)
        channel = codex_channel(parsed, str(r.get("source") or ""), sid)
        sessions.append({
            "id": sid, "sessionKey": session_key("codex", sid),
            "provider": "codex", "providerName": "Codex",
            "path": str(path), "cwd": cwd, "workspaceCwd": cwd, "project": project,
            "branch": str(r.get("git_branch") or ""),
            "title": title or project, "preview": preview,
            "todo": None, "model": str(r.get("model") or parsed.get("model") or ""),
            "status": status, "ago": ago_str(age), "lastActive": int(last_active),
            "live": bool(parsed["active"]),
            "host": channel["channelName"],
            "awaitingTool": bool(parsed.get("awaitingTool")),
            "canChat": False, "closable": False,
            **channel,
        })
        if len(sessions) >= MAX_SESSIONS:
            break
    return sessions


def build_payload(cache, hidden=None):
    """汇总 Claude Code + Codex 会话为统一的 provider/model 会话流。"""
    sessions = build_claude_sessions(cache, hidden) + build_codex_sessions(cache, hidden)

    rank = {"running": 0, "open_stalled": 1, "open_waiting": 2}
    sessions.sort(key=lambda s: (rank.get(s["status"], 9), -s["lastActive"]))

    running = sum(1 for s in sessions if s["status"] == "running")
    attention = sum(1 for s in sessions if s["status"] in ("open_waiting", "open_stalled"))
    open_n = len(sessions)
    providers = {
        "claude": sum(1 for s in sessions if s.get("provider") == "claude"),
        "codex": sum(1 for s in sessions if s.get("provider") == "codex"),
    }
    state = ("working" if running else
             "attention" if attention else
             "idle" if sessions else "sleep")
    summary = {"running": running, "open": open_n, "attention": attention,
               "total": open_n, "state": state, "providers": providers}
    return sessions, summary


def filter_hidden_sessions(sessions, hidden, hidden_activity=None):
    """隐藏只持续到会话再次活动；返回(可见会话, 应移除的过期隐藏键)。

    旧版只保存 key、不保存隐藏时的活动时间。Claude 旧记录继续尊重；Codex 旧记录
    自动迁移恢复，避免用户继续使用同一 App 线程时永远看不到它。
    """
    hidden = hidden or set()
    hidden_activity = hidden_activity or {}
    visible = []
    restored = set()
    for session in sessions:
        key = session.get("sessionKey") or session_key(
            session.get("provider", "claude"), session.get("id", ""))
        legacy_key = str(session.get("id") or "")
        matched_key = key if key in hidden else legacy_key if legacy_key in hidden else ""
        if not matched_key:
            visible.append(session)
            continue
        marker = hidden_activity.get(key)
        if marker is None:
            marker = hidden_activity.get(matched_key)
        last_active = float(session.get("lastActive") or 0)
        if marker is not None and last_active > float(marker):
            restored.add(matched_key)
            visible.append(session)
        elif marker is None and session.get("provider") == "codex":
            restored.add(matched_key)
            visible.append(session)
    return visible, restored


def find_claude():
    """定位 claude 可执行档。双击启动的 App 拿不到终端 PATH,所以:
    ① 问交互 login shell(读 .zshrc,覆盖 nvm 等);② 一串常见安装路径兜底。"""
    cands = []
    for shell_args in (["zsh", "-ilc", "command -v claude"],
                       ["bash", "-ilc", "command -v claude"]):
        try:
            out = subprocess.run(shell_args, capture_output=True, text=True,
                                 timeout=8).stdout.strip().splitlines()
            if out:
                cands.append(out[-1])   # 取最后一行,避开 shell 启动噪声
        except Exception:
            pass
    cands.append(shutil.which("claude") or "")
    cands += ["/opt/homebrew/bin/claude", "/usr/local/bin/claude",
              str(Path.home() / ".claude/local/claude"),
              str(Path.home() / ".local/bin/claude"),
              str(Path.home() / ".bun/bin/claude")]
    try:  # nvm: ~/.nvm/versions/node/<ver>/bin/claude(新版本优先)
        cands += [str(p) for p in sorted(
            Path.home().glob(".nvm/versions/node/*/bin/claude"), reverse=True)]
    except Exception:
        pass
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return ""


def find_codex():
    """定位 Codex CLI:覆盖 ChatGPT/Codex App、VS Code 扩展、npm/Homebrew。"""
    cands = []
    for shell_args in (["zsh", "-ilc", "command -v codex"],
                       ["bash", "-ilc", "command -v codex"]):
        try:
            out = subprocess.run(shell_args, capture_output=True, text=True,
                                 timeout=8).stdout.strip().splitlines()
            if out:
                cands.append(out[-1])
        except Exception:
            pass
    cands.append(shutil.which("codex") or "")
    cands += [
        "/Applications/ChatGPT.app/Contents/Resources/codex",
        "/Applications/Codex.app/Contents/Resources/codex",
        "/opt/homebrew/bin/codex", "/usr/local/bin/codex",
        str(Path.home() / ".local/bin/codex"),
        str(Path.home() / ".bun/bin/codex"),
    ]
    try:
        cands += [str(p) for p in sorted(
            Path.home().glob(".vscode/extensions/openai.chatgpt-*/bin/*/codex"),
            reverse=True)]
        cands += [str(p) for p in sorted(
            Path.home().glob(".nvm/versions/node/*/bin/codex"), reverse=True)]
    except Exception:
        pass
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return ""


def find_vscode():
    """定位 VS Code CLI；桌面 App 启动时的 PATH 往往没有 `code`。"""
    cands = [
        shutil.which("code") or "",
        "/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code",
        str(Path.home() / "Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"),
    ]
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return ""


def vscode_workspace_command(workspace, vscode_path=""):
    """构造聚焦会话所属 VS Code 工作空间的命令；目录已打开时 VS Code 会切到原窗口。"""
    if not workspace or not os.path.exists(workspace):
        return []
    cli = vscode_path or find_vscode()
    return [cli, os.path.abspath(workspace)] if cli else []


def terminal_resume_command(provider, cwd, session_id, claude_path="", codex_path=""):
    """构造可直接交给终端的安全续聊命令(独立函数便于回归引号/空格路径)。"""
    workdir = cwd if os.path.isdir(cwd) else str(Path.home())
    if provider == "codex":
        cli = codex_path or "codex"
        args = f"resume {shlex.quote(session_id)}"
    else:
        cli = claude_path or "claude"
        args = f"--resume {shlex.quote(session_id)}"
    return f"cd {shlex.quote(workdir)} && {shlex.quote(cli)} {args}"


def session_open_url(provider, channel, session_id):
    """返回目标客户端认可的会话深链；终端由 AppleScript 单独处理。"""
    if not session_id:
        return ""
    sid = quote(session_id, safe="")
    if provider == "codex":
        if channel == "app":
            return f"codex://threads/{sid}"
        if channel == "vscode":
            return f"vscode://openai.chatgpt/local/{sid}"
    elif provider == "claude":
        if channel == "app":
            return f"claude://claude.ai/code/{sid}"
        if channel == "vscode":
            return "vscode://Anthropic.claude-code/open?" + urlencode(
                {"session": session_id})
    return ""


def open_wake_page(target):
    """Worker entry: open the original channel, then the AX adapter verifies it."""
    channel = target.get("channel")
    if channel not in ("app", "vscode"):
        raise ValueError("此渠道没有原页面发送适配器")
    sid = target.get("channelSessionId") or target.get("id")
    if target.get("provider") == "claude" and channel == "app" and not target.get("channelSessionId"):
        raise ValueError("缺少 Claude App 原会话映射")
    url = session_open_url(target["provider"], channel, sid)
    if not url:
        raise ValueError("原会话地址不可用")
    if channel == "vscode":
        command = vscode_workspace_command(target.get("workspaceCwd") or target.get("cwd", ""))
        if not command:
            raise ValueError("原 VS Code 工作区不可用")
        subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=True)
        time.sleep(0.8)
    subprocess.run(["open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=True)


_notif_procs = []

def post_notification(title, body, sound=True):
    """弹一条 macOS 系统通知。用 osascript:dev 和打包版都能用、无需通知权限申请。
    (代价:发送方会显示为"脚本编辑器";要 Claude Pet 品牌可后续换 NSUserNotification。)"""
    global _notif_procs
    _notif_procs = [p for p in _notif_procs if p.poll() is None]   # 回收已退出的 osascript,防僵尸堆积
    try:
        snd = ' sound name "Glass"' if sound else ""
        scr = (f"display notification {json.dumps(body, ensure_ascii=False)} "
               f"with title {json.dumps(title, ensure_ascii=False)}{snd}")
        _notif_procs.append(subprocess.Popen(
            ["osascript", "-e", scr],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    except Exception:
        pass


# ──────────────────────────── Qt 桥 ────────────────────────────

class PetApp(QObject):
    wakeJsonChanged = Signal()
    sessionsJsonChanged = Signal()
    summaryJsonChanged = Signal()
    busyChanged = Signal()
    historyReady = Signal(str)
    chatReply = Signal(str)
    chatDone = Signal(str)
    chatFailed = Signal(str)
    petJsonChanged = Signal()
    petEvent = Signal(str)            # 互动/提醒事件 {type, food?, bubble?}
    cursorMoved = Signal(float, float)  # 归一化光标(宠物看向鼠标)
    userModelsChanged = Signal()      # 用户上传模型列表变化
    thumbnailRequested = Signal(str)  # 请 JS 给某模型重拍缩略图
    surfaceStale = Signal()           # 解锁后合成层残留旧帧→请 QML 重建宠物表面
    modelYawChanged = Signal(str, float)  # 用户模型朝向(yaw 弧度)变化→JS 实时转向
    walkChanged = Signal(bool, int)   # 遛弯状态(走/停, 方向±1)→JS 播"走路"动画/转向
    wanderChanged = Signal()          # 遛弯开关变化
    matteDone = Signal(str, str, str, bool)  # 抠图完成(key, slot, 文件名, 成败)worker→主线程
    petScaleChanged = Signal()        # 宠物显示大小(窗口缩放系数)变化
    updateFound = Signal(str, str, str, int)  # 新版本(tag, 摘要, dmg url, 字节数)worker→主线程弹框
    updateProgress = Signal(int)      # 更新包下载进度 0-100(worker→主线程进度条)
    updateFailed = Signal(str)        # 下载/检查失败原因
    updateReady = Signal(str)         # 更新包就绪(dmg 路径)→ 主线程交棒安装脚本
    firstFrame = Signal(str)          # 新表面渲出真宠物首帧(带页面 vid)→ QML 校验后切双缓冲
    reviveRequest = Signal()          # 心跳丢失(页面冻死)→ 请 QML 无缝重建自愈
    pingJS = Signal()                 # 心跳:Python → JS,JS 回 pongJS()
    hibernateReq = Signal()           # 锁屏:请 QML 熄灭整个 web 层(无表面 = 无快照可残留)
    wakeupReq = Signal()              # 解锁:请 QML 冷启动宠物表面

    def __init__(self):
        super().__init__()
        self._sessions_json = "[]"
        self._summary_json = "{}"
        self._cache = {}
        self._proc = None
        self._stderr = b""
        self._buf = b""
        self._result_line = ""
        self._settings = QSettings("claude-pet", "claude-pet")
        # 缓存上次找到的 claude 路径:登录 shell 探测最多卡 16s,缓存后重启即时(失效自动重探)
        cached = self._settings.value("claude/path", "") or ""
        if cached and os.path.isfile(cached) and os.access(cached, os.X_OK):
            self._claude = cached
        else:
            self._claude = find_claude()
            if self._claude:
                self._settings.setValue("claude/path", self._claude)
        cached_codex = self._settings.value("codex/path", "") or ""
        if cached_codex and os.path.isfile(cached_codex) and os.access(cached_codex, os.X_OK):
            self._codex = cached_codex
        else:
            self._codex = find_codex()
            if self._codex:
                self._settings.setValue("codex/path", self._codex)
        self._user_models = self._load_user_models()   # key -> {name, emoji, file, order, thumb}
        self._preferred = self._settings.value("pet/preferred", DEFAULT_SPECIES) or DEFAULT_SPECIES
        try:
            self._pet_scale = max(0.6, min(2.0, float(self._settings.value("pet/scale", 1.0))))
        except Exception:
            self._pet_scale = 1.0
        self._pet = self._load_pet()
        self._pet_json = "{}"
        self._summary = {}
        self._prev_summary = None
        self._prev_session_status = None   # 首刷哨兵(None=还没播种)
        self._stall_notified = set()       # 已就"工具卡住"提醒过的会话(离开停滞即清,可再次提醒)
        self._notified_waiting = {}        # sid->已通知过的回复指纹(preview);防 meta 写盘抖动导致重复弹
        self._notify_enabled = self._settings.value("notify/enabled", "1") != "0"
        self._last_save = time.time()
        try:    # 用户从 pet 列表里手动移除的会话(磁盘无删除信号,只能本地记)
            self._hidden = set(json.loads(self._settings.value("sessions/hidden", "[]") or "[]"))
        except Exception:
            self._hidden = set()
        try:
            hidden_activity = json.loads(
                self._settings.value("sessions/hiddenActivity", "{}") or "{}")
            self._hidden_activity = {
                str(k): float(v) for k, v in hidden_activity.items()
                if isinstance(v, (int, float))
            }
        except Exception:
            self._hidden_activity = {}
        self._win = None              # 宠物窗口(算光标相对位置用)
        self._cursor_last = (None, None)
        self._cursor_timer = QTimer(self)
        self._cursor_timer.setInterval(60)
        self._cursor_timer.timeout.connect(self._tick_cursor)
        self._cursor_timer.start()
        # 桌面遛弯:歇一会→挑个目标→沿屏幕走过去;拖动/开面板/睡觉时暂停
        self._wander_enabled = self._settings.value("pet/wander", "1") != "0"
        self._interacting = False     # 用户按着宠物(拖动中)
        self._ui_open = False         # 面板/菜单开着
        self._wander = {"walking": False, "dir": 1, "target": 0,
                        "next": time.time() + 8}
        self._wander_timer = QTimer(self)
        self._wander_timer.setInterval(33)
        self._wander_timer.timeout.connect(self._tick_wander)
        self._wander_timer.start()
        # 本地 AI 抠图任务队列(照片/视频 → 透明动画 WebP),一次跑一个,FIFO
        self._matte_queue = []
        self._matte_running = False
        self.matteDone.connect(self._finish_matte)
        # 心跳自愈看门狗:页面冻死(白影家族的"表面失活"态)→ 35s 无 pong → 无缝重建。
        # 只在 JS 桥至少接通过一次后才监控(2D 后备/加载期不误杀)
        self._pong = time.time()
        self._web_seen = False
        self._hb_timer = QTimer(self)
        self._hb_timer.setInterval(10000)
        self._hb_timer.timeout.connect(self._tick_heartbeat)
        self._hb_timer.start()
        # 定时器只为刷新"在跑/等你"状态(transcript 新鲜度);只处理开着的十几个,很轻
        self._timer = QTimer(self)
        self._timer.setInterval(3000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        # 事件驱动:Claude 的活进程目录 + Codex 的会话索引变化都近乎即时刷新。
        self._watch_pending = False
        self._watcher = QFileSystemWatcher(self)
        self._watch_session_paths()
        self._watcher.directoryChanged.connect(self._on_sessions_changed)
        self._watcher.fileChanged.connect(self._on_sessions_changed)
        # 锁屏/解锁会让 Qt 合成层残留上一帧(透明轮廓残影);窗口没被隐藏,onVisibleChanged
        # 不触发,所以单独轮询锁屏状态,解锁瞬间发 surfaceStale 让 QML 重建表面。
        self._screen_locked = False
        self._screen_asleep = False
        self._lock_timer = QTimer(self)
        self._lock_timer.setInterval(1500)
        self._lock_timer.timeout.connect(self._poll_screen_lock)
        self._lock_timer.start()
        # 系统睡眠/唤醒时轮询定时器是冻结的,唤醒后检测不可靠。用 macOS 官方唤醒通知兜底,
        # 系统/显示器唤醒必发、主线程可靠触发 → 直接请 QML 重建宠物表面。
        self._setup_wake_observers()
        # 显示器增删/主屏切换(双屏→单屏最典型):窗口被系统迁移到别的屏,旧屏合成缓冲
        # 残留成白影,且 Qt 仍在正常出帧(呈现层看门狗看不见)。监听拓扑变化,去抖后
        # 走完整恢复链(order-out/in + 推尺寸 + 无缝重建),并把窗口位置拉回可见区域
        self._screens_timer = QTimer(self)
        self._screens_timer.setSingleShot(True)
        self._screens_timer.setInterval(1200)   # 拔插会连发多个事件,等迁移尘埃落定
        self._screens_timer.timeout.connect(self._after_screens_changed)
        gapp = QGuiApplication.instance()
        gapp.screenAdded.connect(self._on_screens_changed)
        gapp.screenRemoved.connect(self._on_screens_changed)
        gapp.primaryScreenChanged.connect(self._on_screens_changed)
        # 应用内自动更新:启动 30s 后静默查一次,以后每天一次;发现新版弹框问一声
        self._update_busy = False
        self._update_cancel = False
        self._update_skip = self._settings.value("update/skip", "") or ""
        self.updateFound.connect(self._on_update_found)
        self.updateProgress.connect(self._on_update_progress)
        self.updateFailed.connect(self._on_update_failed)
        self.updateReady.connect(self._on_update_ready)
        self._update_timer = QTimer(self)
        self._update_timer.setInterval(24 * 3600 * 1000)
        self._update_timer.timeout.connect(lambda: self._check_update(False))
        self._update_timer.start()
        QTimer.singleShot(30_000, lambda: self._check_update(False))
        ghost_log(f"pet start pid={os.getpid()} v{APP_VERSION}")
        self._wake = WakeService(USER_MODELS_DIR.parent, open_wake_page, self._codex, self)
        self._wake.changed.connect(self.wakeJsonChanged)
        self.refresh()

    def _on_screens_changed(self, *_a):
        ghost_log(f"display config changed -> {len(QGuiApplication.screens())} screen(s), debounce")
        self._screens_timer.start()

    def _after_screens_changed(self):
        """显示器拓扑变化尘埃落定:位置拉回可见区域 + 完整重建表面。"""
        w = self._win
        if w is None:
            return
        scr = QGuiApplication.screenAt(w.geometry().center()) \
            or QGuiApplication.primaryScreen()
        if scr is not None:                      # 窗口可能停在已消失的屏坐标上,拉回来
            g = scr.availableGeometry()
            nx = max(g.left() + 8, min(w.x(), g.right() - w.width() - 8))
            ny = max(g.top() + 8, min(w.y(), g.bottom() - w.height() - 8))
            if (nx, ny) != (w.x(), w.y()):
                ghost_log(f"pet off-screen after display change, move to ({nx},{ny})")
                w.setX(nx)
                w.setY(ny)
        if not w.isVisible():
            # 藏着(锁屏冬眠/用户隐藏)时 reviveOnWake 必然被跳过 —— 以前这里白发一枪,
            # 拓扑修复形同虚设。记脏标记,解锁/显示时补一枪
            self._screens_dirty = True
            ghost_log("display change settled -> revive deferred (window hidden)")
            return
        ghost_log("display change settled -> full revive")
        self.surfaceStale.emit()                 # QML: order-out/in → 推尺寸 → 无缝重建

    def _setup_wake_observers(self):
        if QGuiApplication.platformName() != "cocoa":
            return
        try:
            from AppKit import NSWorkspace
            nc = NSWorkspace.sharedWorkspace().notificationCenter()

            def on_wake(note):
                if time.time() < getattr(self, "_unlock_revive_until", 0):
                    ghost_log(f"wake notif {note.name()} suppressed (unlock revive in flight)")
                    return
                if getattr(self, "_locked_hidden", False):
                    ghost_log(f"wake notif {note.name()} ignored (locked+hidden, 解锁时冷启)")
                    return
                ghost_log(f"wake notif: {note.name()}")
                self.surfaceStale.emit()

            self._wake_observers = [
                nc.addObserverForName_object_queue_usingBlock_(name, None, None, on_wake)
                for name in ("NSWorkspaceDidWakeNotification",
                             "NSWorkspaceScreensDidWakeNotification",
                             "NSWorkspaceSessionDidBecomeActiveNotification")
            ]
        except Exception as e:
            ghost_log(f"wake observer setup failed: {e}")
        # 白影最凶的触发是锁屏/解锁。确定性防御(v1.4.11 起"冬眠"方案):
        # 锁屏瞬间先熄灭整个 web 层(hibernateReq → QML 销毁两个双缓冲槽),再藏窗、
        # 销毁原生 NSWindow —— 锁屏/睡眠期间没有任何原生窗口/表面/阴影快照存在,
        # 系统无从残留;渲染进程被杀也无所谓(根本没有页面)。解锁后重建原生窗口
        # (全新 CGS window id)+ wakeup 冷启动,真宠物首帧就绪才上台面。
        # 系统级分发通知比轮询快且必发;块跑在主队列(= Qt 主线程),动窗口安全。
        try:
            from Foundation import NSDistributedNotificationCenter, NSOperationQueue
            dc = NSDistributedNotificationCenter.defaultCenter()
            mq = NSOperationQueue.mainQueue()
            self._lock_observers = [
                dc.addObserverForName_object_queue_usingBlock_(
                    "com.apple.screenIsLocked", None, mq,
                    lambda _n: self._do_lock_hide("notif")),
                dc.addObserverForName_object_queue_usingBlock_(
                    "com.apple.screenIsUnlocked", None, mq,
                    lambda _n: self._do_unlock_show("notif")),
            ]
        except Exception as e:
            ghost_log(f"lock observer setup failed: {e}")

    def _do_lock_hide(self, src):
        """锁屏:熄灭 web 层 → 藏窗 → 销毁原生窗口。幂等(通知和轮询都会调)。"""
        if getattr(self, "_locked_hidden", False):
            return
        if getattr(self, "_unlock_show_pending", False):
            # 解锁后 600ms 内又锁上(解锁马上合盖/热角):此刻窗口还没显示,吸收掉
            # 待执行的 show,保持冬眠 —— 否则 _show 会在锁屏状态下把窗口拉活,
            # 整个锁屏周期都有活表面在场,冬眠防线形同虚设
            self._unlock_show_pending = False
            self._locked_hidden = True
            self._unlock_revive_until = 0
            ghost_log(f"screenIsLocked({src}) absorbed pending unlock-show → stay hibernated")
            return
        self._locked_hidden = self._win is not None and self._win.isVisible()
        if not self._locked_hidden:
            return                     # 用户本来就藏着宠物,别动
        ghost_log(f"screenIsLocked({src}) → hibernate + hide + destroy native window")
        self.hibernateReq.emit()       # QML 同步灭掉两个 WebEngine 槽
        self._win.setVisible(False)

        def _destroy_native():
            # web 层拆完再销毁平台窗口;destroy 后 QWindow 保留几何/属性,show 时重建
            if not getattr(self, "_locked_hidden", False) or self._win is None \
                    or self._win.isVisible():
                return                 # 已经解锁/被显示了,别拆台
            try:
                self._win.destroy()
                ghost_log("native window destroyed (locked)")
            except Exception as e:
                ghost_log(f"native destroy failed: {e}")
        QTimer.singleShot(250, _destroy_native)

    def _do_unlock_show(self, src):
        """解锁:重建原生窗口 → 补悬浮属性/阴影失效 → 冷启动宠物。幂等。"""
        if not getattr(self, "_locked_hidden", False) or self._win is None:
            return
        self._locked_hidden = False
        # 接下来 6s 内 wake 通知/锁屏轮询/心跳看门狗统统闭嘴:历史白影全部发生在
        # "解锁 revive 进行中又被第二个触发源拦腰 order-out/in" 的窗口里
        self._unlock_revive_until = time.time() + 6

        def _show():
            if not getattr(self, "_unlock_show_pending", False):
                return                     # 已被"再锁屏"吸收,保持冬眠
            self._unlock_show_pending = False
            try:                           # 亡羊补牢:锁屏通知可能比标记晚到
                import Quartz
                d = Quartz.CGSessionCopyCurrentDictionary()
                if bool(d and d.get("CGSSessionScreenIsLocked")):
                    self._locked_hidden = True
                    self._unlock_revive_until = 0
                    ghost_log("unlock-show aborted (re-locked within 600ms), stay hibernated")
                    return
            except Exception:
                pass
            w = self._win
            ghost_log(f"screenIsUnlocked({src}) → show (fresh native window) + wakeup")
            w.setVisible(True)             # destroy 过,show 会重建平台窗口(新 window id)
            apply_mac_overlay(w)           # winId 变了,悬浮属性/无阴影重新套
            invalidate_shadow(w)
            if getattr(self, "_screens_dirty", False):   # 锁屏期间显示器拓扑变过
                self._screens_dirty = False
                self._after_screens_changed()
            self._pong = time.time()       # 页面刚冷启,心跳从零计
            self._last_frame = time.time()
            self.wakeupReq.emit()          # QML 冷启动:真首帧就绪才上台面
            QTimer.singleShot(2500, lambda: self._detect_ghost("post-unlock"))
        self._unlock_show_pending = True
        QTimer.singleShot(600, _show)

    @Slot(str)
    def logGhost(self, msg):
        ghost_log(f"qml: {msg}")

    def _poll_screen_lock(self):
        """锁屏/解锁、显示器息屏/唤醒都会让 WebEngine 表面残留白影。轮询兜底
        (分发通知偶尔不投递):锁→藏(冬眠),解→冷启;息屏醒来才走 surfaceStale 重建。"""
        try:
            import Quartz
            d = Quartz.CGSessionCopyCurrentDictionary()
            locked = bool(d and d.get("CGSSessionScreenIsLocked"))
            asleep = bool(Quartz.CGDisplayIsAsleep(Quartz.CGMainDisplayID()))
        except Exception:
            return
        if locked and not self._screen_locked:
            self._do_lock_hide("poll")          # 幂等,通知先到就是空操作
        elif self._screen_locked and not locked:
            if getattr(self, "_locked_hidden", False):
                ghost_log("poll unlock → cold start")
                self._do_unlock_show("poll")
            elif time.time() < getattr(self, "_unlock_revive_until", 0):
                ghost_log("poll woke suppressed (unlock revive in flight)")
            else:
                ghost_log(f"poll woke (locked True->False)")
                self.surfaceStale.emit()
        elif self._screen_asleep and not asleep:
            # 显示器息屏→唤醒(没锁屏):表面可能残留,重建;解锁 revive 进行中就别添乱
            if time.time() < getattr(self, "_unlock_revive_until", 0):
                ghost_log("poll display-wake suppressed (unlock revive in flight)")
            elif not getattr(self, "_locked_hidden", False):
                ghost_log(f"poll woke (asleep True->False)")
                self.surfaceStale.emit()
        self._screen_locked = locked
        self._screen_asleep = asleep

    def _watch_session_paths(self):
        paths = []
        for p in (SESSIONS_DIR, CODEX_SESSIONS_DIR):
            if p.is_dir():
                paths.append(str(p))
        db = codex_state_db()
        if db is not None:
            paths.append(str(db))
        known = set(self._watcher.directories()) | set(self._watcher.files())
        fresh = [p for p in paths if p not in known]
        if fresh:
            self._watcher.addPaths(fresh)

    def _on_sessions_changed(self, _path):
        """Claude/Codex 会话文件变动 → 去抖后立刻刷新。"""
        if self._watch_pending:
            return
        self._watch_pending = True

        def fire():
            self._watch_pending = False
            self._watch_session_paths()  # 目录/SQLite 被原子替换过就重新挂上
            self.refresh()
        QTimer.singleShot(150, fire)

    @Property(str, notify=sessionsJsonChanged)
    def sessionsJson(self):
        return self._sessions_json

    @Property(str, notify=wakeJsonChanged)
    def wakeJson(self):
        return self._wake._json

    @Slot(bool)
    def setWakeEnabled(self, enabled):
        self._wake.set_enabled(enabled)

    @Slot(str, bool)
    def setWakeSession(self, key, enabled):
        self._wake.set_session(key, enabled)
        self.refresh()

    @Slot(str)
    def retryWake(self, key):
        self._wake.retry(key)

    @Slot(str)
    def checkWakePage(self, key):
        sessions = json.loads(self._sessions_json)
        target = next((s for s in sessions if s["sessionKey"] == key), None)
        if target is None:
            target = self._wake.queue.entries.get(key, {}).get("target")
        if target:
            self._wake.check_page(target)

    @Slot()
    def requestWakePermission(self):
        self._wake.sender.request_permission()
        self._wake.publish()

    @Slot()
    def installWakeBridge(self):
        self._wake.install_bridge()

    @Slot()
    def openWakeLog(self):
        from PySide6.QtGui import QDesktopServices
        self._wake.queue.log("all", "打开唤醒记录")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(USER_MODELS_DIR.parent / "wake.log")))

    @Property(str, notify=summaryJsonChanged)
    def summaryJson(self):
        return self._summary_json

    @Property(bool, notify=busyChanged)
    def busy(self):
        return self._proc is not None

    @Property(bool, constant=True)
    def claudeFound(self):
        return bool(self._claude)

    @Property(bool, constant=True)
    def codexFound(self):
        return bool(self._codex)

    @Property(bool, constant=True)
    def use3d(self):
        return HAS_WEBENGINE

    @Property(str, constant=True)
    def webUrl(self):
        p = resource_dir() / "web" / "index.html"
        return QUrl.fromLocalFile(str(p)).toString()

    @Property(str, notify=petJsonChanged)
    def petJson(self):
        return self._pet_json

    @Property(str, constant=True)
    def appVersion(self):
        return APP_VERSION

    @Property(str, constant=True)
    def animSlotDefsJson(self):
        """活动槽词表给 QML 槽位编辑器:[{key, name, desc}]。"""
        return json.dumps(ANIM_SLOTS, ensure_ascii=False)

    @Property(bool, notify=wanderChanged)
    def wanderEnabled(self):
        return self._wander_enabled

    @Property(float, notify=petScaleChanged)
    def petScale(self):
        return self._pet_scale

    @Slot(float)
    def setPetScale(self, v):
        v = max(0.6, min(2.0, round(float(v), 2)))
        if abs(v - self._pet_scale) < 0.005:
            return
        self._pet_scale = v
        self._settings.setValue("pet/scale", v)
        self.petScaleChanged.emit()

    @Slot()
    def quitApp(self):
        """右键菜单退出:托盘图标被刘海/整理工具挤掉时,用户仍有退出途径。"""
        QGuiApplication.instance().quit()

    @Property(str, notify=petJsonChanged)
    def preferredSpecies(self):
        return self._preferred

    @Property(str, notify=userModelsChanged)
    def userModelsJson(self):
        """给 JS/QML 的用户模型列表:[{key, name, emoji, type, url|slots, thumb, order}],按 order 排。"""
        out = []
        for key, m in self._user_models.items():
            thumb = USER_MODELS_DIR / (key + ".png")
            entry = {"key": key, "name": m.get("name", "我的模型"),
                     "emoji": m.get("emoji", "🐾"),
                     "iconMode": m.get("iconMode", "auto"),
                     "type": m.get("type", "glb"),
                     "thumb": QUrl.fromLocalFile(str(thumb)).toString() if thumb.is_file() else "",
                     "order": m.get("order", 0),
                     "yaw": float(m.get("yaw", 0.0))}
            if m.get("type") == "anim":
                d = USER_MODELS_DIR / key
                entry["url"] = ""
                # URL 带 ?v=mtime:同名覆盖素材(同扩展名重传)也能让 JS 检测到变化并热重载
                entry["slots"] = {s: QUrl.fromLocalFile(str(d / fn)).toString()
                                     + f"?v={int(_safe_mtime(d / fn) * 1000)}"
                                  for s, fn in m.get("slots", {}).items()}
            else:
                entry["url"] = QUrl.fromLocalFile(str(USER_MODELS_DIR / m["file"])).toString()
            out.append(entry)
        out.sort(key=lambda x: x["order"])
        return json.dumps(out, ensure_ascii=False)

    @Property(str, notify=userModelsChanged)
    def myModelsJson(self):
        """"我的模型"区展示用:受保护内置(我的狗,不可删改)在前 + 用户上传(可删改)。"""
        out = []
        for key, m in PERSONAL_BUILTIN.items():
            thumb = USER_MODELS_DIR / (key + ".png")
            out.append({"key": key, "name": m["name"], "emoji": m["emoji"],
                        "iconMode": "auto", "type": "glb",
                        "thumb": QUrl.fromLocalFile(str(thumb)).toString() if thumb.is_file() else "",
                        "protected": True, "order": -1})
        for entry in json.loads(self.userModelsJson):
            entry["protected"] = False
            out.append(entry)
        return json.dumps(out, ensure_ascii=False)

    @Slot(int, int)
    def savePetPos(self, x, y):
        self._settings.setValue("pet/x", x)
        self._settings.setValue("pet/y", y)

    # ──────────── 宠物养成:状态、衰减、互动 ────────────

    def _all_species(self):
        return set(SPECIES) | set(self._user_models.keys())

    def _load_pet(self):
        pet = {"species": DEFAULT_SPECIES, "hunger": 80.0, "happiness": 70.0,
               "energy": 90.0, "xp": 0, "asleep": False, "manualSleep": False,
               "last": time.time()}
        try:
            saved = json.loads(self._settings.value("pet/state", "") or "{}")
            if isinstance(saved, dict):
                pet.update({k: saved[k] for k in pet if k in saved})
        except Exception:
            pass
        # 开机加载"首选"形象(用户用 ⭐ 设定);首选失效则退回系统默认猫
        pref = self._preferred if self._preferred in self._all_species() else DEFAULT_SPECIES
        pet["species"] = pref
        return pet

    # ──────────── 用户自上传模型 ────────────

    def _models_index_path(self):
        return USER_MODELS_DIR / "models.json"

    def _load_user_models(self):
        """扫描 USER_MODELS_DIR 下的 .glb(3D 模型)+ anim_* 素材子目录(动画宠物)。
        两类都能脱离 models.json 自愈:glb 靠 glob,anim 靠子目录里按槽命名的文件
        (idle.gif 等);索引损坏时备份成 .bak 再重建,绝不静默抹掉用户的宠物。"""
        out = {}
        if not USER_MODELS_DIR.is_dir():
            return out
        idx = self._models_index_path()
        meta = {}
        if idx.is_file():
            try:
                meta = json.loads(idx.read_text())
                if not isinstance(meta, dict):
                    raise ValueError("models.json 不是 dict")
            except Exception:
                meta = {}
                try:    # 坏索引挪走备份:防止下一次 _save_models_index 把残缺状态永久写回
                    idx.replace(idx.parent / "models.json.bak")
                except OSError:
                    pass
        for i, f in enumerate(sorted(USER_MODELS_DIR.glob("*.glb"))):
            key = f.stem
            m = meta.get(key, {})
            out[key] = {"name": m.get("name", f.stem), "emoji": m.get("emoji", "🐾"),
                        "file": f.name, "order": m.get("order", i),
                        "iconMode": m.get("iconMode", "auto"),
                        "yaw": float(m.get("yaw", 0.0)), "type": "glb"}
        for d in sorted(USER_MODELS_DIR.iterdir()):
            if not d.is_dir() or not d.name.startswith("anim_"):
                continue
            key = d.name
            m = meta.get(key, {})
            slots = {s: fn for s, fn in (m.get("slots") or {}).items()
                     if s in ANIM_SLOT_KEYS and (d / fn).is_file()}
            if not slots:       # 索引丢了/为空:按槽名扫目录重建(文件名形如 slot-<毫秒>.ext,新的优先)
                for f in sorted(d.iterdir()):
                    s = f.stem.split("-")[0]
                    if (not f.name.startswith(".") and s in ANIM_SLOT_KEYS
                            and f.suffix.lower() in ANIM_EXTS):
                        slots[s] = f.name
            out[key] = {"name": m.get("name", "动画宠物"), "emoji": m.get("emoji", "🎬"),
                        "file": "", "order": m.get("order", 0),
                        "iconMode": m.get("iconMode", "auto"),
                        "yaw": 0.0, "type": "anim", "slots": slots}
        return out

    def _save_models_index(self):
        try:
            USER_MODELS_DIR.mkdir(parents=True, exist_ok=True)
            meta = {}
            for k, m in self._user_models.items():
                e = {"name": m["name"], "emoji": m["emoji"], "order": m.get("order", 0),
                     "iconMode": m.get("iconMode", "auto"),
                     "yaw": float(m.get("yaw", 0.0)),
                     "type": m.get("type", "glb")}
                if m.get("type") == "anim":
                    e["slots"] = m.get("slots", {})
                meta[k] = e
            p = self._models_index_path()           # 原子写:崩溃/断电中途截断会让模型元数据全丢
            tmp = p.parent / (p.name + ".tmp")
            tmp.write_text(json.dumps(meta, ensure_ascii=False))
            os.replace(tmp, p)
        except OSError:
            pass

    @Slot(str)
    def importModel(self, url):
        """从文件选择器拿到 .glb/.gltf,拷进用户目录,注册并自动切换过去。"""
        src = QUrl(url).toLocalFile() if url.startswith("file:") else url
        src = Path(src)
        if not src.is_file() or src.suffix.lower() not in (".glb", ".gltf"):
            self._emit_event("refuse", bubble="只认 .glb / .gltf 模型哦")
            return
        try:
            USER_MODELS_DIR.mkdir(parents=True, exist_ok=True)
            key = "user_" + os.urandom(4).hex()
            dst = USER_MODELS_DIR / (key + ".glb")
            shutil.copyfile(src, dst)
        except OSError as e:
            self._emit_event("refuse", bubble="导入失败:" + str(e)[:40])
            return
        name = src.stem[:16]
        order = 1 + max((m.get("order", 0) for m in self._user_models.values()), default=-1)
        self._user_models[key] = {"name": name, "emoji": "🐾", "file": dst.name,
                                  "order": order, "type": "glb"}
        self._save_models_index()
        self.userModelsChanged.emit()      # 先让 JS 注册新模型
        self._pet["species"] = key          # 再切过去
        self._emit_event("species", bubble="新模型来啦!")
        self._save_pet()
        self._push_pet()

    @Slot(result=str)
    def createAnimPet(self):
        """创建一只"动画宠物":初始化空活动槽,用户按槽位上传各动作的动画。
        返回 key,QML 拿它直接打开槽位编辑器引导上传。"""
        key = "anim_" + os.urandom(4).hex()
        try:
            (USER_MODELS_DIR / key).mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self._emit_event("refuse", bubble="创建失败:" + str(e)[:40])
            return ""
        order = 1 + max((m.get("order", 0) for m in self._user_models.values()), default=-1)
        self._user_models[key] = {"name": "动画宠物", "emoji": "🎬", "file": "",
                                  "order": order, "iconMode": "auto", "yaw": 0.0,
                                  "type": "anim", "slots": {}}
        self._save_models_index()
        self.userModelsChanged.emit()       # 先注册,JS 才认识这个形象
        self._pet["species"] = key
        self._emit_event("species", bubble="先给我传一段「待机」动画吧~")
        self._save_pet()
        self._push_pet()
        return key

    @staticmethod
    def _png_has_alpha(p):
        """png 是否真带透明像素;读不出来按"有"处理(走老路径,不冒险抠)。"""
        try:
            from PIL import Image
            with Image.open(p) as im:
                if im.mode not in ("RGBA", "LA") and "transparency" not in im.info:
                    return False
                lo, _hi = im.convert("RGBA").getchannel("A").getextrema()
                return lo < 250
        except Exception:
            return True

    @Slot(str, str, str)
    def importSlotAnim(self, key, slot, url):
        """给动画宠物的某个活动槽上传素材。
        照片/系统视频/不带 alpha 的 png → 后台 AI 抠图(matting.py)成透明动画 WebP;
        GIF/WebM 等 → 原样拷贝,背景由 JS 端色键处理(自带透明的素材不动)。
        文件名带毫秒时间戳:重传同槽时 URL 必变,JS 端才会热重载。"""
        m = self._user_models.get(key)
        if not m or m.get("type") != "anim" or slot not in ANIM_SLOT_KEYS:
            return
        src = Path(QUrl(url).toLocalFile() if url.startswith("file:") else url)
        ext = src.suffix.lower()
        if not src.is_file() or ext not in ANIM_EXTS:
            self._emit_event("refuse", bubble="只认 GIF / 视频 / 图片哦")
            return
        needs_matte = (ext in MATTE_PHOTO_EXTS or ext in MATTE_VIDEO_EXTS
                       or (ext == ".png" and not self._png_has_alpha(src)))
        if needs_matte:
            if not HAS_MATTING:
                self._emit_event("refuse", bubble="这台机器抠不了图,请传 GIF/WebM")
                return
            self._enqueue_matte(key, slot, src)
            return
        d = USER_MODELS_DIR / key
        try:
            d.mkdir(parents=True, exist_ok=True)
            dst = d / f"{slot}-{time.time_ns() // 1_000_000}{ext}"
            shutil.copyfile(src, dst)
        except OSError as e:
            self._emit_event("refuse", bubble="导入失败:" + str(e)[:40])
            return
        self._install_slot_file(key, slot, dst.name)
        self._emit_event("species", bubble=f"「{ANIM_SLOT_NAMES[slot]}」学会啦!")

    def _install_slot_file(self, key, slot, fname):
        """槽位素材落位的公共尾巴:换掉旧文件、存索引、重拍缩略图、热重载、切形象。"""
        m = self._user_models.get(key)
        if not m:
            return
        d = USER_MODELS_DIR / key
        old = m["slots"].get(slot)
        if old and old != fname:
            try:
                (d / old).unlink(missing_ok=True)
            except OSError:
                pass
        m["slots"][slot] = fname
        self._save_models_index()
        (USER_MODELS_DIR / (key + ".png")).unlink(missing_ok=True)   # 素材变了→缩略图重拍
        self.userModelsChanged.emit()       # JS 检测到槽位变化会热重载当前形象
        if self._pet["species"] != key:     # 切过去,让用户立刻看到效果
            self._pet["species"] = key
            self._save_pet()
        self._push_pet()

    # ──────────── 后台素材加工队列:AI 抠图 / 手动转向 ────────────

    def _enqueue_matte(self, key, slot, src, kind="matte"):
        self._matte_queue.append((kind, key, slot, src))
        if not self._matte_running:
            self._next_matte()
        else:
            self._emit_event("species", bubble="排上啦,前面还有在加工的~")

    def _next_matte(self):
        if not self._matte_queue:
            self._matte_running = False
            return
        self._matte_running = True
        kind, key, slot, src = self._matte_queue.pop(0)
        self._matte_kind = kind
        d = USER_MODELS_DIR / key
        tmp = d / f".matte-{slot}.tmp.webp"
        self._emit_event("species", bubble=(
            f"🪄 AI 抠图中(「{ANIM_SLOT_NAMES[slot]}」),几秒钟…" if kind == "matte"
            else f"↻ 「{ANIM_SLOT_NAMES[slot]}」转 90° 中…"))

        def work():
            ok = False
            try:
                d.mkdir(parents=True, exist_ok=True)
                ok = (matting.process_media(src, tmp) if kind == "matte"
                      else matting.rotate_media(src, tmp))
            except Exception:
                ok = False
            self.matteDone.emit(key, slot, tmp.name if ok else "", ok)
        threading.Thread(target=work, daemon=True, name="matte").start()

    def _finish_matte(self, key, slot, tmp_name, ok):
        """加工线程回到主线程:落位素材 + 冒泡,然后跑队列里下一个。"""
        kind = getattr(self, "_matte_kind", "matte")
        d = USER_MODELS_DIR / key
        tmp = d / tmp_name if tmp_name else None
        m = self._user_models.get(key)
        if not ok or not m:
            if tmp:
                tmp.unlink(missing_ok=True)
            self._emit_event("refuse", bubble=(
                "没认出主体…换张更清晰的试试?" if kind == "matte" else "这个素材转不了向"))
        else:
            dst = d / f"{slot}-{time.time_ns() // 1_000_000}.webp"
            try:
                os.replace(tmp, dst)
            except OSError:
                self._emit_event("refuse", bubble="结果保存失败")
            else:
                self._install_slot_file(key, slot, dst.name)
                self._emit_event("species", bubble=(
                    f"「{ANIM_SLOT_NAMES[slot]}」抠好上身啦!" if kind == "matte"
                    else f"「{ANIM_SLOT_NAMES[slot]}」摆正了!"))
        self._next_matte()

    @Slot(str, str)
    def rotateSlotAnim(self, key, slot):
        """把某活动槽的素材顺时针转 90°(照片 EXIF 猜不准/素材本来就歪时手动摆正)。"""
        m = self._user_models.get(key)
        if not m or m.get("type") != "anim":
            return
        fn = m.get("slots", {}).get(slot)
        if not fn:
            return
        if fn.lower().endswith(".webm"):
            self._emit_event("refuse", bubble="WebM 转不了向;重传视频会自动摆正")
            return
        if not HAS_MATTING:
            self._emit_event("refuse", bubble="这台机器转不了(缺图像库)")
            return
        self._enqueue_matte(key, slot, USER_MODELS_DIR / key / fn, kind="rotate")

    @Slot(str, str)
    def animSlotFailed(self, slot, msg):
        """JS 端某活动槽素材解码/播放失败时回报(如 H.264 mp4 没有解码器),冒泡告诉用户。"""
        name = ANIM_SLOT_NAMES.get(slot, slot)
        self._emit_event("refuse", bubble=(f"「{name}」动画播不了:{msg}")[:60])

    @Slot(str, str)
    def clearSlotAnim(self, key, slot):
        """清掉动画宠物某个活动槽的素材。"""
        m = self._user_models.get(key)
        if not m or m.get("type") != "anim":
            return
        fn = m.get("slots", {}).pop(slot, None)
        if not fn:
            return
        try:
            (USER_MODELS_DIR / key / fn).unlink(missing_ok=True)
        except OSError:
            pass
        self._save_models_index()
        (USER_MODELS_DIR / (key + ".png")).unlink(missing_ok=True)   # 外观变了→缩略图重拍
        self.userModelsChanged.emit()

    @Slot(str)
    def deleteModel(self, key):
        if key in PROTECTED_SPECIES:        # 受保护形象不可删
            return
        m = self._user_models.pop(key, None)
        if not m:
            return
        try:
            if m.get("type") == "anim":     # 动画宠物:整个素材子目录一起删
                shutil.rmtree(USER_MODELS_DIR / key, ignore_errors=True)
            elif m.get("file"):
                (USER_MODELS_DIR / m["file"]).unlink(missing_ok=True)
            (USER_MODELS_DIR / (key + ".png")).unlink(missing_ok=True)   # 连缩略图
        except OSError:
            pass
        if self._preferred == key:          # 首选被删 → 回系统默认猫
            self._preferred = DEFAULT_SPECIES
            self._settings.setValue("pet/preferred", self._preferred)
        self._save_models_index()
        if self._pet["species"] == key:     # 删的是当前形象 → 退回首选
            self._pet["species"] = self._preferred
            self._save_pet()
        self.userModelsChanged.emit()
        self._push_pet()

    @Slot(str)
    def setPreferred(self, key):
        """⭐ 设为默认:开机加载它、删当前模型时退回它。"""
        if key not in self._all_species():
            return
        self._preferred = key
        self._settings.setValue("pet/preferred", key)
        self.petJsonChanged.emit()          # preferredSpecies 跟着刷新
        self._emit_event("species", bubble="设为默认形象了 ⭐")

    @Slot(str, str)
    def renameModel(self, key, name):
        if key in PROTECTED_SPECIES:        # 受保护形象不可改名
            return
        m = self._user_models.get(key)
        name = (name or "").strip()[:16]
        if not m or not name:
            return
        m["name"] = name
        self._save_models_index()
        self.userModelsChanged.emit()

    @Slot(str, str, str)
    def editModel(self, key, name, icon):
        """编辑用户模型:改名 + 选图标。icon=='__thumb__' 用模型截图,否则当 emoji。"""
        if key in PROTECTED_SPECIES:
            return
        m = self._user_models.get(key)
        if not m:
            return
        name = (name or "").strip()[:16]
        if name:
            m["name"] = name
        if icon == "__thumb__":
            m["iconMode"] = "auto"
        elif icon:
            m["emoji"] = icon
            m["iconMode"] = "emoji"
        self._save_models_index()
        self.userModelsChanged.emit()

    @Slot(str)
    def reorderModels(self, keys_json):
        """按给定 key 顺序重排用户模型。"""
        try:
            keys = json.loads(keys_json)
        except Exception:
            return
        for i, k in enumerate(keys):
            if k in self._user_models:
                self._user_models[k]["order"] = i
        self._save_models_index()
        self.userModelsChanged.emit()

    @Slot(str, int)
    def rotateModel(self, key, steps):
        """把用户模型绕竖直轴转 steps×90°(脸朝向相机用),实时生效并存盘记住。"""
        m = self._user_models.get(key)
        if not m or m.get("type") == "anim":    # 动画宠物是 2D 平面,转向无意义
            return
        import math
        yaw = (m.get("yaw", 0.0) + steps * (math.pi / 2)) % (2 * math.pi)
        m["yaw"] = yaw
        self._save_models_index()
        self.modelYawChanged.emit(key, yaw)   # JS 端实时转向 + 重拍缩略图
        self.userModelsChanged.emit()         # 列表/配置同步

    @Slot(str)
    def recaptureThumbnail(self, key):
        """重拍缩略图:确保切到该模型,再让 JS 渲染当前帧。"""
        if key not in self._user_models:
            return
        if self._pet["species"] != key:
            self._pet["species"] = key
            self._save_pet()
            self._push_pet()
        self.thumbnailRequested.emit(key)

    @Slot(str, str)
    def saveThumbnail(self, key, data_url):
        """JS 渲染好的缩略图(data:image/png;base64,...)落地成 <key>.png。
        用户模型和受保护内置(我的狗)都可有缩略图。"""
        if (key not in self._user_models and key not in PERSONAL_BUILTIN) \
                or "," not in data_url:
            return
        import base64
        try:
            raw = base64.b64decode(data_url.split(",", 1)[1])
            (USER_MODELS_DIR / (key + ".png")).write_bytes(raw)
        except (ValueError, OSError):
            return
        self.userModelsChanged.emit()

    def _save_pet(self):
        self._pet["last"] = time.time()
        self._settings.setValue("pet/state", json.dumps(self._pet))
        self._last_save = time.time()

    def attach_window(self, win):
        self._win = win
        # 呈现层看门狗的数据源:每上屏一帧记一次时间戳。
        # frameSwapped 在渲染线程发出,槽里只写时间戳(GIL 原子),不碰任何 Qt 对象
        self._last_frame = time.time()
        try:
            win.frameSwapped.connect(self._on_frame_swapped)
        except Exception as e:
            ghost_log(f"frameSwapped connect failed: {e}")

    def _on_frame_swapped(self):
        self._last_frame = time.time()

    def _decay_pet(self):
        """按流逝时间衰减;离线时间也算(封顶 24h)。"""
        now = time.time()
        hours = min(max(now - self._pet.get("last", now), 0) / 3600,
                    DECAY_CAP_HOURS)
        self._pet["last"] = now
        if hours <= 0:
            return
        p = self._pet
        p["hunger"] = _clamp100(p["hunger"] - DECAY_PER_HOUR["hunger"] * hours)
        if p["asleep"]:
            p["energy"] = _clamp100(p["energy"] + ENERGY_SLEEP_PER_HOUR * hours)
        else:
            p["energy"] = _clamp100(p["energy"] - DECAY_PER_HOUR["energy"] * hours)
        sad = DECAY_PER_HOUR["happiness"] + (HUNGRY_SAD_PER_HOUR if p["hunger"] < 25 else 0)
        p["happiness"] = _clamp100(p["happiness"] - sad * hours)
        # 睡饱自动醒(仅限自动入睡;用户手动哄睡的只能用户叫醒,否则精力满时
        # 刚设置睡觉,下个 3s tick 就被"睡饱"叫醒);太困自动睡
        if p["asleep"] and p["energy"] >= 99.5 and not p.get("manualSleep"):
            p["asleep"] = False
            self._wake_grace()
            self._emit_event("wake")
        elif not p["asleep"] and p["energy"] < 8:
            p["asleep"] = True
            p["manualSleep"] = False
            self._emit_event("sleep")

    def _pet_mode(self):
        p, s = self._pet, self._summary
        if p["asleep"]:
            return "sleep"
        if s.get("running", 0) > 0:
            return "working"
        if s.get("attention", 0) > 0:
            return "attention"
        if p["hunger"] < 25:
            return "hungry"
        if p["happiness"] < 25:
            return "sad"
        if p["energy"] < 20:
            return "tired"
        if p["happiness"] > 80:
            return "happy"
        return "idle"

    def _push_pet(self):
        p = self._pet
        data = {"species": p["species"], "hunger": round(p["hunger"]),
                "happiness": round(p["happiness"]), "energy": round(p["energy"]),
                "xp": int(p["xp"]), "level": pet_level(p["xp"]),
                "xpInLevel": int(p["xp"]) % 100,
                "mode": self._pet_mode(), "asleep": p["asleep"]}
        j = json.dumps(data, ensure_ascii=False)
        if j != self._pet_json:
            self._pet_json = j
            self.petJsonChanged.emit()
        if time.time() - self._last_save > 60:
            self._save_pet()

    def _emit_event(self, etype, bubble=None, **extra):
        if bubble is None:
            lines = BUBBLES.get(etype)
            bubble = random.choice(lines) if lines else ""
        payload = {"type": etype, "bubble": bubble}
        payload.update(extra)
        self.petEvent.emit(json.dumps(payload, ensure_ascii=False))

    def _gain_xp(self, n):
        before = pet_level(self._pet["xp"])
        self._pet["xp"] = int(self._pet["xp"]) + n
        after = pet_level(self._pet["xp"])
        if after > before:
            self._emit_event("levelup", bubble=f"升到 Lv.{after} 啦!我们更熟了~")

    def _wake_grace(self):
        """刚醒来别立刻遛弯跑掉(用户多半正看着/要互动),缓 8~15 秒。"""
        self._wander["next"] = max(self._wander.get("next", 0),
                                   time.time() + random.uniform(8, 15))

    def _wake_if_asleep(self):
        if self._pet["asleep"]:
            self._pet["asleep"] = False
            self._pet["manualSleep"] = False
            self._wake_grace()
            self._emit_event("wake")
            return True
        return False

    @Slot(str)
    def feedPet(self, food):
        f = FOODS.get(food)
        if not f:
            return
        self._wake_if_asleep()
        p = self._pet
        if p["hunger"] > 95:
            self._emit_event("refuse", bubble=random.choice(BUBBLES["eat_full"]))
            return
        p["hunger"] = _clamp100(p["hunger"] + f["hunger"])
        p["happiness"] = _clamp100(p["happiness"] + f["happiness"])
        p["energy"] = _clamp100(p["energy"] + f["energy"])
        self._gain_xp(5)
        self._emit_event("eat", food=food)
        self._save_pet()
        self._push_pet()

    @Slot()
    def strokePet(self):
        if self._wake_if_asleep():
            self._push_pet()
            return
        self._pet["happiness"] = _clamp100(self._pet["happiness"] + 6)
        self._gain_xp(2)
        self._emit_event("stroke")
        self._save_pet()
        self._push_pet()

    @Slot()
    def playPet(self):
        self._wake_if_asleep()
        p = self._pet
        if p["energy"] < 15:
            self._emit_event("refuse", bubble=random.choice(BUBBLES["play_tired"]))
            return
        p["happiness"] = _clamp100(p["happiness"] + 15)
        p["energy"] = _clamp100(p["energy"] - 7)
        p["hunger"] = _clamp100(p["hunger"] - 4)
        self._gain_xp(8)
        self._emit_event("play")
        self._save_pet()
        self._push_pet()

    @Slot()
    def toggleSleep(self):
        p = self._pet
        p["asleep"] = not p["asleep"]
        p["manualSleep"] = p["asleep"]
        if not p["asleep"]:
            self._wake_grace()
        self._emit_event("sleep" if p["asleep"] else "wake")
        self._save_pet()
        self._push_pet()

    @Slot(str)
    def setSpecies(self, species):
        if species not in self._all_species() or species == self._pet["species"]:
            return
        self._pet["species"] = species
        self._emit_event("species")
        self._save_pet()
        self._push_pet()

    @Slot(str)
    def webFirstFrame(self, vid=""):
        """JS 渲出真宠物首帧后回报(带页面 vid)→ QML 校验是不是正在等的新表面再切。"""
        ghost_log(f"firstFrame vid={vid}")
        self.firstFrame.emit(vid)

    @Slot()
    def pongJS(self):
        self._pong = time.time()

    def _tick_heartbeat(self):
        # ① 呈现层看门狗:窗口可见却 >8s 没有任何帧上屏(动画常开,健康时帧流不断)
        #    = 画面卡死在窗口服务器的旧快照上(锁屏白影的本体,和触发路径无关的直接检测)。
        #    修复动作走 reviveOnWake:order-out/in 丢快照 → 显示时推尺寸换后备缓冲 + 无缝重建
        # 阈值 20s + 冷却 60s:窗口被别的窗口完全盖住时 macOS 会暂停渲染,帧流也会停,
        # 那不是故障;冷却保证即便误判也只是偶尔重建一次,不会连环折腾
        now = time.time()
        if (self._win is not None and self._win.isVisible()
                and getattr(self, "_last_frame", 0) > 0
                and now - self._last_frame > 20
                and now - getattr(self, "_last_stall_fix", 0) > 60):
            ghost_log(f"presentation stalled {now - self._last_frame:.0f}s -> full revive")
            self._last_stall_fix = now
            self._last_frame = now        # 恢复要时间,别连环触发
            self.surfaceStale.emit()
        # ② 页面心跳:JS 冻死 → 无缝重建。窗口藏着(锁屏冬眠时根本没有页面)不查:
        # 以前整夜锁屏会每 35s 空转一次 revive,一夜白拆几百次表面
        if not self._web_seen:
            return
        if self._win is not None and not self._win.isVisible():
            self._pong = now              # 挂起心跳,显示后从零计
            return
        if time.time() < getattr(self, "_unlock_revive_until", 0):
            self._pong = now              # 解锁冷启动进行中,别抢戏
            return
        self.pingJS.emit()
        if now - self._pong > 35:
            ghost_log("heartbeat lost -> seamless revive")
            self._pong = now
            self.reviveRequest.emit()

    @Slot()
    def webReady(self):
        """JS 桥接好后要一次全量状态(先发用户模型,JS 才能识别用户形象)。"""
        self._web_seen = True
        self._pong = time.time()
        self.userModelsChanged.emit()
        self.petJsonChanged.emit()
        if self._wander["walking"]:     # 表面重建时正在遛弯:补发状态,别让 JS 停在原地滑行
            self.walkChanged.emit(True, self._wander["dir"])

    # ──────────── 桌面遛弯:宠物在屏幕上自主走动 ────────────

    @Slot(bool)
    def setWander(self, on):
        self._wander_enabled = bool(on)
        self._settings.setValue("pet/wander", "1" if on else "0")
        self.wanderChanged.emit()
        if on:
            self._wander["next"] = time.time() + 2   # 刚打开:马上走两步给用户看
        else:
            self._wander_stop()

    @Slot(bool)
    def setInteracting(self, on):
        """QML 在鼠标按下/松开时调:拖动宠物期间暂停遛弯,别跟用户抢窗口。"""
        self._interacting = bool(on)

    @Slot(bool)
    def setUiOpen(self, on):
        """面板/菜单开着时站住不走,免得窗口跟丢宠物。"""
        self._ui_open = bool(on)

    def _wander_stop(self):
        wd = self._wander
        if not wd["walking"]:
            return
        wd["walking"] = False
        self.walkChanged.emit(False, wd["dir"])
        wd["next"] = time.time() + random.uniform(5, 14)
        if self._win is not None:
            self.savePetPos(self._win.x(), self._win.y())

    def _tick_wander(self):
        """歇一会 → 在当前屏幕挑个目标 x → 走过去(JS 同步播"走路"动画/转向)。"""
        w = self._win
        if (not self._wander_enabled or w is None or not w.isVisible()
                or self._pet["asleep"] or self._interacting or self._ui_open):
            self._wander_stop()
            return
        now = time.time()
        wd = self._wander
        if not wd["walking"]:
            if now < wd["next"]:
                return
            scr = w.screen()
            if scr is None:
                return
            g = scr.availableGeometry()
            lo, hi = g.left() + 8, g.right() - w.width() - 8
            if hi <= lo:
                wd["next"] = now + 15
                return
            tx = random.randint(lo, hi)
            if abs(tx - w.x()) < 120:       # 目标太近不值得起身,过会儿再约
                wd["next"] = now + 3
                return
            wd["target"] = tx
            wd["dir"] = 1 if tx > w.x() else -1
            wd["walking"] = True
            self.walkChanged.emit(True, wd["dir"])
            return
        nx = w.x() + WANDER_SPEED_PX * wd["dir"]
        if (wd["dir"] > 0 and nx >= wd["target"]) or (wd["dir"] < 0 and nx <= wd["target"]):
            w.setX(wd["target"])
            self._wander_stop()
        else:
            w.setX(nx)

    def _tick_cursor(self):
        if self._win is None or not self._win.isVisible():
            return
        pos = QCursor.pos()
        cx = self._win.x() + self._win.width() / 2
        cy = self._win.y() + self._win.height() / 2
        nx = max(-1.2, min(1.2, (pos.x() - cx) / 240.0))
        ny = max(-0.8, min(0.8, (pos.y() - cy) / 240.0))
        last = self._cursor_last
        if last[0] is not None and abs(nx - last[0]) < 0.02 and abs(ny - last[1]) < 0.02:
            return
        self._cursor_last = (nx, ny)
        self.cursorMoved.emit(nx, ny)

    @Slot(str)
    def hideSession(self, key):
        """暂时隐藏会话；它再次活动时自动恢复，不改任一 AI 的存档。"""
        if key:
            self._hidden.add(key)
            try:
                current = json.loads(self._sessions_json)
            except Exception:
                current = []
            session = next((s for s in current if s.get("sessionKey") == key), None)
            self._hidden_activity[key] = float(
                session.get("lastActive") if session else time.time())
            self._save_hidden_sessions()
            self.refresh()

    def _save_hidden_sessions(self):
        self._settings.setValue("sessions/hidden", json.dumps(sorted(self._hidden)))
        self._settings.setValue(
            "sessions/hiddenActivity",
            json.dumps(self._hidden_activity, sort_keys=True))

    @Slot()
    def unhideSessions(self):
        """恢复所有被隐藏的会话。"""
        self._hidden.clear()
        self._hidden_activity.clear()
        self._save_hidden_sessions()
        self.refresh()

    @Slot(str, str)
    def closeSession(self, provider, sid):
        """真正关闭会话:结束对应的 claude 进程(等于替你关掉那个窗口)。
        先 SIGTERM 让它优雅退出(会自清 sessions 文件),1.5s 还活着再 SIGKILL 兜底。"""
        # Codex Desktop/VS Code 的多个任务共享后台进程,无法安全单杀一个会话。
        if provider != "claude":
            self.refresh()
            return
        ent = live_sessions().get(sid)
        pid = ent.get("pid") if ent else None
        if not isinstance(pid, int):
            self.refresh()
            return
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass

        def hard_kill():
            cur = live_sessions().get(sid)     # 复查 sid→pid:claude 退出会自清会话文件
            if cur and cur.get("pid") == pid:  # 还是同一个 claude 才强杀,防 PID 回收误杀无关进程
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            self.refresh()
        QTimer.singleShot(1500, hard_kill)

    @Slot()
    def refresh(self):
        # 先读取完整列表，才能判断一个被隐藏的会话是否有了新活动。
        sessions, _ = build_payload(self._cache)
        sessions, restored = filter_hidden_sessions(
            sessions, self._hidden, self._hidden_activity)
        if restored:
            self._hidden.difference_update(restored)
            for key in restored:
                self._hidden_activity.pop(key, None)
            self._save_hidden_sessions()
        self._wake.refresh(sessions)
        for session in sessions:
            key = session["sessionKey"]
            row = self._wake.queue.entries.get(key, {})
            session["wakeEnabled"] = key not in self._wake.queue.ignored
            session["wakeState"] = row.get("state", "")
            if row.get("state") in ("waiting_quota", "waiting_page", "sending", "sent", "uncertain"):
                session["quotaBlocked"] = True
        running = sum(1 for s in sessions if s["status"] == "running")
        attention = sum(1 for s in sessions
                        if s["status"] in ("open_waiting", "open_stalled"))
        providers = {
            "claude": sum(1 for s in sessions if s.get("provider") == "claude"),
            "codex": sum(1 for s in sessions if s.get("provider") == "codex"),
        }
        summary = {
            "running": running, "open": len(sessions), "attention": attention,
            "total": len(sessions),
            "state": ("working" if running else "attention" if attention else
                      "idle" if sessions else "sleep"),
            "providers": providers,
        }
        summary["hidden"] = len(self._hidden)
        sj = json.dumps(sessions, ensure_ascii=False)
        mj = json.dumps(summary, ensure_ascii=False)
        if sj != self._sessions_json:
            self._sessions_json = sj
            self.sessionsJsonChanged.emit()
        if mj != self._summary_json:
            self._summary_json = mj
            self.summaryJsonChanged.emit()

        # ── 会话级系统通知:进入"需要你"状态弹一次(宠物藏起来/在别的全屏 app 也能收到)
        #    ① open_waiting:Claude 回完纯文本在等你回复
        #    ② open_stalled 且"工具待执行"且停 ≥STALL_ALERT_SECS:多半在等你批准(已排除"收到结果还在思考"+短工具)
        #    去重靠"回复指纹"(preview):同一轮回复只弹一次。ai-title/mode 等 meta 写盘会让状态
        #    waiting→running→waiting 抖动,但 preview 不变 → 不重复弹;换新一轮回复(preview 变)才再弹。
        now = time.time()
        if self._prev_session_status is None:
            # 首刷只播种当前等待会话的指纹,不通知(避免启动把已有等待会话全弹一遍)
            self._notified_waiting = {s["sessionKey"]: (s.get("preview") or s.get("title") or "")
                                      for s in sessions
                                      if s["status"] == "open_waiting" and s.get("path")}
        elif self._notify_enabled:
            for s in sessions:
                sid = s["sessionKey"]
                ai_name = s.get("providerName") or "AI"
                if not s.get("path"):                       # 跳过空"新会话"
                    continue
                if s.get("quotaBlocked"):
                    continue  # Quota errors have their own waiting UI; don't say "ready for input".
                if s["status"] == "open_waiting":
                    fp = s.get("preview") or s.get("title") or ""
                    if self._notified_waiting.get(sid) != fp:
                        self._notified_waiting[sid] = fp
                        post_notification(
                            f"🐾 {s.get('project') or '会话'} · 等你回复",
                            fp or f"{ai_name} 回完了,等你继续", sound=True)
                elif (s["status"] == "open_stalled" and s.get("awaitingTool")
                        and (now - s.get("lastActive", now)) >= STALL_ALERT_SECS
                        and sid not in self._stall_notified):
                    self._stall_notified.add(sid)
                    secs = int(now - s.get("lastActive", now))
                    post_notification(
                        f"🐾 {s.get('project') or '会话'} · 可能在等你批准",
                        f"{ai_name} 想跑个工具,停了 {secs}s 没动 —— 去看看要不要批准/继续", sound=True)
        # 清理已消失的会话(防去重表无限增长);仍在的保留指纹,防状态抖动重复弹
        alive = {s["sessionKey"] for s in sessions}
        self._notified_waiting = {k: v for k, v in self._notified_waiting.items() if k in alive}
        self._stall_notified = {s["sessionKey"] for s in sessions
                                if s["status"] == "open_stalled"
                                and s["sessionKey"] in self._stall_notified}
        self._prev_session_status = {s["sessionKey"]: s["status"] for s in sessions}

        # ── 宠物心跳:衰减 + 会话事件联动
        prev = self._prev_summary
        self._summary = summary
        hungry_before = self._pet["hunger"] < 25
        self._decay_pet()
        if not hungry_before and self._pet["hunger"] < 25:
            self._emit_event("hungry")
        if prev is not None:
            if prev.get("running", 0) > 0 and summary.get("running", 0) == 0:
                self._pet["happiness"] = _clamp100(self._pet["happiness"] + 5)
                self._gain_xp(15)
                if not self._pet["asleep"]:
                    self._emit_event("workDone")
            elif prev.get("running", 0) == 0 and summary.get("running", 0) > 0:
                if not self._pet["asleep"]:
                    self._emit_event("workStart")
            if prev.get("attention", 0) == 0 and summary.get("attention", 0) > 0:
                self._emit_event("attention")
        self._prev_summary = summary
        self._push_pet()

    @Slot(bool)
    def setNotifyEnabled(self, on):
        self._notify_enabled = bool(on)
        self._settings.setValue("notify/enabled", "1" if on else "0")

    @Slot()
    def clearGhost(self):
        """手动驱散透明窗口残留的'白影':阴影快照失效 + 整窗 order-out/in + 重建表面。
        自动清除(唤醒/解锁)偶尔漏网时的一键兜底。"""
        self.logGhost("manual clearGhost")
        if self._win is not None:
            invalidate_shadow(self._win)
        self.surfaceStale.emit()

    @Slot()
    def detectGhost(self):
        """托盘"检测白影":当场比对上屏像素,检出自动修复并在 ghost.log 留证。"""
        self._detect_ghost("manual")

    def _detect_ghost(self, tag="auto"):
        """白影自检:比对 Qt 场景图认为画了什么(grabWindow) vs 屏幕上实际合成了什么
        (CGWindowListCreateImage)。native 有大片亮白不透明、Qt 却认为该处全透明,
        = 窗口级残留(白影)。检出走修复梯:invalidateShadow → 原生窗口重建,
        每步留日志 —— 若再复发,日志能直接证明残留在哪一层、哪招治好的。"""
        w = self._win
        if w is None or not w.isVisible():
            return False
        try:
            from PySide6.QtGui import QImage
            qt_img = w.grabWindow().convertToFormat(QImage.Format_RGBA8888)
        except Exception as e:
            ghost_log(f"detector({tag}): grabWindow failed: {e}")
            return False
        try:
            import Quartz
            nswin = _nswindow_of(w)
            if nswin is None:
                return False
            cg = Quartz.CGWindowListCreateImage(
                Quartz.CGRectNull, Quartz.kCGWindowListOptionIncludingWindow,
                int(nswin.windowNumber()),
                Quartz.kCGWindowImageBoundsIgnoreFraming
                | Quartz.kCGWindowImageBestResolution)
            if cg is None:
                ghost_log(f"detector({tag}): native capture unavailable (无录屏权限?跳过)")
                return False
            nw, nh = Quartz.CGImageGetWidth(cg), Quartz.CGImageGetHeight(cg)
            bpr = Quartz.CGImageGetBytesPerRow(cg)
            buf = bytes(Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(cg)))
        except Exception as e:
            ghost_log(f"detector({tag}): native capture failed: {e}")
            return False
        qw, qh = qt_img.width(), qt_img.height()
        if not (nw and nh and qw and qh) or len(buf) < nh * bpr:
            return False
        qbits = qt_img.constBits()
        qbpr = qt_img.bytesPerLine()
        ghost_px = total = 0
        for ny in range(0, nh, 3):
            qy = min(qh - 1, ny * qh // nh)
            nrow, qrow = ny * bpr, qy * qbpr
            for nx in range(0, nw, 3):
                total += 1
                o = nrow + nx * 4          # CG 默认 BGRA(premultiplied, little-endian)
                a = buf[o + 3]
                if a < 180:
                    continue
                lo = a * 85 // 100         # premultiplied:亮白 ≈ 各通道接近 alpha
                if buf[o] < lo or buf[o + 1] < lo or buf[o + 2] < lo:
                    continue
                qo = qrow + min(qw - 1, nx * qw // nw) * 4
                if qbits[qo + 3] < 40:     # Qt 认为该处全透明,native 的白从哪来的?
                    ghost_px += 1
        ratio = ghost_px / max(total, 1)
        if ratio > 0.004:
            ghost_log(f"GHOST DETECTED ({tag}) white-over-transparent "
                      f"{ghost_px}/{total} = {ratio:.2%}")
            if not tag.startswith("verify"):
                self._remediate_ghost()
            return True
        ghost_log(f"detector({tag}) clean ({ghost_px}/{total})")
        return False

    def _remediate_ghost(self):
        """修复梯:先无损的 invalidateShadow;复查仍在 → 原生窗口销毁重建(核弹)。"""
        now = time.time()
        if now - getattr(self, "_last_remediate", 0) < 60:
            ghost_log("remediate skipped (cooldown)")
            return
        self._last_remediate = now
        invalidate_shadow(self._win)

        def _recheck():
            if self._detect_ghost("verify-shadow"):
                ghost_log("ghost survived invalidateShadow -> native window recreate")
                self._hard_reset_window()
                QTimer.singleShot(4000, lambda: self._detect_ghost("verify-final"))
            else:
                ghost_log("ghost cleared by invalidateShadow (RC=阴影快照,实锤)")
        QTimer.singleShot(600, _recheck)

    # ──────────── 应用内自动更新 ────────────

    @Slot()
    def checkUpdateManual(self):
        """托盘「检查更新」:无新版也回话;忽略"跳过此版本"。"""
        self._check_update(True)

    def _check_update(self, manual):
        if self._update_busy:
            return
        if not manual and getattr(self, "_locked_hidden", False):
            return                        # 锁屏冬眠中别弹框,明天这时候再查
        def work():
            try:
                import urllib.request
                req = urllib.request.Request(UPDATE_API, headers={
                    "Accept": "application/vnd.github+json",
                    "User-Agent": f"claude-pet/{APP_VERSION}"})
                with urllib.request.urlopen(req, timeout=12) as r:
                    rel = json.loads(r.read().decode("utf-8", "replace"))
                tag = rel.get("tag_name", "") or ""
                if _ver_tuple(tag) <= _ver_tuple(APP_VERSION):
                    ghost_log(f"update check: {tag or '?'} <= v{APP_VERSION}, up to date")
                    if manual:
                        post_notification("Claude Pet", f"已是最新版本 v{APP_VERSION}", sound=False)
                    return
                if not manual and tag == self._update_skip:
                    ghost_log(f"update check: {tag} skipped by user")
                    return
                asset = next((a for a in rel.get("assets", [])
                              if str(a.get("name", "")).endswith(".dmg")), None)
                if asset is None:
                    ghost_log(f"update check: {tag} has no dmg asset")
                    if manual:
                        post_notification("Claude Pet", f"新版本 {tag} 没有安装包,去 Releases 页看看", sound=False)
                    return
                notes = (rel.get("body") or "").strip()
                if len(notes) > 500:
                    notes = notes[:500] + "…"
                ghost_log(f"update available: {tag} ({int(asset.get('size', 0)) >> 20}MB)")
                self.updateFound.emit(tag, notes,
                                      asset.get("browser_download_url", ""),
                                      int(asset.get("size", 0)))
            except Exception as e:
                ghost_log(f"update check failed: {e}")
                if manual:
                    post_notification("Claude Pet", "检查更新失败(网络不可达?)", sound=False)
        threading.Thread(target=work, daemon=True, name="upd-check").start()

    def _update_can_install(self):
        """只有打包版且装在 /Applications 才自动换包;源码跑着开发时别把自己覆盖了。"""
        return (getattr(sys, "frozen", False) or getattr(self, "_update_allow_source", False)) \
            and Path("/Applications/Claude Pet.app").is_dir()

    def _on_update_found(self, tag, notes, url, size):
        if self._update_busy:
            return
        self._emit_event("update", bubble=f"发现新版本 {tag}!")
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox()
        box.setWindowTitle("Claude Pet 更新")
        box.setText(f"发现新版本 {tag}(当前 v{APP_VERSION})")
        info = f"下载约 {max(1, size >> 20)}MB,更新完成后自动重启宠物。"
        if notes:
            info = notes + "\n\n" + info
        box.setInformativeText(info)
        can = self._update_can_install()
        b_up = box.addButton("立即更新" if can else "打开下载页", QMessageBox.AcceptRole)
        box.addButton("稍后", QMessageBox.RejectRole)
        b_skip = box.addButton("跳过此版本", QMessageBox.DestructiveRole)
        box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        box.exec()
        clicked = box.clickedButton()
        if clicked is b_up:
            if can:
                self._start_update_download(tag, url, size)
            else:
                from PySide6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl(UPDATE_PAGE))
        elif clicked is b_skip:
            self._update_skip = tag
            self._settings.setValue("update/skip", tag)
            ghost_log(f"update {tag} skipped by user")

    def _start_update_download(self, tag, url, size):
        self._update_busy = True
        self._update_cancel = False
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QProgressDialog
        dlg = QProgressDialog(f"正在下载 Claude Pet {tag} …", "取消", 0, 100)
        dlg.setWindowTitle("Claude Pet 更新")
        dlg.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.setMinimumDuration(0)
        dlg.setValue(0)
        dlg.canceled.connect(lambda: setattr(self, "_update_cancel", True))
        self._update_dlg = dlg
        dest = USER_MODELS_DIR.parent / "updates" / f"ClaudePet-{tag}.dmg"

        def work():
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                import urllib.request
                req = urllib.request.Request(url, headers={
                    "User-Agent": f"claude-pet/{APP_VERSION}"})
                with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:
                    total = int(r.headers.get("Content-Length") or size or 0)
                    got = 0
                    while True:
                        if self._update_cancel:
                            raise RuntimeError("cancelled")
                        chunk = r.read(1 << 18)
                        if not chunk:
                            break
                        f.write(chunk)
                        got += len(chunk)
                        if total:
                            self.updateProgress.emit(int(got * 100 / total))
                if total and got < total:
                    raise RuntimeError(f"incomplete download {got}/{total}")
                self.updateReady.emit(str(dest))
            except Exception as e:
                try:
                    dest.unlink()
                except Exception:
                    pass
                self.updateFailed.emit(str(e))
        threading.Thread(target=work, daemon=True, name="upd-dl").start()

    def _on_update_progress(self, pct):
        dlg = getattr(self, "_update_dlg", None)
        if dlg is not None:
            dlg.setValue(pct)

    def _close_update_dlg(self):
        dlg = getattr(self, "_update_dlg", None)
        self._update_dlg = None
        if dlg is not None:
            try:
                dlg.close()
                dlg.deleteLater()
            except Exception:
                pass

    def _on_update_failed(self, err):
        self._close_update_dlg()
        self._update_busy = False
        if "cancelled" in err:
            ghost_log("update download cancelled")
            self._emit_event("update", bubble="那就先不更新啦~")
            return
        ghost_log(f"update download failed: {err}")
        post_notification("Claude Pet", "更新下载失败,可到 GitHub Releases 手动下载", sound=False)

    def _on_update_ready(self, dmg):
        """更新包就绪:写好安装脚本(等本进程退出→挂载→换包→去隔离→重启),交棒后退出。"""
        self._close_update_dlg()
        updates = USER_MODELS_DIR.parent / "updates"
        script = updates / "install.zsh"
        log = updates / "install.log"
        script.write_text(f'''#!/bin/zsh
exec >>"{log}" 2>&1
echo "== $(date) installing {Path(dmg).name}"
while kill -0 {os.getpid()} 2>/dev/null; do sleep 0.3; done
MNT=$(hdiutil attach -nobrowse -readonly "{dmg}" | awk -F'\\t' '/\\/Volumes\\//{{print $NF; exit}}')
if [ ! -d "$MNT/Claude Pet.app" ]; then
  echo "mount/app missing (MNT=$MNT)"; open "{UPDATE_PAGE}"; exit 1
fi
rm -rf "/Applications/Claude Pet.app"
ditto "$MNT/Claude Pet.app" "/Applications/Claude Pet.app"
xattr -cr "/Applications/Claude Pet.app" || true
hdiutil detach "$MNT" -quiet || true
rm -f "{dmg}"
echo "== done, relaunching"
open "/Applications/Claude Pet.app"
''')
        os.chmod(script, 0o755)
        ghost_log(f"update handing over to installer: {script}")
        subprocess.Popen(["/bin/zsh", str(script)], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._save_pet()
        QGuiApplication.instance().quit()

    def _hard_reset_window(self):
        """核弹级清除:web 层熄灭 → 原生 NSWindow 销毁重建 → 冷启动。
        任何窗口级残留(阴影快照/泄漏图层/陈旧后备缓冲)都活不过它。"""
        w = self._win
        if w is None:
            return
        ghost_log("hard reset: hibernate + native destroy + cold start")
        self.hibernateReq.emit()
        w.setVisible(False)

        def _reborn():
            try:
                w.destroy()
            except Exception as e:
                ghost_log(f"hard reset destroy failed: {e}")
            w.setVisible(True)
            apply_mac_overlay(w)
            invalidate_shadow(w)
            self._pong = time.time()
            self._last_frame = time.time()
            self.wakeupReq.emit()
            ghost_log("hard reset done")
        QTimer.singleShot(300, _reborn)

    @Slot()
    def configWindows(self):
        """面板/菜单显示时由 QML 调:给所有窗口(含刚显示的工具窗口)套悬浮属性 + becomesKeyOnlyIfNeeded。
        启动时这俩还没实例化、被漏配了,所以每次显示补一遍(apply_mac_overlay 幂等)。"""
        for w in QGuiApplication.allWindows():
            apply_mac_overlay(w)

    @Slot(str, str)
    def loadHistory(self, provider, path):
        entries = read_jsonl(Path(path), tail=HISTORY_BYTES)
        msgs = []
        if provider == "codex":
            for e in entries:
                outer = e.get("type")
                payload = e.get("payload") or {}
                inner = payload.get("type", "")
                if outer == "event_msg" and inner in ("user_message", "agent_message"):
                    txt = str(payload.get("message") or "").strip()
                    if not txt or (inner == "user_message" and META_PAT.search(txt)):
                        continue
                    msgs.append({
                        "role": "me" if inner == "user_message" else "codex",
                        "text": txt, "tools": [],
                    })
                elif (outer == "response_item"
                      and inner in ("function_call", "custom_tool_call", "local_shell_call")):
                    label = str(payload.get("name") or inner)
                    if (msgs and msgs[-1]["role"] == "codex"
                            and label not in msgs[-1]["tools"]
                            and len(msgs[-1]["tools"]) < 6):
                        msgs[-1]["tools"].append(label)
            self.historyReady.emit(json.dumps(msgs[-80:], ensure_ascii=False))
            return

        for e in entries:
            if e.get("isSidechain"):
                continue
            t = e.get("type")
            msg = e.get("message") or {}
            if t == "assistant":
                txt = block_text(msg)
                tools = [tool_label(b) for b in tool_uses(msg)]
                if txt or tools:
                    msgs.append({"role": "claude", "text": txt, "tools": tools})
            elif t == "user":
                if has_tool_result(msg):
                    continue
                txt = block_text(msg)
                if txt and not META_PAT.search(txt):
                    msgs.append({"role": "me", "text": txt, "tools": []})
        self.historyReady.emit(json.dumps(msgs[-80:], ensure_ascii=False))

    @Slot(str, str, str, bool)
    def sendMessage(self, session_id, cwd, text, accept_edits):
        if self._proc is not None:
            self.chatFailed.emit("上一条还在处理中")
            return
        if not self._claude:
            self.chatFailed.emit("没找到 claude 命令,请确认已安装 Claude Code")
            return
        args = ["-p", text, "--resume", session_id,
                "--output-format", "stream-json", "--verbose"]
        if accept_edits:
            args += ["--permission-mode", "acceptEdits"]
        proc = QProcess(self)
        proc.setWorkingDirectory(cwd if os.path.isdir(cwd) else str(Path.home()))
        proc.readyReadStandardOutput.connect(self._on_stdout)
        proc.readyReadStandardError.connect(self._on_stderr)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_proc_error)
        self._buf = b""
        self._stderr = b""
        self._result_line = ""
        self._proc = proc
        proc.start(self._claude, args)
        self.busyChanged.emit()

    def _on_stdout(self):
        if not self._proc:
            return
        self._buf += bytes(self._proc.readAllStandardOutput())
        while b"\n" in self._buf:
            line, self._buf = self._buf.split(b"\n", 1)
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except Exception:
                continue
            text = line.decode("utf-8", "replace")
            if e.get("type") == "result":
                self._result_line = text
            self.chatReply.emit(text)

    def _on_stderr(self):
        if self._proc:
            self._stderr += bytes(self._proc.readAllStandardError())

    def _on_proc_error(self, err):
        # QProcess.FailedToStart 时 finished 不会触发,必须在这清状态,否则 busy 永久卡死、续聊全废
        if err != QProcess.ProcessError.FailedToStart or self._proc is None:
            return
        proc = self._proc
        self._proc = None
        proc.deleteLater()
        self.busyChanged.emit()
        self.chatFailed.emit("无法启动 claude(路径可能已失效,试试重启宠物)")

    def _on_finished(self, code, _status):
        result = self._result_line
        err = self._stderr.decode("utf-8", "replace").strip()
        proc = self._proc
        self._proc = None
        if proc:
            proc.deleteLater()
        self.busyChanged.emit()
        if not result and code != 0:
            self.chatFailed.emit(err[-400:] if err else f"claude 退出码 {code}")
        else:
            self.chatDone.emit(result or "{}")
        self.refresh()

    @Slot()
    def stopChat(self):
        if self._proc:
            self._proc.terminate()

    @Slot(str, str, str)
    def openTerminal(self, provider, cwd, session_id):
        cmd = terminal_resume_command(provider, cwd, session_id,
                                      self._claude, self._codex)
        osa = 'tell application "Terminal"\nactivate\ndo script "{}"\nend tell'.format(
            cmd.replace("\\", "\\\\").replace('"', '\\"'))
        subprocess.Popen(["osascript", "-e", osa])

    @Slot(str, str, str, str, str, str)
    def openSession(self, provider, channel, cwd, workspace_cwd,
                    session_id, channel_session_id):
        """按会话来源跳回精确页面；旧版 App 缺少映射时只激活对应客户端。"""
        if channel == "terminal":
            self.openTerminal(provider, cwd, session_id)
            return
        target_id = channel_session_id or (session_id if provider == "codex" else "")
        url = session_open_url(provider, channel, target_id)
        try:
            if channel == "vscode" and url:
                # VS Code 的 URI handler 总把深链交给当前活动窗口。先按工作空间路径
                # 聚焦原窗口，再发会话 URI，避免 A 工作空间的会话落进 B 窗口。
                workspace_cmd = vscode_workspace_command(workspace_cwd)
                if workspace_cmd:
                    subprocess.Popen(workspace_cmd, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
                    QTimer.singleShot(900, lambda target=url: subprocess.Popen(
                        ["open", target], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL))
                else:
                    subprocess.Popen(["open", url], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
            elif url:
                subprocess.Popen(["open", url], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
            elif channel == "app":
                app_name = "Claude" if provider == "claude" else "ChatGPT"
                subprocess.Popen(["open", "-a", app_name], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
        except OSError as exc:
            ghost_log(f"open session failed {provider}/{channel}: {exc}")


def position_pet(win, settings):
    """放到上次保存的位置;没有或已不在任何屏幕上,则放到鼠标所在屏幕的右下角。"""
    try:
        sx = int(settings.value("pet/x", -10**6))
        sy = int(settings.value("pet/y", -10**6))
    except (TypeError, ValueError):
        sx = sy = -10**6
    if sx > -10**6:
        cx, cy = sx + win.width() // 2, sy + 20
        for s in QGuiApplication.screens():
            if s.geometry().contains(cx, cy):
                win.setPosition(sx, sy)
                return
    screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    g = screen.availableGeometry()
    win.setPosition(g.right() - win.width() - 28, g.bottom() - win.height() - 60)


def apply_mac_overlay(win):
    """悬浮件窗口:所有空间可见、压过全屏 App、不受 Mission Control 影响。"""
    if QGuiApplication.platformName() != "cocoa":
        return
    try:
        from ctypes import c_void_p
        import objc
        view = objc.objc_object(c_void_p=c_void_p(int(win.winId())))
        nswin = view.window()
        if nswin is None:
            return
        # CanJoinAllSpaces | Stationary | FullScreenAuxiliary。
        # macOS 15 起 CanJoinAllSpaces 与 MoveToActiveSpace(1<<1,Qt 给工具窗口默认带上)
        # 互斥,直接 OR 会抛 NSInternalInconsistencyException,导致整段悬浮配置被跳过
        # (面板恢复抢焦点 → 宠物失活 → 白影复发)。先清掉 MoveToActiveSpace 再加,
        # 且层级/键窗属性各自独立设置,一步失败不拖累其余。
        behavior = (int(nswin.collectionBehavior()) & ~(1 << 1)) \
            | (1 << 0) | (1 << 4) | (1 << 8)
        try:
            nswin.setCollectionBehavior_(behavior)
        except Exception as e:
            ghost_log(f"overlay behavior failed: {e}")
        try:
            nswin.setLevel_(25)  # NSStatusWindowLevel:高于全屏 App 的普通层
        except Exception as e:
            ghost_log(f"overlay level failed: {e}")
        # Qt.Tool 面板/菜单 = NSPanel:点按钮不抢焦点、只点文本框才变 key。诊断:记录是否真成了 NSPanel。
        ok_panel = False
        try:
            nswin.setBecomesKeyOnlyIfNeeded_(True)
            ok_panel = True
        except Exception:
            pass
        try:
            nswin.setHidesOnDeactivate_(False)   # 工具窗口默认切到别 app 会自动藏,关掉这毛病
        except Exception:
            pass
        # 宠物窗禁用 NSWindow 阴影(白影本体):透明无边框窗口的阴影快照由 WindowServer
        # 缓存且不会自动失效(rdar://27121204),锁屏前的白模帧会以白影贴在活内容后。
        # QML 侧有 NoDropShadowWindowHint,这里是原生兜底(窗口重建/flag 丢失都罩住)
        no_shadow = ""
        if win.title() == "Claude Pet":
            try:
                nswin.setHasShadow_(False)
                no_shadow = " hasShadow=NO"
            except Exception as e:
                ghost_log(f"setHasShadow failed: {e}")
        try:
            with open(GHOST_LOG, "a") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} overlay '{win.title()}' "
                        f"class={nswin.className()} keyOnlyIfNeeded={ok_panel}{no_shadow}\n")
        except Exception:
            pass
    except Exception as e:
        print(f"overlay 设置失败(无碍运行): {e}", file=sys.stderr)


def _nswindow_of(win):
    """QWindow → NSWindow(平台窗口不存在时返回 None)。"""
    try:
        from ctypes import c_void_p
        import objc
        wid = int(win.winId())
        if not wid:
            return None
        return objc.objc_object(c_void_p=c_void_p(wid)).window()
    except Exception:
        return None


def invalidate_shadow(win):
    """强制 WindowServer 丢弃本窗口缓存的阴影快照(白影一键失效)。
    Electron 为同一缺陷专门开了 invalidateShadow() API,这里等价。"""
    if QGuiApplication.platformName() != "cocoa":
        return
    try:
        nswin = _nswindow_of(win)
        if nswin is not None:
            nswin.invalidateShadow()
            ghost_log("invalidateShadow ok")
    except Exception as e:
        ghost_log(f"invalidateShadow failed: {e}")


def hide_dock_icon():
    """accessory 模式:无 Dock 图标,点击宠物不会触发空间切换。"""
    if QGuiApplication.platformName() != "cocoa":
        return
    try:
        from AppKit import NSApplication
        NSApplication.sharedApplication().setActivationPolicy_(1)  # Accessory
    except Exception as e:
        print(f"accessory 设置失败(无碍运行): {e}", file=sys.stderr)


# 锁文件放稳定目录:$TMPDIR 会被 macOS 定期清理(3 天),宠物挂机久了锁没了,
# 下次启动杀不掉旧实例 → 双实例透明窗口叠在一起 = 各种"白影"
LOCK_FILE = USER_MODELS_DIR.parent / "pet.pid"
_LEGACY_LOCK = Path(tempfile.gettempdir()) / "claude-pet.pid"


def kill_previous_instance():
    """只允许一只宠物在桌面上:启动时杀掉已有实例。
    两个实例各记各的模型、窗口透明叠在一起,会看到"前一个模型的白色残影"。"""
    old = 0
    for lf in (LOCK_FILE, _LEGACY_LOCK):    # 兼容老版本写在 $TMPDIR 的锁
        try:
            old = int(lf.read_text().strip())
            if old:
                break
        except (OSError, ValueError):
            continue
    if old and old != os.getpid():
        try:  # 确认这个 PID 确实是本宠物(防 PID 复用误杀);兼容直跑(pet.py)与打包(Claude Pet)
            r = subprocess.run(["ps", "-p", str(old), "-o", "command="],
                               capture_output=True, text=True, timeout=3)
            if "pet.py" in r.stdout or "Claude Pet" in r.stdout:
                os.kill(old, signal.SIGTERM)
                for _ in range(20):           # 等它退干净再继续
                    time.sleep(0.05)
                    try:
                        os.kill(old, 0)
                    except OSError:
                        break
        except (OSError, subprocess.SubprocessError):
            pass
    for lf in (LOCK_FILE, _LEGACY_LOCK):    # 两处都写:老版本启动时也能看见我们
        try:
            lf.parent.mkdir(parents=True, exist_ok=True)
            lf.write_text(str(os.getpid()))
        except OSError:
            pass


def main():
    if "--dump" in sys.argv:
        sessions, summary = build_payload({})
        print(json.dumps({"summary": summary, "sessions": sessions},
                         ensure_ascii=False, indent=1))
        return 0
    if "--notifytest" in sys.argv:   # 只发一条测试通知就退出,不碰正在跑的宠物(在 guard 之前)
        post_notification("🐾 Claude Pet · 测试通知",
                          "看到这条就说明系统通知通道是通的 ✅", sound=True)
        time.sleep(0.5)              # 等 osascript 把通知投递出去再退出
        return 0
    kill_previous_instance()
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    if HAS_WEBENGINE:
        # --allow-file-access-from-files: file:// 页面加载 ES module(three.js)
        # 三个 disable-background*:透明悬浮窗会被 Chromium 判定为"被遮挡/后台"而把
        # rAF 降到 ~6fps,动画整体慢放 0.3 倍,必须关掉这些节流。
        # --disable-gpu-compositing:改用软件合成(WebGL 仍走 GPU,只是合成回读到内存)。
        # 白影(失活/锁屏后旧 GPU 表面残留成白色)整类问题的釜底抽薪:没有委托 GPU 表面
        # 就没有表面可残留。窗口只有 180x215,实测稳态总 CPU 约 +7%,动画帧率不受影响
        # (酷刑测试 36 帧窗口隔离采样,A/B 均无伪影)。想换回 GPU 合成:CLAUDE_PET_GPU=1
        flags = ("--allow-file-access-from-files "
                 "--disable-backgrounding-occluded-windows "
                 "--disable-renderer-backgrounding "
                 "--disable-background-timer-throttling")
        if os.environ.get("CLAUDE_PET_GPU") != "1":
            flags += " --disable-gpu-compositing"
        os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", flags)
        QtWebEngineQuick.initialize()  # 必须在 QGuiApplication 之前
    app = QApplication(sys.argv)   # QApplication(非 QGuiApplication):菜单栏托盘需要 QtWidgets
    app.setApplicationName("Claude Pet")
    app.setOrganizationName("claude-pet")
    app.setQuitOnLastWindowClosed(False)
    pet = PetApp()
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("petApp", pet)
    engine.load(QUrl.fromLocalFile(str(resource_dir() / "qml" / "Main.qml")))
    if not engine.rootObjects():
        print("QML 加载失败", file=sys.stderr)
        return 1
    win = engine.rootObjects()[0]
    hide_dock_icon()
    position_pet(win, pet._settings)
    pet.attach_window(win)
    app.aboutToQuit.connect(pet._save_pet)

    # ── 菜单栏(状态栏)托盘图标 + 显示/隐藏 + 退出
    # 刘海屏 MacBook 菜单栏放不下时图标会被系统直接挤掉(用户反馈"看不到猫咪图标"),
    # 所以核心操作(退出/大小/形象)都在宠物右键菜单里有份,托盘只是快捷方式
    if not QSystemTrayIcon.isSystemTrayAvailable():
        ghost_log("system tray unavailable")
    tray_icon = QIcon(str(resource_dir() / "web" / "assets" / "tray-cat.png"))
    if tray_icon.isNull():
        ghost_log("tray icon png failed to load, fallback to text icon")
        from PySide6.QtCore import Qt as _Qt
        from PySide6.QtGui import QFont, QPainter, QPixmap
        pm = QPixmap(36, 36)
        pm.fill(_Qt.transparent)
        p = QPainter(pm)
        p.setFont(QFont("Apple Color Emoji", 26))
        p.drawText(pm.rect(), _Qt.AlignCenter, "🐱")
        p.end()
        tray_icon = QIcon(pm)
    tray_icon.setIsMask(True)   # macOS template 图:自动适配深/浅色菜单栏
    tray = QSystemTrayIcon(tray_icon, app)
    tray.setToolTip("Claude Pet")
    tray_menu = QMenu()
    act_show = QAction("显示 / 隐藏宠物", tray_menu)
    act_show.triggered.connect(lambda: win.setVisible(not win.isVisible()))
    tray_menu.addAction(act_show)
    act_notify = QAction("🔔 需要我时通知", tray_menu)
    act_notify.setCheckable(True)
    act_notify.setChecked(pet._notify_enabled)
    act_notify.toggled.connect(pet.setNotifyEnabled)
    tray_menu.addAction(act_notify)
    act_ghost = QAction("🧹 清除白影", tray_menu)
    act_ghost.triggered.connect(pet.clearGhost)
    tray_menu.addAction(act_ghost)
    act_detect = QAction("🔍 检测白影", tray_menu)
    act_detect.triggered.connect(pet.detectGhost)
    tray_menu.addAction(act_detect)
    act_update = QAction("⬆️ 检查更新", tray_menu)
    act_update.triggered.connect(pet.checkUpdateManual)
    tray_menu.addAction(act_update)
    tray_menu.addSeparator()
    act_quit = QAction("退出宠物", tray_menu)
    act_quit.triggered.connect(app.quit)
    tray_menu.addAction(act_quit)
    tray.setContextMenu(tray_menu)
    tray.show()
    pet._tray, pet._tray_menu = tray, tray_menu   # 持引用,防 GC
    for w in QGuiApplication.allWindows():
        apply_mac_overlay(w)
        # 窗口重新显示时层级可能被 Qt 重置,重新套一遍(幂等)
        w.visibleChanged.connect(lambda _v, w=w: apply_mac_overlay(w))
    if "--smoke" in sys.argv:
        QTimer.singleShot(3000, app.quit)
    if "--probe" in sys.argv:  # 临时诊断:窗口几何/可见性心跳
        win = engine.rootObjects()[0]
        probe = QTimer(win)
        probe.setInterval(2000)
        probe.timeout.connect(lambda: print(
            f"[probe] vis={win.isVisible()} visibility={win.visibility()} "
            f"pos=({win.x()},{win.y()}) {win.width()}x{win.height()} "
            f"opacity={win.opacity()}", flush=True))
        probe.start()
        QTimer.singleShot(15000, app.quit)
    if "--ghosttest" in sys.argv:  # 复现残影:长时间隐藏(让 macOS 释放 GPU 表面)→显示
        QTimer.singleShot(5000, lambda: (win.setVisible(False), print("[ghost] hidden", flush=True)))
        QTimer.singleShot(20000, lambda: (win.setVisible(True), print("[ghost] shown", flush=True)))
        QTimer.singleShot(40000, app.quit)
    if "--locktest" in sys.argv:
        # 一键复现历史白影的完整触发序列(不用真锁屏):
        # 杀渲染进程(睡眠死法) → 锁屏冬眠 → 解锁冷启 → 中途乱入 surfaceStale(轮询碰撞)
        # → 像素级白影检测。PASS 条件:检测干净 + 窗口可见 + 宽度没漂移。
        _lt = {"fail": False}

        def _lt_kill_renderer():
            import subprocess
            pids = subprocess.run(["pgrep", "-f", "QtWebEngineProcess.*--type=renderer"],
                                  capture_output=True, text=True).stdout.split()
            n = 0
            for p in pids:
                cmd = subprocess.run(["ps", "-o", "command=", "-p", p],
                                     capture_output=True, text=True).stdout
                if sys.prefix in cmd:      # 只杀本进程(.venv)的渲染进程,别误伤已安装的 app
                    os.kill(int(p), 9)
                    n += 1
            print(f"[locktest] killed {n} renderer(s)", flush=True)

        def _lt_check(tag):
            ghost = pet._detect_ghost(f"locktest-{tag}")
            vis, wd = win.isVisible(), win.width()
            ok = (not ghost) and vis and wd == round(180 * pet._pet_scale)
            if not ok:
                _lt["fail"] = True
            print(f"[locktest] {tag}: ghost={ghost} visible={vis} width={wd} "
                  f"{'OK' if ok else 'FAIL'}", flush=True)

        def _lt_done():
            print(f"[locktest] {'FAIL' if _lt['fail'] else 'PASS'}", flush=True)
            app.exit(1 if _lt["fail"] else 0)
        QTimer.singleShot(5000, lambda: _lt_check("baseline"))
        QTimer.singleShot(7000, _lt_kill_renderer)          # 崩溃自愈 + firstFrame 归属测试
        QTimer.singleShot(12000, lambda: pet._do_lock_hide("locktest"))
        QTimer.singleShot(16000, lambda: pet._do_unlock_show("locktest"))
        QTimer.singleShot(17800, pet.surfaceStale.emit)     # 模拟轮询在冷启中途乱入
        QTimer.singleShot(26000, lambda: _lt_check("post-unlock"))
        QTimer.singleShot(28000, _lt_done)
    if "--updatetest" in sys.argv:
        # 自动更新端到端:把自己伪装成 0.0.1 → 手动检查 → 弹框(人点「立即更新」)→
        # 下载最新 Release DMG → 退出交棒安装脚本 → 换包重启。源码运行也放行安装
        globals()["APP_VERSION"] = "0.0.1"
        pet._update_allow_source = True
        print("[updatetest] spoofed version 0.0.1, checking…", flush=True)
        QTimer.singleShot(2000, pet.checkUpdateManual)
    if "--updateauto" in sys.argv:
        # 同上但跳过弹框直接下载安装(无人值守回归):打印进度,装完自动重启新包
        globals()["APP_VERSION"] = "0.0.1"
        pet._update_allow_source = True
        pet.updateFound.disconnect(pet._on_update_found)
        pet.updateFound.connect(lambda tag, notes, url, size: (
            print(f"[updateauto] found {tag}, downloading {size >> 20}MB…", flush=True),
            pet._start_update_download(tag, url, size)))
        pet.updateProgress.connect(lambda p: p % 20 == 0 and print(f"[updateauto] {p}%", flush=True))
        pet.updateFailed.connect(lambda e: (print(f"[updateauto] FAIL {e}", flush=True), app.exit(1)))
        pet.updateReady.connect(lambda d: print(f"[updateauto] ready {d}, handing over", flush=True))
        QTimer.singleShot(2000, lambda: pet._check_update(True))
    if "--scaletest" in sys.argv:  # 大小调节端到端:setPetScale → 窗口按脚底锚点缩放
        def _sc_check(expect_s):
            w, e = win.width(), round(180 * expect_s)
            print(f"[scaletest] scale={expect_s} width={w} expect={e} "
                  f"{'OK' if w == e else 'FAIL'}", flush=True)
            if w != e:
                app.exit(1)
        QTimer.singleShot(3000, lambda: pet.setPetScale(1.5))
        QTimer.singleShot(4000, lambda: _sc_check(1.5))
        QTimer.singleShot(5000, lambda: pet.setPetScale(1.0))
        QTimer.singleShot(6000, lambda: _sc_check(1.0))
        QTimer.singleShot(7000, app.quit)
    if "--yawscan" in sys.argv:  # 扫泰迪四个朝向找正脸
        k = "user_1324c848"
        QTimer.singleShot(2000, lambda: pet.setSpecies(k))
        for i in range(1, 4):
            QTimer.singleShot(6000 + i * 5000, lambda: (pet.rotateModel(k, 1), print("[yaw] +90", flush=True)))
        QTimer.singleShot(30000, app.quit)
    if "--shots" in sys.argv:  # README 截图助手:2.5s 开会话面板 → 7s 换开菜单+槽位编辑器 → 14s 退出
        from PySide6.QtCore import QMetaObject
        root = engine.rootObjects()[0]
        panelw = root.findChild(QObject, "panelWin")
        menuw = root.findChild(QObject, "petMenuWin")
        QTimer.singleShot(2500, lambda: QMetaObject.invokeMethod(panelw, "toggle"))

        def _open_slots():
            QMetaObject.invokeMethod(panelw, "toggle")
            QMetaObject.invokeMethod(menuw, "toggle")
            sp = root.findChild(QObject, "slotPop")
            key = next((k for k, m in pet._user_models.items()
                        if m.get("type") == "anim" and m.get("slots")), "")
            if sp is not None and key:
                sp.setProperty("targetKey", key)
                sp.setProperty("visible", True)
        QTimer.singleShot(7000, _open_slots)
        QTimer.singleShot(14000, app.quit)
    if "--stockdemo" in sys.argv:  # 推广实录编舞:白狗日常表演 → 现场导入柯基视频变身;打 [mark] 供后期对时间轴
        idx = sys.argv.index("--stockdemo")
        corgi = sys.argv[idx + 1]           # 柯基素材 mp4 路径
        pet._wander_enabled = False          # 走位全由编舞控制
        anim_st = {"target": None, "dir": 1}
        tick = QTimer(win)
        tick.setInterval(33)

        def _tick_walk():
            if anim_st["target"] is None:
                return
            d_ = anim_st["dir"]
            nx = win.x() + 3 * d_
            done = (d_ > 0 and nx >= anim_st["target"]) or (d_ < 0 and nx <= anim_st["target"])
            win.setX(anim_st["target"] if done else nx)
            if done:
                anim_st["target"] = None
                pet.walkChanged.emit(False, d_)
        tick.timeout.connect(_tick_walk)
        tick.start()

        def walk_to(dx):
            tx = win.x() + dx
            anim_st["dir"] = 1 if dx > 0 else -1
            anim_st["target"] = tx
            pet.walkChanged.emit(True, anim_st["dir"])

        def mark(name):
            print(f"[mark] {time.time():.2f} {name}", flush=True)

        WHITE_DOG = "anim_f0bba12a"          # 用户的白狗(六槽齐全)
        holder = {}

        def act(t, name, fn):
            def run():
                mark(name)
                fn()
            QTimer.singleShot(t, run)
        act(2000, "ready", lambda: (pet._pet.__setitem__("asleep", False),
                                    pet.setSpecies(WHITE_DOG)))
        act(5000, "walk-right", lambda: walk_to(260))
        act(11000, "feed", lambda: pet.feedPet("fish"))
        act(17000, "walk-left", lambda: walk_to(-260))
        act(23000, "sleep", pet.toggleSleep)
        act(29000, "wake", pet.toggleSleep)

        def import_corgi():
            k = pet.createAnimPet()
            holder["k"] = k
            pet.importSlotAnim(k, "idle", corgi)
            pet.importSlotAnim(k, "walk", corgi)

        act(32000, "corgi-import", import_corgi)

        def poll_corgi():                    # 抠图队列空了 → 柯基上场走两步
            if pet._matte_running or pet._matte_queue:
                QTimer.singleShot(800, poll_corgi)
                return
            mark("corgi-live")
            QTimer.singleShot(2500, lambda: (mark("corgi-walk"), walk_to(240)))
            QTimer.singleShot(9000, lambda: mark("end"))
        QTimer.singleShot(35000, poll_corgi)
    if "--revivetest" in sys.argv:  # 白闪检测:循环开关菜单(每次关闭触发 reviveHard),外部高速连拍
        from PySide6.QtCore import QMetaObject
        menu2 = engine.rootObjects()[0].findChild(QObject, "petMenuWin")
        for i in range(8):
            QTimer.singleShot(6000 + i * 3000, lambda: QMetaObject.invokeMethod(menu2, "toggle"))
            QTimer.singleShot(7200 + i * 3000, lambda: QMetaObject.invokeMethod(menu2, "toggle"))
        QTimer.singleShot(32000, app.quit)
    if "--torture" in sys.argv:  # 白影酷刑测试:穷举触发路径,外部脚本按时间轴截屏比对
        from PySide6.QtCore import QMetaObject
        from AppKit import NSApplication
        root = engine.rootObjects()[0]
        menu = root.findChild(QObject, "petMenuWin")
        panelw = root.findChild(QObject, "panelWin")
        nsapp = NSApplication.sharedApplication()

        def step(ms, name, fn):
            def run():
                print(f"[torture] {ms/1000:.1f}s {name}", flush=True)
                fn()
            QTimer.singleShot(ms, run)
        tgl = lambda w: (lambda: QMetaObject.invokeMethod(w, "toggle"))
        act = lambda: nsapp.activateIgnoringOtherApps_(True)
        deact = lambda: nsapp.deactivate()
        step(6000, "baseline", lambda: None)
        for i in range(3):                       # 菜单开/关 ×3
            step(8000 + i * 2400, f"menu-open{i}", tgl(menu))
            step(9200 + i * 2400, f"menu-close{i}", tgl(menu))
        for i in range(2):                       # 面板开/关 ×2
            step(16000 + i * 3000, f"panel-open{i}", tgl(panelw))
            step(17500 + i * 3000, f"panel-close{i}", tgl(panelw))
        for i in range(3):                       # App 激活/失活 ×3
            step(22000 + i * 3000, f"activate{i}", act)
            step(23500 + i * 3000, f"deactivate{i}", deact)
        step(31000, "hide", lambda: win.setVisible(False))
        step(33000, "show", lambda: win.setVisible(True))
        step(36000, "hide2", lambda: win.setVisible(False))
        step(38000, "show2", lambda: win.setVisible(True))
        step(41000, "clearGhost", pet.clearGhost)
        step(44000, "clearGhost2", pet.clearGhost)
        # 用户实际场景:面板开着 → App 激活 → 点别处失活 → 挂几秒 → 关面板
        step(47000, "panel-open-user", tgl(panelw))
        step(48500, "activate-user", act)
        step(50000, "deactivate-user", deact)
        step(54000, "panel-close-user", tgl(panelw))
        step(58000, "end", lambda: None)
        QTimer.singleShot(60000, app.quit)
    if "--deacttest" in sys.argv:  # 复现"面板开着时点别处 → App 失活 → 白影":4s 开菜单,6s 激活自己,外部脚本 8s 激活别的 App
        from PySide6.QtCore import QMetaObject
        menu = engine.rootObjects()[0].findChild(QObject, "petMenuWin")
        if menu is not None:
            QTimer.singleShot(4000, lambda: QMetaObject.invokeMethod(menu, "toggle"))

        def _activate_self():
            try:
                from AppKit import NSApplication
                NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
                print("[deact] self activated", flush=True)
            except Exception as e:
                print(f"[deact] activate failed: {e}", flush=True)
        QTimer.singleShot(6000, _activate_self)
        QTimer.singleShot(30000, app.quit)
    if "--animdemo" in sys.argv:  # 动画宠物全链路冒烟:创建→逐槽导入→喂食→遛弯,结束自动清理
        idx = sys.argv.index("--animdemo")
        assets = sys.argv[idx + 1:idx + 4]   # idle / walk / eat 素材路径
        holder = {}

        def mk():
            pet._pet["asleep"] = False       # 睡着不遛弯,测试要确定性
            holder["k"] = pet.createAnimPet()
            for slot, a in zip(["idle", "walk", "eat"], assets):
                pet.importSlotAnim(holder["k"], slot, a)
            print(f"[animdemo] created {holder['k']} slots={assets}", flush=True)
        QTimer.singleShot(2500, mk)
        QTimer.singleShot(12000, lambda: pet.feedPet("fish"))
        # 同扩展名重传回归:用第 3 个素材覆盖 idle 槽,JS 必须检测到变化并热重载
        if len(assets) >= 3:
            QTimer.singleShot(
                18000, lambda: (pet.importSlotAnim(holder.get("k", ""), "idle", assets[2]),
                                print("[animdemo] re-imported idle (same ext)", flush=True)))

        def cleanup():
            if holder.get("k"):
                thumb = USER_MODELS_DIR / (holder["k"] + ".png")
                if thumb.is_file():          # 留个缩略图快照,验证抠图效果用
                    shutil.copyfile(thumb, Path(tempfile.gettempdir()) / "animdemo-thumb.png")
                    print(f"[animdemo] thumb -> {tempfile.gettempdir()}/animdemo-thumb.png", flush=True)
                pet.deleteModel(holder["k"])
                print("[animdemo] cleaned up", flush=True)
            app.quit()
        QTimer.singleShot(40000, cleanup)
    if "--menu" in sys.argv:  # 直接弹喂养菜单(调试/截图),60s 后退出
        from PySide6.QtCore import QMetaObject
        menu = engine.rootObjects()[0].findChild(QObject, "petMenuWin")
        if menu is not None:
            QTimer.singleShot(1200, lambda: QMetaObject.invokeMethod(menu, "toggle"))
        QTimer.singleShot(60000, app.quit)
    if "--demo" in sys.argv:  # 自动互动一轮,方便录屏/截图验证
        from PySide6.QtCore import QMetaObject
        QTimer.singleShot(3000, lambda: pet.feedPet("fish"))
        QTimer.singleShot(7000, pet.strokePet)
        QTimer.singleShot(10000, pet.playPet)
        QTimer.singleShot(14500, pet.toggleSleep)
        QTimer.singleShot(17000, pet.toggleSleep)
        menu = engine.rootObjects()[0].findChild(QObject, "petMenuWin")
        if menu is not None:
            QTimer.singleShot(18000, lambda: QMetaObject.invokeMethod(menu, "toggle"))
        QTimer.singleShot(21000, app.quit)
    rc = app.exec()
    del engine  # 引擎先于 petApp 销毁,避免析构期 QML 绑定访问空对象
    return rc


if __name__ == "__main__":
    sys.exit(main())
