"""macOS original-page adapter. Never starts a replacement AI executor."""
import re
import subprocess
import time
from urllib.parse import parse_qs, unquote, urlparse


def normalized(value):
    return re.sub(r"\s+", "", str(value or "")).casefold()


def route_matches(value, target):
    """An exact route/session field, not a title or a coincidental ID substring."""
    sid = target.get("channelSessionId") or target.get("id")
    if not sid:
        return False
    parsed = urlparse(str(value))
    query = parse_qs(parsed.query)
    if any(sid in query.get(k, []) for k in ("session", "threadId", "thread", "sessionId")):
        if target["provider"] == "claude":
            return "anthropic.claude-code" in str(value).lower() or parsed.scheme == "claude"
        return "openai.chatgpt" in str(value).lower() or "codex" in str(value).lower()
    parts = unquote(parsed.path).strip("/").split("/")
    if parsed.scheme in ("codex", "claude") and parsed.netloc:
        parts.insert(0, parsed.netloc)
    return (len(parts) >= 2 and parts[-1] == sid and parts[-2] in ("threads", "thread", "local", "code")
            and (parsed.scheme in ("codex", "claude") or "codex" in str(value).lower()
                 or "openai.chatgpt" in str(value).lower()))


def page_matches(records, target, anchor):
    if any(r.get("role") == "AXWebArea" and (
           route_matches(r.get("url", ""), target) or route_matches(r.get("identifier", ""), target))
           for r in records):
        return "session"
    # Some desktop clients omit the route from AX. Require both a matching heading
    # and the complete most recent user message within the same conversation area.
    title = normalized(target.get("title"))
    prompt = normalized(anchor)
    headings = [normalized(r.get("text")) for r in records if r.get("role") in ("AXHeading", "AXButton")]
    visible = [normalized(r.get("text")) for r in records if r.get("role") in
               ("AXStaticText", "AXHeading", "AXTextArea") and not r.get("editable")]
    if len(title) >= 12 and len(prompt) >= 32 and title in headings and prompt in visible:
        return "heading+message"
    return ""


