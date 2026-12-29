import QtQuick
import QtQuick.Window

// Shows where the pointer is going, before it gets there. Never takes a click.
Window {
    id: halo
    width: 280; height: 150
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
    property string label: ""
    function show(px, py, text) {
        halo.x = px - width / 2; halo.y = py - 50; label = text
        halo.visible = true; run.restart()
    }
    Rectangle {
        id: ring
        x: halo.width / 2 - width / 2; y: 50 - height / 2
        width: 64; height: width; radius: width / 2
        color: "transparent"; border.color: theme.voice; border.width: 2.5
    }
    Rectangle {
        id: chip
        visible: halo.label
        anchors.horizontalCenter: ring.horizontalCenter
        y: 86; height: 26; width: Math.min(240, word.implicitWidth + 20); radius: 8; color: "#F0191A1D"
        Text { id: word; anchors.centerIn: parent; width: Math.min(implicitWidth, 220); elide: Text.ElideRight
               text: halo.label; color: "white"; font.family: theme.font; font.pixelSize: 12 }
    }
    SequentialAnimation {
        id: run
        ParallelAnimation {
            NumberAnimation { target: ring; property: "width"; from: 72; to: 26; duration: 380; easing.type: Easing.OutCubic }
            NumberAnimation { target: ring; property: "opacity"; from: 0; to: 1; duration: 140 }
            NumberAnimation { target: chip; property: "opacity"; from: 0; to: 1; duration: 140 }
        }
        PauseAnimation { duration: 260 }
        ParallelAnimation {
            NumberAnimation { target: ring; property: "width"; to: 46; duration: 220; easing.type: Easing.OutCubic }
            NumberAnimation { target: ring; property: "opacity"; to: 0; duration: 220 }
            NumberAnimation { target: chip; property: "opacity"; to: 0; duration: 220 }
        }
        ScriptAction { script: halo.visible = false }
    }
}
