import QtQuick

// The one button shape. Presses in at once, lets go softly.
Rectangle {
    id: tap
    property string text: ""
    property string icon: ""
    property bool strong: false
    property bool quiet: false
    property bool on: false
    property color ink: theme.ink
    signal clicked()
    implicitWidth: row.implicitWidth + (text ? 24 : 14)
    implicitHeight: 32
    radius: 10
    color: strong ? theme.ink : on ? theme.press : area.containsMouse ? theme.hover : quiet ? "transparent" : theme.fill
    scale: area.pressed ? 0.96 : 1
    Behavior on scale { NumberAnimation { duration: 110; easing.type: Easing.OutCubic } }
    Behavior on color { ColorAnimation { duration: 120 } }
    Accessible.role: Accessible.Button
    Accessible.name: text || icon
    Accessible.onPressAction: clicked()
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 6
        Icon { visible: tap.icon; name: tap.icon; size: 17; anchors.verticalCenter: parent.verticalCenter
               color: tap.strong ? theme.surface : tap.ink }
        Text { visible: tap.text; text: tap.text; font.family: theme.font; font.pixelSize: 13; font.weight: Font.DemiBold
               color: tap.strong ? theme.surface : tap.ink; anchors.verticalCenter: parent.verticalCenter }
    }
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: tap.clicked() }
}
