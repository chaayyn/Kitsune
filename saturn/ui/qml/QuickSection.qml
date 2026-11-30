import QtQuick
import QtQuick.Layouts

// Raccourcis rapides : bascules, puis actions. La corbeille demande deux clics.
ColumnLayout {
    id: section
    readonly property var toggles: Saturn.quickActions.filter(a => a.kind === "toggle")
    readonly property var commands: Saturn.quickActions.filter(a => a.kind !== "toggle")

    spacing: 2
    Component.onCompleted: Saturn.refreshQuick()
    Repeater {
        model: section.toggles
        delegate: SwitchRow {
            required property var modelData
            title: modelData.label
            checked: modelData.active
            onToggled: Saturn.runQuick(modelData.id, false)
        }
    }
    GridLayout {
        Layout.fillWidth: true
        Layout.topMargin: 6
        columns: 2
        rowSpacing: 6
        columnSpacing: 6
        Repeater {
            model: section.commands
            delegate: ActionButton {
                id: command
                required property var modelData
                readonly property bool counted: modelData.kind === "danger" || modelData.id === "eject"
                property bool armed: false
                Layout.fillWidth: true
                compact: true
                danger: armed
                enabled: !counted || modelData.count > 0
                text: armed ? "Supprimer " + modelData.count + " ?" : modelData.label + (counted && modelData.count > 0 ? "  " + modelData.count : "")
                onClicked: {
                    if (modelData.kind === "danger" && !armed) { armed = true; disarm.restart(); return }
                    Saturn.runQuick(modelData.id, armed)
                    armed = false
                }
                Timer { id: disarm; interval: 4000; onTriggered: command.armed = false }
            }
        }
    }
}
