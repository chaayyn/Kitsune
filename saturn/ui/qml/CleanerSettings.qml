import QtQuick
import QtQuick.Layouts

// Place prise par les caches. Rien n'est effacé sans confirmation.
ColumnLayout {
    id: page
    property var caches: []
    property var system: []
    property real total: 0
    property real freed: 0
    property bool loading: true
    spacing: 16

    function bytes(v) {
        const units = ["o", "ko", "Mo", "Go"]
        let i = 0
        while (v >= 1000 && i < 3) { v /= 1000; i++ }
        return Number(v || 0).toLocaleString(Qt.locale("fr_FR"), "f", v < 10 && i > 1 ? 1 : 0) + " " + units[i]
    }
    function scan() { loading = true; Saturn.ask("cleaner", "scan", {}) }
    Component.onCompleted: scan()
    Connections {
        target: Saturn
        function onAnswered(module, action, result) {
            if (module !== "cleaner") return
            page.loading = false
            if (result.error || result.caches === undefined) return
            page.caches = result.caches
            page.system = result.system
            page.total = result.total
            if (action === "clean") page.freed = result.freed
        }
    }
    component Title: Text { color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 600 }); font.pixelSize: 15 }
    component Note: Text { Layout.fillWidth: true; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12; wrapMode: Text.WordWrap; textFormat: Text.PlainText }
    component Line: Item {
        id: line
        property string title: ""
        property string detail: ""
        property string amount: ""
        property string ask: "Confirmer"
        property string action: "Vider"
        property bool first: false
        property bool usable: true
        signal confirmed()
        Layout.fillWidth: true
        implicitHeight: 56
        Rectangle { visible: !line.first; x: 16; width: parent.width - 32; height: 1; color: Theme.border }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 16
            anchors.rightMargin: 12
            spacing: 12
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1
                Text { Layout.fillWidth: true; text: line.title; elide: Text.ElideRight; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 13 }
                Text { Layout.fillWidth: true; visible: text.length > 0; text: line.detail; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 11 }
            }
            Text { text: line.amount; color: Theme.text; font.family: Theme.monoFont; font.pixelSize: 12 }
            ConfirmButton { enabled: line.usable; label: line.action; ask: line.ask; onConfirmed: line.confirmed() }
        }
    }

    RowLayout {
        Title { Layout.fillWidth: true; text: page.loading ? "Mesure en cours…" : "Caches  ·  " + page.bytes(page.total) }
        Text { visible: page.freed > 0; text: page.bytes(page.freed) + " libérés"; color: Theme.accent; font.family: Theme.monoFont; font.pixelSize: 12 }
        ActionButton { compact: true; icon: "refresh-cw"; text: "Mesurer"; onClicked: page.scan() }
    }
    Card {
        visible: page.caches.length > 0
        Repeater {
            model: page.caches
            delegate: Line {
                required property var modelData
                required property int index
                first: index === 0
                title: modelData.name
                detail: modelData.open.length ? "Ouvert : fermez-le pour vider son cache" : modelData.files + " fichiers, refaits au besoin"
                amount: page.bytes(modelData.size)
                usable: modelData.open.length === 0
                ask: "Effacer " + page.bytes(modelData.size) + " ?"
                onConfirmed: Saturn.ask("cleaner", "clean", { id: modelData.id, confirm: true })
            }
        }
    }
    Note { visible: !page.loading && page.caches.length === 0; text: "Aucun cache connu ne prend de place." }
    Title { visible: page.system.length > 0; text: "Système" }
    Note { visible: page.system.length > 0; text: "Ces commandes s'ouvrent dans un terminal, qui demande votre mot de passe." }
    Card {
        visible: page.system.length > 0
        Repeater {
            model: page.system
            delegate: Line {
                required property var modelData
                required property int index
                first: index === 0
                title: modelData.name
                detail: modelData.command + (modelData.detail ? "  ·  " + modelData.detail : "")
                amount: modelData.size > 0 ? page.bytes(modelData.size) : ""
                action: "Ouvrir…"
                ask: "Ouvrir le terminal ?"
                onConfirmed: Saturn.ask("cleaner", "system", { id: modelData.id, confirm: true })
            }
        }
    }
}
