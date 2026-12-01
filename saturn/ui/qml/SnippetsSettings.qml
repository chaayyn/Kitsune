import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as C

// Extraits de texte : liste et édition.
ColumnLayout {
    id: page
    readonly property string listText: JSON.stringify(Saturn.state("snippets", Saturn.statesRevision).snippets || [])
    readonly property var snippets: JSON.parse(listText)
    property int editing: -1     // -1 : rien ; 0 : nouveau ; sinon l'identifiant
    property int armed: -1
    spacing: 12

    function edit(snippet) {
        editing = snippet ? snippet.id : 0
        title.text = snippet ? snippet.title : ""
        trigger.text = snippet ? snippet.trigger : ""
        body.text = snippet ? snippet.body : ""
        title.forceActiveFocus()
    }
    function save() {
        const params = { title: title.text, trigger: trigger.text, body: body.text }
        if (editing > 0) params.id = editing
        pendingText = listText
        Saturn.act("snippets", "save", params)
        closer.restart()
    }
    // La page d'édition ne se ferme que si l'extrait a bien été enregistré.
    property string pendingText: ""
    Timer { id: closer; interval: 400; onTriggered: if (page.listText !== page.pendingText) page.editing = -1 }
    Timer { id: disarm; interval: 4000; onTriggered: page.armed = -1 }

    Card {
        visible: page.snippets.length > 0
        Repeater {
            model: page.snippets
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
                    Icon { name: "text-quote"; size: 16; tint: Theme.accent }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        Text { Layout.fillWidth: true; text: entry.modelData.title; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 13 }
                        Text { Layout.fillWidth: true; text: entry.modelData.body.replace(/\s+/g, " "); textFormat: Text.PlainText; elide: Text.ElideRight; maximumLineCount: 1; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 11 }
                    }
                    Text { text: entry.modelData.trigger; textFormat: Text.PlainText; color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 11 }
                    ActionButton { compact: true; text: "Modifier"; onClicked: page.edit(entry.modelData) }
                    ActionButton {
                        compact: true
                        danger: page.armed === entry.modelData.id
                        text: danger ? "Confirmer" : "Supprimer"
                        onClicked: {
                            if (danger) { Saturn.act("snippets", "delete", { id: entry.modelData.id }); page.armed = -1 }
                            else { page.armed = entry.modelData.id; disarm.restart() }
                        }
                    }
                }
            }
        }
    }
    Card {
        visible: page.editing >= 0
        padding: 14
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 8
            RowLayout {
                spacing: 8
                TextInputField { id: title; Layout.fillWidth: true; placeholderText: "Titre"; font.family: Theme.displayFont; maximumLength: 80 }
                TextInputField { id: trigger; Layout.preferredWidth: 150; placeholderText: "Abréviation"; maximumLength: 32 }
            }
            C.ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 130
                C.TextArea {
                    id: body
                    placeholderText: "Texte. {date}, {heure} et {jour} sont remplacés."
                    placeholderTextColor: Theme.textFaint
                    color: Theme.text
                    selectionColor: Theme.accent
                    selectedTextColor: Theme.onAccent
                    selectByMouse: true
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    font.family: Theme.monoFont
                    font.pixelSize: 12
                    background: Rectangle { radius: 8; color: Theme.surfaceRaised; border.width: 1; border.color: body.activeFocus ? Theme.accent : Theme.border }
                }
            }
            RowLayout {
                spacing: 8
                ActionButton { compact: true; variant: "primary"; text: "Enregistrer"; enabled: body.text.trim().length > 0; onClicked: page.save() }
                ActionButton { compact: true; text: "Annuler"; onClicked: page.editing = -1 }
            }
        }
    }
    ActionButton { visible: page.editing < 0; compact: true; icon: "plus"; text: "Nouvel extrait"; onClicked: page.edit(null) }
}
