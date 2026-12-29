import QtQuick
import QtQuick.Shapes

// Line icons on a 24 x 24 grid.
Item {
    id: icon
    property string name: ""
    property color color: "black"
    property real weight: 1.8
    property real size: 18
    implicitWidth: size
    implicitHeight: size
    readonly property var paths: ({
        "stop": "M7 7 H17 V17 H7 Z",
        "check": "M5 12.5 L10 17.5 L19 7",
        "close": "M7 7 L17 17 M17 7 L7 17",
        "down": "M7 10 L12 15 L17 10",
        "back": "M14 6 L8 12 L14 18",
        "send": "M12 19 V5 M6 11 L12 5 L18 11",
        "mic": "M12 4 C10.3 4 9 5.3 9 7 V11.5 C9 13.2 10.3 14.5 12 14.5 C13.7 14.5 15 13.2 15 11.5 V7 C15 5.3 13.7 4 12 4 Z M6 11.5 C6 15 8.7 17.5 12 17.5 C15.3 17.5 18 15 18 11.5 M12 17.5 V20.5",
        "sliders": "M4 8 H13 M17 8 H20 M4 16 H7 M11 16 H20 M13 8 A2 2 0 1 0 17 8 A2 2 0 1 0 13 8 M7 16 A2 2 0 1 0 11 16 A2 2 0 1 0 7 16",
        "folder": "M4 7.5 C4 6.7 4.7 6 5.5 6 H9.5 L11.5 8.5 H18.5 C19.3 8.5 20 9.2 20 10 V17 C20 17.8 19.3 18.5 18.5 18.5 H5.5 C4.7 18.5 4 17.8 4 17 Z",
        "hand": "M6 4 L18 10.5 L12.6 12.4 L10.5 18 Z",
        "power": "M12 4 V11 M7.5 7 C5.9 8.3 5 10 5 12 C5 15.9 8.1 19 12 19 C15.9 19 19 15.9 19 12 C19 10 18.1 8.3 16.5 7"
    })
    Shape {
        width: 24; height: 24
        scale: icon.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: icon.color
            strokeWidth: icon.weight
            fillColor: icon.name === "stop" ? icon.color : "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: icon.paths[icon.name] || "" }
        }
    }
}
