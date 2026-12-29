import QtQuick

// A labelled setting with a sentence that says what it does.
Item {
    id: sw
    property string label: ""
    property string about: ""
    property bool on: false
    signal toggled(bool value)
    width: parent ? parent.width : 300
    implicitHeight: Math.max(40, words.implicitHeight + 14)
    Accessible.role: Accessible.CheckBox
    Accessible.name: label
    Accessible.checked: on
    Column {
        id: words
        anchors { left: parent.left; right: knob.left; rightMargin: 16; verticalCenter: parent.verticalCenter }
        spacing: 1
        Text { width: parent.width; text: sw.label; color: theme.ink; font.family: theme.font; font.pixelSize: 13; wrapMode: Text.Wrap }
        Text { width: parent.width; visible: text; text: sw.about; color: theme.muted; font.family: theme.font; font.pixelSize: 12; wrapMode: Text.Wrap }
    }
    Rectangle {
        id: knob
        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
        width: 38; height: 22; radius: 11
        color: sw.on ? theme.go : theme.press
        Behavior on color { ColorAnimation { duration: 160 } }
        Rectangle {
            width: 16; height: 16; radius: 8; y: 3; x: sw.on ? 19 : 3; color: "white"
            Behavior on x { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
        }
    }
    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: sw.toggled(!sw.on) }
}
