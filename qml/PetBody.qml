import QtQuick

// 橙色小猫本体:纯 QML 形状,无图片资源
Item {
    id: root
    property string mood: "idle"   // working | attention | idle | sleep
    property int badge: 0
    property bool attention: false
    signal clicked()
    signal rightClicked()
    signal dragged(real dx, real dy)
    signal dragEnded()

    property real bounce: 0
    onMoodChanged: {
        if (mood !== "working") bounce = 0
        if (mood !== "attention") cat.rotation = 0
    }

    SequentialAnimation {
        running: root.mood === "working"
        loops: Animation.Infinite
        NumberAnimation { target: root; property: "bounce"; to: -7; duration: 270; easing.type: Easing.OutQuad }
        NumberAnimation { target: root; property: "bounce"; to: 0; duration: 270; easing.type: Easing.InQuad }
    }

    // 地上的影子
    Rectangle {
        width: 64 + root.bounce * 1.6; height: 11; radius: 5.5
        color: "#2E000000"
        anchors.horizontalCenter: parent.horizontalCenter
        y: 124
    }

    Item {
        id: cat
        width: 108; height: 104
        anchors.horizontalCenter: parent.horizontalCenter
        y: 18 + root.bounce
        property real eyeH: 16

        SequentialAnimation {
            running: root.mood === "attention"
            loops: Animation.Infinite
            NumberAnimation { target: cat; property: "rotation"; to: -5; duration: 90 }
            NumberAnimation { target: cat; property: "rotation"; to: 5; duration: 150 }
            NumberAnimation { target: cat; property: "rotation"; to: 0; duration: 90 }
            PauseAnimation { duration: 1100 }
        }

        transform: Scale { id: breath; origin.x: 54; origin.y: 95; yScale: 1 }
        SequentialAnimation {
            running: true
            loops: Animation.Infinite
            NumberAnimation { target: breath; property: "yScale"; to: 1.035; duration: 1600; easing.type: Easing.InOutSine }
            NumberAnimation { target: breath; property: "yScale"; to: 1.0; duration: 1600; easing.type: Easing.InOutSine }
        }

        // 耳朵
        Rectangle { x: 10; y: 5; width: 30; height: 30; radius: 9; rotation: 45; color: "#F08A36" }
        Rectangle { x: 68; y: 5; width: 30; height: 30; radius: 9; rotation: 45; color: "#F08A36" }
        Rectangle { x: 17; y: 12; width: 15; height: 15; radius: 5; rotation: 45; color: "#FFC9A3" }
        Rectangle { x: 76; y: 12; width: 15; height: 15; radius: 5; rotation: 45; color: "#FFC9A3" }

        // 身体
        Rectangle {
            x: 2; y: 16; width: 104; height: 88; radius: 41
            gradient: Gradient {
                GradientStop { position: 0; color: "#FFB25E" }
                GradientStop { position: 1; color: "#F08A36" }
            }
        }

        // 眼睛(高度变化实现眨眼/睡觉眯眼)
        Rectangle {
            x: 31; width: 12; radius: 6; color: "#3A2A1C"
            height: root.mood === "sleep" ? 3 : cat.eyeH
            y: 55 - height / 2
            Behavior on height { NumberAnimation { duration: 60 } }
        }
        Rectangle {
            x: 65; width: 12; radius: 6; color: "#3A2A1C"
            height: root.mood === "sleep" ? 3 : cat.eyeH
            y: 55 - height / 2
            Behavior on height { NumberAnimation { duration: 60 } }
        }

        // 腮红
        Rectangle { x: 19; y: 64; width: 14; height: 8; radius: 4; color: "#73FF8FA3" }
        Rectangle { x: 75; y: 64; width: 14; height: 8; radius: 4; color: "#73FF8FA3" }

        // 嘴
        Text {
            y: 60; width: 108
            horizontalAlignment: Text.AlignHCenter
            text: "ω"; color: "#7A4318"
            font.pixelSize: 15; font.bold: true
        }
    }

    SequentialAnimation {
        id: blinkAnim
        NumberAnimation { target: cat; property: "eyeH"; to: 3; duration: 70 }
        NumberAnimation { target: cat; property: "eyeH"; to: 16; duration: 110 }
    }
    Timer {
        interval: 3000; repeat: true
        running: root.mood !== "sleep"
        onTriggered: { blinkAnim.start(); interval = 2200 + Math.random() * 3200 }
    }

    // 思考点点(干活时)
    Row {
        visible: root.mood === "working"
        anchors.horizontalCenter: parent.horizontalCenter
        y: 2; spacing: 5
        Repeater {
            model: 3
            Rectangle {
                id: dot
                required property int index
                width: 7; height: 7; radius: 3.5; color: "#9BD1FF"
                SequentialAnimation on opacity {
                    running: root.mood === "working"
                    loops: Animation.Infinite
                    PauseAnimation { duration: dot.index * 170 }
                    NumberAnimation { to: 0.15; duration: 300 }
                    NumberAnimation { to: 1; duration: 300 }
                }
            }
        }
    }

    // 睡觉 zzz
    Text {
        visible: root.mood === "sleep"
        text: "💤"; x: 92; font.pixelSize: 15
        SequentialAnimation on y {
            running: root.mood === "sleep"
            loops: Animation.Infinite
            NumberAnimation { from: 16; to: 7; duration: 1300; easing.type: Easing.InOutSine }
            NumberAnimation { from: 7; to: 16; duration: 1300; easing.type: Easing.InOutSine }
        }
    }

    // 会话数角标
    Rectangle {
        visible: root.badge > 0
        x: parent.width - 32; y: 4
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
        onCanceled: petApp.setInteracting(false)   // 抓取被抢时防 _interacting 卡死
        onReleased: function(mouse) {
            petApp.setInteracting(false)
            if (moved) root.dragEnded()
            else if (mouse.button === Qt.RightButton) root.rightClicked()
            else root.clicked()
        }
    }
}
