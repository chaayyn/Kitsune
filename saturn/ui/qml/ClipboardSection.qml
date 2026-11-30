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
}
