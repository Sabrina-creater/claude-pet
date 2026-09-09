"""Authenticated local IPC to the original Claude VS Code page and its process."""
import json
import os
import re
import socket
import stat
import time
from pathlib import Path
from origin_wakeup import OriginalPageSender


class BackgroundSender:
    def __init__(self, directory):
        self.directory = Path(directory) / "bridge"

    @staticmethod
    def supports(target):
        return target.get("provider") == "claude" and target.get("channel") == "vscode"

    def endpoints(self):
        try:
            info = self.directory.stat()
            if info.st_uid != os.getuid() or info.st_mode & 0o077:
                return []
        except OSError:
            return []
        endpoints = []
        for file in self.directory.glob("*.json"):
            try:
                info = file.stat()
                if info.st_uid != os.getuid() or info.st_mode & 0o077 or file.is_symlink():
                    continue
                item = json.loads(file.read_text())
                os.kill(int(item["pid"]), 0)
                path = Path(item["socket"])
                info = path.lstat()
                if (item.get("protocol") == 1 and path.parent == self.directory and
                        stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077):
                    endpoints.append(item)
            except (OSError, ValueError, KeyError, TypeError, OverflowError):
                continue
        return endpoints

    def available(self):
        return bool(self.endpoints())

    @staticmethod
    def request(endpoint, payload):
        sent = False
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(20)
                client.connect(endpoint["socket"])
                data = {**payload, "protocol":1, "token":endpoint["token"]}
                # Once writing begins, even a timeout or partial write is uncertain.
                sent = True
                client.sendall((json.dumps(data, ensure_ascii=False) + "\n").encode())
                chunks = b""
                while b"\n" not in chunks and len(chunks) < 32768:
                    piece = client.recv(8192)
                    if not piece:
                        break
                    chunks += piece
                return json.loads(chunks.split(b"\n")[0])
        except (OSError, ValueError, KeyError):
            uncertain = sent and payload.get("operation") == "send"
            return {"status":"uncertain" if uncertain else "retry",
                    "message":"后台发送回执未确认，不会重复提交" if uncertain else "原 VS Code 后台通道暂未连接"}

    def send(self, target, text, anchor, eligible, prepare_only=False):
        if not eligible():
            return {"status":"cancelled", "message":"会话已继续或监控已暂停"}
        session_id = target.get("channelSessionId") or target["id"]
        matches = []
        for endpoint in self.endpoints():
            result = self.request(endpoint, {"operation":"probe", "sessionId":session_id})
            if result.get("status") == "prepared" and result.get("sessionId") == session_id:
                matches.append((endpoint, result))
        if len(matches) != 1:
            return {"status":"retry", "message":"等待唯一原页面的后台通道。安装支持并重新加载原 VS Code 窗口后自动重试"}
        endpoint, page = matches[0]
        if prepare_only:
            return {**page, "message":"已验证原 session 的后台连接；锁屏无需辅助功能或前台焦点"}
        marker = re.search(r"\[Claude Pet wake:([a-f0-9]{32})\]", text)
        if not marker or not eligible():
            return {"status":"cancelled", "message":"会话已变化或唤醒请求无效"}
        result = self.request(endpoint, {"operation":"send", "sessionId":session_id,
            "requestId":marker[1], "text":text, "pageId":page["pageId"],
            "lastUserId":page["lastUserId"], "expiresAt":int(time.time()*1000) + 15000})
        if result.get("status") == "submitted" and not (
                result.get("pageReceived") and result.get("backendReceived") and
                result.get("sessionId") == session_id and result.get("pageId") == page["pageId"]):
            return {"status":"uncertain", "message":"后台与原页面回执不一致，请核对原会话"}
        return result


class WakeSender:
    def __init__(self, directory, open_page):
        self.background = BackgroundSender(directory)
        self.page = OriginalPageSender(open_page)

    def available(self, target=None):
        if target and self.background.supports(target):
            return True  # Report a missing bridge in the queue, without opening UI.
        return self.page.available()

    def request_permission(self):
        return self.page.request_permission()

    def send(self, target, text, anchor, eligible, prepare_only=False):
        sender = self.background if self.background.supports(target) else self.page
        return sender.send(target, text, anchor, eligible, prepare_only=prepare_only)
