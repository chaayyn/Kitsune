import QtQuick
import QtQuick.Layouts

// Programmes en écoute, ceux que le réseau peut joindre d'abord.
ColumnLayout {
    id: page
    property string portsText: "[]"
    readonly property var ports: JSON.parse(portsText)
    property int exposed: 0
    spacing: 14

    function reload() { Saturn.ask("ports", "status", {}) }
    Component.onCompleted: reload()
    Timer { interval: 4000; repeat: true; running: page.visible; onTriggered: page.reload() }
    Connections {
        target: Saturn
        function onAnswered(module, action, result) {
            if (module !== "ports" || result.error) return
            if (action === "status") { page.portsText = JSON.stringify(result.ports); page.exposed = result.exposed }
            else page.reload()
        }
    }
    RowLayout {
        Text { Layout.fillWidth: true; text: page.ports.length + " en écoute  ·  " + (page.exposed === 0 ? "aucun visible du réseau" : page.exposed === 1 ? "1 visible du réseau" : page.exposed + " visibles du réseau"); color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 600 }); font.pixelSize: 15 }
        ActionButton { compact: true; icon: "refresh-cw"; text: "Relire"; onClicked: page.reload() }
    }
    Card {
        visible: page.ports.length > 0
        Repeater {
            model: page.ports
            delegate: Item {
                id: entry
                required property var modelData
                required property int index
                Layout.fillWidth: true
                implicitHeight: 54
                Rectangle { visible: entry.index > 0; x: 16; width: parent.width - 32; height: 1; color: Theme.border }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 16
                    anchors.rightMargin: 12
                    spacing: 12
                    Text { Layout.preferredWidth: 58; text: entry.modelData.port; color: "#FFFFFF"; font.family: Theme.monoFont; font.weight: Font.DemiBold; font.pixelSize: 14 }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        Text { Layout.fillWidth: true; text: entry.modelData.process || "Programme du système"; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 13 }
                        Text { Layout.fillWidth: true; text: [entry.modelData.protocol, entry.modelData.addresses.join(", "), entry.modelData.service].filter(t => t).join("  ·  "); textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 11 }
                    }
                    Text { visible: entry.modelData.exposed; text: "Visible du réseau"; color: "#FF9F43"; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 11 }
                    ConfirmButton { visible: entry.modelData.mine; label: "Arrêter"; ask: "Fermer " + entry.modelData.process + " ?"; onConfirmed: Saturn.ask("ports", "stop_process", { pid: entry.modelData.pid, port: entry.modelData.port, confirm: true }) }
                }
            }
        }
    }
    Text { visible: page.ports.length === 0; text: "Aucun programme n'écoute."; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 13 }
}
