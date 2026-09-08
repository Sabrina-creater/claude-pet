import QtQuick
import QtQuick.Layouts

// 点宠物弹出的面板:Claude Code + Codex 会话管理 / 历史 / 原渠道续聊
Rectangle {
    id: panelRoot
    signal closeRequested()

    color: "#F215161C"
    radius: 22
    border.width: 1
    border.color: "#2BFFFFFF"

    property var sessions: JSON.parse(petApp.sessionsJson)
    property var summary: JSON.parse(petApp.summaryJson)
    property var wake: JSON.parse(petApp.wakeJson)
    property bool showWake: false
    property var current: null
    property var msgs: []
    property string providerFilter: "all"
    property var filteredSessions: filterSessions(sessions, providerFilter)

    onMsgsChanged: Qt.callLater(function() { msgList.positionViewAtEnd() })

    function findLive(cur, list) {
        if (!cur) return null
        for (var i = 0; i < list.length; i++)
            if (list[i].sessionKey === cur.sessionKey) return list[i]
        return cur
    }
    property var live: findLive(current, sessions)

    // 聊天页自动跟读:该会话的存档有新写入(别处续聊/桌面端在干活)就重读历史
    property int histStamp: 0
    onSessionsChanged: {
        if (!current || !live || petApp.busy) return
        if ((live.lastActive || 0) > histStamp) {
            histStamp = live.lastActive
            petApp.loadHistory(live.provider, live.path)
        }
    }

    function stColor(s) {
        if (s === "running") return "#41D98D"
        if (s === "open_waiting") return "#FFC44D"
        if (s === "open_stalled") return "#FF9F43"
        if (s === "waiting") return "#FFC44D"
        if (s === "stalled") return "#FF7A5C"
        return "#7A7F8A"
    }
    function stLabel(s, provider) {
        if (s === "running") return "正在干活"
        if (s === "open_waiting") return provider === "codex" ? "等你继续" : "开着 · 等你"
        if (s === "open_stalled") return provider === "codex" ? "可能等授权" : "开着 · 可能等授权"
        if (s === "waiting") return "等你回复"
        if (s === "stalled") return "已中断"
        return provider === "codex" ? "最近使用" : "空闲"
    }
    function providerName(provider) {
        return provider === "codex" ? "Codex" : "Claude"
    }
    function providerColor(provider) {
        return provider === "codex" ? "#62D6B4" : "#D97757"
    }
    function providerBg(provider) {
        return provider === "codex" ? "#2662D6B4" : "#26D97757"
    }
    function filterSessions(list, provider) {
        if (provider === "all") return list
        var out = []
        for (var i = 0; i < list.length; i++)
            if (list[i].provider === provider) out.push(list[i])
        return out
    }
    function providerCount(provider) {
        return summary.providers && summary.providers[provider]
               ? summary.providers[provider] : 0
    }
    function terminalCount(provider) {
        var count = 0
        for (var i = 0; i < sessions.length; i++)
            if (sessions[i].provider === provider && sessions[i].channel === "terminal") count++
        return count
    }
    function channelAvailable(s) {
        if (!s || s.channel !== "terminal") return true
        return s.provider === "codex" ? petApp.codexFound : petApp.claudeFound
    }
    function openOrigin(s) {
        if (!s || !channelAvailable(s)) return
        petApp.openSession(s.provider, s.channel || "terminal", s.cwd,
                           s.workspaceCwd || s.cwd, s.id, s.channelSessionId || "")
    }
    function toolLabel(b) {
        var inp = b.input || {}
        var hint = inp.file_path ? String(inp.file_path).split("/").pop()
                 : inp.command ? String(inp.command).slice(0, 22)
                 : inp.description ? String(inp.description).slice(0, 22)
                 : ""
        return hint ? b.name + " · " + hint : b.name
    }

    function openChat(s) {
        current = s
        msgs = []
        histStamp = s.lastActive || 0
        petApp.loadHistory(s.provider, s.path)
        if (s.provider === "claude")
            Qt.callLater(function() { inputEdit.forceActiveFocus() })
    }

    function send() {
        var t = inputEdit.text.trim()
        if (!t || petApp.busy || !live || live.provider !== "claude") return
        var a = msgs.slice()
        a.push({ role: "me", text: t, tools: [] })
        msgs = a
        petApp.sendMessage(live.id, live.cwd, t, autoEdit.on)
        inputEdit.text = ""
    }

    Connections {
        target: petApp
        function onHistoryReady(j) { panelRoot.msgs = JSON.parse(j) }
        function onChatReply(j) {
            var e = JSON.parse(j)
            if (e.type !== "assistant") return
            var m = e.message || {}
            var txt = "", tools = []
            var content = m.content || []
            for (var i = 0; i < content.length; i++) {
                var b = content[i]
                if (b.type === "text") txt += b.text
                else if (b.type === "tool_use") tools.push(panelRoot.toolLabel(b))
            }
            if (txt === "" && tools.length === 0) return
            var a = panelRoot.msgs.slice()
            a.push({ role: "claude", text: txt.trim(), tools: tools })
            panelRoot.msgs = a
        }
        function onChatDone(j) {
            var r = {}
            try { r = JSON.parse(j) } catch (e) {}
            var cost = r.total_cost_usd !== undefined ? " · $" + Number(r.total_cost_usd).toFixed(4) : ""
            var dur = r.duration_ms !== undefined ? " · " + Math.round(r.duration_ms / 1000) + "s" : ""
            var a = panelRoot.msgs.slice()
            a.push({ role: "sys", tools: [],
                     text: r.is_error ? "⚠️ 出错:" + (r.result || "未知错误")
                                      : "✅ 本轮完成" + cost + dur })
            panelRoot.msgs = a
            // 后台回复若切换了 ID，明确提示；不再偷偷跳到另一个会话。
            if (r.session_id && panelRoot.current && r.session_id !== panelRoot.current.id) {
                a = panelRoot.msgs.slice()
                a.push({ role: "sys", tools: [], text: "返回了不同的会话 ID，未认定为原会话续跑。请打开原渠道检查。" })
                panelRoot.msgs = a
            }
        }
        function onChatFailed(err) {
            var a = panelRoot.msgs.slice()
            a.push({ role: "sys", text: "⚠️ " + err, tools: [] })
            panelRoot.msgs = a
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 14
        spacing: 10

        // ── 标题栏
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Rectangle {
                visible: !!panelRoot.current || panelRoot.showWake
                width: 28; height: 28; radius: 14
                color: backMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                Text { anchors.centerIn: parent; text: "‹"; color: "#ECEEF2"; font.pixelSize: 18 }
                MouseArea {
                    id: backMa; anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { panelRoot.current = null; panelRoot.msgs = []; panelRoot.showWake = false }
                }
            }
            Text {
                Layout.fillWidth: true
                text: panelRoot.showWake ? "额度与原页唤醒" : panelRoot.current && panelRoot.live
                      ? (panelRoot.live.title || panelRoot.live.project)
                      : "🐾 AI 会话"
                color: "#ECEEF2"; font.pixelSize: 15; font.bold: true
                elide: Text.ElideRight
            }
            Rectangle {
                visible: !panelRoot.showWake
                implicitWidth: wakeBtnText.implicitWidth + 16; height: 28; radius: 9
                color: "#264DA3FF"
                Accessible.role: Accessible.Button
                Accessible.name: "额度唤醒"
                Accessible.onPressAction: panelRoot.showWake = true
                Text {
                    id: wakeBtnText; anchors.centerIn: parent
                    text: "唤醒" + (panelRoot.wake.pending ? " · " + panelRoot.wake.pending : "")
                    color: "#9BC7FF"; font.pixelSize: 11
                }
                MouseArea {
                    anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                    onClicked: panelRoot.showWake = true
                }
            }
            Rectangle {
                visible: !panelRoot.current
                width: 28; height: 28; radius: 14
                color: refMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                Text { anchors.centerIn: parent; text: "↻"; color: "#ECEEF2"; font.pixelSize: 14 }
                MouseArea {
                    id: refMa; anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: petApp.refresh()
                }
            }
            Rectangle {
                width: 28; height: 28; radius: 14
                color: clMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                Text { anchors.centerIn: parent; text: "✕"; color: "#ECEEF2"; font.pixelSize: 12 }
                MouseArea {
                    id: clMa; anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: panelRoot.closeRequested()
                }
            }
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: panelRoot.showWake ? 2 : panelRoot.current ? 1 : 0

            // ════════ 页 0:会话列表 ════════
            ColumnLayout {
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    text: "管理 " + (summary.open || 0) + " 个会话 · "
                        + (summary.running || 0) + " 个在跑 · 本地同步"
                    color: "#9BA1AC"; font.pixelSize: 12
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    Repeater {
                        model: [
                            { key: "all", name: "全部", count: summary.open || 0 },
                            { key: "claude", name: "Claude", count: panelRoot.providerCount("claude") },
                            { key: "codex", name: "Codex", count: panelRoot.providerCount("codex") }
                        ]
                        Rectangle {
                            id: filterChip
                            required property var modelData
                            property bool selected: panelRoot.providerFilter === modelData.key
                            radius: 9; height: 25
                            implicitWidth: filterTxt.implicitWidth + 18
                            color: selected
                                   ? (modelData.key === "all" ? "#334B5262" : panelRoot.providerBg(modelData.key))
                                   : (filterMa.containsMouse ? "#24FFFFFF" : "#12FFFFFF")
                            border.width: selected ? 1 : 0
                            border.color: modelData.key === "all" ? "#657080" : panelRoot.providerColor(modelData.key)
                            Text {
                                id: filterTxt; anchors.centerIn: parent
                                text: filterChip.modelData.name + "  " + filterChip.modelData.count
                                color: filterChip.selected && filterChip.modelData.key !== "all"
                                       ? panelRoot.providerColor(filterChip.modelData.key) : "#B8BDC7"
                                font.pixelSize: 10; font.bold: filterChip.selected
                            }
                            MouseArea {
                                id: filterMa; anchors.fill: parent; hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: panelRoot.providerFilter = filterChip.modelData.key
                            }
                        }
                    }
                    Item { Layout.fillWidth: true }
                }
                Rectangle {
                    visible: !petApp.claudeFound && panelRoot.providerCount("claude") > 0
                    Layout.fillWidth: true
                    implicitHeight: 30; radius: 8; color: "#33FF5D5D"
                    Text {
                        anchors.centerIn: parent
                        text: "⚠️ 未找到 claude 命令,聊天功能不可用"
                        color: "#FFB3B3"; font.pixelSize: 11
                    }
                }
                Rectangle {
                    visible: !petApp.codexFound && panelRoot.terminalCount("codex") > 0
                    Layout.fillWidth: true
                    implicitHeight: 30; radius: 8; color: "#3362D6B4"
                    Text {
                        anchors.centerIn: parent
                        text: "⚠️ 未找到 codex 命令,终端跳转不可用"
                        color: "#A9F0DC"; font.pixelSize: 11
                    }
                }
                ListView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true; spacing: 8
                    model: panelRoot.filteredSessions
                    delegate: Rectangle {
                        id: card
                        required property var modelData
                        width: ListView.view.width
                        radius: 14
                        color: cardMa.containsMouse ? "#2A2D38" : "#23252E"
                        implicitHeight: cardCol.implicitHeight + 22

                        Column {
                            id: cardCol
                            z: 1
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 11 }
                            spacing: 5
                            RowLayout {
                                width: parent.width
                                spacing: 6
                                Rectangle { width: 8; height: 8; radius: 4; color: panelRoot.stColor(card.modelData.status) }
                                Rectangle {
                                    radius: 5; color: panelRoot.providerBg(card.modelData.provider)
                                    implicitWidth: providerTxt.implicitWidth + 10; implicitHeight: 17
                                    Text {
                                        id: providerTxt; anchors.centerIn: parent
                                        text: panelRoot.providerName(card.modelData.provider)
                                        color: panelRoot.providerColor(card.modelData.provider)
                                        font.pixelSize: 9; font.bold: true
                                    }
                                }
                                Text {
                                    text: card.modelData.project
                                    color: "#ECEEF2"; font.pixelSize: 13; font.bold: true
                                    elide: Text.ElideRight
                                    Layout.maximumWidth: 118
                                }
                                Item { Layout.fillWidth: true }
                                Text {
                                    text: card.modelData.quotaBlocked ? "额度受限" : panelRoot.stLabel(card.modelData.status, card.modelData.provider)
                                    color: panelRoot.stColor(card.modelData.status)
                                    font.pixelSize: 11
                                }
                                Text { text: card.modelData.ago; color: "#6E7480"; font.pixelSize: 11 }
                            }
                            Row {
                                visible: !!card.modelData.model || !!card.modelData.branch || !!card.modelData.channelName
                                width: parent.width; spacing: 5
                                Rectangle {
                                    visible: !!card.modelData.model
                                    radius: 5; color: "#1AFFFFFF"
                                    width: Math.min(modelTxt.implicitWidth + 10, 126); height: 17
                                    Text {
                                        id: modelTxt; anchors.centerIn: parent; width: parent.width - 10
                                        text: card.modelData.model || ""; color: "#B5BAC5"; font.pixelSize: 9
                                        elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter
                                    }
                                }
                                Rectangle {
                                    visible: !!card.modelData.branch
                                    radius: 5; color: "#1AFFFFFF"
                                    width: Math.min(brTxt.implicitWidth + 10, 112); height: 17
                                    Text {
                                        id: brTxt; anchors.centerIn: parent; width: parent.width - 10
                                        text: "⎇ " + (card.modelData.branch || ""); color: "#9BA1AC"; font.pixelSize: 9
                                        elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter
                                    }
                                }
                                Rectangle {
                                    visible: !!card.modelData.channelName
                                    radius: 5; color: "#264DA3FF"
                                    implicitWidth: hostTxt.implicitWidth + 10; height: 17
                                    Text {
                                        id: hostTxt; anchors.centerIn: parent
                                        text: (card.modelData.channelName || "") + "  ↗"
                                        color: "#9BC7FF"; font.pixelSize: 9; font.bold: true
                                    }
                                }
                            }
                            Text {
                                width: parent.width
                                text: card.modelData.title
                                color: "#C7CBD4"; font.pixelSize: 12
                                wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                            }
                            Text {
                                visible: !!card.modelData.preview
                                width: parent.width
                                text: card.modelData.preview
                                color: "#777D89"; font.pixelSize: 11
                                elide: Text.ElideRight; maximumLineCount: 1
                            }
                            RowLayout {
                                visible: !!card.modelData.todo
                                width: parent.width
                                spacing: 8
                                Rectangle {
                                    Layout.fillWidth: true
                                    height: 5; radius: 2.5; color: "#3A3D49"
                                    Rectangle {
                                        width: card.modelData.todo
                                               ? parent.width * card.modelData.todo.done / Math.max(1, card.modelData.todo.total)
                                               : 0
                                        height: parent.height; radius: 2.5; color: "#FF9F43"
                                        Behavior on width { NumberAnimation { duration: 300 } }
                                    }
                                }
                                Text {
                                    text: card.modelData.todo ? card.modelData.todo.done + "/" + card.modelData.todo.total : ""
                                    color: "#9BA1AC"; font.pixelSize: 11
                                }
                            }
                            Text {
                                visible: !!(card.modelData.todo && card.modelData.todo.active)
                                width: parent.width
                                text: "▸ " + (card.modelData.todo ? card.modelData.todo.active : "")
                                color: "#FF9F43"; font.pixelSize: 11; elide: Text.ElideRight
                            }
                            RowLayout {
                                width: parent.width
                                spacing: 8
                                Text {
                                    Layout.fillWidth: true
                                    text: card.modelData.channelHint || "打开原会话"
                                    color: panelRoot.channelAvailable(card.modelData) ? "#7189A9" : "#805F63"
                                    font.pixelSize: 9; elide: Text.ElideRight
                                }
                                Rectangle {
                                    visible: card.modelData.channel === "app" || card.modelData.channel === "vscode"
                                    implicitWidth: wakeSessionText.implicitWidth + 12; implicitHeight: 20
                                    radius: 7; color: card.modelData.wakeEnabled ? "#2641D98D" : "#1AFFFFFF"
                                    Text {
                                        id: wakeSessionText; anchors.centerIn: parent
                                        text: card.modelData.wakeEnabled ? "自动唤醒 ✓" : "自动唤醒 —"
                                        color: "#B9C1CE"; font.pixelSize: 9
                                    }
                                    MouseArea {
                                        anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                        onClicked: petApp.setWakeSession(card.modelData.sessionKey, !card.modelData.wakeEnabled)
                                    }
                                }
                                Rectangle {
                                    radius: 7
                                    color: historyMa.containsMouse ? "#334DA3FF" : "#1AFFFFFF"
                                    implicitWidth: historyTxt.implicitWidth + 14; implicitHeight: 20
                                    Text {
                                        id: historyTxt; anchors.centerIn: parent
                                        text: "记录"; color: "#B9C1CE"; font.pixelSize: 9
                                    }
                                    MouseArea {
                                        id: historyMa; anchors.fill: parent; hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: function(mouse) {
                                            mouse.accepted = true
                                            panelRoot.openChat(card.modelData)
                                        }
                                    }
                                }
                            }
                        }
                        MouseArea {
                            id: cardMa
                            anchors.fill: parent
                            hoverEnabled: true
                            enabled: panelRoot.channelAvailable(card.modelData)
                            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ForbiddenCursor
                            onClicked: panelRoot.openOrigin(card.modelData)
                        }
                        // 暂时隐藏这个会话；有新活动会自动回来，不动任一 AI 的文件
                        Rectangle {
                            visible: cardMa.containsMouse || rmMa.containsMouse || coMa.containsMouse
                                     || historyMa.containsMouse
                            anchors { top: parent.top; right: parent.right; margins: 6 }
                            width: 20; height: 20; radius: 10
                            color: rmMa.containsMouse ? "#FF5D5D" : "#33FFFFFF"
                            z: 2
                            Text { anchors.centerIn: parent; text: "✕"; color: "white"; font.pixelSize: 11 }
                            MouseArea {
                                id: rmMa; anchors.fill: parent; hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: petApp.hideSession(card.modelData.sessionKey)
                            }
                        }
                        // Claude 能按 sid 安全结束独立进程;Codex 多会话共享后台,不显示此按钮。
                        Rectangle {
                            visible: card.modelData.closable === true
                                     && (cardMa.containsMouse || rmMa.containsMouse || coMa.containsMouse
                                         || historyMa.containsMouse)
                            anchors { top: parent.top; right: parent.right; topMargin: 6; rightMargin: 32 }
                            width: 20; height: 20; radius: 10
                            color: coMa.containsMouse ? "#FF9F43" : "#33FFFFFF"
                            z: 2
                            Text { anchors.centerIn: parent; text: "⏻"; color: "white"; font.pixelSize: 12 }
                            MouseArea {
                                id: coMa; anchors.fill: parent; hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    closePop.targetProvider = card.modelData.provider
                                    closePop.targetKey = card.modelData.id
                                    closePop.targetName = card.modelData.title || card.modelData.project
                                    closePop.running = (card.modelData.status === "running")
                                    closePop.visible = true
                                }
                            }
                        }
                    }
                    Text {
                        visible: panelRoot.filteredSessions.length === 0
                        anchors.centerIn: parent
                        text: panelRoot.providerFilter === "all"
                              ? "😴 最近没有 Claude 或 Codex 会话\n去开个工吧"
                              : "这个来源暂时没有会话"
                        color: "#6E7480"; font.pixelSize: 13
                        horizontalAlignment: Text.AlignHCenter
                        lineHeight: 1.4
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "Claude 实时 · Codex 最近 48 小时"; color: "#565B66"; font.pixelSize: 10 }
                    Item { Layout.fillWidth: true }
                    Text {
                        visible: (panelRoot.summary.hidden || 0) > 0
                        text: "恢复隐藏(" + (panelRoot.summary.hidden || 0) + ")"
                        color: unhMa.containsMouse ? "#9BD1FF" : "#565B66"
                        font.pixelSize: 10
                        MouseArea {
                            id: unhMa; anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: petApp.unhideSessions()
                        }
                    }
                    Text { visible: (panelRoot.summary.hidden || 0) > 0; text: "·"; color: "#565B66"; font.pixelSize: 10 }
                    Text {
                        text: "退出宠物"
                        color: quitMa.containsMouse ? "#FF8A8A" : "#565B66"
                        font.pixelSize: 10
                        MouseArea {
                            id: quitMa; anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: Qt.quit()
                        }
                    }
                }
            }

            // ════════ 页 1:聊天 ════════
            ColumnLayout {
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    Rectangle {
                        width: 8; height: 8; radius: 4
                        color: panelRoot.live ? panelRoot.stColor(panelRoot.live.status) : "#777"
                    }
                    Rectangle {
                        visible: !!panelRoot.live
                        radius: 5
                        color: panelRoot.live ? panelRoot.providerBg(panelRoot.live.provider) : "transparent"
                        implicitWidth: detailProviderTxt.implicitWidth + 10; implicitHeight: 18
                        Text {
                            id: detailProviderTxt; anchors.centerIn: parent
                            text: panelRoot.live ? panelRoot.providerName(panelRoot.live.provider) : ""
                            color: panelRoot.live ? panelRoot.providerColor(panelRoot.live.provider) : "#999"
                            font.pixelSize: 9; font.bold: true
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: panelRoot.live
                              ? panelRoot.stLabel(panelRoot.live.status, panelRoot.live.provider)
                                + " · " + panelRoot.live.project
                                + (panelRoot.live.branch ? " ⎇ " + panelRoot.live.branch : "")
                                + (panelRoot.live.model ? " · " + panelRoot.live.model : "")
                              : ""
                        color: "#9BA1AC"; font.pixelSize: 11
                        elide: Text.ElideRight
                    }
                    Rectangle {
                        radius: 8
                        color: originMa.containsMouse ? "#334DA3FF" : "#1AFFFFFF"
                        implicitWidth: originTxt.implicitWidth + 14; implicitHeight: 22
                        opacity: panelRoot.channelAvailable(panelRoot.live) ? 1 : 0.5
                        Text {
                            id: originTxt; anchors.centerIn: parent
                            text: "↗ " + (panelRoot.live ? panelRoot.live.channelName : "原会话")
                            color: "#C7CBD4"; font.pixelSize: 10
                        }
                        MouseArea {
                            id: originMa; anchors.fill: parent; hoverEnabled: true
                            enabled: panelRoot.channelAvailable(panelRoot.live)
                            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ForbiddenCursor
                            onClicked: panelRoot.openOrigin(panelRoot.live)
                        }
                    }
                }

                ListView {
                    id: msgList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true; spacing: 8
                    model: panelRoot.msgs
                    delegate: Item {
                        id: msgItem
                        required property var modelData
                        width: ListView.view.width
                        implicitHeight: bubble.height
                        Rectangle {
                            id: bubble
                            property bool me: msgItem.modelData.role === "me"
                            property bool sys: msgItem.modelData.role === "sys"
                            property real maxW: msgItem.width * 0.88 - 24
                            anchors.right: me ? parent.right : undefined
                            anchors.left: me ? undefined : parent.left
                            width: bubbleCol.implicitWidth + 24
                            height: bubbleCol.implicitHeight + 18
                            radius: 13
                            color: me ? "#3DFF9F43" : sys ? "#1A8AB4FF" : "#262934"
                            Column {
                                id: bubbleCol
                                x: 12; y: 9
                                spacing: 6
                                Flow {
                                    visible: msgItem.modelData.tools && msgItem.modelData.tools.length > 0
                                    width: bubble.maxW
                                    spacing: 4
                                    Repeater {
                                        model: msgItem.modelData.tools || []
                                        Rectangle {
                                            id: chip
                                            required property var modelData
                                            radius: 5; color: "#14FFFFFF"
                                            implicitWidth: chipTxt.implicitWidth + 10
                                            implicitHeight: 17
                                            Text { id: chipTxt; anchors.centerIn: parent; text: "🔧 " + chip.modelData; color: "#9BA1AC"; font.pixelSize: 9 }
                                        }
                                    }
                                }
                                TextEdit {
                                    visible: !!msgItem.modelData.text
                                    width: Math.min(implicitWidth, bubble.maxW)
                                    text: msgItem.modelData.text || ""
                                    color: bubble.sys ? "#9BC7FF" : "#E6E8ED"
                                    font.pixelSize: 12
                                    wrapMode: TextEdit.Wrap
                                    readOnly: true
                                    selectByMouse: true
                                    selectionColor: "#FF9F43"
                                }
                            }
                        }
                    }
                }

                RowLayout {
                    visible: petApp.busy && !!panelRoot.live && panelRoot.live.provider === "claude"
                    Layout.fillWidth: true
                    spacing: 6
                    Text {
                        text: "●●●"
                        color: "#FF9F43"; font.pixelSize: 10
                        SequentialAnimation on opacity {
                            running: petApp.busy
                            loops: Animation.Infinite
                            NumberAnimation { to: 0.25; duration: 450 }
                            NumberAnimation { to: 1; duration: 450 }
                        }
                    }
                    Text { text: "Claude 正在干活,步骤会陆续出现…"; color: "#9BA1AC"; font.pixelSize: 11 }
                    Item { Layout.fillWidth: true }
                    Rectangle {
                        radius: 8
                        color: stopMa.containsMouse ? "#4DFF5D5D" : "#33FF5D5D"
                        implicitWidth: stopTxt.implicitWidth + 14; implicitHeight: 22
                        Text { id: stopTxt; anchors.centerIn: parent; text: "■ 停止"; color: "#FFB3B3"; font.pixelSize: 10 }
                        MouseArea {
                            id: stopMa; anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: petApp.stopChat()
                        }
                    }
                }
                Rectangle {
                    visible: !!(panelRoot.live && panelRoot.live.status === "running" && !petApp.busy)
                    Layout.fillWidth: true
                    implicitHeight: 28; radius: 8; color: "#2641D98D"
                    Text {
                        anchors.centerIn: parent
                        text: panelRoot.live && panelRoot.live.provider === "codex"
                              ? "⏳ Codex 正在别处干活,建议等本轮完成再续聊"
                              : "⏳ 会话正在别处干活,等它停下来再插话"
                        color: "#8FE6BC"; font.pixelSize: 11
                    }
                }
                Rectangle {
                    visible: !!(panelRoot.live && panelRoot.live.live === true
                                && panelRoot.live.provider === "claude"
                                && panelRoot.live.status !== "running" && !petApp.busy)
                    Layout.fillWidth: true
                    implicitHeight: 28; radius: 8; color: "#26FFC44D"
                    Text {
                        anchors.centerIn: parent
                        text: "💡 该会话在" + (panelRoot.live && panelRoot.live.host ? panelRoot.live.host : "别处") + "开着,这边发消息那边不会实时显示"
                        color: "#F2D49B"; font.pixelSize: 11
                    }
                }

                Rectangle {
                    visible: !!panelRoot.live && panelRoot.live.provider === "codex"
                    Layout.fillWidth: true
                    implicitHeight: 48; radius: 12
                    color: codexTermMa.containsMouse ? "#3362D6B4" : "#2262D6B4"
                    border.width: 1; border.color: "#5262D6B4"
                    opacity: panelRoot.channelAvailable(panelRoot.live) ? 1 : 0.5
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12
                        Text { text: "◎"; color: "#62D6B4"; font.pixelSize: 16; font.bold: true }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 1
                            Text {
                                text: "在" + (panelRoot.live ? panelRoot.live.channelName : "原渠道") + "继续 Codex"
                                color: "#DDF9F1"; font.pixelSize: 12; font.bold: true
                            }
                            Text { text: "直达原会话，不丢上下文和工作目录"; color: "#86BFAF"; font.pixelSize: 9 }
                        }
                        Text { text: "↗"; color: "#A9F0DC"; font.pixelSize: 13 }
                    }
                    MouseArea {
                        id: codexTermMa; anchors.fill: parent; hoverEnabled: true
                        enabled: panelRoot.channelAvailable(panelRoot.live)
                        cursorShape: Qt.PointingHandCursor
                        onClicked: panelRoot.openOrigin(panelRoot.live)
                    }
                }

                Rectangle {
                    visible: !!panelRoot.live && panelRoot.live.provider === "claude"
                    Layout.fillWidth: true
                    radius: 14
                    color: "#23252E"
                    border.width: 1
                    border.color: inputEdit.activeFocus ? "#FF9F43" : "#343845"
                    implicitHeight: Math.min(110, Math.max(46, inputEdit.implicitHeight + 22))
                    enabled: !petApp.busy && petApp.claudeFound
                             && !!panelRoot.live && panelRoot.live.status !== "running"
                    opacity: enabled ? 1 : 0.55
                    Flickable {
                        id: inputFlick
                        anchors.fill: parent
                        anchors.margins: 11
                        contentWidth: width
                        contentHeight: inputEdit.implicitHeight
                        clip: true
                        TextEdit {
                            id: inputEdit
                            width: inputFlick.width
                            color: "#E6E8ED"
                            font.pixelSize: 13
                            wrapMode: TextEdit.Wrap
                            selectByMouse: true
                            selectionColor: "#FF9F43"
                            Keys.onReturnPressed: function(event) {
                                if (event.modifiers & Qt.ShiftModifier) {
                                    event.accepted = false
                                } else {
                                    event.accepted = true
                                    panelRoot.send()
                                }
                            }
                        }
                    }
                    Text {
                        visible: inputEdit.text.length === 0
                        anchors { left: parent.left; verticalCenter: parent.verticalCenter; leftMargin: 12 }
                        text: "继续指挥这个会话… (Enter 发送,Shift+Enter 换行)"
                        color: "#5A5F6B"; font.pixelSize: 12
                    }
                }
                RowLayout {
                    visible: !!panelRoot.live && panelRoot.live.provider === "claude"
                    Layout.fillWidth: true
                    spacing: 8
                    Rectangle {
                        id: autoEdit
                        property bool on: false
                        width: 34; height: 20; radius: 10
                        color: on ? "#FF9F43" : "#3A3D49"
                        Rectangle {
                            width: 16; height: 16; radius: 8; color: "white"
                            y: 2; x: parent.on ? 16 : 2
                            Behavior on x { NumberAnimation { duration: 120 } }
                        }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: autoEdit.on = !autoEdit.on }
                    }
                    Text { text: "自动同意文件编辑"; color: "#9BA1AC"; font.pixelSize: 11 }
                    Item { Layout.fillWidth: true }
                    Rectangle {
                        property bool sendEnabled: !petApp.busy && petApp.claudeFound
                                                   && inputEdit.text.trim().length > 0
                                                   && !!panelRoot.live && panelRoot.live.status !== "running"
                        radius: 12
                        color: sendMa.containsMouse && sendEnabled ? "#FFB061" : "#FF9F43"
                        opacity: sendEnabled ? 1 : 0.4
                        implicitWidth: sendTxt.implicitWidth + 26; implicitHeight: 30
                        Text { id: sendTxt; anchors.centerIn: parent; text: "发送 ↑"; color: "#1B1C22"; font.pixelSize: 12; font.bold: true }
                        MouseArea {
                            id: sendMa; anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: if (parent.sendEnabled) panelRoot.send()
                        }
                    }
                }
            }
            WakePanel { Layout.fillWidth: true; Layout.fillHeight: true }
        }
    }

    // 关闭会话确认弹层(结束进程)
    Rectangle {
        id: closePop
        property string targetProvider: "claude"
        property string targetKey: ""
        property string targetName: ""
        property bool running: false
        visible: false
        anchors.centerIn: parent
        width: 286; height: closeCol.implicitHeight + 32; radius: 14; z: 200
        color: "#23252E"; border.width: 1; border.color: closePop.running ? "#FF5D5D" : "#3A6EA5"
        Column {
            id: closeCol
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 16 }
            spacing: 12
            Text { text: "关闭会话"; color: "#ECEEF2"; font.pixelSize: 14; font.bold: true
                   anchors.horizontalCenter: parent.horizontalCenter }
            Text {
                width: parent.width; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter
                text: (closePop.running ? "⚠️ 它正在干活,强制关闭会中断!\n\n" : "")
                      + "结束「" + closePop.targetName + "」的进程?\n它会真正停止并从列表消失。"
                color: closePop.running ? "#FFB3B3" : "#C7CBD4"; font.pixelSize: 12; lineHeight: 1.3
            }
            Row {
                spacing: 12; anchors.horizontalCenter: parent.horizontalCenter
                Rectangle {
                    width: 92; height: 32; radius: 8; color: ccMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                    Text { anchors.centerIn: parent; text: "取消"; color: "#C7CBD4"; font.pixelSize: 12 }
                    MouseArea { id: ccMa; anchors.fill: parent; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor; onClicked: closePop.visible = false }
                }
                Rectangle {
                    width: 110; height: 32; radius: 8; color: cokMa.containsMouse ? "#FF7A6B" : "#FF5D5D"
                    Text { anchors.centerIn: parent; text: "结束进程"; color: "white"; font.pixelSize: 12; font.bold: true }
                    MouseArea { id: cokMa; anchors.fill: parent; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            petApp.closeSession(closePop.targetProvider, closePop.targetKey)
                            closePop.visible = false
                        } }
                }
            }
        }
    }
}
