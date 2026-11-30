import QtQuick
import QtQuick.Shapes

// Emplacement libre : cercle bleu en pointillés.
Item {
    id: circle
    property int size: 44
    property string icon: "plus"
    property string label: ""
    signal clicked()

    width: size
    height: size
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: label
    Keys.onReturnPressed: clicked()
    Keys.onSpacePressed: clicked()

    Rectangle { anchors.fill: parent; radius: width / 2; color: Qt.alpha(Theme.accent, hover.hovered || circle.activeFocus ? 0.18 : 0.04); Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } } }
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: Theme.accent
            strokeWidth: 1.5
            fillColor: "transparent"
            strokeStyle: ShapePath.DashLine
            dashPattern: [3, 2.5]
            PathAngleArc { centerX: circle.size / 2; centerY: circle.size / 2; radiusX: circle.size / 2 - 1; radiusY: radiusX; startAngle: 0; sweepAngle: 360 }
        }
    }
    Icon { anchors.centerIn: parent; name: circle.icon; size: Math.round(circle.size * 0.42); tint: Theme.accent }
    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: circle.clicked() }
}
