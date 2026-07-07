import QtQuick
import QtWebEngine
import QtWebChannel

// 3D 宠物本体:透明 WebEngineView 跑 Three.js,鼠标交互全部在 QML 层处理
Item {
    id: root
    property string mood: "idle"   // 兼容旧接口;3D 姿态由桥上的 petJson 驱动
    property int badge: 0
    property bool attention: false
    signal clicked()
    signal rightClicked()
    signal dragged(real dx, real dy)
    signal dragEnded()

    // 表面身份:双缓冲两个槽各是一个实例,页面把 vid 附在 firstFrame 回报上,
    // Main.qml 只接受"正在等的那个新表面"的首帧 —— 旧页面 reload 后再发不算数
    readonly property string vid: "" + Date.now() + "-" + Math.floor(Math.random() * 1e6)

    WebChannel { id: channel }
    Component.onCompleted: channel.registerObjects({ "petApp": petApp })

    // 窗口隐藏/显示、锁屏解锁后,QtWebEngine 会残留上一次的旧渲染表面(贴在透明画布后
    // 形成"白影")。reload 换一张干净表面彻底消除。由 Main 在窗口重新可见时调用。
    function reloadWeb() { web.reload() }

    WebEngineView {
        id: web
        anchors.fill: parent
        url: petApp.webUrl + (petApp.webUrl.indexOf("?") >= 0 ? "&" : "?") + "vid=" + root.vid
        backgroundColor: "transparent"
        webChannel: channel
        onRenderProcessTerminated: function(status, code) {
            // 睡眠期间系统会杀渲染进程,以前这里只进 console(没人看得见)——记进 ghost.log 留痕
            console.warn("WebEngine 渲染进程退出:", status, code, "→ reload")
            petApp.logGhost("renderProcessTerminated status=" + status + " code=" + code + " vid=" + root.vid)
            reloadTimer.start()
        }
        onJavaScriptConsoleMessage: function(level, message, line, source) {
            if (level > 0 || message.indexOf("[anim]") === 0)
                console.log("[web]", message)
        }
        Timer { id: reloadTimer; interval: 600; onTriggered: web.reload() }
    }

    // 会话数角标(沿用 2D 版样式)
    Rectangle {
        visible: root.badge > 0
        x: parent.width - 30; y: 26
        width: 26; height: 26; radius: 13
        color: root.attention ? "#FF5D5D" : "#4DA3FF"
        border.width: 2; border.color: "#33FFFFFF"
        Text {
            anchors.centerIn: parent
            text: root.badge > 99 ? "99+" : root.badge
            color: "white"
            font.pixelSize: root.badge > 9 ? 10 : 12
            font.bold: true
        }
    }

    // 单击 = 面板;双击 = 摸摸;拖动 = 移动;右键 = 喂养菜单
    Timer {
        id: clickTimer
        interval: 230
        onTriggered: root.clicked()
    }
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: Qt.PointingHandCursor
        property point pressPos
        property bool moved: false
        onPressed: function(mouse) {
            pressPos = Qt.point(mouse.x, mouse.y); moved = false
            petApp.setInteracting(true)   // 按住/拖动期间暂停遛弯
        }
        onPositionChanged: function(mouse) {
            if (!pressed) return
            var dx = mouse.x - pressPos.x
            var dy = mouse.y - pressPos.y
            if (!moved && Math.abs(dx) + Math.abs(dy) > 6) moved = true
            if (moved) root.dragged(dx, dy)
        }
        // 抓取被抢(弹窗/锁屏/表面重建)时只会收到 canceled,不补这个 _interacting 会卡死、遛弯停摆
        onCanceled: petApp.setInteracting(false)
        onReleased: function(mouse) {
            petApp.setInteracting(false)
            if (moved) { root.dragEnded(); return }
            if (mouse.button === Qt.RightButton) { root.rightClicked(); return }
            if (clickTimer.running) {          // 230ms 内第二次点 = 双击摸摸
                clickTimer.stop()
                petApp.strokePet()
            } else {
                clickTimer.start()
            }
        }
    }
}
