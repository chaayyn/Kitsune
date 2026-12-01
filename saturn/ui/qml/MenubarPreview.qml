import QtQuick
import QtQuick.Layouts

// Aperçu de la barre du haut, avec les vraies valeurs.
Rectangle {
    id: bar
    readonly property string itemsText: (Saturn.state("menubar", Saturn.statesRevision).items || []).join()
    readonly property var items: itemsText ? itemsText.split(",") : []
    readonly property var sample: Saturn.state("monitor", Saturn.statesRevision)
    Layout.fillWidth: true
    implicitHeight: 64
    radius: 16
    color: "#000000"
    border.width: 1
    border.color: Theme.border

    function bytes(v) {
        const units = ["o", "ko", "Mo", "Go"]
        let i = 0
        while (v >= 1000 && i < 3) { v /= 1000; i++ }
        return Number(v || 0).toLocaleString(Qt.locale("fr_FR"), "f", v < 10 && i > 1 ? 1 : 0) + " " + units[i]
    }
    function text(item) {
        switch (item) {
        case "cpu": return sample.cpu === undefined ? "" : Math.round(sample.cpu * 100) + "%"
        case "memory": return sample.memory === undefined ? "" : Math.round(sample.memory * 100) + "%"
        case "network": return sample.down === undefined ? "" : "↓" + bytes(sample.down) + " ↑" + bytes(sample.up)
        case "battery": return sample.battery === undefined ? "" : Math.round(sample.battery * 100) + "%"
        case "timer": return "04:32"
        case "agents": return "2"
        }
        return ""
    }
    Component.onCompleted: Saturn.loadState("monitor")
    Timer { interval: 2000; repeat: true; running: bar.visible; onTriggered: Saturn.loadState("monitor") }

    RowLayout {
        anchors.right: parent.right
        anchors.rightMargin: 24
        anchors.verticalCenter: parent.verticalCenter
        spacing: 12
        Image { source: SaturnIcon; sourceSize.width: 32; sourceSize.height: 32; Layout.preferredWidth: 16; Layout.preferredHeight: 16 }
        Repeater {
            model: bar.items
            delegate: RowLayout {
                required property string modelData
                visible: value.text.length > 0
                spacing: 5
                Icon { size: 13; name: ({ network: "globe" })[parent.modelData] || parent.modelData; tint: Theme.text }
                Text { id: value; text: bar.text(parent.modelData); color: Theme.text; font.family: Theme.monoFont; font.pixelSize: 12 }
            }
        }
    }
}