class OriginalPageSender:
    def __init__(self, open_page):
        self.open_page = open_page

    @staticmethod
    def available():
        try:
            import ApplicationServices as AX
            return bool(AX.AXIsProcessTrusted())
        except ImportError:
            return False

    @staticmethod
    def request_permission():
        import ApplicationServices as AX
        from AppKit import NSWorkspace
        from Foundation import NSURL
        AX.AXIsProcessTrustedWithOptions({AX.kAXTrustedCheckOptionPrompt: True})
        NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"))

    def send(self, target, text, anchor, eligible, prepare_only=False):
        if not self.available():
            return {"status":"retry", "message":"请在系统设置 → 隐私与安全性 → 辅助功能中允许 Claude Pet"}
        if target.get("channel") not in ("app", "vscode"):
            return {"status":"retry", "message":"终端尚未绑定原标签页；不会新开终端续跑"}
        import objc
        with objc.autorelease_pool():
            return self._send(target, text, anchor, eligible, prepare_only)

    def _send(self, target, text, anchor, eligible, prepare_only):
        import ApplicationServices as AX
        from AppKit import NSRunningApplication, NSWorkspace, NSApplicationActivateIgnoringOtherApps
        import Quartz

        def get(element, attribute, default=None):
            try:
                error, value = AX.AXUIElementCopyAttributeValue(element, attribute, None)
                return value if error == 0 and value is not None else default
            except Exception:
                return default

        def string(value):
            return str(value.absoluteString()) if hasattr(value, "absoluteString") else str(value or "")

        def locked():
            info = Quartz.CGSessionCopyCurrentDictionary() or {}
            return bool(info.get("CGSSessionScreenIsLocked", False)) or not info.get("kCGSSessionOnConsoleKey", True)

        def result(status, message):
            return {"status":status, "message":message}

        if locked():
            return result("retry", "屏幕已锁定，解锁后自动重试")
        if not eligible():
            return result("cancelled", "会话已经变化或自动唤醒已暂停")
        try:
            self.open_page(target)
        except (OSError, subprocess.SubprocessError) as exc:
            return result("retry", "无法打开原渠道：" + str(exc)[:160])
        if target["channel"] == "vscode":
            bundle_ids = ("com.microsoft.VSCode",)
        elif target["provider"] == "claude":
            bundle_ids = ("com.anthropic.claudefordesktop",)
        else:
            bundle_ids = ("com.openai.codex", "com.openai.chat")
        deadline = time.monotonic() + 18
        selected = None
        while time.monotonic() < deadline:
            if not eligible() or locked():
                return result("cancelled", "会话已变化或屏幕已锁定，未发送")
            apps = [app for bid in bundle_ids for app in
                    NSRunningApplication.runningApplicationsWithBundleIdentifier_(bid)]
            matches = []
            for app in apps:
                root = AX.AXUIElementCreateApplication(app.processIdentifier())
                AX.AXUIElementSetMessagingTimeout(root, 0.2)
                # Electron enables the full web accessibility tree on this request.
                AX.AXUIElementSetAttributeValue(root, "AXManualAccessibility", True)
                for window in get(root, "AXWindows", []):
                    if get(window, "AXMinimized", False):
                        continue
                    records, stack, seen = [], [(window, None)], set()
                    while stack and len(records) < 3500 and time.monotonic() < deadline:
                        node, area = stack.pop()
                        identity = hash(node)
                        if identity in seen:
                            continue
                        seen.add(identity)
                        role = get(node, "AXRole", "")
                        if role == "AXWebArea":
                            area = identity
                        description = string(get(node, "AXDescription", ""))
                        value = string(get(node, "AXValue", ""))
                        title = string(get(node, "AXTitle", ""))
                        editable = role in ("AXTextArea", "AXTextField") and bool(
                            get(node, "AXEnabled", True))
                        records.append({"node":node, "area":area, "role":role,
                                        "url":string(get(node, "AXURL", "")),
                                        "identifier":string(get(node, "AXIdentifier", "")),
                                        "text":value or title or description, "title":title,
                                        "description":description, "value":value,
                                        "placeholder":string(get(node, "AXPlaceholderValue", "")),
                                        "editable":editable})
                        stack.extend((child, area) for child in reversed(get(node, "AXChildren", [])))
                    for area in {r["area"] for r in records if r["area"] is not None}:
                        group = [r for r in records if r["area"] == area]
                        proof = page_matches(group, target, anchor)
                        if not proof:
                            continue
                        inputs = [r for r in group if r["editable"] and (
                            re.search(r"message input|message|prompt|ask|follow.?up|发送|输入|回复|提问", r["description"] + " " + r["placeholder"], re.I))]
                        if len(inputs) != 1:
                            continue
                        matches.append((app, root, window, group, inputs[0], proof))
            if len(matches) > 1:
                return result("retry", "多个页面匹配同一会话，请只保留一个可发送的原页面")
            if matches:
                selected = matches[0]
                break
            time.sleep(0.35)
        if selected is None:
            return result("retry", "未确认原会话页面及唯一输入框；保留等待，不新建会话")
        app, root, window, records, input_record, proof = selected
        field = input_record["node"]
        existing = string(get(field, "AXValue", ""))
        placeholders = ("⌘ Esc to focus or unfocus Claude", "Queue another message…")
        if existing and existing not in placeholders and existing != input_record["placeholder"]:
            return result("retry", "原输入框已有草稿，保留草稿并等待")
        if any(re.search(r"^(Claude is working|Stop generating|Stop response|停止生成|停止响应)$",
                         r["text"], re.I) for r in records):
            return result("cancelled", "原会话已经在执行，跳过本次唤醒")
        if prepare_only:
            return result("prepared", "已确认原页面和空输入框（未发送）；身份依据：" + proof)
        if not eligible():
            return result("cancelled", "原会话状态已变化，未发送")
        app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
        AX.AXUIElementPerformAction(window, "AXRaise")
        if AX.AXUIElementSetAttributeValue(field, "AXFocused", True) != 0:
            return result("retry", "原输入框暂时无法聚焦")
        time.sleep(0.15)

        def still_focused():
            front = NSWorkspace.sharedWorkspace().frontmostApplication()
            current = [{**r, "url":string(get(r["node"], "AXURL", "")),
                        "identifier":string(get(r["node"], "AXIdentifier", "")),
                        "text":string(get(r["node"], "AXValue", "")) or
                               string(get(r["node"], "AXTitle", "")) or
                               string(get(r["node"], "AXDescription", ""))} for r in records]
            return (front and front.processIdentifier() == app.processIdentifier()
                    and get(root, "AXFocusedUIElement") == field and not locked()
                    and bool(page_matches(current, target, anchor)))

        if not still_focused() or not eligible():
            return result("cancelled", "焦点或会话状态已变化，未发送")
        # Use real input events (AXValue alone doesn't update React's draft state).
        # Unicode strings avoid changing the user's clipboard/input method.
        try:
            for start in range(0, len(text), 16):
                if not still_focused():
                    return result("uncertain", "输入期间焦点改变；未按发送，请检查原页面草稿")
                chunk = text[start:start + 16]
                event = Quartz.CGEventCreateKeyboardEvent(None, 0, True)
                Quartz.CGEventKeyboardSetUnicodeString(event, len(chunk.encode("utf-16-le")) // 2, chunk)
                Quartz.CGEventPostToPid(app.processIdentifier(), event)
                release = Quartz.CGEventCreateKeyboardEvent(None, 0, False)
                Quartz.CGEventPostToPid(app.processIdentifier(), release)
                time.sleep(0.012)
            time.sleep(0.15)
            if not still_focused() or not eligible() or string(get(field, "AXValue", "")) != text:
                return result("uncertain", "输入未完整匹配或会话已变化；未发送，请检查原页草稿")
            # Find the send action within the composer's own parent; never press a
            # generic page-wide button or Enter in an unverified focused element.
            parent = get(field, "AXParent")
            send_buttons = []
            for _ in range(4):
                if parent is None:
                    break
                nodes, pending = [], [parent]
                while pending and len(nodes) < 100:
                    node = pending.pop()
                    nodes.append(node)
                    pending.extend(get(node, "AXChildren", []))
                buttons = [n for n in nodes if get(n, "AXRole") == "AXButton" and get(n, "AXEnabled", False)]
                named = [n for n in buttons if re.search(r"^(Send|Send message|Submit|发送|发送消息)(?:\s|$)",
                         string(get(n, "AXDescription", "")) or string(get(n, "AXTitle", "")), re.I)]
                # Claude's send button has no AX name; in its composer it is the
                # single enabled unnamed button (voice/add/model all have names).
                unnamed = [n for n in buttons if not string(get(n, "AXDescription", ""))
                           and not string(get(n, "AXTitle", ""))]
                send_buttons = named or (unnamed if target["provider"] == "claude" and proof == "session" else [])
                if len(send_buttons) == 1:
                    break
                parent = get(parent, "AXParent")
            if len(send_buttons) != 1 or not still_focused() or not eligible():
                return result("uncertain", "已填入原页但未确认发送按钮；请检查草稿，不会重复提交")
            error = AX.AXUIElementPerformAction(send_buttons[0], "AXPress")
            if error != 0:
                return result("uncertain", "发送按钮未返回成功；等待核对原会话")
            return result("submitted", "已在原页面点击发送，等待同一会话的消息回执")
        except Exception as exc:
            return result("uncertain", "输入或发送中断，请核对原页：" + str(exc)[:120])
