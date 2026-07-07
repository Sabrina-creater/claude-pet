import QtQuick

// 宠物悬浮窗(主窗口)+ 会话面板 + 喂养菜单
Window {
    id: petWin
    width: 180; height: 215
    // NoDropShadow 是白影修复的核心之一:透明无边框窗口的 NSWindow 阴影快照由
    // WindowServer 缓存,且在这种窗口上不会自动失效(Apple 已知缺陷 rdar://27121204),
    // 锁屏前的旧帧会以"白影"形式贴在活内容后面,重建 WebEngine/order-out-in 都清不掉。
    // 从创建起就没有阴影 → 这份快照根本不存在。宠物自带贴脚影子,不损失观感。
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint
    color: "transparent"
    visible: true
    title: "Claude Pet"

    property var summary: JSON.parse(petApp.summaryJson)
    // 初始位置由 Python 端 position_pet() 负责(多屏感知)

    // ── 宠物显示大小:窗口按系数缩放,Three.js 画布 anchors.fill 自动跟随。
    // 注意不能把 width 写成绑定 —— nudge(width += 12)会打断绑定,改用函数式赋值;
    // 缩放时保持"脚底中心"不动,宠物原地变大变小,不会瞬移
    function applyScale() {
        var s = petApp.petScale
        var nw = Math.round(180 * s), nh = Math.round(215 * s)
        if (nw === width && nh === height) return
        x += Math.round((width - nw) / 2)
        y += height - nh
        width = nw; height = nh
    }
    Component.onCompleted: applyScale()
    Connections {
        target: petApp
        function onPetScaleChanged() { petWin.applyScale() }
    }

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
    property string _expectedVid: ""   // 正在等首帧的新表面身份;别的页面发的 firstFrame 不作数
    property bool _hibernated: false   // 锁屏冬眠中:web 层已整体熄灭,解锁后冷启动
    readonly property Item petBody: _frontIsA ? slotA.item : slotB.item

    function reviveHard() {           // 名字保留;行为已是无缝双缓冲
        if (_revivePending) return
        if (!petApp.use3d) return     // 2D 后备小猫没有 WebEngine,无影可清
        if (destroyOldTimer.running) { destroyOldTimer.stop(); _destroyOld() }
        _revivePending = true
        var back = _frontIsA ? slotB : slotA
        back.active = true            // 隐形加载新表面
        _expectedVid = (back.item && back.item.vid) ? back.item.vid : ""
        petApp.logGhost("reviveHard (seamless) expect vid=" + _expectedVid)
        swapTimeout.restart()
    }
    function _finishSwap() {
        if (!_revivePending) return
        _revivePending = false
        _expectedVid = ""
        swapTimeout.stop()
        _frontIsA = !_frontIsA        // 两面 opacity 交叉淡入 120ms
        destroyOldTimer.restart()     // 旧表面多陪跑一会再销毁,盖住合成器换帧空档
        petApp.logGhost("seamless swap done")
    }
    function _destroyOld() { (_frontIsA ? slotB : slotA).active = false }
    // 兜底强切 8s:真宠物解码(动画宠物逐帧 decode)最长可到 4s+,兜底不能抢在
    // 真首帧前面把半成品端上台面;强切前旧表面一直在场,不会出现空窗
    Timer { id: swapTimeout; interval: 8000; onTriggered: petWin._finishSwap() }
    Timer { id: destroyOldTimer; interval: 350; onTriggered: petWin._destroyOld() }

    // 锁屏冬眠:整个 web 层熄灭 —— 锁屏/睡眠期间没有任何表面存在,系统想拍快照
    // 也只能拍到全透明;渲染进程被系统杀掉也无所谓(根本没有页面)。Python 侧随后
    // 会藏窗 + 销毁原生窗口。解锁后 wakeup() 冷启动:空台面上无缝加载真宠物。
    function hibernate() {
        _hibernated = true
        swapTimeout.stop(); destroyOldTimer.stop(); nudgeTimer.stop()
        _revivePending = false
        _expectedVid = ""
        if (petApp.use3d) { slotA.active = false; slotB.active = false }
        petApp.logGhost("hibernate: web layer down")
    }
    function wakeup() {
        if (!_hibernated) return
        _hibernated = false
        _wasHidden = false
        if (!petApp.use3d) return
        _frontIsA = true              // 台面为空(slotA 已灭),reviveHard 在 slotB 冷启动,
        reviveHard()                  // 真首帧到了才淡入 —— 中间没有任何半成品上屏
    }

    Timer { id: wakeShowTimer; interval: 220; repeat: false; onTriggered: { petWin.visible = true; petWin._wakeReviving = false } }
    function reviveOnWake() {
        // 用户主动隐藏着就别擅自弹出来;换面正在进行时也别拦腰 order-out(交叉淡入/
        // 销毁旧面的 350ms 窗口被打断,恰是历史白影的定妆时机之一)
        if (!petWin.visible || _wakeReviving || _revivePending || destroyOldTimer.running) {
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
            if (_hibernated) return   // 解锁冷启动走 wakeup(),不做 nudge/revive
            // 推一下窗口尺寸:逼窗口服务器重新分配后备缓冲,丢弃隐藏前的旧快照。
            // restart 而非 start:60ms 内连续隐藏/显示时 start 是空操作,宽度会累加漂移
            petWin.width += 12
            nudgeTimer.restart()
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
        function onFirstFrame(vid) {                         // 新表面首帧就绪 → 无缝接管
            // 只认正在等的那个新表面:崩溃后自动 reload 的旧页面/初次启动的页面
            // 也会报 firstFrame,拿它们当"新表面就绪"会把半成品换上台面
            if (!petWin._revivePending) return
            if (vid !== petWin._expectedVid) {
                petApp.logGhost("firstFrame IGNORED vid=" + vid + " expected=" + petWin._expectedVid)
                return
            }
            petWin._finishSwap()
        }
        function onReviveRequest() { petWin.reviveHard() }   // 心跳丢失 → 自愈重建
        function onHibernateReq() { petWin.hibernate() }     // 锁屏:web 层整体熄灭
        function onWakeupReq() { petWin.wakeup() }           // 解锁:冷启动真宠物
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
        // 400 宽:装得下状态条右侧数值、四个投喂/互动按钮、大小百分比和标题栏全部按钮
        // (312 时新增的 ⏻/大小行会把右缘内容挤出窗外)
        width: 400; height: 632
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
