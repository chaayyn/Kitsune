import QtQuick
import QtQuick.Layouts

// Agents IA : sessions, jetons et limites.
ColumnLayout {
    id: card
    readonly property int maxSessions: 5
    // Relu à l'identique, il ne doit rien refaire : comparé par son texte.
    readonly property string infoText: JSON.stringify(Saturn.state("agents", Saturn.statesRevision))
    readonly property var info: JSON.parse(infoText)
    // Un outil installé mais jamais utilisé n'apprend rien.
    readonly property var tools: (info.tools || []).filter(t => t.sessions.length || t.limits.length || t.week.messages)
    property real now: Date.now() / 1000
    property int beats: 0
    spacing: 12

    // « 456 M », « 1,6 Md » : quatre chiffres au plus, comme dans l'extension GNOME.
    function tokens(value) {
        const short = (n, unit) => Number(n).toLocaleString(Qt.locale("fr_FR"), "f", n >= 100 ? 0 : 1) + " " + unit
        if (value >= 1e9) return short(value / 1e9, "Md")
        if (value >= 1e6) return short(value / 1e6, "M")
        return value >= 1000 ? Math.round(value / 1000) + " k" : String(value || 0)
    }
    function elapsed(seconds) {
        const m = Math.floor(Math.max(0, seconds) / 60), h = Math.floor(m / 60)
        return m < 1 ? Math.max(0, Math.floor(seconds)) + " s" : m < 60 ? m + " min" : h < 24 ? h + " h " + String(m % 60).padStart(2, "0") : Math.floor(h / 24) + " j"
    }
    Component.onCompleted: Saturn.loadState("agents")
    Timer { interval: 1000; repeat: true; running: card.visible; onTriggered: { card.now = Date.now() / 1000; if (++card.beats % 10 === 0) Saturn.loadState("agents") } }

    Text { visible: card.tools.length === 0; text: "Aucune activité récente"; color: Theme.textFaint; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }
    Repeater {
        model: card.tools
        delegate: ColumnLayout {
            id: tool
            required property var modelData
            Layout.fillWidth: true
            spacing: 5
            RowLayout {
                Text { Layout.fillWidth: true; text: tool.modelData.name; elide: Text.ElideRight; color: "#FFFFFF"; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 700 }); font.pixelSize: 14 }
                Text { text: tool.modelData.busy > 0 ? tool.modelData.busy + " en cours" : "Au repos"; color: tool.modelData.busy > 0 ? "#7FB0FF" : Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 11 }
            }
            Repeater {
                model: tool.modelData.sessions.slice(0, card.maxSessions)
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.minimumHeight: 22
                    spacing: 9
                    Rectangle { implicitWidth: 7; implicitHeight: 7; radius: 4; color: parent.modelData.busy ? Theme.accent : parent.modelData.waiting ? "#FF9F43" : "#5A5B61" }
                    Text { Layout.fillWidth: true; text: parent.modelData.label; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 13 }
                    Text { text: parent.modelData.since > 0 ? card.elapsed(card.now - parent.modelData.since) : ""; color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 11 }
                }
            }
            Text { visible: tool.modelData.sessions.length > card.maxSessions; text: "et " + (tool.modelData.sessions.length - card.maxSessions) + " de plus"; color: Theme.textFaint; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }
            Repeater {
                model: tool.modelData.limits
                delegate: ColumnLayout {
                    id: limit
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 4
                    RowLayout {
                        Text { Layout.fillWidth: true; text: limit.modelData.label + (limit.modelData.resets > card.now ? "  ·  remise à zéro " + Qt.formatDateTime(new Date(limit.modelData.resets * 1000), limit.modelData.resets - card.now < 86400 ? "'à' HH:mm" : "'le' d/MM") : ""); color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 11 }
                        Text { text: Math.round(limit.modelData.percent) + "%"; color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 11 }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 5
                        radius: 3
                        color: Qt.rgba(1, 1, 1, 0.17)
                        Rectangle { height: parent.height; radius: 3; width: parent.width * limit.modelData.percent / 100; color: Theme.text }
                    }
                }
            }
            RowLayout {
                Layout.topMargin: 3
                spacing: 8
                uniformCellSizes: true
                Repeater {
                    model: [["5 heures", tool.modelData.five_hours], ["Aujourd'hui", tool.modelData.today], ["7 jours", tool.modelData.week]]
                    delegate: Rectangle {
                        id: stat
                        required property var modelData
                        Layout.fillWidth: true
                        implicitHeight: statColumn.implicitHeight + 14
                        radius: 10
                        color: Qt.rgba(1, 1, 1, 0.05)
                        Column {
                            id: statColumn
                            x: 9; y: 7
                            width: stat.width - 18
                            spacing: 1
                            Text { width: parent.width; elide: Text.ElideRight; text: stat.modelData[0]; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 11 }
                            Text { width: parent.width; elide: Text.ElideRight; text: card.tokens(stat.modelData[1].input + stat.modelData[1].output); color: "#FFFFFF"; font.family: Theme.monoFont; font.weight: Font.DemiBold; font.pixelSize: 14 }
                            Text { width: parent.width; elide: Text.ElideRight; text: "cache " + card.tokens(stat.modelData[1].cache); color: Theme.textFaint; font.family: Theme.monoFont; font.pixelSize: 10 }
                        }
                    }
                }
            }
        }
    }
}
