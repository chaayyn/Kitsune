import QtQuick
import QtQuick.Layouts

// Moniteur, réseau et températures, un volet à la fois ; chacun disparaît avec sa fonction.
ColumnLayout {
    id: section
    readonly property var all: [["monitor", "Moniteur"], ["network", "Réseau"], ["sensors", "Températures"]]
    readonly property string partIds: all.filter(p => Saturn.running(p[0], Saturn.modulesRevision)).map(p => p[0]).join()
    readonly property var parts: partIds ? partIds.split(",") : []
    property string part: ""
    readonly property string current: parts.includes(part) ? part : parts[0] || ""
    spacing: 8
    RowLayout {
        visible: section.parts.length > 1
        spacing: 4
        uniformCellSizes: true
        Repeater {
            model: section.parts
            delegate: Chip { required property string modelData; text: section.all.find(p => p[0] === modelData)[1]; checked: section.current === modelData; onClicked: section.part = modelData }
        }
    }
    Loader { Layout.fillWidth: true; active: section.current === "monitor"; visible: active; sourceComponent: MonitorGrid { compact: true } }
    Card { visible: section.current === "network"; padding: 11; Loader { Layout.fillWidth: true; active: section.current === "network"; sourceComponent: NetworkCard {} } }
    Card { visible: section.current === "sensors"; padding: 11; Loader { Layout.fillWidth: true; active: section.current === "sensors"; sourceComponent: SensorsCard {} } }
}
