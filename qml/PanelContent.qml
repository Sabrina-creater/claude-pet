import QtQuick
import QtQuick.Layouts

// 点宠物弹出的面板:会话列表 + 聊天页
Rectangle {
    id: panelRoot
    signal closeRequested()

    color: "#F215161C"
    radius: 22
    border.width: 1
    border.color: "#2BFFFFFF"

    property var sessions: JSON.parse(petApp.sessionsJson)
    property var summary: JSON.parse(petApp.summaryJson)
    property var current: null
    property var msgs: []

    onMsgsChanged: Qt.callLater(function() { msgList.positionViewAtEnd() })

    function findLive(cur, list) {
        if (!cur) return null
        for (var i = 0; i < list.length; i++)
            if (list[i].id === cur.id) return list[i]
        return cur
    }
    property var live: findLive(current, sessions)

    // 聊天页自动跟读:该会话的存档有新写入(别处续聊/桌面端在干活)就重读历史
    property int histStamp: 0
    onSessionsChanged: {
        if (!current || !live || petApp.busy) return
        if ((live.lastActive || 0) > histStamp) {
            histStamp = live.lastActive
            petApp.loadHistory(live.path)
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
    function stLabel(s) {
        if (s === "running") return "正在干活"
        if (s === "open_waiting") return "开着 · 等你"
        if (s === "open_stalled") return "开着 · 可能等授权"
        if (s === "waiting") return "等你回复"
        if (s === "stalled") return "已中断"
        return "空闲"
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
        petApp.loadHistory(s.path)
        Qt.callLater(function() { inputEdit.forceActiveFocus() })
    }

    function send() {
        var t = inputEdit.text.trim()
        if (!t || petApp.busy || !live) return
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
            // 续聊可能 fork 出新 session id,跟过去
            if (r.session_id && panelRoot.current && r.session_id !== panelRoot.current.id) {
                var c = JSON.parse(JSON.stringify(panelRoot.current))
                c.id = r.session_id
                panelRoot.current = c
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
                visible: !!panelRoot.current
                width: 28; height: 28; radius: 14
                color: backMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                Text { anchors.centerIn: parent; text: "‹"; color: "#ECEEF2"; font.pixelSize: 18 }
                MouseArea {
                    id: backMa; anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { panelRoot.current = null; panelRoot.msgs = [] }
                }
            }
            Text {
                Layout.fillWidth: true
                text: panelRoot.current && panelRoot.live
                      ? (panelRoot.live.title || panelRoot.live.project)
                      : "🐾 我的 Claude 会话"
                color: "#ECEEF2"; font.pixelSize: 15; font.bold: true
                elide: Text.ElideRight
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
            currentIndex: panelRoot.current ? 1 : 0

            // ════════ 页 0:会话列表 ════════
            ColumnLayout {
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    text: "开着 " + (summary.open || 0) + " 个会话 · "
                        + (summary.running || 0) + " 个在跑 · 实时同步"
                    color: "#9BA1AC"; font.pixelSize: 12
                }
                Rectangle {
                    visible: !petApp.claudeFound
                    Layout.fillWidth: true
                    implicitHeight: 30; radius: 8; color: "#33FF5D5D"
                    Text {
                        anchors.centerIn: parent
                        text: "⚠️ 未找到 claude 命令,聊天功能不可用"
                        color: "#FFB3B3"; font.pixelSize: 11
                    }
                }
                ListView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true; spacing: 8
                    model: panelRoot.sessions
                    delegate: Rectangle {
                        id: card
                        required property var modelData
                        width: ListView.view.width
                        radius: 14
                        color: cardMa.containsMouse ? "#2A2D38" : "#23252E"
                        implicitHeight: cardCol.implicitHeight + 22

                        Column {
                            id: cardCol
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 11 }
                            spacing: 5
                            RowLayout {
                                width: parent.width
                                spacing: 6
                                Rectangle { width: 8; height: 8; radius: 4; color: panelRoot.stColor(card.modelData.status) }
                                Text {
                                    text: card.modelData.project
                                    color: "#ECEEF2"; font.pixelSize: 13; font.bold: true
                                    elide: Text.ElideRight
                                    Layout.maximumWidth: 120
                                }
                                Rectangle {
                                    visible: !!card.modelData.branch
                                    radius: 5; color: "#1AFFFFFF"
                                    implicitWidth: brTxt.implicitWidth + 10; implicitHeight: 16
                                    Text { id: brTxt; anchors.centerIn: parent; text: "⎇ " + card.modelData.branch; color: "#9BA1AC"; font.pixelSize: 9 }
                                }
                                Rectangle {
                                    visible: !!card.modelData.host
                                    radius: 5; color: "#264DA3FF"
                                    implicitWidth: hostTxt.implicitWidth + 10; implicitHeight: 16
                                    Text { id: hostTxt; anchors.centerIn: parent; text: card.modelData.host; color: "#9BC7FF"; font.pixelSize: 9 }
                                }
                                Item { Layout.fillWidth: true }
                                Text {
                                    text: panelRoot.stLabel(card.modelData.status)
                                    color: panelRoot.stColor(card.modelData.status)
                                    font.pixelSize: 11
                                }
                                Text { text: card.modelData.ago; color: "#6E7480"; font.pixelSize: 11 }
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
                        }
                        MouseArea {
                            id: cardMa
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: panelRoot.openChat(card.modelData)
                        }
                        // 从列表移除(隐藏)这个会话 —— 不动 Claude 的文件
                        Rectangle {
                            visible: cardMa.containsMouse || rmMa.containsMouse || coMa.containsMouse
                            anchors { top: parent.top; right: parent.right; margins: 6 }
                            width: 20; height: 20; radius: 10
                            color: rmMa.containsMouse ? "#FF5D5D" : "#33FFFFFF"
                            z: 2
                            Text { anchors.centerIn: parent; text: "✕"; color: "white"; font.pixelSize: 11 }
                            MouseArea {
                                id: rmMa; anchors.fill: parent; hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: petApp.hideSession(card.modelData.id)
                            }
                        }
                        // 关闭会话(结束进程)—— 真正停掉那个 claude
                        Rectangle {
                            visible: cardMa.containsMouse || rmMa.containsMouse || coMa.containsMouse
                            anchors { top: parent.top; right: parent.right; topMargin: 6; rightMargin: 32 }
                            width: 20; height: 20; radius: 10
                            color: coMa.containsMouse ? "#FF9F43" : "#33FFFFFF"
                            z: 2
                            Text { anchors.centerIn: parent; text: "⏻"; color: "white"; font.pixelSize: 12 }
                            MouseArea {
                                id: coMa; anchors.fill: parent; hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    closePop.targetKey = card.modelData.id
                                    closePop.targetName = card.modelData.title || card.modelData.project
                                    closePop.running = (card.modelData.status === "running")
                                    closePop.visible = true
                                }
                            }
                        }
                    }
                    Text {
                        visible: panelRoot.sessions.length === 0
                        anchors.centerIn: parent
                        text: "😴 当前没有开着的 Claude 会话\n去开个工吧"
                        color: "#6E7480"; font.pixelSize: 13
                        horizontalAlignment: Text.AlignHCenter
                        lineHeight: 1.4
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "开/关会话实时同步"; color: "#565B66"; font.pixelSize: 10 }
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
                    Text {
                        Layout.fillWidth: true
                        text: panelRoot.live
                              ? panelRoot.stLabel(panelRoot.live.status) + " · " + panelRoot.live.project
                                + (panelRoot.live.branch ? " ⎇ " + panelRoot.live.branch : "")
                              : ""
                        color: "#9BA1AC"; font.pixelSize: 11
                        elide: Text.ElideRight
                    }
                    Rectangle {
                        radius: 8
                        color: termMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                        implicitWidth: termTxt.implicitWidth + 14; implicitHeight: 22
                        Text { id: termTxt; anchors.centerIn: parent; text: "⌘ 在终端打开"; color: "#C7CBD4"; font.pixelSize: 10 }
                        MouseArea {
                            id: termMa; anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: if (panelRoot.live) petApp.openTerminal(panelRoot.live.cwd, panelRoot.live.id)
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
                    visible: petApp.busy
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
                        text: "⏳ 会话正在别处干活,等它停下来再插话"
                        color: "#8FE6BC"; font.pixelSize: 11
                    }
                }
                Rectangle {
                    visible: !!(panelRoot.live && panelRoot.live.live === true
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
        }
    }

    // 关闭会话确认弹层(结束进程)
    Rectangle {
        id: closePop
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
                        onClicked: { petApp.closeSession(closePop.targetKey); closePop.visible = false } }
                }
            }
        }
    }
}
