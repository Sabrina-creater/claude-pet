import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: root
    property var wake: JSON.parse(petApp.wakeJson)
    spacing: 9

    component Action: Rectangle {
        id: action
        property string text: ""
        property bool accent: false
        signal tapped()
        implicitWidth: label.implicitWidth + 18
        implicitHeight: 28
        radius: 8
        color: accent ? "#334DA3FF" : (hover.containsMouse ? "#33FFFFFF" : "#1AFFFFFF")
        Accessible.role: Accessible.Button
        Accessible.name: text
        Accessible.onPressAction: tapped()
        Text { id: label; anchors.centerIn: parent; text: action.text; color: "#C7CBD4"; font.pixelSize: 11 }
        MouseArea {
            id: hover; anchors.fill: parent; hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: action.tapped()
        }
    }

    RowLayout {
        Layout.fillWidth: true
        ColumnLayout {
            Layout.fillWidth: true; spacing: 3
            Text { text: "额度恢复后，在原页面继续"; color: "#ECEEF2"; font.pixelSize: 14; font.bold: true }
            Text {
                text: root.wake.enabled ? "已开启 · " + root.wake.pending + " 个会话等待处理" : "已暂停 · 等待记录会保留"
                color: root.wake.enabled ? "#8FE6BC" : "#9BA1AC"; font.pixelSize: 11
            }
        }
        Action {
            text: root.wake.enabled ? "暂停全部" : "开启唤醒"
            accent: root.wake.enabled
            onTapped: petApp.setWakeEnabled(!root.wake.enabled)
        }
    }
    Text {
        Layout.fillWidth: true
        text: root.wake.quota.label || "Codex 额度暂不可读"
        color: "#9BA1AC"; font.pixelSize: 11; wrapMode: Text.Wrap
    }
    RowLayout {
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true
            text: root.wake.background ? "Claude VS Code · 后台通道已连接" : "Claude VS Code · 等待安装或重新加载后台通道"
            color: root.wake.background ? "#8FE6BC" : "#FFC44D"
            font.pixelSize: 11; wrapMode: Text.Wrap
        }
        Action { text: "安装 / 修复"; onTapped: petApp.installWakeBridge() }
    }
    Rectangle {
        visible: !root.wake.accessibility
        Layout.fillWidth: true
        implicitHeight: permissionCol.implicitHeight + 18
        radius: 10; color: "#26FFC44D"
        ColumnLayout {
            id: permissionCol
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 9 }
            Text {
                Layout.fillWidth: true
                text: "Claude VS Code 后台唤醒无需辅助功能。其他渠道仍需辅助功能权限，并在解锁后发送。"
                color: "#F2D49B"; font.pixelSize: 11; wrapMode: Text.Wrap
            }
            Action { text: "打开辅助功能设置"; onTapped: petApp.requestWakePermission() }
        }
    }
    Text {
        visible: !!root.wake.lastCheck
        Layout.fillWidth: true
        text: root.wake.lastCheck || ""
        color: "#9BC7FF"; font.pixelSize: 11; wrapMode: Text.Wrap
    }
    ListView {
        Layout.fillWidth: true; Layout.fillHeight: true
        clip: true; spacing: 8
        model: root.wake.rows
        delegate: Rectangle {
            id: row
            required property var modelData
            width: ListView.view.width
            implicitHeight: content.implicitHeight + 20
            radius: 12; color: "#23252E"
            ColumnLayout {
                id: content
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 10 }
                spacing: 5
                Text {
                    Layout.fillWidth: true
                    text: row.modelData.target.title || row.modelData.target.project
                    color: "#ECEEF2"; font.pixelSize: 12; font.bold: true
                    wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: (row.modelData.target.channelName || "原渠道") + " · " + row.modelData.label
                    color: row.modelData.state === "running" ? "#8FE6BC" : "#FFC44D"
                    font.pixelSize: 11
                }
                Text {
                    visible: !!row.modelData.resetLabel && row.modelData.state === "waiting_quota"
                    text: "预计恢复 " + row.modelData.resetLabel + " · "
                          + (row.modelData.remaining > 0 ? Math.ceil(row.modelData.remaining / 60) + " 分钟后检查" : "等待唤醒")
                    color: "#9BA1AC"; font.pixelSize: 10
                }
                Text {
                    visible: !!row.modelData.detail
                    Layout.fillWidth: true
                    text: row.modelData.detail || ""
                    color: "#9BA1AC"; font.pixelSize: 10; wrapMode: Text.Wrap
                }
                RowLayout {
                    spacing: 6
                    Action { text: "检查原页"; onTapped: petApp.checkWakePage(row.modelData.key) }
                    Action {
                        text: "立即重试"
                        visible: row.modelData.state === "waiting_quota" || row.modelData.state === "waiting_page" || row.modelData.state === "needs_user"
                        onTapped: petApp.retryWake(row.modelData.key)
                    }
                    Item { Layout.fillWidth: true }
                    Action {
                        text: row.modelData.state === "paused" ? "恢复" : "暂停"
                        onTapped: petApp.setWakeSession(row.modelData.key, row.modelData.state === "paused")
                    }
                }
            }
        }
        Text {
            visible: root.wake.rows.length === 0
            anchors.centerIn: parent
            width: parent.width - 24
            text: "尚未发现额度中断\n开启后自动监控 App 和 VS Code 会话"
            color: "#777D89"; font.pixelSize: 12
            horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; lineHeight: 1.5
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true
            text: "Claude VS Code 支持锁屏续跑；请保留原标签页\n已有草稿、等待授权或电脑睡眠时无法续跑"
            color: "#777D89"; font.pixelSize: 10
        }
        Action { text: "查看记录"; onTapped: petApp.openWakeLog() }
    }
}
