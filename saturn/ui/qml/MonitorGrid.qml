import QtQuick
import QtQuick.Layouts

// Tuiles du moniteur. Une mesure absente fait disparaître sa tuile.
ColumnLayout {
    id: grid

    property bool compact: false
    readonly property var sample: Saturn.state("monitor", Saturn.statesRevision)
    readonly property var tiles: [
        { key: "cpu", icon: "cpu", name: "CPU" }, { key: "gpu", icon: "gpu", name: "GPU" },
        { key: "memory", icon: "memory", name: "Mémoire" }, { key: "battery", icon: "battery", name: "Batterie" },
        { key: "down", icon: "globe", name: "Réseau" }, { key: "disk_free", icon: "disk", name: "Disponible" },
        { key: "power", icon: "plug", name: "Énergie" }
    ].filter(t => sample[t.key] !== undefined)
    readonly property string shape: tiles.map(t => t.key).join()
    property var rows: []

    spacing: compact ? 8 : 10
    onShapeChanged: {
        const rest = tiles.slice(), out = []
        let three = !compact && rest.filter(t => ["cpu", "gpu", "memory"].includes(t.key)).length === 3
        while (rest.length) { out.push(rest.splice(0, three ? 3 : 2)); three = false }
        rows = out
    }
    Component.onCompleted: Saturn.loadState("monitor")
    Timer { interval: 1500; repeat: true; running: grid.visible; onTriggered: Saturn.loadState("monitor") }

    function bytes(v, suffix) {
        const units = ["o", "ko", "Mo", "Go", "To"]
        let i = 0
        while (v >= 1000 && i < 4) { v /= 1000; i++ }
        return v.toLocaleString(Qt.locale("fr_FR"), "f", v < 10 && i > 1 ? 1 : 0) + " " + units[i] + (suffix || "")
    }
    function percent(v) { return Math.round(v * 100) + "%" }
    function main(k) {
        switch (k) {
        case "down": return "↓ " + bytes(sample.down, "/s")
        case "disk_free": return bytes(sample.disk_free)
        case "power": return Number(sample.power).toLocaleString(Qt.locale("fr_FR"), "f", 1) + " W"
        default: return percent(sample[k])
        }
    }
    function sub(k) { return k === "down" ? "↑ " + bytes(sample.up, "/s") : k === "power" ? (sample.charging ? "En charge" : "Sur batterie") : "" }
    function level(k) { return k === "disk_free" ? 1 - sample.disk_free / sample.disk_total : sample[k] }

    Repeater {
        model: grid.rows
        delegate: RowLayout {
            id: line
            required property var modelData
            Layout.fillWidth: true
            spacing: grid.spacing
            uniformCellSizes: true
            Repeater {
                model: line.modelData
                delegate: Rectangle {
                    id: tile
                    required property var modelData
                    readonly property string key: modelData.key
                    readonly property string second: grid.sub(key)
                    Layout.fillWidth: true
                    implicitHeight: 74
                    radius: grid.compact ? 14 : 18
                    color: hover.hovered ? (grid.compact ? Theme.surfaceRaised : "#26262A") : (grid.compact ? Theme.surface : "#151517")
                    border.width: 1
                    border.color: Theme.border
                    Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
                    HoverHandler { id: hover }
                    Icon { x: 13; y: 10; name: tile.modelData.icon; size: 14; tint: Theme.textMuted }
                    Text { x: 35; y: 9; text: tile.modelData.name; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 12 }
                    Text { x: 13; y: tile.second ? 30 : 27; text: grid.main(tile.key); color: "#FFFFFF"; font.family: Theme.monoFont; font.weight: Font.DemiBold; font.pixelSize: tile.second ? 15 : 21 }
                    Text { visible: tile.second.length > 0; x: 13; y: 51; text: tile.second; color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 11 }
                    Rectangle {
                        visible: !tile.second
                        x: 13; y: 60; width: parent.width - 26; height: 5; radius: 2.5
                        color: Qt.rgba(1, 1, 1, 0.17)
                        Rectangle { height: 5; radius: 2.5; color: Theme.text; width: parent.width * Math.max(0, Math.min(1, tile.second ? 0 : grid.level(tile.key) || 0)); Behavior on width { NumberAnimation { duration: Theme.durationSlow; easing.type: Easing.OutExpo } } }
                    }
                }
            }
        }
    }
}
