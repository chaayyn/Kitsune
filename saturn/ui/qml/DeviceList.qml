import QtQuick
import QtQuick.Layouts

// Sorties ou micros ; celui en cours est coché.
ColumnLayout {
    id: list
    property string kind: "output"
    // Relu à l'identique, il ne doit rien refaire : comparé par son texte.
    readonly property string audioText: JSON.stringify(Saturn.state("audio", Saturn.statesRevision))
    readonly property var audio: JSON.parse(audioText)
    readonly property var devices: (kind === "output" ? audio.outputs : audio.inputs) || []
    visible: devices.length > (kind === "output" ? 1 : 0)
    spacing: 1
    Repeater {
        model: list.devices
        delegate: Item {
            id: device
            required property var modelData
            Layout.fillWidth: true
            implicitHeight: 30
            activeFocusOnTab: true
            Accessible.role: Accessible.RadioButton
            Accessible.name: modelData.label
            Accessible.checked: modelData.default
            Keys.onReturnPressed: Saturn.act("audio", "select", { kind: list.kind, target: modelData.id })
            Rectangle { anchors.fill: parent; radius: 8; color: hover.hovered || device.activeFocus ? Theme.surfaceRaised : "transparent"; Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } } }
            Icon { x: 8; anchors.verticalCenter: parent.verticalCenter; size: 14; name: list.kind === "output" ? "speaker" : "mic"; tint: device.modelData.default ? Theme.accent : Theme.textFaint }
            Text { x: 31; width: parent.width - 62; anchors.verticalCenter: parent.verticalCenter; text: device.modelData.label; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12; elide: Text.ElideRight }
            Icon { anchors.right: parent.right; anchors.rightMargin: 9; anchors.verticalCenter: parent.verticalCenter; visible: device.modelData.default; name: "check"; size: 14; tint: Theme.accent }
            HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: Saturn.act("audio", "select", { kind: list.kind, target: device.modelData.id }) }
        }
    }
}
