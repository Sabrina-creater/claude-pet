import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQml.Models

// 右键宠物弹出的喂养面板:状态条 + 喂食/互动 + 形象切换(内置 + 用户上传)
Rectangle {
    id: menuRoot
    signal closeRequested()

    color: "#F215161C"
    radius: 22
    border.width: 1
    border.color: "#2BFFFFFF"

    property var pet: JSON.parse(petApp.petJson || "{}")
    property string pref: petApp.preferredSpecies || "cat"   // 首选(默认)形象

    // 只保留 3 个官方高级模型(不可删);realdog 在"我的模型"区
    property var speciesList: [
        { key: "realcat",  emoji: "🐈", name: "高级猫" },
        { key: "realfox",  emoji: "🦊", name: "高级狐狸" },
        { key: "realbird", emoji: "🦜", name: "高级鹦鹉" }
    ]
    // "我的模型"区列表:受保护的我的狗 + 用户上传(来自 Python)
    property var myModels: JSON.parse(petApp.myModelsJson || "[]")
    // 用户上传的模型(来自 Python),并成完整形象列表
    property var userModels: JSON.parse(petApp.userModelsJson || "[]")
    property var allSpecies: {
        var u = myModels.map(function (m) {
            return { key: m.key, emoji: m.emoji, name: m.name, user: true }
        })
        return speciesList.concat(u)
    }
    function speciesInfo(key) {
        for (var i = 0; i < allSpecies.length; i++)
            if (allSpecies[i].key === key) return allSpecies[i]
        return speciesList[0]
    }

    FileDialog {
        id: modelDialog
        title: "选择 3D 模型 (.glb / .gltf)"
        nameFilters: ["3D 模型 (*.glb *.gltf *.GLB *.GLTF)", "所有文件 (*)"]
        onAccepted: petApp.importModel(selectedFile)
    }
    FileDialog {
        id: animDialog
        title: "选择动作素材 (照片/视频会自动 AI 抠图)"
        // 大小写都要列:iPhone 隔空投送/导出的是大写 .MOV/.HEIC,原生面板按 glob 匹配会置灰小写规则外的文件
        nameFilters: [
            "动画/视频/照片 (*.gif *.webp *.apng *.png *.jpg *.jpeg *.heic *.mp4 *.mov *.m4v *.webm *.GIF *.WEBP *.PNG *.JPG *.JPEG *.HEIC *.MP4 *.MOV *.M4V *.WEBM)",
            "所有文件 (*)"
        ]
        onAccepted: petApp.importSlotAnim(slotPop.targetKey, slotPop.pendingSlot, selectedFile)
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 10

        // ── 标题:形象 + 等级
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Text { text: menuRoot.speciesInfo(menuRoot.pet.species).emoji; font.pixelSize: 30 }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                RowLayout {
                    spacing: 8
                    Text {
                        text: menuRoot.speciesInfo(menuRoot.pet.species).name
                        color: "#ECEEF2"; font.pixelSize: 15; font.bold: true
                    }
                    Rectangle {
                        radius: 6; color: "#26FF9F43"
                        implicitWidth: lvTxt.implicitWidth + 12; implicitHeight: 17
                        Text {
                            id: lvTxt; anchors.centerIn: parent
                            text: "Lv." + (menuRoot.pet.level || 1)
                            color: "#FFB061"; font.pixelSize: 10; font.bold: true
                        }
                    }
                }
                // 经验条
                Rectangle {
                    Layout.fillWidth: true
                    height: 5; radius: 2.5; color: "#3A3D49"
                    Rectangle {
                        width: parent.width * (menuRoot.pet.xpInLevel || 0) / 100
                        height: parent.height; radius: 2.5; color: "#FF9F43"
                        Behavior on width { NumberAnimation { duration: 300 } }
                    }
                }
            }
            // ⭐ 设当前形象为默认(开机加载它)
            Rectangle {
                property bool isPref: menuRoot.pet.species === menuRoot.pref
                width: 28; height: 28; radius: 14
                color: starMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                Text {
                    anchors.centerIn: parent
                    text: parent.isPref ? "⭐" : "☆"
                    color: parent.isPref ? "#FFD24D" : "#9BA1AC"; font.pixelSize: 15
                }
                MouseArea {
                    id: starMa; anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: petApp.setPreferred(menuRoot.pet.species)
                }
                Rectangle {
                    visible: starMa.containsMouse
                    anchors.bottom: parent.top; anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottomMargin: 3
                    radius: 6; color: "#E62A2D38"; implicitWidth: stTip.implicitWidth + 12; implicitHeight: 19
                    Text { id: stTip; anchors.centerIn: parent
                           text: parent.parent.isPref ? "已是默认形象" : "设为默认形象"
                           color: "#ECEEF2"; font.pixelSize: 10 }
                }
            }
            // ⏻ 退出:菜单栏图标可能被刘海/图标整理工具挤掉,退出不能只依赖托盘
            Rectangle {
                width: 28; height: 28; radius: 14
                color: qtMa.containsMouse ? "#33FF5D5D" : "#1AFFFFFF"
                Text { anchors.centerIn: parent; text: "⏻"
                       color: qtMa.containsMouse ? "#FF8484" : "#9BA1AC"; font.pixelSize: 13 }
                MouseArea {
                    id: qtMa; anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: petApp.quitApp()
                }
                Rectangle {
                    visible: qtMa.containsMouse
                    anchors.bottom: parent.top; anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottomMargin: 3
                    radius: 6; color: "#E62A2D38"; implicitWidth: qtTip.implicitWidth + 12; implicitHeight: 19
                    Text { id: qtTip; anchors.centerIn: parent; text: "退出宠物"
                           color: "#ECEEF2"; font.pixelSize: 10 }
                }
            }
            Rectangle {
                width: 28; height: 28; radius: 14
                color: clMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                Text { anchors.centerIn: parent; text: "✕"; color: "#ECEEF2"; font.pixelSize: 12 }
                MouseArea {
                    id: clMa; anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: menuRoot.closeRequested()
                }
            }
        }

        // ── 三条状态
        Repeater {
            model: [
                { icon: "🍗", label: "饱食", key: "hunger",    color: "#FF9F43" },
                { icon: "💗", label: "心情", key: "happiness", color: "#FF7BAC" },
                { icon: "⚡", label: "精力", key: "energy",    color: "#4DA3FF" }
            ]
            RowLayout {
                id: statRow
                required property var modelData
                Layout.fillWidth: true
                spacing: 8
                Text { text: statRow.modelData.icon; font.pixelSize: 13 }
                Text {
                    text: statRow.modelData.label
                    color: "#9BA1AC"; font.pixelSize: 11
                    Layout.preferredWidth: 28
                }
                Rectangle {
                    Layout.fillWidth: true
                    height: 9; radius: 4.5; color: "#3A3D49"
                    Rectangle {
                        property real v: menuRoot.pet[statRow.modelData.key] || 0
                        width: parent.width * v / 100
                        height: parent.height; radius: 4.5
                        color: v < 25 ? "#FF5D5D" : statRow.modelData.color
                        Behavior on width { NumberAnimation { duration: 400 } }
                    }
                }
                Text {
                    text: Math.round(menuRoot.pet[statRow.modelData.key] || 0)
                    color: "#C7CBD4"; font.pixelSize: 11
                    Layout.preferredWidth: 22
                    horizontalAlignment: Text.AlignRight
                }
            }
        }

        // ── 喂食
        Text { text: "投喂"; color: "#6E7480"; font.pixelSize: 11 }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Repeater {
                model: [
                    { key: "fish",   emoji: "🐟", name: "小鱼干" },
                    { key: "apple",  emoji: "🍎", name: "苹果" },
                    { key: "cake",   emoji: "🍰", name: "蛋糕" },
                    { key: "coffee", emoji: "☕", name: "咖啡" }
                ]
                Rectangle {
                    id: foodBtn
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 52; radius: 12
                    color: foodMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                    Column {
                        anchors.centerIn: parent
                        spacing: 2
                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: foodBtn.modelData.emoji; font.pixelSize: 19
                        }
                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: foodBtn.modelData.name
                            color: "#9BA1AC"; font.pixelSize: 9
                        }
                    }
                    MouseArea {
                        id: foodMa; anchors.fill: parent; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: petApp.feedPet(foodBtn.modelData.key)
                    }
                }
            }
        }

        // ── 互动
        Text { text: "互动"; color: "#6E7480"; font.pixelSize: 11 }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Repeater {
                // 模型必须是纯静态字面量:一旦绑定 pet.asleep/wanderEnabled,任何状态
                // 刷新(含 3s 心跳)都会整行销毁重建——悬停闪跳、点击被吃。
                // 动态文案全部下沉到按钮内部绑定,行本身永不重建。
                model: ["stroke", "play", "sleep", "wander"]
                Rectangle {
                    id: actBtn
                    required property string modelData
                    readonly property bool isOn: modelData === "wander" && petApp.wanderEnabled
                    Layout.fillWidth: true
                    implicitHeight: 40; radius: 12
                    color: actBtn.isOn ? "#3DFF9F43"
                         : actMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                    border.width: actBtn.isOn ? 1 : 0
                    border.color: "#FF9F43"
                    Row {
                        anchors.centerIn: parent
                        spacing: 6
                        Text {
                            font.pixelSize: 15
                            text: actBtn.modelData === "stroke" ? "✋"
                                : actBtn.modelData === "play" ? "🧶"
                                : actBtn.modelData === "sleep"
                                  ? (menuRoot.pet.asleep ? "☀️" : "💤") : "🚶"
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            color: "#C7CBD4"; font.pixelSize: 12
                            text: actBtn.modelData === "stroke" ? "摸摸"
                                : actBtn.modelData === "play" ? "玩球"
                                : actBtn.modelData === "sleep"
                                  ? (menuRoot.pet.asleep ? "叫醒" : "睡觉")
                                : (petApp.wanderEnabled ? "遛弯 ✓" : "遛弯")
                        }
                    }
                    MouseArea {
                        id: actMa; anchors.fill: parent; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (actBtn.modelData === "stroke") petApp.strokePet()
                            else if (actBtn.modelData === "play") petApp.playPet()
                            else if (actBtn.modelData === "wander")
                                petApp.setWander(!petApp.wanderEnabled)
                            else petApp.toggleSleep()
                        }
                    }
                }
            }
        }

        // ── 宠物显示大小:60% ~ 200%,拖动实时生效,双击手柄回 100%
        Text { text: "大小"; color: "#6E7480"; font.pixelSize: 11 }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text { text: "🐾"; font.pixelSize: 12 }
            Rectangle {
                id: scaleTrack
                Layout.fillWidth: true
                height: 22; radius: 11; color: "#1AFFFFFF"
                readonly property real minS: 0.6
                readonly property real maxS: 2.0
                readonly property real t: (petApp.petScale - minS) / (maxS - minS)
                Rectangle {          // 已选段
                    width: Math.max(parent.height, parent.width * parent.t)
                    height: parent.height; radius: 11; color: "#334DA3FF"
                }
                Rectangle {          // 手柄
                    x: (parent.width - width) * parent.t
                    width: 22; height: 22; radius: 11
                    color: scaleMa.pressed ? "#7FB6FF" : "#4DA3FF"
                    border.width: 2; border.color: "#33FFFFFF"
                }
                MouseArea {
                    id: scaleMa
                    anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    function setFrom(mx) {
                        var t = Math.max(0, Math.min(1, (mx - 11) / (width - 22)))
                        petApp.setPetScale(scaleTrack.minS + t * (scaleTrack.maxS - scaleTrack.minS))
                    }
                    onPressed: function (m) { setFrom(m.x) }
                    onPositionChanged: function (m) { if (pressed) setFrom(m.x) }
                    onDoubleClicked: petApp.setPetScale(1.0)
                }
            }
            Text {
                text: Math.round(petApp.petScale * 100) + "%"
                color: "#C7CBD4"; font.pixelSize: 11
                Layout.preferredWidth: 36
                horizontalAlignment: Text.AlignRight
            }
        }

        // ── 换形象(内置);⭐ 角标标出默认形象
        Text { text: "换形象"; color: "#6E7480"; font.pixelSize: 11 }
        GridLayout {
            Layout.fillWidth: true
            columns: 6
            rowSpacing: 6; columnSpacing: 6
            Repeater {
                model: menuRoot.speciesList
                Rectangle {
                    id: spCell
                    required property var modelData
                    property bool current: menuRoot.pet.species === modelData.key
                    Layout.fillWidth: true
                    implicitHeight: 42; radius: 10
                    color: current ? "#3DFF9F43"
                         : spMa.containsMouse ? "#33FFFFFF" : "#14FFFFFF"
                    border.width: current ? 1 : 0
                    border.color: "#FF9F43"
                    Text { anchors.centerIn: parent; text: spCell.modelData.emoji; font.pixelSize: 19 }
                    Text {
                        visible: menuRoot.pref === spCell.modelData.key
                        text: "⭐"; font.pixelSize: 9
                        anchors.top: parent.top; anchors.left: parent.left; anchors.margins: 2
                    }
                    MouseArea {
                        id: spMa; anchors.fill: parent; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: petApp.setSpecies(spCell.modelData.key)
                    }
                    Rectangle {
                        visible: spMa.containsMouse
                        anchors.bottom: parent.top; anchors.bottomMargin: 3
                        anchors.horizontalCenter: parent.horizontalCenter
                        radius: 6; color: "#E62A2D38"
                        implicitWidth: tipTxt.implicitWidth + 12; implicitHeight: 19
                        Text { id: tipTxt; anchors.centerIn: parent; text: spCell.modelData.name
                               color: "#ECEEF2"; font.pixelSize: 10 }
                    }
                }
            }
        }

        // ── 我的模型(上传的):缩略图 + 改名 + 删除 + 拖动排序
        RowLayout {
            Layout.fillWidth: true
            Text { text: "我的模型"; color: "#6E7480"; font.pixelSize: 11 }
            Item { Layout.fillWidth: true }
            Rectangle {
                radius: 8; color: acMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                implicitWidth: acTxt.implicitWidth + 16; implicitHeight: 22
                Text { id: acTxt; anchors.centerIn: parent; text: "🎬 动画宠物"
                       color: "#FFC98A"; font.pixelSize: 10 }
                MouseArea { id: acMa; anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        var k = petApp.createAnimPet()
                        if (k) { slotPop.targetKey = k; slotPop.visible = true }
                    } }
            }
            Rectangle {
                radius: 8; color: upMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                implicitWidth: upTxt.implicitWidth + 16; implicitHeight: 22
                Text { id: upTxt; anchors.centerIn: parent; text: "➕ 上传模型"
                       color: "#9BD1FF"; font.pixelSize: 10 }
                MouseArea { id: upMa; anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor; onClicked: modelDialog.open() }
            }
        }
        Text {
            visible: menuRoot.userModels.length === 0
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: "点 ➕ 上传 3D 模型(.glb/.gltf),或点 🎬 创建动画宠物 —— 给每个动作上传 GIF/视频,背景自动抠透明"
            color: "#565B66"; font.pixelSize: 11
        }

        DelegateModel {
            id: userVM
            model: menuRoot.myModels
            delegate: DropArea {
                id: da
                required property var modelData
                required property int index
                width: 76; height: 92
                onEntered: function (drag) {
                    var from = drag.source.visualIndex
                    var to = da.DelegateModel.itemsIndex
                    if (from !== undefined && from !== to) userVM.items.move(from, to)
                }
                Rectangle {
                    id: uc
                    width: 70; height: 88; radius: 10
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.verticalCenter: parent.verticalCenter
                    property int visualIndex: da.DelegateModel.itemsIndex   // 拖动排序用
                    property bool current: menuRoot.pet.species === da.modelData.key
                    color: current ? "#3DFF9F43" : ucMa.containsMouse ? "#2A2D38" : "#1A222A"
                    border.width: 1; border.color: current ? "#FF9F43" : "#2C3340"
                    Drag.active: ucMa.drag.active
                    Drag.hotSpot.x: 35; Drag.hotSpot.y: 44
                    scale: ucMa.held ? 1.08 : 1.0     // 长按拾起的手感
                    Behavior on scale { NumberAnimation { duration: 120 } }
                    states: State {
                        when: uc.Drag.active
                        ParentChange { target: uc; parent: menuRoot }
                        AnchorChanges { target: uc
                            anchors.horizontalCenter: undefined; anchors.verticalCenter: undefined }
                    }
                    Column {
                        anchors.centerIn: parent; spacing: 3
                        Item {
                            width: 46; height: 46; anchors.horizontalCenter: parent.horizontalCenter
                            // 用户选了 emoji 就显示 emoji,否则有截图显示截图、没有则 emoji 兜底
                            property bool useThumb: da.modelData.iconMode !== "emoji"
                                                    && da.modelData.thumb !== ""
                            Image {
                                anchors.fill: parent; fillMode: Image.PreserveAspectFit
                                source: parent.useThumb ? da.modelData.thumb : ""
                                visible: parent.useThumb
                                cache: false; asynchronous: true
                            }
                            Text { anchors.centerIn: parent; visible: !parent.useThumb
                                   text: da.modelData.emoji; font.pixelSize: 26 }
                        }
                        Text {
                            width: 62; anchors.horizontalCenter: parent.horizontalCenter
                            text: da.modelData.name; color: "#C7CBD4"; font.pixelSize: 9
                            horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
                        }
                    }
                    MouseArea {
                        id: ucMa; anchors.fill: parent; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        // 平滑手势分工:直接左右拖 = 列表滑动(ListView 接管);
                        // 长按拾起后再拖 = 排序(preventStealing 防列表抢走)
                        property bool held: false
                        drag.target: held ? uc : null
                        preventStealing: held
                        onPressAndHold: held = true
                        onCanceled: held = false
                        onClicked: petApp.setSpecies(da.modelData.key)
                        onReleased: {
                            if (!held) return
                            held = false
                            uc.Drag.drop()
                            var keys = []
                            for (var i = 0; i < userVM.items.count; i++)
                                keys.push(userVM.items.get(i).model.modelData.key)
                            petApp.reorderModels(JSON.stringify(keys))
                        }
                    }
                    Rectangle {   // 删除 ✕(受保护项不显示)
                        visible: ucMa.containsMouse && !da.modelData.protected
                        anchors.top: parent.top; anchors.right: parent.right; anchors.margins: 2
                        width: 16; height: 16; radius: 8
                        color: dMa.containsMouse ? "#FF5D5D" : "#CC3A3D49"
                        Text { anchors.centerIn: parent; text: "✕"; color: "white"; font.pixelSize: 9 }
                        MouseArea { id: dMa; anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: petApp.deleteModel(da.modelData.key) }
                    }
                    Rectangle {   // 改名 ✎(受保护项不显示)
                        visible: ucMa.containsMouse && !da.modelData.protected
                        anchors.top: parent.top; anchors.left: parent.left; anchors.margins: 2
                        width: 16; height: 16; radius: 8
                        color: rMa.containsMouse ? "#4DA3FF" : "#CC3A3D49"
                        Text { anchors.centerIn: parent; text: "✎"; color: "white"; font.pixelSize: 9 }
                        MouseArea { id: rMa; anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                renamePop.targetKey = da.modelData.key
                                renameField.text = da.modelData.name
                                renamePop.selIcon = da.modelData.iconMode === "emoji"
                                                    ? da.modelData.emoji : "__thumb__"
                                renamePop.visible = true
                                renameField.forceActiveFocus()
                            } }
                    }
                    Rectangle {   // 转向 ↻:每点转 90°,把脸转正对着你(仅 3D 模型)
                        visible: ucMa.containsMouse && !da.modelData.protected
                                 && da.modelData.type !== "anim"
                        anchors.bottom: parent.bottom; anchors.right: parent.right; anchors.margins: 2
                        width: 16; height: 16; radius: 8
                        color: rotMa.containsMouse ? "#FF9F43" : "#CC3A3D49"
                        Text { anchors.centerIn: parent; text: "↻"; color: "white"; font.pixelSize: 11 }
                        MouseArea { id: rotMa; anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (menuRoot.pet.species !== da.modelData.key)
                                    petApp.setSpecies(da.modelData.key)  // 先切过去才看得到转向
                                petApp.rotateModel(da.modelData.key, 1)
                            } }
                    }
                    Rectangle {   // 🎬 动作动画槽(仅动画宠物):打开槽位编辑器上传/管理各动作
                        visible: ucMa.containsMouse && da.modelData.type === "anim"
                        anchors.bottom: parent.bottom; anchors.right: parent.right; anchors.margins: 2
                        width: 16; height: 16; radius: 8
                        color: slMa.containsMouse ? "#FF9F43" : "#CC3A3D49"
                        Text { anchors.centerIn: parent; text: "🎬"; font.pixelSize: 8 }
                        MouseArea { id: slMa; anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (menuRoot.pet.species !== da.modelData.key)
                                    petApp.setSpecies(da.modelData.key)  // 切过去,上传后立刻看到
                                slotPop.targetKey = da.modelData.key
                                slotPop.visible = true
                            } }
                    }
                    Text {   // 受保护项标个锁
                        visible: !!da.modelData.protected
                        text: "🔒"; font.pixelSize: 9
                        anchors.top: parent.top; anchors.right: parent.right; anchors.margins: 3
                    }
                }
            }
        }
        ListView {
            id: modelsRow
            Layout.fillWidth: true
            Layout.preferredHeight: menuRoot.myModels.length > 0 ? 96 : 0
            visible: menuRoot.myModels.length > 0
            orientation: ListView.Horizontal
            spacing: 6; clip: true
            interactive: true                          // 模型多了可左右滑动挑选
            boundsBehavior: Flickable.StopAtBounds
            flickDeceleration: 4000
            model: userVM
        }
        Rectangle {   // 滑动位置指示条(内容超出可视区才显示)
            visible: modelsRow.visible && modelsRow.contentWidth > modelsRow.width
            Layout.fillWidth: true
            Layout.preferredHeight: 3
            radius: 1.5; color: "#22FFFFFF"
            Rectangle {
                height: parent.height; radius: 1.5; color: "#66FF9F43"
                width: parent.width * modelsRow.visibleArea.widthRatio
                x: parent.width * modelsRow.visibleArea.xPosition
            }
        }

        Item { Layout.fillHeight: true }
        Text {
            Layout.fillWidth: true
            text: "左右滑动挑选 · 长按拖动排序 · 🎬动作动画 · 🚶遛弯 · v" + petApp.appVersion
            color: "#565B66"; font.pixelSize: 10
            horizontalAlignment: Text.AlignHCenter
        }
    }

    // 活动槽编辑器:引导用户给动画宠物的每个活动上传动画
    Rectangle {
        id: slotPop
        objectName: "slotPop"
        property string targetKey: ""
        property string pendingSlot: ""
        property var slotDefs: JSON.parse(petApp.animSlotDefsJson || "[]")
        // 跟着 myModels 活着走:上传/清除后状态即时刷新
        property var entry: {
            for (var i = 0; i < menuRoot.myModels.length; i++)
                if (menuRoot.myModels[i].key === targetKey) return menuRoot.myModels[i]
            return null
        }
        property var slots: entry && entry.slots ? entry.slots : ({})
        visible: false
        anchors.centerIn: parent
        width: 282; height: slotCol.implicitHeight + 28; radius: 12
        color: "#262934"; border.width: 1; border.color: "#3A6EA5"
        // 兜底拦截:没有这层,点在标题/行间隙等无 MouseArea 处会穿透误触下层菜单按钮(投喂/睡觉…)
        MouseArea { anchors.fill: parent; hoverEnabled: true }
        Column {
            id: slotCol
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 14 }
            spacing: 7
            Text {
                text: (slotPop.entry ? slotPop.entry.name : "动画宠物") + " · 动作动画"
                color: "#ECEEF2"; font.pixelSize: 12; font.bold: true
                anchors.horizontalCenter: parent.horizontalCenter
            }
            Text {
                width: parent.width
                text: "给每个活动传一段素材:真实照片/视频(jpg/heic/mp4/mov)会本地 AI 抠图成透明动画;GIF/WebM 纯色背景自动变透明。至少上传「待机」;没传的动作自动用待机代替。"
                color: "#9BA1AC"; font.pixelSize: 10; wrapMode: Text.Wrap
            }
            Repeater {
                model: slotPop.slotDefs
                Rectangle {
                    id: slotRow
                    required property var modelData
                    property bool filled: slotPop.slots[modelData.key] !== undefined
                    width: slotCol.width; height: 38; radius: 9
                    color: srMa.containsMouse ? "#2E3442" : "#1A222A"
                    border.width: 1; border.color: filled ? "#3D7A4F" : "#2C3340"
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.left: parent.left; anchors.leftMargin: 10
                        spacing: 8
                        Text { text: slotRow.filled ? "✅" : "⬆️"; font.pixelSize: 13
                               anchors.verticalCenter: parent.verticalCenter }
                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 1
                            Text { text: slotRow.modelData.name; color: "#ECEEF2"
                                   font.pixelSize: 11; font.bold: true }
                            Text { text: slotRow.modelData.desc; color: "#6E7480"; font.pixelSize: 9 }
                        }
                    }
                    Text {
                        visible: !slotRow.filled
                        anchors.right: parent.right; anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        text: "点击上传"; color: "#9BD1FF"; font.pixelSize: 9
                    }
                    MouseArea {
                        id: srMa; anchors.fill: parent; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            slotPop.pendingSlot = slotRow.modelData.key
                            animDialog.open()
                        }
                    }
                    Rectangle {   // 转 90°(悬停时出现):抠图方向不对时手动摆正
                        visible: slotRow.filled && srMa.containsMouse
                        anchors.right: parent.right; anchors.rightMargin: 30
                        anchors.verticalCenter: parent.verticalCenter
                        width: 16; height: 16; radius: 8
                        color: srotMa.containsMouse ? "#FF9F43" : "#CC3A3D49"
                        Text { anchors.centerIn: parent; text: "↻"; color: "white"; font.pixelSize: 11 }
                        MouseArea { id: srotMa; anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: petApp.rotateSlotAnim(slotPop.targetKey, slotRow.modelData.key) }
                    }
                    Rectangle {   // 清除该槽(悬停时出现)
                        visible: slotRow.filled && srMa.containsMouse
                        anchors.right: parent.right; anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        width: 16; height: 16; radius: 8
                        color: scMa.containsMouse ? "#FF5D5D" : "#CC3A3D49"
                        Text { anchors.centerIn: parent; text: "✕"; color: "white"; font.pixelSize: 9 }
                        MouseArea { id: scMa; anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: petApp.clearSlotAnim(slotPop.targetKey, slotRow.modelData.key) }
                    }
                }
            }
            Text {
                width: parent.width
                text: "手机拍的宠物视频直接传就行(自动抠图,几秒);上传后立刻生效,可随时重传替换"
                color: "#565B66"; font.pixelSize: 9; wrapMode: Text.Wrap
            }
            Rectangle {
                width: 80; height: 28; radius: 8
                anchors.horizontalCenter: parent.horizontalCenter
                color: sdMa.containsMouse ? "#FFB061" : "#FF9F43"
                Text { anchors.centerIn: parent; text: "完成"; color: "#1B1C22"
                       font.pixelSize: 11; font.bold: true }
                MouseArea { id: sdMa; anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor; onClicked: slotPop.visible = false }
            }
        }
    }

    // 编辑弹层:改名 + 选图标(模型截图 / emoji)
    Rectangle {
        id: renamePop
        property string targetKey: ""
        property string selIcon: "__thumb__"     // "__thumb__"=用模型截图,否则是 emoji
        property var emojis: ["🐶","🐱","🦊","🐻","🐼","🐯","🦁","🐰","🐸","🐵","🦉","🐲","🐢","🐙","🦜","🌵","🤖","🐧"]
        visible: false
        anchors.centerIn: parent
        width: 276; height: editCol.implicitHeight + 28; radius: 12   // 高度跟内容走,按钮不被裁
        color: "#262934"; border.width: 1; border.color: "#3A6EA5"
        Column {
            id: editCol
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 14 }
            spacing: 9
            Text { text: "编辑模型"; color: "#ECEEF2"; font.pixelSize: 12
                   anchors.horizontalCenter: parent.horizontalCenter }
            Rectangle {
                width: parent.width; height: 30; radius: 8; color: "#1A222A"
                border.width: 1; border.color: "#3A6EA5"
                TextInput {
                    id: renameField
                    anchors.fill: parent; anchors.margins: 8
                    color: "#ECEEF2"; font.pixelSize: 12; clip: true; maximumLength: 16
                    onAccepted: { petApp.editModel(renamePop.targetKey, text, renamePop.selIcon)
                                  renamePop.visible = false }
                }
            }
            Text { text: "图标(选 emoji 或用模型截图)"; color: "#6E7480"; font.pixelSize: 10 }
            Grid {
                width: parent.width; columns: 6; spacing: 4
                Rectangle {     // 首格:用模型截图
                    width: 38; height: 38; radius: 8
                    property bool sel: renamePop.selIcon === "__thumb__"
                    color: sel ? "#3DFF9F43" : "#1A222A"
                    border.width: sel ? 1 : 0; border.color: "#FF9F43"
                    Text { anchors.centerIn: parent; text: "🖼"; font.pixelSize: 17 }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                        onClicked: renamePop.selIcon = "__thumb__" }
                }
                Repeater {
                    model: renamePop.emojis
                    Rectangle {
                        id: ecell
                        required property var modelData
                        width: 38; height: 38; radius: 8
                        property bool sel: renamePop.selIcon === ecell.modelData
                        color: sel ? "#3DFF9F43" : "#1A222A"
                        border.width: sel ? 1 : 0; border.color: "#FF9F43"
                        Text { anchors.centerIn: parent; text: ecell.modelData; font.pixelSize: 18 }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                            onClicked: renamePop.selIcon = ecell.modelData }
                    }
                }
            }
            Row {
                spacing: 10; anchors.horizontalCenter: parent.horizontalCenter
                topPadding: 4
                Rectangle {
                    width: 80; height: 28; radius: 8; color: cancMa.containsMouse ? "#33FFFFFF" : "#1AFFFFFF"
                    Text { anchors.centerIn: parent; text: "取消"; color: "#C7CBD4"; font.pixelSize: 11 }
                    MouseArea { id: cancMa; anchors.fill: parent; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor; onClicked: renamePop.visible = false }
                }
                Rectangle {
                    width: 80; height: 28; radius: 8; color: okMa.containsMouse ? "#FFB061" : "#FF9F43"
                    Text { anchors.centerIn: parent; text: "确定"; color: "#1B1C22"; font.pixelSize: 11; font.bold: true }
                    MouseArea { id: okMa; anchors.fill: parent; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { petApp.editModel(renamePop.targetKey, renameField.text, renamePop.selIcon)
                                     renamePop.visible = false } }
                }
            }
        }
    }
}
