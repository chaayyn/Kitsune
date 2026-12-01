import QtQuick
import QtQuick.Layouts

// Cinq dernières copies et actions du presse-papiers.
ColumnLayout {
    id: section
    signal used()

    spacing: 3
    Component.onCompleted: Saturn.refreshRecent()

    Repeater {
        model: Saturn.clipboardActive ? Saturn.recentClips : []
        delegate: Item {
            id: entry
            required property var modelData
            Layout.fillWidth: true
            implicitHeight: 30
            Accessible.role: Accessible.Button
            Accessible.name: modelData.preview
            Rectangle { anchors.fill: parent; radius: 8; color: hover.hovered ? Theme.surfaceRaised : "transparent"; Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } } }
            Icon { x: 8; anchors.verticalCenter: parent.verticalCenter; size: 13; tint: Theme.textFaint; name: entry.modelData.kind === "image" ? "display" : entry.modelData.kind === "files" ? "copy" : "paste-text" }
            Text { x: 30; width: parent.width - 38; anchors.verticalCenter: parent.verticalCenter; text: entry.modelData.preview; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12; elide: Text.ElideRight; textFormat: Text.PlainText }
            HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: { Saturn.copyEntry(entry.modelData.id); section.used() } }
        }
    }
    Text { visible: Saturn.clipboardActive && Saturn.recentClips.length === 0; text: "L'historique est vide"; color: Theme.textFaint; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 11 }
    RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: 4
        spacing: 6
        ActionButton { Layout.fillWidth: true; visible: Saturn.clipboardActive; compact: true; text: "Historique"; onClicked: { section.used(); Saturn.openClipboard() } }
        ActionButton { Layout.fillWidth: true; visible: Saturn.running("paste_plain", Saturn.modulesRevision); compact: true; text: "Coller brut"; onClicked: { section.used(); Saturn.runAction("paste_plain", "paste") } }
        ActionButton { Layout.fillWidth: true; visible: Saturn.running("clipboard_clear", Saturn.modulesRevision); compact: true; text: "Vider"; onClicked: Saturn.runAction("clipboard_clear", "clear") }
    }

    // Extraits de texte.
    readonly property string snippetsText: JSON.stringify((Saturn.state("snippets", Saturn.statesRevision).snippets || []).slice(0, 5).map(s => ({ id: s.id, title: s.title, trigger: s.trigger })))
    Repeater {
        model: JSON.parse(section.snippetsText)
        delegate: Item {
            id: snippet
            required property var modelData
            Layout.fillWidth: true
            implicitHeight: 30
            Accessible.role: Accessible.Button
            Accessible.name: "Insérer : " + modelData.title
            Rectangle { anchors.fill: parent; radius: 8; color: snippetHover.hovered ? Theme.surfaceRaised : "transparent"; Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } } }
            Icon { x: 8; anchors.verticalCenter: parent.verticalCenter; size: 13; tint: Theme.textFaint; name: "text-quote" }
            Text { x: 30; width: parent.width - 100; anchors.verticalCenter: parent.verticalCenter; text: snippet.modelData.title; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12; elide: Text.ElideRight; textFormat: Text.PlainText }
            Text { anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; text: snippet.modelData.trigger; textFormat: Text.PlainText; color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 11 }
            HoverHandler { id: snippetHover; cursorShape: Qt.PointingHandCursor }
            // Le panneau rend d'abord le clavier à la fenêtre d'avant.
            TapHandler { onTapped: { section.used(); later.snippet = snippet.modelData.id; later.restart() } }
        }
    }
    Timer { id: later; property int snippet: -1; interval: 300; onTriggered: Saturn.insertSnippet(snippet, false) }
}
