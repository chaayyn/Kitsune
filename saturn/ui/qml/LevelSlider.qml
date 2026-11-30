import QtQuick
import QtQuick.Layouts

// Icône et curseur. kind : "volume", "display" ou "keyboard".
RowLayout {
    id: level

    property string kind: "volume"
    property int barHeight: 8
    property int iconSize: 16
    readonly property string moduleId: kind === "volume" ? "audio" : "brightness"
    readonly property var info: Saturn.state(moduleId, Saturn.statesRevision)
    readonly property bool muted: kind === "volume" && info.muted === true
    readonly property bool usable: info.available === true && (kind === "volume" || info[kind] >= 0)
    readonly property real current: kind === "volume" ? (info.volume || 0) : (info[kind] || 0)
    property real dragged: -1
    readonly property real value: Math.max(0, Math.min(1, dragged >= 0 ? dragged : current))

    visible: usable
    spacing: 9

    function send(v) {
        dragged = Math.max(0, Math.min(1, v))
        if (!throttle.running)
            throttle.restart()
    }
    Timer {
        id: throttle
        interval: 60
        onTriggered: if (level.dragged >= 0)
            Saturn.act(level.moduleId, "set", level.kind === "volume" ? { volume: level.dragged } : { target: level.kind, value: level.dragged })
    }

    Item {
        implicitWidth: 24
        implicitHeight: 24
        Accessible.role: Accessible.Button
        Accessible.name: level.kind === "volume" ? "Couper le son" : "Luminosité"
        Rectangle { anchors.fill: parent; radius: 8; color: iconHover.hovered && level.kind === "volume" ? Theme.surfaceHover : "transparent" }
        Icon {
            anchors.centerIn: parent
            size: level.iconSize
            name: level.kind === "volume" ? (level.muted ? "volume-off" : "volume") : level.kind === "display" ? "sun" : "keyboard"
            tint: level.muted ? Theme.textMuted : Theme.text
        }
        HoverHandler { id: iconHover }
        TapHandler { enabled: level.kind === "volume"; onTapped: Saturn.act("audio", "set", { muted: !level.muted }) }
    }
    Item {
        id: track
        Layout.fillWidth: true
        implicitHeight: 22
        activeFocusOnTab: true
        opacity: level.muted ? 0.45 : 1
        Accessible.role: Accessible.Slider
        Accessible.name: level.kind === "volume" ? "Volume" : level.kind === "display" ? "Luminosité" : "Éclairage du clavier"
        Keys.onLeftPressed: { level.send(level.value - 0.05); release.restart() }
        Keys.onRightPressed: { level.send(level.value + 0.05); release.restart() }
        Timer { id: release; interval: 600; onTriggered: level.dragged = -1 }

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width
            height: area.containsMouse || area.pressed ? level.barHeight + 2 : level.barHeight
            radius: height / 2
            color: Qt.rgba(1, 1, 1, 0.16)
            border.width: track.activeFocus ? 1 : 0
            border.color: Theme.accent
            clip: true
            Behavior on height { NumberAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
            Rectangle { height: parent.height; radius: height / 2; width: Math.max(level.value > 0 ? height : 0, parent.width * level.value); color: Theme.text }
        }
        MouseArea {
            id: area
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            preventStealing: true
            onPressed: (m) => { release.stop(); level.send(m.x / width) }
            onPositionChanged: (m) => { if (pressed) level.send(m.x / width) }
            onReleased: release.restart()
            onWheel: (w) => { level.send(level.value + (w.angleDelta.y > 0 ? 0.05 : -0.05)); release.restart() }
        }
    }
}
