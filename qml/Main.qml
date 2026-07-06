import QtQuick

// 宠物悬浮窗(主窗口)+ 会话面板 + 喂养菜单
Window {
    id: petWin
    width: 180; height: 215
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
    color: "transparent"
    visible: true
    title: "Claude Pet"

    property var summary: JSON.parse(petApp.summaryJson)
    // 初始位置由 Python 端 position_pet() 负责(多屏感知)

    // 隐藏→显示 / 锁屏→解锁后,上一只模型的渲染表面会残留成"透明轮廓"。
    // 它不在网页里(reload 没用),在 Qt 合成层 + 窗口后备缓冲。彻底清:
    //   ① 拆掉重建整个 WebEngineView(连原生合成层一起销毁)
    //   ② 轻推窗口尺寸,逼窗口服务器重新分配后备缓冲、丢弃旧快照
    // 隐藏/显示、锁屏/解锁、息屏/系统睡眠后回来,上一帧会残留成"白影"——macOS 释放了
    // WebEngine 的 GPU 表面,回来时模型还没贴纹理的那张白模型帧,卡在 Qt 合成层/窗口快照里。
    // 两级清除:
    //   reviveHard —— 销毁重建整个 WebEngineView(全新 GL 上下文)+ 推尺寸。清子层级残影。
    //   reviveOnWake —— 唤醒时还要把整窗 order-out/in,丢弃 macOS 睡眠时给窗口存的旧快照
    //                   (只重建子层清不掉它),order-in 经 onVisibleChanged 再触发 reviveHard。
    property bool _wasHidden: false
    property bool _wakeReviving: false

    // ── 双缓冲无缝重建(v1.4.8):旧的 reviveHard 是"销毁→空窗 0.3s→重建",
    // 频繁触发(每次关面板)时宠物反复消失弹回,观感就像出鬼影。现在:
    // 新表面先在 opacity 0 下加载,页面报"首帧就绪"(petApp.firstFrame)才瞬间接管、
    // 销毁旧表面 —— 旧画面全程在场:零空窗、零白闪。页面挂死时 4.5s 兜底强切。
    // (WebEngine 在 opacity 0 下照常渲染;--disable-backgrounding* 保证不被节流)
    property bool _frontIsA: true
    property bool _revivePending: false
    readonly property Item petBody: _frontIsA ? slotA.item : slotB.item

    function reviveHard() {           // 名字保留;行为已是无缝双缓冲
        if (_revivePending) return
        if (!petApp.use3d) return     // 2D 后备小猫没有 WebEngine,无影可清
        if (destroyOldTimer.running) { destroyOldTimer.stop(); _destroyOld() }
        petApp.logGhost("reviveHard (seamless)")
        _revivePending = true;
        (_frontIsA ? slotB : slotA).active = true   // 隐形加载新表面
        swapTimeout.restart()
    }
    function _finishSwap() {
        if (!_revivePending) return
        _revivePending = false
        swapTimeout.stop()
        _frontIsA = !_frontIsA        // 两面 opacity 交叉淡入 120ms
        destroyOldTimer.restart()     // 旧表面多陪跑一会再销毁,盖住合成器换帧空档
        petApp.logGhost("seamless swap done")
    }
    function _destroyOld() { (_frontIsA ? slotB : slotA).active = false }
    Timer { id: swapTimeout; interval: 4500; onTriggered: petWin._finishSwap() }
    Timer { id: destroyOldTimer; interval: 350; onTriggered: petWin._destroyOld() }

    Timer { id: wakeShowTimer; interval: 220; repeat: false; onTriggered: { petWin.visible = true; petWin._wakeReviving = false } }
    function reviveOnWake() {
        if (!petWin.visible || _wakeReviving) {       // 用户主动隐藏着就别擅自弹出来
            petApp.logGhost("reviveOnWake skipped (hidden/busy)")
            return
        }
        _wakeReviving = true
        petApp.logGhost("reviveOnWake order-out/in")
        petWin.visible = false      // order-out → 丢弃 macOS 睡眠快照
        wakeShowTimer.start()       // order-in → onVisibleChanged → reviveHard
    }
    Timer { id: nudgeTimer; interval: 60; onTriggered: petWin.width -= 12 }
    onVisibleChanged: {
        if (!visible) { _wasHidden = true; return }
        if (_wasHidden) {
            _wasHidden = false
            // 推一下窗口尺寸:逼窗口服务器重新分配后备缓冲,丢弃隐藏(锁屏)前的旧快照。
            // 这是锁屏白影的关键一步 —— 只重建 WebEngine 子层清不掉窗口级的陈旧快照
            petWin.width += 12
            nudgeTimer.start()
            reviveHard()
        }
    }

    // 3D 宠物(WebEngine)双缓冲槽位;加载失败自动退回 2D 小猫
    Loader {
        id: slotA
        anchors.fill: parent
        active: true
        opacity: petWin._frontIsA ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 120 } }
        enabled: petWin._frontIsA          // 背面的 MouseArea 不接事件
        source: petApp.use3d ? "Pet3DBody.qml" : "PetBody.qml"
        onStatusChanged: {
            if (status === Loader.Error && source !== Qt.resolvedUrl("PetBody.qml"))
                source = "PetBody.qml"
        }
    }
    Loader {
        id: slotB
        anchors.fill: parent
        active: false
        opacity: petWin._frontIsA ? 0 : 1
        Behavior on opacity { NumberAnimation { duration: 120 } }
        enabled: !petWin._frontIsA
        source: petApp.use3d ? "Pet3DBody.qml" : "PetBody.qml"
        onStatusChanged: {
            if (status === Loader.Error && source !== Qt.resolvedUrl("PetBody.qml"))
                source = "PetBody.qml"
        }
    }
    Binding {
        target: petWin.petBody; property: "mood"
        value: petWin.summary.state || "idle"
        when: petWin.petBody !== null
    }
    Binding {
        target: petWin.petBody; property: "badge"
        value: petWin.summary.total || 0
        when: petWin.petBody !== null
    }
    Binding {
        target: petWin.petBody; property: "attention"
        value: (petWin.summary.attention || 0) > 0
        when: petWin.petBody !== null
    }
    Connections {
        target: petWin.petBody
        ignoreUnknownSignals: true
        function onClicked() { panel.toggle() }
        function onRightClicked() { petMenuWin.toggle() }
        function onDragged(dx, dy) { petWin.x += dx; petWin.y += dy }
        function onDragEnded() { petApp.savePetPos(petWin.x, petWin.y) }
    }

    // 宠物说话的气泡
    Rectangle {
        id: bubble
        property string line: ""
        function show(t) { line = t; bubbleTimer.restart() }
        visible: line !== ""
        anchors.horizontalCenter: parent.horizontalCenter
        y: 2
        radius: 11
        color: "#F2FFFFFF"
        width: Math.min(bubbleTxt.implicitWidth + 20, parent.width - 8)
        height: bubbleTxt.implicitHeight + 12
        Text {
            id: bubbleTxt
            anchors.centerIn: parent
            width: Math.min(implicitWidth, bubble.width - 20)
            text: bubble.line
            color: "#2A2D38"; font.pixelSize: 11; font.bold: true
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
        }
        Timer {
            id: bubbleTimer
            interval: 2800
            onTriggered: bubble.line = ""
        }
    }
    Connections {
        target: petApp
        function onPetEvent(j) {
            var e = JSON.parse(j)
            if (e.bubble) bubble.show(e.bubble)
        }
        function onSurfaceStale() { petWin.reviveOnWake() }  // 唤醒:order-out/in + 重建
        function onFirstFrame() { petWin._finishSwap() }     // 新表面首帧就绪 → 无缝接管
        function onReviveRequest() { petWin.reviveHard() }   // 心跳丢失 → 自愈重建
    }

    // 在宠物所在屏幕内、贴着宠物就近摆一个子窗口
    function placeNear(w, ww, wh) {
        var s = petWin.screen
        var sx = s ? s.virtualX : 0
        var sy = s ? s.virtualY : 0
        var sw = s ? s.width : 1920
        var sh = s ? s.height : 1080
        var px = petWin.x - ww - 14
        if (px < sx + 8) px = petWin.x + petWin.width + 14
        if (px + ww > sx + sw - 8) px = sx + sw - ww - 8
        var py = petWin.y + petWin.height - wh
        if (py < sy + 30) py = sy + 30
        if (py + wh > sy + sh - 8) py = sy + sh - wh - 8
        w.x = px; w.y = py
    }

    // 会话/聊天面板
    Window {
        id: panel
        objectName: "panelWin"
        width: 430; height: 600
        // Qt.Tool → NSPanel:配合 Python 端的 becomesKeyOnlyIfNeeded,点按钮不抢焦点 → 宠物不失活、不出白影
        flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        color: "transparent"
        visible: false
        title: "Claude Pet 面板"

        // 显示时让 Python 给工具窗口补上 becomesKeyOnlyIfNeeded(启动时此窗口还没实例化、漏配了)
        // 面板/菜单开着时通知 Python 暂停遛弯,别让宠物带着面板跑
        // 关闭时重建宠物表面兜底清白影(聊天框打字仍会抢焦点,失活期间可能糊出白影)
        onVisibleChanged: {
            if (visible) Qt.callLater(function(){ petApp.configWindows() })
            else petWin.reviveHard()
            petApp.setUiOpen(panel.visible || petMenuWin.visible)
        }

        function toggle() {
            if (visible) { visible = false; return }
            petMenuWin.visible = false
            petWin.placeNear(panel, width, height)
            visible = true
        }

        PanelContent {
            anchors.fill: parent
            onCloseRequested: panel.visible = false
        }

        Shortcut {
            sequence: "Esc"
            onActivated: panel.visible = false
        }
    }

    // 喂养菜单(右键宠物)
    Window {
        id: petMenuWin
        objectName: "petMenuWin"
        width: 312; height: 596
        flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        color: "transparent"
        visible: false
        title: "Claude Pet 喂养"

        onVisibleChanged: {
            if (visible) Qt.callLater(function(){ petApp.configWindows() })
            else petWin.reviveHard()
            petApp.setUiOpen(panel.visible || petMenuWin.visible)
        }

        function toggle() {
            if (visible) { visible = false; return }
            panel.visible = false
            petWin.placeNear(petMenuWin, width, height)
            visible = true
        }

        PetMenu {
            anchors.fill: parent
            onCloseRequested: petMenuWin.visible = false
        }

        Shortcut {
            sequence: "Esc"
            onActivated: petMenuWin.visible = false
        }
    }
}
