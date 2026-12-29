import QtQuick
import QtQuick.Window
import QtQuick.Effects

Window {
    id: win
    readonly property int pad: 22           // room for the shadow
    readonly property int wide: 456
    property string page: "jobs"            // jobs, models, settings
    property bool pinned: false             // opened by hand
    readonly property bool active: app.mic === "talk" || app.mic === "writing" || app.busy || app.question !== ""
    readonly property bool open: !dragging && (pinned || active || linger.running || (hover.hovered && jobs.count > 0 && page === "jobs" && lingered))
    property bool lingered: false
    property real level: 0
    property string heard: ""

    // One still, see-through window over the whole screen; the panel moves inside
    // it. Moving or resizing the window itself is what used to flicker. It takes the
    // mouse only while the pointer is on the panel (App._let_through).
    // One pixel is left out, or Windows would take it for a full-screen app.
    x: app.area.x + (has("right") ? 1 : 0)
    y: app.area.y
    width: app.area.width - 1
    height: app.area.height
    readonly property real offset: has("right") ? 1 : 0

    // ---- where the panel lives: "free", or an edge, or two edges for a corner
    property bool dragging: false
    property bool aside: false               // out of the way of a click for a moment
    property bool asideLeft: false
    property string near: "free"             // the place it would stick to while dragged
    property string last: app.dock           // so it can glide away from an edge it leaves
    property point grip: Qt.point(0, 0)
    property point hand: Qt.point(0, 0)      // the tab's middle while dragged
    readonly property string dock: dragging ? near : aside ? "free" : app.dock
    onDockChanged: if (dock !== "free") last = dock
    function has(side) { return !aside && !dragging && app.dock.indexOf(side) >= 0 }
    function joins(where, side) { return where.indexOf(side) >= 0 }
    function kind(where) { const v = joins(where, "left") || joins(where, "right"), h = joins(where, "top") || joins(where, "bottom"); return v && h ? "corner" : v ? "side" : "pill" }
    readonly property string form: open ? "open" : kind(dock)
    readonly property size tab: form === "corner" ? Qt.size(68, 62) : form === "side" ? Qt.size(42, 112) : Qt.size(Math.max(168, head.tabWidth), 34)
    function keep(v, low, high) { return Math.max(low, Math.min(high, v)) }
    /** the left edge of something w wide when it lives at `where` */
    function placeX(where, w) { const mid = app.place.x * width; return joins(where, "left") ? -offset : joins(where, "right") ? width - w : keep(mid - w / 2, 14, width - w - 14) }
    function placeY(where, h) {
        if (joins(where, "top")) return 0
        if (joins(where, "bottom")) return height - h
        const mid = app.place.y * height, small = kind(where) === "side" ? 112 : 34
        // Opens down in the upper half of the screen and up in the lower half.
        return keep(mid < height / 2 ? mid - small / 2 : mid + small / 2 - h, 14, height - h - 14)
    }
    function nearest(p) {
        const l = p.x, r = width - p.x, t = p.y, b = height - p.y
        const v = t < 110 ? "top" : b < 110 ? "bottom" : "", h = l < 130 ? "left" : r < 130 ? "right" : ""
        if (v && h) return v + "-" + h
        return t < 52 ? "top" : b < 52 ? "bottom" : l < 88 ? "left" : r < 88 ? "right" : "free"
    }
    property real pull: dragging && near === "free" ? 0 : 1    // 1 = held by the edge, 0 = follows the hand
    Behavior on pull { enabled: win.dragging; NumberAnimation { duration: 170; easing.type: Easing.OutCubic } }

    function startDrag() {
        const p = app.cursor()
        grip = Qt.point(keep(panel.x + panel.width / 2 - p.x, -70, 70), keep(panel.y + 17 - p.y, -14, 14))
        near = app.dock; hand = Qt.point(p.x + grip.x, p.y + grip.y)
        pinned = false; linger.stop(); lingered = false
        app.hold(true)
        dragging = true
    }
    function endDrag() {
        if (!dragging) return
        app.placed(near, keep(hand.x / width, 0, 1), keep(hand.y / height, 0, 1))
        dragging = false
        app.hold(false)
    }
    FrameAnimation {
        running: win.dragging
        onTriggered: {
            const p = app.cursor()   // the pointer on the screen, not in the window
            win.near = win.nearest(p)
            win.hand = Qt.point(p.x + win.grip.x, p.y + win.grip.y)
        }
    }
    visible: true
    color: "transparent"
    title: "Spasca Dive"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool

    QtObject {
        id: theme
        readonly property bool dark: app.dark
        readonly property string font: "Segoe UI"
        readonly property color surface: dark ? "#1B1C1F" : "#FCFCFA"
        readonly property color ink: dark ? "#F3F2EE" : "#191A1D"
        readonly property color muted: dark ? "#A0A19F" : "#66686B"
        readonly property color line: dark ? "#303236" : "#E7E6E1"
        readonly property color fill: dark ? "#292B2F" : "#F1F0EC"
        readonly property color hover: dark ? "#33363B" : "#E9E8E3"
        readonly property color press: dark ? "#3E4147" : "#DDDCD6"
        readonly property color voice: "#E2502B"   // sindoor: the mic is open, or a click is coming
        readonly property color go: dark ? "#3DAE7C" : "#1C7F56"
    }

    Halo { id: halo }

    ListModel { id: jobs }
    Timer { id: linger; interval: 14000; onTriggered: win.heard = "" }
    Timer { id: levelDrop; interval: 160; onTriggered: win.level = 0 }

    Connections {
        target: app
        function onJob(card) {
            const row = { number: card.id, request: card.request, state: card.state, now: card.now, kind: card.kind,
                          model: card.model, result: card.result, plan: JSON.stringify(card.plan),
                          options: JSON.stringify(card.options) }
            for (let i = 0; i < jobs.count; i++)
                if (jobs.get(i).number === card.id) { jobs.set(i, row); if (!app.busy) { win.lingered = true; linger.restart() } return }
            for (let i = jobs.count - 1; i >= 0; i--)   // keep running jobs and the last finished one
                if (!["thinking", "acting", "waiting"].includes(jobs.get(i).state)) jobs.remove(i)
            jobs.insert(0, row)
            win.heard = ""; win.page = "jobs"
        }
        function onLevel(value) { win.level = value; levelDrop.restart() }
        function onPartial(text) { win.heard = text; win.page = "jobs" }
        function onTarget(x, y, label) { halo.show(x, y, label) }
        function onAside(on, left) { win.asideLeft = left; win.aside = on }
        function onNote(text) { note.text = text; noteTimer.restart(); linger.restart() }
    }

    Item {
        id: panel
        readonly property real goalW: win.open ? win.wide : win.tab.width
        readonly property real goalH: win.open ? Math.min(win.height - 28, body.y + body.implicitHeight + 14) : win.tab.height
        readonly property real goalX: win.aside ? (win.asideLeft ? 14 : win.width - goalW - 14) : win.placeX(win.dock, goalW)
        readonly property real goalY: win.placeY(win.aside ? app.dock : win.dock, goalH) + (win.aside && win.joins(app.dock, "top") ? 14 : win.aside && win.joins(app.dock, "bottom") ? -14 : 0)

        property real restX: goalX
        property real restY: goalY
        Behavior on restX { enabled: !win.dragging; NumberAnimation { duration: 260; easing.type: Easing.OutQuint } }
        Behavior on restY { enabled: !win.dragging; NumberAnimation { duration: 260; easing.type: Easing.OutQuint } }
        // Dragged: the hand, or the edge it is drawn to. Both use the size of this very frame.
        readonly property real heldX: win.joins(win.last, "left") ? -win.offset : win.joins(win.last, "right") ? win.width - width : win.hand.x - width / 2
        readonly property real heldY: win.joins(win.last, "top") ? 0 : win.joins(win.last, "bottom") ? win.height - height : win.hand.y - height / 2
        x: win.dragging ? (win.hand.x - width / 2) * (1 - win.pull) + win.keep(heldX, 0, win.width - width) * win.pull
           : win.joins(win.dock, "right") ? win.width - width : restX
        y: win.dragging ? (win.hand.y - height / 2) * (1 - win.pull) + win.keep(heldY, 0, win.height - height) * win.pull
           : win.joins(win.dock, "bottom") ? win.height - height : restY
        width: goalW
        height: goalH
        Behavior on width { NumberAnimation { duration: 260; easing.type: Easing.OutQuint } }
        Behavior on height { NumberAnimation { duration: 260; easing.type: Easing.OutQuint } }
        onXChanged: app.panelAt(x, y, width, height)
        onYChanged: app.panelAt(x, y, width, height)
        onWidthChanged: app.panelAt(x, y, width, height)
        onHeightChanged: app.panelAt(x, y, width, height)

        MultiEffect {
            source: plate; anchors.fill: plate
            shadowEnabled: true; shadowColor: "#000000"; shadowOpacity: theme.dark ? 0.5 : 0.24
            shadowBlur: 0.7; shadowVerticalOffset: win.joins(win.dock, "bottom") ? -4 : 5; blurMax: 24; autoPaddingEnabled: false
        }
        Plate {
            id: plate
            anchors.fill: parent; anchors.margins: -win.pad
            pad: win.pad; color: theme.surface; line: theme.line
            visible: false; layer.enabled: true; layer.smooth: true
            round: win.open ? 18 : win.form === "corner" ? 52 : win.form === "side" ? 18 : 17
            atTop: win.joins(win.dock, "top") ? 1 : 0
            atBottom: win.joins(win.dock, "bottom") ? 1 : 0
            atLeft: win.joins(win.dock, "left") ? 1 : 0
            atRight: win.joins(win.dock, "right") ? 1 : 0
            Behavior on round { NumberAnimation { duration: 240; easing.type: Easing.OutQuint } }
            Behavior on atTop { NumberAnimation { duration: 210; easing.type: Easing.OutCubic } }
            Behavior on atBottom { NumberAnimation { duration: 210; easing.type: Easing.OutCubic } }
            Behavior on atLeft { NumberAnimation { duration: 210; easing.type: Easing.OutCubic } }
            Behavior on atRight { NumberAnimation { duration: 210; easing.type: Easing.OutCubic } }
        }
        HoverHandler { id: hover; onHoveredChanged: if (hovered && linger.running) linger.restart() }

        Item {
            anchors.fill: parent
            clip: true

            // ------------------------------------------------ always visible
            Item {
                id: head
                width: parent.width
                height: win.open ? 46 : win.tab.height
                readonly property real tabWidth: glyph.width + Math.min(230, title.implicitWidth) + chip.width + 46
                readonly property bool wordy: win.open || win.form === "pill"
                Behavior on height { NumberAnimation { duration: 220; easing.type: Easing.OutQuint } }

                Item {
                    id: glyph
                    // In a corner it sits a little towards the corner, where the room is.
                    x: head.wordy ? 14 : (parent.width - 24) / 2 + (win.form !== "corner" ? 0 : win.joins(win.dock, "left") ? -4 : 4); width: 24
                    y: win.form !== "corner" ? 0 : win.joins(win.dock, "top") ? -4 : 4; height: win.form === "side" ? 58 : parent.height
                    readonly property string mode: app.mic === "talk" ? "listen" : (app.busy || app.mic === "writing") ? "work"
                                                   : app.mic === "hands_free" ? "listen" : "rest"
                    property real phase: 0
                    NumberAnimation on phase { running: glyph.mode === "work"; from: 0; to: 6.283; duration: 950; loops: Animation.Infinite }
                    Row {
                        anchors.centerIn: parent; spacing: 2.4
                        Repeater {
                            model: 5
                            Rectangle {
                                required property int index
                                readonly property real shape: [0.55, 0.85, 1, 0.8, 0.5][index]
                                anchors.verticalCenter: parent.verticalCenter
                                width: 2.8; radius: 1.4
                                height: glyph.mode === "listen" ? 4 + 17 * shape * win.level
                                      : glyph.mode === "work" ? 5 + 6 * (1 + Math.sin(glyph.phase - index * 0.9)) / 1.2 : 4
                                color: glyph.mode === "listen" ? theme.voice : glyph.mode === "work" ? theme.ink : theme.muted
                                Behavior on height { enabled: glyph.mode !== "work"; NumberAnimation { duration: 70 } }
                                Behavior on color { ColorAnimation { duration: 150 } }
                            }
                        }
                    }
                }
                Text {
                    id: title
                    opacity: head.wordy ? 1 : 0
                    visible: opacity > 0
                    Behavior on opacity { NumberAnimation { duration: head.wordy ? 180 : 60 } }
                    anchors { left: glyph.right; leftMargin: 9; right: win.open ? stopButton.left : chip.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
                    elide: Text.ElideRight
                    font.family: theme.font; font.pixelSize: 13; font.weight: Font.DemiBold
                    color: theme.ink
                    text: app.status
                }
                Tap {
                    id: stopButton
                    visible: app.busy && win.open
                    width: visible ? implicitWidth : 0
                    anchors { right: chip.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
                    implicitHeight: 28
                    icon: "stop"; text: "Stop"; ink: theme.voice
                    onClicked: app.stop()
                }
                // Three bars for how strong a model is at work. They climb when a job is routed up.
                Rectangle {
                    id: chip
                    opacity: head.wordy ? 1 : 0
                    visible: opacity > 0
                    Behavior on opacity { NumberAnimation { duration: head.wordy ? 180 : 60 } }
                    anchors { right: parent.right; rightMargin: win.open ? 10 : 8; verticalCenter: parent.verticalCenter }
                    height: 26; width: chipRow.implicitWidth + 16; radius: 9
                    color: chipArea.containsMouse || win.page === "models" && win.open ? theme.hover : win.open ? theme.fill : "transparent"
                    Accessible.role: Accessible.Button
                    Accessible.name: "Model: " + app.modelLabel
                    Row {
                        id: chipRow
                        anchors.centerIn: parent; spacing: 7
                        Row {
                            spacing: 2; anchors.verticalCenter: parent.verticalCenter
                            Repeater {
                                model: 3
                                Rectangle {
                                    required property int index
                                    width: 3; height: 5 + index * 3; radius: 1.5; anchors.bottom: parent.bottom
                                    color: index < app.strength ? theme.ink : theme.press
                                    Behavior on color { ColorAnimation { duration: 260 } }
                                }
                            }
                        }
                        Text { text: app.modelLabel; color: theme.ink; font.family: theme.font; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
                    }
                    MouseArea {
                        id: chipArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { if (win.open && win.page === "models") win.page = "jobs"; else { win.page = "models"; win.pinned = true } }
                    }
                }
                // The upright tab has no room for words: the bars alone.
                Row {
                    visible: win.form === "side"
                    spacing: 2.5; anchors.horizontalCenter: parent.horizontalCenter; y: 68
                    Repeater {
                        model: 3
                        Rectangle { required property int index; width: 3.5; height: 6 + index * 4; radius: 1.7; anchors.bottom: parent.bottom; color: index < app.strength ? theme.ink : theme.press }
                    }
                }
                MouseArea {
                    anchors { left: parent.left; right: win.open ? stopButton.left : head.wordy ? chip.left : parent.right; top: parent.top; bottom: parent.bottom }
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (win.open) { win.pinned = false; linger.stop(); win.lingered = false; win.page = "jobs"; app.leaveKeyboard() }
                        else { win.pinned = true; win.page = "jobs" }
                    }
                }
                DragHandler {
                    target: null; cursorShape: active ? Qt.ClosedHandCursor : undefined
                    onActiveChanged: active ? win.startDrag() : win.endDrag()
                }
            }

            // ------------------------------------------------------ opened
            Column {
                id: body
                y: 46
                x: 16
                width: win.wide - 32
                spacing: 12
                opacity: win.open ? 1 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: win.open ? 200 : 90 } }

                Text {   // the words as they arrive
                    width: parent.width; visible: win.heard !== "" && win.page === "jobs"
                    text: win.heard; color: theme.ink; wrapMode: Text.Wrap
                    font.family: theme.font; font.pixelSize: 17
                }

                // ---- a question that waits for yes or no
                Rectangle {
                    width: parent.width; visible: app.question !== ""
                    height: visible ? ask.implicitHeight + 26 : 0
                    radius: 12; color: theme.fill
                    Rectangle {
                        id: fuse; height: 2.5; radius: 1.2; color: theme.voice; x: 12; y: parent.height - 6
                        NumberAnimation on width { id: burn; running: false; from: win.wide - 56; to: 0; duration: app.questionSeconds * 1000 }
                        Connections { target: app; function onQuestionChanged() { if (app.question) burn.restart(); else burn.stop() } }
                    }
                    Column {
                        id: ask
                        x: 14; y: 11; width: parent.width - 28; spacing: 10
                        Text { width: parent.width; text: app.question.split("\n")[0]; color: theme.ink; wrapMode: Text.Wrap; maximumLineCount: 4; elide: Text.ElideRight
                               font.family: theme.font; font.pixelSize: 14; font.weight: Font.DemiBold }
                        Text { width: parent.width; visible: text; text: app.question.split("\n").slice(1).join(" "); color: theme.muted; wrapMode: Text.WrapAnywhere; maximumLineCount: 2; elide: Text.ElideRight
                               font.family: "Consolas"; font.pixelSize: 11 }
                        Row {
                            spacing: 8
                            Tap { text: "Yes, do it"; strong: true; onClicked: app.answer(true) }
                            Tap { text: "No"; onClicked: app.answer(false); color: theme.press }
                            Text { text: "or hold " + app.talkKey + " and say yes or no"; color: theme.muted; font.family: theme.font; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
                        }
                    }
                }

                // ---- jobs and their to-do lists
                Column {
                    width: parent.width; spacing: 14; visible: win.page === "jobs" && jobs.count > 0
                    Repeater {
                        model: jobs
                        Column {
                            id: job
                            required property int number
                            required property string request
                            required property string state
                            required property string now
                            required property string kind
                            required property string result
                            required property string plan
                            required property string options
                            readonly property var items: JSON.parse(plan)
                            readonly property bool live: ["thinking", "acting", "waiting"].includes(state)
                            width: parent.width; spacing: 7
                            Item {
                                width: parent.width; height: asked.implicitHeight
                                Text { id: asked; width: parent.width - (oneStop.visible ? 34 : 0); text: job.request; color: theme.ink; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
                                       font.family: theme.font; font.pixelSize: 14; font.weight: Font.DemiBold }
                                Tap { id: oneStop; visible: job.live && jobs.count > 1; anchors.right: parent.right; y: -5; implicitHeight: 28; quiet: true; icon: "close"; onClicked: app.stopJob(job.number) }
                            }
                            Repeater {
                                model: job.items.length
                                Row {
                                    id: item
                                    required property int index
                                    readonly property var one: job.items[index] || ({ text: "", done: false, current: false })
                                    spacing: 9
                                    Rectangle {
                                        width: 16; height: 16; radius: 5; y: 2
                                        color: item.one.done ? theme.go : "transparent"
                                        border.color: item.one.done ? theme.go : item.one.current ? theme.ink : theme.press; border.width: 1.5
                                        Behavior on color { ColorAnimation { duration: 180 } }
                                        Icon { anchors.centerIn: parent; name: "check"; size: 13; weight: 3; color: "white"
                                               scale: item.one.done ? 1 : 0.4; opacity: item.one.done ? 1 : 0
                                               Behavior on scale { NumberAnimation { duration: 200; easing.type: Easing.OutBack } }
                                               Behavior on opacity { NumberAnimation { duration: 120 } } }
                                    }
                                    Text { width: job.width - 25; text: item.one.text; wrapMode: Text.Wrap; font.family: theme.font; font.pixelSize: 13
                                           font.weight: item.one.current ? Font.DemiBold : Font.Normal
                                           color: item.one.done ? theme.muted : theme.ink }
                                }
                            }
                            Text { width: parent.width; visible: job.live && job.now; text: job.now + (job.kind === "work" ? "  (in the background)" : "")
                                   color: theme.muted; elide: Text.ElideRight; font.family: theme.font; font.pixelSize: 13 }
                            Text { width: parent.width; visible: !job.live; wrapMode: Text.Wrap; font.family: theme.font; font.pixelSize: 14; lineHeight: 1.15
                                   text: job.result || (job.state === "stopped" ? "Stopped." : "Done.")
                                   color: job.state === "failed" ? theme.voice : theme.ink }
                            Flow {
                                width: parent.width; spacing: 7; visible: offers.count > 0
                                Repeater { id: offers; model: JSON.parse(job.options)
                                    Tap { required property string modelData; text: modelData; onClicked: app.ask(modelData) } }
                            }
                        }
                    }
                }
                Text {
                    width: parent.width; visible: win.page === "jobs" && jobs.count === 0 && !win.heard && !app.question
                    text: "Hold " + app.talkKey + " and speak. Try \u201cOpen Notepad and write hello\u201d."
                    color: theme.muted; wrapMode: Text.Wrap; font.family: theme.font; font.pixelSize: 13
                }

                // ---- models
                Column {
                    width: parent.width; spacing: 2; visible: win.page === "models"
                    ModelRow { label: "Auto"; about: app.ladderText + " for hard jobs"; chosen: app.model === "auto"; onPicked: { app.setModel("auto"); win.page = "jobs" } }
                    Rectangle { width: parent.width; height: 1; color: theme.line }
                    Flickable {
                        width: parent.width; height: Math.min(contentHeight, 300); contentHeight: list.implicitHeight; clip: true; boundsBehavior: Flickable.StopAtBounds
                        Column {
                            id: list; width: parent.width; spacing: 2
                            Repeater {
                                model: app.models
                                ModelRow { required property var modelData; label: modelData.name; about: modelData.about; faded: modelData.older
                                           chosen: app.model === modelData.id; onPicked: { app.setModel(modelData.id); win.page = "jobs" } }
                            }
                        }
                    }
                    Text { visible: app.models.length === 0; text: "Asking Claude Code which models your plan has\u2026"; color: theme.muted; font.family: theme.font; font.pixelSize: 13 }
                }

                // ---- settings
                Flickable {
                    width: parent.width; height: Math.min(contentHeight, 380); visible: win.page === "settings"
                    contentHeight: opts.implicitHeight; clip: true; boundsBehavior: Flickable.StopAtBounds
                    Column {
                        id: opts; width: parent.width - 6; spacing: 4
                        Item {
                            width: parent.width; height: 44
                            Column { anchors.verticalCenter: parent.verticalCenter; width: parent.width - 100
                                Text { text: "Working folder"; color: theme.ink; font.family: theme.font; font.pixelSize: 13 }
                                Text { width: parent.width; text: app.folder; elide: Text.ElideMiddle; color: theme.muted; font.family: theme.font; font.pixelSize: 12 } }
                            Tap { anchors { right: parent.right; verticalCenter: parent.verticalCenter } text: "Change"; onClicked: app.pickFolder() }
                        }
                        Item {
                            width: parent.width; height: 44
                            Text { anchors.verticalCenter: parent.verticalCenter; text: "Hold to talk"; color: theme.ink; font.family: theme.font; font.pixelSize: 13 }
                            Row { anchors { right: parent.right; verticalCenter: parent.verticalCenter } spacing: 6
                                Repeater { model: ["right ctrl", "f8", "f9"]
                                    Tap { required property string modelData; text: modelData === "right ctrl" ? "Right Ctrl" : modelData.toUpperCase(); on: app.options.talk_key === modelData; onClicked: app.setOption("talk_key", modelData) } } }
                        }
                        Item {
                            width: parent.width; height: 44
                            Text { anchors.verticalCenter: parent.verticalCenter; text: "Read replies aloud"; color: theme.ink; font.family: theme.font; font.pixelSize: 13 }
                            Row { anchors { right: parent.right; verticalCenter: parent.verticalCenter } spacing: 6
                                Repeater { model: [["off", "Off"], ["hands_free", "Hands-free"], ["always", "Always"]]
                                    Tap { required property var modelData; text: modelData[1]; on: app.options.speak === modelData[0]; onClicked: app.setOption("speak", modelData[0]) } } }
                        }
                        Item {   // the same nine places without dragging
                            width: parent.width; height: 92
                            Column { anchors.verticalCenter: parent.verticalCenter; width: parent.width - 130; spacing: 1
                                Text { text: "Place on the screen"; color: theme.ink; font.family: theme.font; font.pixelSize: 13 }
                                Text { width: parent.width; text: "Or drag the tab anywhere. It sticks to edges and corners."; wrapMode: Text.Wrap; color: theme.muted; font.family: theme.font; font.pixelSize: 12 } }
                            Grid {
                                anchors { right: parent.right; verticalCenter: parent.verticalCenter } columns: 3; spacing: 4
                                Repeater {
                                    model: [["top-left", 0, 0], ["top", .5, 0], ["top-right", 1, 0], ["left", 0, .5], ["free", .5, .5], ["right", 1, .5], ["bottom-left", 0, 1], ["bottom", .5, 1], ["bottom-right", 1, 1]]
                                    Rectangle {
                                        required property var modelData
                                        width: 34; height: 24; radius: 6
                                        color: app.dock === modelData[0] ? theme.ink : spot.containsMouse ? theme.press : theme.fill
                                        Accessible.role: Accessible.RadioButton
                                        Accessible.name: modelData[0] === "free" ? "Middle of the screen" : modelData[0]
                                        Rectangle { width: 9; height: 5; radius: 1.5; x: 5 + parent.modelData[1] * 15; y: 5 + parent.modelData[2] * 9; color: app.dock === parent.modelData[0] ? theme.surface : theme.muted }
                                        MouseArea { id: spot; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.placed(parent.modelData[0], parent.modelData[1], parent.modelData[2]) }
                                    }
                                }
                            }
                        }
                        Switch { label: "Ask before risky steps"; about: "Sending, deleting and posting wait for your yes. Payments, logins and shell commands always ask."; on: app.options.ask_first; onToggled: v => app.setOption("ask_first", v) }
                        Switch { label: "Open apps while I still talk"; about: "\u201cOpen Spotify and\u2026\u201d opens it at once."; on: app.options.early_open; onToggled: v => app.setOption("early_open", v) }
                        Switch { label: "May look at pictures of the screen"; about: "Only when names are not enough. Password apps are blacked out."; on: app.options.pictures; onToggled: v => app.setOption("pictures", v) }
                        Switch { label: "Hands-free: only after \u201cSpasca Dive\u201d"; about: "Ignores talk that does not start with the name."; on: app.options.name_first; onToggled: v => app.setOption("name_first", v) }
                        Switch { label: "Say \u201cOn it\u201d while working"; on: app.options.fillers; onToggled: v => app.setOption("fillers", v) }
                        Text { width: parent.width; topPadding: 6; wrapMode: Text.Wrap; color: theme.muted; font.family: theme.font; font.pixelSize: 12
                               text: "Stops everything: " + app.options.stop_phrases.join(", ") + ", or Esc twice.\nVersion " + app.version }
                        Item { width: parent.width; height: 40; Tap { anchors.verticalCenter: parent.verticalCenter; icon: "power"; text: "Quit Spasca Dive"; onClicked: app.quit() } }
                    }
                }

                Text { id: note; width: parent.width; visible: text !== ""; wrapMode: Text.Wrap; color: theme.muted; font.family: theme.font; font.pixelSize: 12
                       Timer { id: noteTimer; interval: 7000; onTriggered: note.text = "" } }

                // ---- type instead of talking
                Rectangle {
                    width: parent.width; height: 40; radius: 12; color: theme.fill
                    border.width: field.activeFocus ? 1.5 : 0; border.color: theme.ink
                    TextInput {
                        id: field
                        anchors { left: parent.left; leftMargin: 13; right: go.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
                        color: theme.ink; selectionColor: theme.ink; selectedTextColor: theme.surface; clip: true
                        font.family: theme.font; font.pixelSize: 14
                        Accessible.name: "Type a request"
                        onAccepted: {   // the user's window must be in front again before the job looks for it
                            const wish = text.trim()
                            if (wish) { text = ""; field.focus = false; app.leaveKeyboard(); app.ask(wish) }
                        }
                        Keys.onEscapePressed: { field.focus = false; app.leaveKeyboard() }
                        Text { visible: !field.text; text: "Type a request"; color: theme.muted; font: field.font }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.IBeamCursor; onPressed: mouse => { app.takeKeyboard(); field.forceActiveFocus(); mouse.accepted = false } }
                    }
                    Rectangle {   // send when there is text, else hold to talk
                        id: go
                        anchors { right: parent.right; rightMargin: 5; verticalCenter: parent.verticalCenter }
                        width: 30; height: 30; radius: 9
                        color: app.mic === "talk" ? theme.voice : field.text ? theme.ink : goArea.containsMouse ? theme.press : "transparent"
                        scale: goArea.pressed ? 0.93 : 1
                        Behavior on scale { NumberAnimation { duration: 110; easing.type: Easing.OutCubic } }
                        Accessible.role: Accessible.Button
                        Accessible.name: field.text ? "Send" : "Hold to talk"
                        Icon { anchors.centerIn: parent; size: 18; name: field.text ? "send" : "mic"; color: app.mic === "talk" ? "white" : field.text ? theme.surface : theme.ink }
                        MouseArea {
                            id: goArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onPressed: if (!field.text) app.talk()
                            onReleased: { if (app.mic === "talk") app.release(); else if (field.text) field.accepted() }
                        }
                    }
                }

                // ---- everyday switches
                Item {
                    width: parent.width; height: 32
                    Row {
                        spacing: 6
                        Tap { text: "English"; on: app.language === "en"; quiet: true; onClicked: app.setLanguage("en") }
                        Tap { text: "हिंदी"; on: app.language === "hi"; quiet: true; onClicked: app.setLanguage("hi") }
                        Rectangle { width: 1; height: 16; color: theme.line; anchors.verticalCenter: parent.verticalCenter }
                        Tap { text: "Hands-free"; on: app.handsFree; quiet: true; ink: app.handsFree ? theme.voice : theme.ink; onClicked: app.setHandsFree(!app.handsFree) }
                    }
                    Row {
                        anchors.right: parent.right; spacing: 8
                        Column {   // how much of the plan is used
                            visible: app.limit > 0; spacing: 4; anchors.verticalCenter: parent.verticalCenter
                            Text { text: app.limitText; color: app.limit > 0.9 ? theme.voice : theme.muted; font.family: theme.font; font.pixelSize: 11 }
                            Rectangle { width: 76; height: 3; radius: 1.5; color: theme.press
                                Rectangle { width: parent.width * Math.min(1, app.limit); height: 3; radius: 1.5; color: app.limit > 0.9 ? theme.voice : theme.ink } }
                        }
                        Tap { icon: win.page === "settings" ? "back" : "sliders"; quiet: true; onClicked: { win.pinned = true; win.page = win.page === "settings" ? "jobs" : "settings" } }
                    }
                }
            }
        }
    }

    component ModelRow: Rectangle {
        id: mrow
        property string label: ""
        property string about: ""
        property bool chosen: false
        property bool faded: false
        signal picked()
        width: parent ? parent.width : 0; height: 46; radius: 10
        color: chosen ? theme.fill : rowArea.containsMouse ? theme.hover : "transparent"
        Accessible.role: Accessible.RadioButton
        Accessible.name: label
        Column {
            anchors { left: parent.left; leftMargin: 12; right: parent.right; rightMargin: 40; verticalCenter: parent.verticalCenter }
            Text { text: mrow.label; color: mrow.faded ? theme.muted : theme.ink; font.family: theme.font; font.pixelSize: 13; font.weight: Font.DemiBold }
            Text { width: parent.width; text: mrow.about; elide: Text.ElideRight; color: theme.muted; font.family: theme.font; font.pixelSize: 12 }
        }
        Icon { visible: mrow.chosen; name: "check"; size: 18; color: theme.go; weight: 2.4; anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter } }
        MouseArea { id: rowArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: mrow.picked() }
    }
}
