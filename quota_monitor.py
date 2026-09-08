"""Read quota failures and persist original-page wakeups. No model calls here."""
import hashlib
import json
import re
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

RATE_ERROR = re.compile(
    r"(?:you(?:'|’)ve hit your (?:session|usage|weekly) limit|usage limit reached|"
    r"rate[_ -]limit|usage_limit_reached|额度(?:已用完|耗尽)|达到.*使用上限)", re.I)
PROMPT = "继续上一轮因额度限制中断的已授权任务。先检查已完成部分，避免重复执行；需要用户信息或授权时停下说明。"
MARKER = "[Claude Pet wake:"
TARGET_FIELDS = ("provider", "id", "sessionKey", "channel", "channelSessionId", "channelExact",
                 "workspaceCwd", "cwd", "path", "title", "project", "channelName", "model")
LABELS = {"waiting_quota": "等待额度恢复", "waiting_page": "等待原页面", "sending": "正在唤醒",
          "sent": "已发送，等待原会话回执", "running": "原会话已继续", "watching": "继续监控",
          "uncertain": "发送结果待核对", "paused": "本会话已暂停", "needs_user": "需要处理"}


def text_content(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(str(v.get("text", "")) for v in value if isinstance(v, dict)
                         and v.get("type") in ("text", "input_text", "output_text"))
    return ""


def timestamp(value, fallback):
    if isinstance(value, (int, float)):
        return float(value / 1000 if value > 1e12 else value)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return fallback


def reset_time(message, anchor, info=None):
    """Resolve wall-clock resets relative to the error date, never today's date."""
    info = info or {}
    for key in ("resetsAt", "resets_at", "reset_at"):
        if isinstance(info.get(key), (int, float)) and info[key] > 0:
            return timestamp(info[key], anchor)
    match = re.search(r"resets?\s+(?:(today|tomorrow)\s+)?(?:at\s+)?"
                      r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*\(([^)]+)\)", message, re.I)
    if match:
        day, hour, minute, meridiem, zone = match.groups()
        try:
            local = datetime.fromtimestamp(anchor, ZoneInfo(zone))
            h = int(hour)
            if meridiem:
                h = h % 12 + (12 if meridiem.lower() == "pm" else 0)
            result = local.replace(hour=h, minute=int(minute or 0), second=0, microsecond=0)
            if (day or "").lower() == "tomorrow" or result.timestamp() < anchor - 60:
                result += timedelta(days=1)
            return result.timestamp()
        except (ValueError, KeyError):
            pass
    duration = re.search(r"(?:try again|resets?)\s+in\s+(?:(\d+)\s*h(?:ours?)?)?\s*"
                         r"(?:(\d+)\s*m(?:inutes?)?)?", message, re.I)
    if duration and any(duration.groups()):
        return anchor + int(duration[1] or 0) * 3600 + int(duration[2] or 0) * 60
    return None


def read_snapshot(path, provider):
    """Only genuine error records count; quoted limits in user/tool text do not."""
    p = Path(path)
    try:
        stat = p.stat()
        with p.open("rb") as f:
            start = max(0, stat.st_size - 1024 * 1024)
            f.seek(start)
            if start:
                f.readline()
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    blocked, latest_user, revision, markers = None, "", "", []
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("isSidechain"):
            continue
        kind = e.get("type")
        payload = e.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        msg = e.get("message") or {}
        if not isinstance(msg, dict):
            msg = {"content": msg}
        content = text_content(msg.get("content"))
        user = kind == "user" and bool(content) and not e.get("isMeta")
        assistant = kind == "assistant"
        error_record = bool(assistant and (e.get("isApiErrorMessage") or e.get("error")))
        detail = str(e.get("error") or "") + " " + content
        info = e.get("rate_limit_info") or {}
        if not isinstance(info, dict):
            info = {}
        if kind == "rate_limit_event" and info.get("status") == "rejected":
            error_record, detail = True, "rate_limit"
        if provider == "codex":
            inner = payload.get("type", "")
            if kind == "event_msg":
                content = str(payload.get("message") or "")
                user = inner == "user_message" and bool(content)
                assistant = inner == "agent_message"
                # Codex serializes usage errors as a terminal agent message in some versions.
                error_record = inner in ("error", "turn_failed") or (
                    assistant and bool(re.match(r"^(?:Error:\s*)?(?:You(?:'|’)ve hit your|Usage limit reached)", content, re.I)))
                detail = json.dumps(payload, ensure_ascii=False)
                info = payload.get("error") if isinstance(payload.get("error"), dict) else payload
                if inner in ("task_started", "task_cancelled", "turn_aborted"):
                    blocked = None
                    revision = e.get("uuid") or hashlib.sha256(line.encode()).hexdigest()[:20]
            elif kind == "response_item" and payload.get("type") == "message":
                content = text_content(payload.get("content"))
                user = payload.get("role") == "user" and bool(content)
                assistant = payload.get("role") == "assistant"
                error_record = assistant and bool(re.match(
                    r"^(?:Error:\s*)?(?:You(?:'|’)ve hit your|Usage limit reached)", content, re.I))
                detail = content
        if user:
            latest_user = content
            markers.extend(re.findall(r"\[Claude Pet wake:([a-f0-9]+)\]", content))
            blocked = None
        elif assistant and not error_record:
            blocked = None
        if user or assistant or error_record:
            revision = str(e.get("uuid") or hashlib.sha256(line.encode()).hexdigest()[:20])
        if error_record:
            blocked = None
            if RATE_ERROR.search(detail):
                when = timestamp(e.get("timestamp"), stat.st_mtime)
                blocked = {"event": revision, "at": when, "reset": reset_time(detail, when, info),
                           "reason": detail.strip()[:220]}
    return {"blocked": blocked, "revision": revision, "lastUser": latest_user,
            "markers": markers, "mtime": stat.st_mtime}


class WakeQueue:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.path = self.directory / "wake-queue.json"
        self.entries, self.ignored = {}, set()
        self.enabled = False
        try:
            saved = json.loads(self.path.read_text())
            self.entries = saved.get("entries", {})
            self.ignored = set(saved.get("ignored", []))
            self.enabled = bool(saved.get("enabled", False))
        except (OSError, ValueError, TypeError):
            pass
        for entry in self.entries.values():
            if entry.get("state") in ("sending", "sent"):
                entry.update(state="uncertain", detail="应用重启，核对上次发送结果；不会直接重发")
            if entry.get("pausedState") in ("sending", "sent"):
                entry["pausedState"] = "uncertain"
        self._snapshots = {}

    def save(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"enabled": self.enabled, "ignored": sorted(self.ignored),
                                  "entries": self.entries}, ensure_ascii=False, indent=2))
        tmp.chmod(0o600)
        tmp.replace(self.path)

    def log(self, key, message):
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / "wake.log"
        if path.exists() and path.stat().st_size > 2 * 1024 * 1024:
            path.replace(path.with_suffix(".previous.log"))
        with path.open("a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {key} {message}\n")
        path.chmod(0o600)

    def snapshot(self, target, fresh=False):
        path = target.get("path", "")
        try:
            stat = Path(path).stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            return None
        cached = self._snapshots.get(path)
        if fresh or not cached or cached[0] != stamp:
            cached = (stamp, read_snapshot(path, target["provider"]))
            self._snapshots[path] = cached
        return cached[1]

    def observe(self, sessions, now=None):
        now = time.time() if now is None else now
        before = json.dumps(self.entries, sort_keys=True)
        targets = {k: v["target"] for k, v in self.entries.items()}
        targets.update({s["sessionKey"]: {k:s[k] for k in TARGET_FIELDS if k in s} for s in sessions})
        for key, target in targets.items():
            if target.get("channel") not in ("app", "vscode"):
                continue
            snap = self.snapshot(target)
            if not snap:
                continue
            failure = snap["blocked"]
            entry = self.entries.get(key)
            if not entry and not failure:
                continue
            if entry and entry["state"] == "sending":
                continue  # Worker owns the page until its completion signal.
            if not entry:
                entry = {"target": target, "attempts": 0, "event": "", "state": "watching"}
                self.entries[key] = entry
            if entry["state"] not in ("sent", "uncertain"):
                entry["target"] = target
            if key in self.ignored:
                if entry["state"] != "paused":
                    entry["pausedState"] = entry["state"]
                    entry["pausedDetail"] = entry.get("detail", "")
                entry.update(state="paused", detail="本会话自动唤醒已暂停")
                continue
            if entry["state"] == "paused":
                entry.update(state=entry.pop("pausedState", "waiting_quota"),
                             detail=entry.pop("pausedDetail", ""))
            if failure:
                if failure["event"] != entry.get("event"):
                    old = entry.get("event")
                    entry.update(event=failure["event"], blockedAt=failure["at"],
                                 resetAt=failure["reset"], reason=failure["reason"],
                                 nextAt=max(now, failure["reset"] + 20) if failure["reset"] else now + 300,
                                 state="waiting_quota", detail="" if failure["reset"] else "恢复时间未知，5 分钟后尝试")
                    # A genuine future quota window may repeat; rapid unknown failures are bounded.
                    if failure["reset"] and failure["reset"] > now + 300:
                        entry["attempts"] = 0
                    if entry["attempts"] >= 3:
                        entry.update(state="needs_user", detail="连续 3 次仍受限，请检查账户或调整恢复时间")
                    self.log(key, "检测到额度中断" if not old else "原会话再次受限")
            elif entry.get("request") in snap["markers"]:
                if entry["state"] != "running":
                    entry.update(state="running", detail="已在原会话看到本次续跑消息")
                    self.log(key, "原会话已接收续跑消息")
            elif entry["state"] in ("waiting_quota", "waiting_page", "sent", "uncertain", "needs_user"):
                if snap["revision"] != entry.get("event"):
                    entry.update(state="watching", detail="原会话已有新进展，撤销旧唤醒", attempts=0)
            if entry["state"] == "sent" and now - entry.get("sentAt", now) > 40:
                entry.update(state="uncertain", detail="未确认原会话回执，请查看原页；不会自动重发")
        if json.dumps(self.entries, sort_keys=True) != before:
            self.save()

    def eligible(self, key, event):
        entry = self.entries.get(key)
        if not self.enabled or key in self.ignored or not entry or entry.get("event") != event:
            return False
        snap = self.snapshot(entry["target"], fresh=True)
        return bool(snap and snap["blocked"] and snap["blocked"]["event"] == event)

    def due(self, now=None):
        now = time.time() if now is None else now
        if not self.enabled:
            return None
        candidates = [(e.get("nextAt", 0), key) for key,e in self.entries.items()
                      if key not in self.ignored and e["state"] in ("waiting_quota", "waiting_page")
                      and e.get("nextAt", now + 1) <= now]
        return min(candidates)[1] if candidates else None

    def begin(self, key, now=None):
        entry = self.entries[key]
        request = uuid.uuid4().hex
        entry.update(state="sending", request=request, sentAt=now or time.time(), detail="正在确认原页面")
        self.save()  # Persist intent before any UI submission.
        return {**entry, "text": f"{PROMPT} {MARKER}{request}]"}

    def finish(self, key, request, result, now=None):
        now = time.time() if now is None else now
        entry = self.entries.get(key)
        if not entry or entry.get("request") != request:
            return
        status = result.get("status")
        if status == "submitted":
            entry.update(state="sent", sentAt=now, attempts=entry["attempts"] + 1)
        elif status == "uncertain":
            entry.update(state="uncertain")
        elif status == "cancelled":
            snap = self.snapshot(entry["target"], fresh=True)
            still_blocked = snap and snap["blocked"] and snap["blocked"]["event"] == entry["event"]
            entry.update(state="waiting_page" if still_blocked else "watching", nextAt=now + 60)
        else:
            entry.update(state="waiting_page", nextAt=now + 60)
        entry["detail"] = result.get("message", "")
        self.log(key, entry["state"] + " " + entry["detail"])
        self.save()

    def rows(self, now=None):
        now = time.time() if now is None else now
        rows = []
        for key, e in self.entries.items():
            row = {**e, "key": key, "label": LABELS.get(e["state"], e["state"])}
            reset = e.get("resetAt")
            row["resetLabel"] = datetime.fromtimestamp(reset).astimezone().strftime("%m-%d %H:%M") if reset else ""
            row["remaining"] = max(0, int(e.get("nextAt", now) - now))
            rows.append(row)
        rows.sort(key=lambda e:(e["state"] in ("watching", "running", "paused"), e.get("nextAt", 0)))
        return rows
