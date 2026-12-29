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
    readonly property bool open: pinned || active || linger.running || (hover.hovered && jobs.count > 0 && page === "jobs" && lingered)
    property bool lingered: false
    property real level: 0
    property string heard: ""

    width: wide + pad * 2
    // Grow at once, shrink only after the panel has finished moving. Resizing on
    // every frame would cut its lower edge.
    property real held: 34
    height: Math.max(held, panel.goal) + pad
    Timer { id: letGo; interval: 330; onTriggered: win.held = panel.goal }
    Connections { target: panel; function onGoalChanged() { if (panel.goal >= win.held) { letGo.stop(); win.held = panel.goal } else letGo.restart() } }
    y: 0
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
        function onAside(x) { win.x = x }
        function onNote(text) { note.text = text; noteTimer.restart(); linger.restart() }
    }
    Behavior on x { enabled: !drag.active; NumberAnimation { duration: 170; easing.type: Easing.OutCubic } }

    Item {
        id: panel
        readonly property int tabWidth: head.implicitWidth
        readonly property int goal: win.open ? body.y + body.implicitHeight + 14 : head.height
        x: win.pad + (win.wide - width) / 2
        y: 0
        width: win.open ? win.wide : Math.max(168, tabWidth)
        height: goal
        Behavior on width { NumberAnimation { duration: 260; easing.type: Easing.OutQuint } }
        Behavior on height { NumberAnimation { duration: 260; easing.type: Easing.OutQuint } }

        MultiEffect {
            source: plate; anchors.fill: plate
            shadowEnabled: true; shadowColor: "#000000"; shadowOpacity: theme.dark ? 0.5 : 0.24
            shadowBlur: 0.7; shadowVerticalOffset: 5; blurMax: 24; autoPaddingEnabled: true
        }
        // It hangs from the top edge like a tab: square at the top, round below.
        Rectangle {
            id: plate
            anchors.fill: parent; anchors.topMargin: -16
            radius: 16; color: theme.surface; border.color: theme.line; border.width: 1; visible: false
            layer.enabled: true
        }
        HoverHandler { id: hover; onHoveredChanged: if (hovered && linger.running) linger.restart() }

        Item {
            anchors.fill: parent
            clip: true

            // ------------------------------------------------ always visible
            Item {
                id: head
                width: parent.width
                height: win.open ? 46 : 34
                implicitWidth: glyph.width + Math.min(230, title.implicitWidth) + chip.width + 46
                Behavior on height { NumberAnimation { duration: 220; easing.type: Easing.OutQuint } }

                Item {
                    id: glyph
                    x: 14; width: 24; height: parent.height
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
                MouseArea {
                    anchors { left: parent.left; right: win.open ? stopButton.left : chip.left; top: parent.top; bottom: parent.bottom }
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (win.open) { win.pinned = false; linger.stop(); win.lingered = false; win.page = "jobs"; app.leaveKeyboard() }
                        else { win.pinned = true; win.page = "jobs" }
                    }
                }
                DragHandler {
                    id: drag; target: null; yAxis.enabled: false
                    property real from: 0
                    onActiveChanged: { if (active) from = win.x; else app.moved(win.x) }
                    onTranslationChanged: if (active) win.x = Math.max(app.screenLeft - win.pad, Math.min(app.screenLeft + app.screenWidth - win.width + win.pad, from + translation.x))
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
