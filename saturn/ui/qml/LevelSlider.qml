import QtQuick
import QtQuick.Layouts

// Icône et curseur. kind : "volume", "mic", "stream" (avec target), "display", "keyboard" ou "monitor" (avec target).
RowLayout {
    id: level

    property string kind: "volume"
    property string target: ""
    property real maximum: 1
    readonly property bool sound: ["volume", "mic", "stream"].includes(kind)
    property int barHeight: 8
    property int iconSize: 16
    readonly property bool monitor: kind === "monitor"
    readonly property string moduleId: sound ? "audio" : monitor ? "displays" : "brightness"
    readonly property var info: Saturn.state(moduleId, Saturn.statesRevision)
    readonly property var stream: kind === "stream" ? (info.streams || []).find(x => x.id === target) : null
    readonly property var screen: monitor ? (info.monitors || []).find(x => x.id === target) : null
    readonly property bool muted: kind === "volume" ? info.muted === true : kind === "mic" ? info.mic_muted === true : stream ? stream.muted : false
    readonly property real current: kind === "volume" ? (info.volume || 0) : kind === "mic" ? (info.mic_volume || 0) : kind === "stream" ? (stream ? stream.volume : 0) : monitor ? (screen ? Math.max(0, screen.level) : 0) : (info[kind] || 0)
    readonly property bool usable: monitor ? !!screen && screen.method !== "none" : info.available === true && (kind === "volume" || (kind === "mic" ? info.mic_volume >= 0 : kind === "stream" ? stream !== undefined && stream !== null : info[kind] >= 0))
    readonly property var address: kind === "mic" ? ({ kind: "input" }) : kind === "stream" ? ({ kind: "stream", target: target }) : ({})
    property real dragged: -1
    readonly property real value: Math.max(0, Math.min(maximum, dragged >= 0 ? dragged : current))

    visible: usable
    spacing: 9

    function send(v) {
        dragged = Math.max(0, Math.min(maximum, v))
        if (!throttle.running)
            throttle.restart()
    }
    Timer {
        id: throttle
        interval: 60
        onTriggered: if (level.dragged >= 0)
            Saturn.act(level.moduleId, "set", level.sound ? Object.assign({ volume: level.dragged }, level.address) : level.monitor ? { id: level.target, value: level.dragged } : { target: level.kind, value: level.dragged })
    }

    Item {
        implicitWidth: 24
        implicitHeight: 24
        Accessible.role: Accessible.Button
        Accessible.name: level.kind === "mic" ? "Couper le micro" : level.sound ? "Couper le son" : "Luminosité"
        Rectangle { anchors.fill: parent; radius: 8; color: iconHover.hovered && level.sound ? Theme.surfaceHover : "transparent" }
        Icon {
            anchors.centerIn: parent
            size: level.iconSize
            name: level.kind === "mic" ? (level.muted ? "mic-off" : "mic") : level.sound ? (level.muted ? "volume-off" : "volume") : level.kind === "display" ? "sun" : level.monitor ? "display" : "keyboard"
            tint: level.muted ? Theme.textMuted : Theme.text
        }
        HoverHandler { id: iconHover }
        TapHandler { enabled: level.sound; onTapped: Saturn.act("audio", "set", Object.assign({ muted: !level.muted }, level.address)) }
    }
    Item {
        id: track
        Layout.fillWidth: true
        implicitHeight: 22
        activeFocusOnTab: true
        opacity: level.muted ? 0.45 : 1
        Accessible.role: Accessible.Slider
        Accessible.name: level.kind === "volume" ? "Volume" : level.kind === "display" ? "Luminosité" : level.monitor ? "Luminosité de " + (level.screen ? level.screen.name : "l'écran") : "Éclairage du clavier"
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
            Rectangle { height: parent.height; radius: height / 2; width: Math.max(level.value > 0 ? height : 0, parent.width * level.value / level.maximum); color: Theme.text
                Rectangle { visible: level.value > 1; x: track.width / level.maximum; width: parent.width - x; height: parent.height; topRightRadius: height / 2; bottomRightRadius: height / 2; color: "#FF9F43" }
            }
            Rectangle { visible: level.maximum > 1; x: parent.width / level.maximum; width: 1; height: parent.height; color: Qt.rgba(0, 0, 0, 0.6) }
        }
        MouseArea {
            id: area
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            preventStealing: true
            onPressed: (m) => { release.stop(); level.send(m.x / width * level.maximum) }
            onPositionChanged: (m) => { if (pressed) level.send(m.x / width * level.maximum) }
            onReleased: release.restart()
            onWheel: (w) => { level.send(level.value + (w.angleDelta.y > 0 ? 0.05 : -0.05)); release.restart() }
        }
    }
}
