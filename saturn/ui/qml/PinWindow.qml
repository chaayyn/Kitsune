import QtQuick
import QtQuick.Window

// Image épinglée à l'écran : au-dessus des fenêtres, déplaçable ; la molette règle l'opacité,
// un double clic ou Échap la retire.
Window {
    id: pin
    property string path: ""
    readonly property real fit: Math.min(1, (Screen.desktopAvailableWidth * 0.45) / Math.max(1, image.sourceSize.width),
                                         (Screen.desktopAvailableHeight * 0.45) / Math.max(1, image.sourceSize.height))
    width: Math.max(80, image.sourceSize.width * fit) + 2
    height: Math.max(60, image.sourceSize.height * fit) + 2
    title: "Saturn — Épingle"
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.Window | Qt.WindowStaysOnTopHint
    visible: true

    Shortcut { sequences: ["Escape"]; onActivated: pin.destroy() }

    Rectangle {
        anchors.fill: parent
        radius: 10
        color: "#000000"
        border.width: 1
        border.color: Qt.rgba(1, 1, 1, 0.18)
        clip: true
        Image {
            id: image
            anchors.fill: parent
            anchors.margins: 1
            source: pin.path ? "file://" + pin.path : ""
            fillMode: Image.PreserveAspectFit
            smooth: true
        }
        DragHandler { target: null; onActiveChanged: if (active) pin.startSystemMove() }
        TapHandler { onDoubleTapped: pin.destroy() }
        WheelHandler { onWheel: (event) => image.opacity = Math.max(0.25, Math.min(1, image.opacity + event.angleDelta.y / 1200)) }
    }
}
