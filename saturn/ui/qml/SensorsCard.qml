import QtQuick
import QtQuick.Layouts

// Températures et ventilateurs.
ColumnLayout {
    id: card
    readonly property var info: Saturn.state("sensors", Saturn.statesRevision)
    readonly property string heatIds: (info.temperatures || []).map(t => t.id).join(";")
    readonly property string fanIds: (info.fans || []).map(f => f.id).join(";")
    spacing: 6

    Component.onCompleted: Saturn.loadState("sensors")
    Timer { interval: 1500; repeat: true; running: card.visible; onTriggered: Saturn.loadState("sensors") }

    Text { visible: !card.heatIds && !card.fanIds; text: "Aucun capteur lisible"; color: Theme.textFaint; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }
    Repeater {
        model: card.heatIds ? card.heatIds.split(";") : []
        delegate: ColumnLayout {
            id: heat
            required property string modelData
            readonly property var entry: (card.info.temperatures || []).find(t => t.id === modelData) || ({ label: "", value: 0, critical: 0 })
            readonly property bool hot: entry.value >= (entry.critical > 0 ? entry.critical - 10 : 85)
            Layout.fillWidth: true
            spacing: 4
            RowLayout {
                Text { Layout.fillWidth: true; elide: Text.ElideRight; text: heat.entry.label; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 13 }
                Text { text: Math.round(heat.entry.value) + " °C"; color: heat.hot ? "#FF9F43" : Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 12 }
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 5
                radius: 2.5
                color: Qt.rgba(1, 1, 1, 0.17)
                Rectangle { height: 5; radius: 2.5; color: heat.hot ? "#FF9F43" : Theme.text; width: parent.width * Math.max(0, Math.min(1, (heat.entry.value - 20) / 80)); Behavior on width { NumberAnimation { duration: Theme.durationSlow; easing.type: Easing.OutExpo } } }
            }
        }
    }
    Repeater {
        model: card.fanIds ? card.fanIds.split(";") : []
        delegate: RowLayout {
            id: fan
            required property string modelData
            readonly property var entry: (card.info.fans || []).find(f => f.id === modelData) || ({ label: "", rpm: 0 })
            Layout.fillWidth: true
            Layout.minimumHeight: 24
            spacing: 8
            Icon { name: "fan"; size: 14; tint: Theme.textMuted }
            Text { Layout.fillWidth: true; elide: Text.ElideRight; text: fan.entry.label; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 13 }
            Text { text: fan.entry.rpm > 0 ? Math.round(fan.entry.rpm) + " tr/min" : "Arrêté"; color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 12 }
        }
    }
}
