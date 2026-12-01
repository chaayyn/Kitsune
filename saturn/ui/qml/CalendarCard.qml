import QtQuick
import QtQuick.Layouts

// Prochains évènements, regroupés par jour.
ColumnLayout {
    id: card
    readonly property int maxShown: 8
    // Relu à l'identique, il ne doit rien refaire : comparé par son texte.
    readonly property string infoText: JSON.stringify(Saturn.state("calendar", Saturn.statesRevision))
    readonly property var info: JSON.parse(infoText)
    readonly property var events: info.events || []
    property real now: Date.now() / 1000
    spacing: 5

    function dayName(unix) {
        const midnight = d => new Date(d.getFullYear(), d.getMonth(), d.getDate())
        const day = new Date(unix * 1000)
        const days = Math.round((midnight(day) - midnight(new Date())) / 86400000)
        if (days <= 0) return "Aujourd'hui"
        if (days === 1) return "Demain"
        const text = day.toLocaleDateString(Qt.locale("fr_FR"), "dddd d MMMM")
        return text.charAt(0).toUpperCase() + text.slice(1)
    }
    function clock(unix) { return Qt.formatTime(new Date(unix * 1000), "HH:mm") }
    function when(event) { return event.all_day ? "Journée" : event.start <= now ? "→ " + clock(event.end) : clock(event.start) }

    Component.onCompleted: Saturn.loadState("calendar")
    Timer { interval: 30000; repeat: true; running: card.visible; onTriggered: card.now = Date.now() / 1000 }

    Text {
        visible: card.events.length === 0
        text: card.info.calendars ? "Rien de prévu dans les " + card.info.days + " jours" : "Aucun agenda trouvé"
        color: Theme.textFaint; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12
    }
    Repeater {
        model: card.events.slice(0, card.maxShown)
        delegate: ColumnLayout {
            id: entry
            required property var modelData
            required property int index
            readonly property string day: card.dayName(modelData.start)
            Layout.fillWidth: true
            spacing: 5
            Text {
                visible: entry.index === 0 || card.dayName(card.events[entry.index - 1].start) !== entry.day
                Layout.topMargin: 4
                text: entry.day; color: "#8E8F96"; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 700 }); font.pixelSize: 11
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Rectangle { implicitWidth: 3; Layout.fillHeight: true; Layout.minimumHeight: 22; radius: 2; color: entry.modelData.color || Theme.accent }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Text { Layout.fillWidth: true; text: entry.modelData.title; textFormat: Text.PlainText; elide: Text.ElideRight; maximumLineCount: 1; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 13 }
                    Text { Layout.fillWidth: true; visible: text.length > 0; text: entry.modelData.location.split("\n")[0]; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 11 }
                }
                Text { text: card.when(entry.modelData); color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 12 }
            }
        }
    }
    Text { visible: card.events.length > card.maxShown; text: card.events.length - card.maxShown > 1 ? "et " + (card.events.length - card.maxShown) + " autres" : "et 1 autre"; color: Theme.textFaint; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }
}
