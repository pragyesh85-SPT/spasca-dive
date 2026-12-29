import QtQuick
import QtQuick.Shapes

// The body of the panel. Every corner is one curve between a point on the
// horizontal edge and a point on the vertical one. Moving those two points
// turns a round corner into a flare that flows into the screen's edge, or into
// a square one where two edges meet.
Item {
    id: plate
    property real pad: 22
    property real round: 16
    property real flare: 12
    // 0 to 1: how much the panel is joined to that edge of the screen
    property real atTop: 0
    property real atBottom: 0
    property real atLeft: 0
    property real atRight: 0
    property color color: "black"
    property color line: "gray"

    readonly property real w: width - pad * 2
    readonly property real h: height - pad * 2
    readonly property real r: Math.min(round, w / 2, h / 2)
    // The joined side reaches just past the edge, so its outline is not seen.
    readonly property real x0: pad - 1.5 * atLeft
    readonly property real x1: pad + w + 1.5 * atRight
    readonly property real y0: pad - 1.5 * atTop
    readonly property real y1: pad + h + 1.5 * atBottom

    // How far each point sits from the corner, inwards. e = joined to this
    // edge, o = joined to the other one.
    function along(e, o) { return (1 - e) * (1 - o) * r - e * (1 - o) * flare + (1 - e) * o * flare }

    readonly property real tlh: x0 + along(atTop, atLeft)
    readonly property real tlv: y0 + along(atLeft, atTop)
    readonly property real trh: x1 - along(atTop, atRight)
    readonly property real trv: y0 + along(atRight, atTop)
    readonly property real brh: x1 - along(atBottom, atRight)
    readonly property real brv: y1 - along(atRight, atBottom)
    readonly property real blh: x0 + along(atBottom, atLeft)
    readonly property real blv: y1 - along(atLeft, atBottom)
    readonly property real k: 0.5523   // makes a cubic curve a quarter circle

    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            fillColor: plate.color; strokeColor: plate.line; strokeWidth: 1
            startX: plate.tlh; startY: plate.y0
            PathLine { x: plate.trh; y: plate.y0 }
            PathCubic {
                x: plate.x1; y: plate.trv
                control1X: plate.trh + (plate.x1 - plate.trh) * plate.k; control1Y: plate.y0
                control2X: plate.x1; control2Y: plate.trv + (plate.y0 - plate.trv) * plate.k
            }
            PathLine { x: plate.x1; y: plate.brv }
            PathCubic {
                x: plate.brh; y: plate.y1
                control1X: plate.x1; control1Y: plate.brv + (plate.y1 - plate.brv) * plate.k
                control2X: plate.brh + (plate.x1 - plate.brh) * plate.k; control2Y: plate.y1
            }
            PathLine { x: plate.blh; y: plate.y1 }
            PathCubic {
                x: plate.x0; y: plate.blv
                control1X: plate.blh + (plate.x0 - plate.blh) * plate.k; control1Y: plate.y1
                control2X: plate.x0; control2Y: plate.blv + (plate.y1 - plate.blv) * plate.k
            }
            PathLine { x: plate.x0; y: plate.tlv }
            PathCubic {
                x: plate.tlh; y: plate.y0
                control1X: plate.x0; control1Y: plate.tlv + (plate.y0 - plate.tlv) * plate.k
                control2X: plate.tlh + (plate.x0 - plate.tlh) * plate.k; control2Y: plate.y0
            }
        }
    }
}
