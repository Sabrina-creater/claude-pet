"""Qt orchestration of quota monitoring and serialized original-page sends."""
import json
import selectors
import subprocess
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal
from quota_monitor import WakeQueue
from background_wakeup import WakeSender
from bridge_install import candidates, install


def read_codex_limits(binary):
    """Read account limits only. No thread/resume or turn/start requests."""
    if not binary:
        return {"label":"Codex CLI 不可用"}
    proc = subprocess.Popen([binary, "app-server"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    selector = selectors.DefaultSelector()
    selector.register(proc.stdout, selectors.EVENT_READ)
    pending, initialized = b"", False
    try:
        proc.stdin.write((json.dumps({"id":1,"method":"initialize","params":{
            "clientInfo":{"name":"claude_pet_quota","version":"1.5.0"}}}) + "\n").encode())
        proc.stdin.flush()
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if not selector.select(0.3):
                if proc.poll() is not None:
                    break
                continue
            import os
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk:
                break
            pending += chunk
            while b"\n" in pending:
                line, pending = pending.split(b"\n", 1)
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("id") == 1 and not initialized:
                    if "error" in event:
                        return {"label":"Codex 额度暂不可读"}
                    initialized = True
                    proc.stdin.write(b'{"method":"initialized"}\n{"id":2,"method":"account/rateLimits/read"}\n')
                    proc.stdin.flush()
                elif event.get("id") == 2:
                    data = event.get("result") or {}
                    buckets = data.get("rateLimitsByLimitId") or {"codex":data.get("rateLimits")}
                    windows = []
                    for bucket, value in buckets.items():
                        if not isinstance(value, dict):
                            continue
                        for key in ("primary", "secondary"):
                            window = value.get(key)
                            if isinstance(window, dict) and isinstance(window.get("usedPercent"), (int, float)):
                                windows.append({"bucket":bucket, "window":key,
                                                "used":window["usedPercent"],
                                                "minutes":window.get("windowDurationMins"),
                                                "reset":window.get("resetsAt")})
                    main = [w for w in windows if w["bucket"] == "codex"] or windows
                    labels = []
                    for w in main[:2]:
                        mins = w.get("minutes")
                        duration = f"{mins // 1440}天" if mins and mins % 1440 == 0 else f"{mins // 60}小时" if mins and mins % 60 == 0 else f"{mins}分钟" if mins else "窗口"
                        labels.append(f"{duration} {w['used']:.0f}%")
                    return {"label":"Codex 已用 " + " · ".join(labels) if labels else "Codex 额度暂不可读",
                            "windows":windows, "checkedAt":time.time()}
        return {"label":"Codex 额度读取超时"}
    except (OSError, ValueError, BrokenPipeError):
        return {"label":"Codex 额度暂不可读"}
    finally:
        selector.close()
        try:
            proc.stdin.close()
            proc.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        proc.stdout.close()


class WakeService(QObject):
    changed = Signal()
    finished = Signal(str, str, object)
    limitsReady = Signal(object)
    checkReady = Signal(str, object)

    def __init__(self, directory, open_page, codex_binary="", parent=None):
        super().__init__(parent)
        self.queue = WakeQueue(directory)
        self.sender = WakeSender(directory, open_page)
        self.codex_binary = codex_binary
        self.active = None
        self.last_check = ""
        self.limits = {"label":"Codex 额度读取中…"}
        self._limits_busy = False
        self._json = ""
        self.finished.connect(self._finished)
        self.limitsReady.connect(self._limits_ready)
        self.checkReady.connect(self._check_ready)
        self.timer = QTimer(self)
        self.timer.setInterval(120000)
        self.timer.timeout.connect(self._poll_limits)
        self.timer.start()
        QTimer.singleShot(1500, self._poll_limits)
        self.publish()

    def publish(self):
        rows = self.queue.rows()
        value = json.dumps({"enabled":self.queue.enabled, "accessibility":self.sender.available(),
                            "background":self.sender.background.available(),
                            "rows":rows, "active":self.active or "", "lastCheck":self.last_check,
                            "quota":self.limits,
                            "pending":sum(r["state"] not in ("paused", "watching", "running") for r in rows)},
                           ensure_ascii=False)
        if value != self._json:
            self._json = value
            self.changed.emit()

    def refresh(self, sessions):
        self.queue.observe(sessions)
        self.publish()
        if self.active:
            return
        key = self.queue.due()
        if key and self.sender.available(self.queue.entries[key]["target"]):
            self.start(key)

    def start(self, key):
        if self.active or key not in self.queue.entries:
            return
        entry = self.queue.entries[key]
        if not self.queue.eligible(key, entry["event"]):
            return
        entry = self.queue.begin(key)
        self.active = key
        self.publish()
        snapshot = self.queue.snapshot(entry["target"], fresh=True)

        def work():
            try:
                answer = self.sender.send(entry["target"], entry["text"], snapshot["lastUser"],
                                          lambda:self.queue.eligible(key, entry["event"]))
            except Exception as exc:
                answer = {"status":"uncertain", "message":"页面操作异常，请核对后重试：" + str(exc)[:160]}
            self.finished.emit(key, entry["request"], answer)
        threading.Thread(target=work, daemon=True, name="pet-origin-wakeup").start()

    def _finished(self, key, request, result):
        self.queue.finish(key, request, result)
        self.active = None
        self.publish()

    def set_enabled(self, enabled):
        self.queue.enabled = bool(enabled)
        self.queue.save()
        self.queue.log("all", "开启自动唤醒" if enabled else "暂停自动唤醒")
        self.publish()

    def install_bridge(self):
        try:
            paths = candidates()
            if not paths:
                raise ValueError("未找到本地 Claude VS Code 插件")
            self.last_check = "\n".join(install(path) for path in paths)
        except (OSError, ValueError, KeyError) as exc:
            self.last_check = "后台通道安装未完成：" + str(exc)[:220]
        self.queue.log("all", self.last_check)
        self.publish()

    def set_session(self, key, enabled):
        if enabled:
            self.queue.ignored.discard(key)
        else:
            self.queue.ignored.add(key)
        self.queue.save()
        self.publish()

    def retry(self, key):
        entry = self.queue.entries.get(key)
        if self.active or not entry:
            return
        if entry["state"] in ("uncertain", "sent", "sending"):
            self.last_check = "上次发送结果未确认，请先查看原页；可取消监控，不能直接重复提交"
        else:
            entry.update(state="waiting_quota", nextAt=time.time(), attempts=0)
            self.queue.save()
        self.publish()

    def check_page(self, target):
        if self.active:
            return
        snap = self.queue.snapshot(target, fresh=True)
        if not snap:
            self.last_check = "会话存档暂不可读"
            self.publish()
            return
        self.active = target["sessionKey"]
        self.last_check = "正在定位原页面（只检查，不发送）"
        self.publish()

        def work():
            try:
                answer = self.sender.send(target, "", snap["lastUser"], lambda:True, prepare_only=True)
            except Exception as exc:
                answer = {"message":"原页检查失败：" + str(exc)[:160]}
            self.checkReady.emit(target["sessionKey"], answer)
        threading.Thread(target=work, daemon=True, name="pet-origin-check").start()

    def _check_ready(self, key, result):
        self.active = None
        self.last_check = result.get("message", "检查结束")
        self.queue.log(key, "原页检查 " + self.last_check)
        self.publish()

    def _poll_limits(self):
        if self._limits_busy:
            return
        self._limits_busy = True
        def work():
            try:
                result = read_codex_limits(self.codex_binary)
            except Exception:
                result = {"label":"Codex 额度暂不可读"}
            self.limitsReady.emit(result)
        threading.Thread(target=work, daemon=True, name="pet-quota-read").start()

    def _limits_ready(self, result):
        self._limits_busy = False
        self.limits = result
        # Fill an unknown reset from the ordinary Codex bucket only. Never treat
        # a missing percentage/window as zero or use a different model bucket.
        blocked = [w for w in result.get("windows", []) if w["bucket"] == "codex"
                   and w["used"] >= 100 and isinstance(w.get("reset"), (int, float))
                   and w["reset"] > time.time()]
        changed = False
        for entry in self.queue.entries.values():
            if (blocked and entry["target"]["provider"] == "codex" and not entry.get("resetAt")
                    and entry["state"] == "waiting_quota"):
                reset = max(w["reset"] for w in blocked)
                entry.update(resetAt=reset, nextAt=reset+20, detail="恢复时间来自 Codex 账户额度")
                changed = True
        if changed:
            self.queue.save()
        self.publish()
