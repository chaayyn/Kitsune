import QtQuick
import QtQuick.Layouts

// Un raccourci clavier : la combinaison en touches, un clic pour en taper une autre,
// Effacer et Par défaut. Hors GNOME, Saturn ne peut pas poser de raccourci global :
// on montre la commande à lier dans les réglages clavier du bureau.
ColumnLayout {
    id: field

    property string value: ""
    property string defaultValue: ""
    property var conflicts: []
    property string command: ""
    readonly property bool gnome: Saturn.desktop === "gnome"
    property bool recording: false
    property string hint: ""

    signal picked(string accel)
    signal resetRequested()

    spacing: 8

    function start() {
        hint = ""
        recording = true
        capture.forceActiveFocus()
        Saturn.suspendShortcuts(true)
    }
    function stop() {
        if (!recording)
            return
        recording = false
        Saturn.suspendShortcuts(false)
    }
    Component.onDestruction: stop()

    RowLayout {
        visible: field.gnome
        Layout.fillWidth: true
        spacing: 8

        Rectangle {
            id: capture
            Layout.preferredWidth: Math.max(200, keys.implicitWidth + 24)
            implicitHeight: 34
            radius: 8
            color: field.recording ? Theme.surface : (captureHover.hovered ? Theme.surfaceHover : Theme.surfaceRaised)
            border.width: 1
            border.color: field.recording ? Theme.accent : (field.conflicts.length > 0 ? Theme.danger
                          : (captureHover.hovered ? Theme.borderStrong : Theme.border))
            Behavior on border.color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: field.recording ? "Appuyez sur la nouvelle combinaison"
                             : "Raccourci : " + (field.value ? Saturn.shortcutDisplay(field.value) : "aucun") + ". Changer"

            onActiveFocusChanged: if (!activeFocus) field.stop()
            Keys.onShortcutOverride: (event) => { event.accepted = field.recording }
            Keys.onPressed: (event) => {
                if (!field.recording) {
                    if (event.key === Qt.Key_Return || event.key === Qt.Key_Space) { field.start(); event.accepted = true }
                    return
                }
                event.accepted = true
                if (event.modifiers === Qt.NoModifier && event.key === Qt.Key_Escape) { field.stop(); return }
                if (event.modifiers === Qt.NoModifier && event.key === Qt.Key_Backspace) { field.stop(); field.picked(""); return }
                const accel = Saturn.shortcutFromKey(event.key, event.modifiers)
                if (accel === "")
                    return  // Super, Ctrl… seuls : on attend la touche
                if (accel === "?") { field.hint = "Touche que Saturn ne sait pas nommer."; return }
                if (accel === "!") { field.hint = "Ajoutez Super, Ctrl ou Alt : sinon la touche ne marcherait plus dans les applis."; return }
                field.stop()
                field.picked(accel)
            }

            HoverHandler { id: captureHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: field.recording ? field.stop() : field.start() }

            Row {
                id: keys
                anchors.verticalCenter: parent.verticalCenter
                x: 12
                spacing: 4
                visible: !field.recording && field.value !== ""
                Repeater {
                    model: field.value ? Saturn.shortcutDisplay(field.value).split(" + ") : []
                    delegate: Rectangle {
                        required property string modelData
                        width: keyText.implicitWidth + 12
                        height: 22
                        radius: 5
                        color: Theme.background
                        border.width: 1
                        border.color: Theme.borderStrong
                        Text {
                            id: keyText
                            anchors.centerIn: parent
                            text: parent.modelData
                            color: Theme.text
                            font.family: Theme.monoFont
                            font.pixelSize: 11
                        }
                    }
                }
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                x: 12
                visible: field.recording || field.value === ""
                text: field.recording ? "Appuyez sur la combinaison…" : "Aucun"
                color: field.recording ? Theme.accent : Theme.textFaint
                font.family: Theme.displayFont
                font.pixelSize: 12
                font.variableAxes: ({ "wght": 450 })
            }
        }

        ActionButton {
            visible: field.value !== "" && !field.recording
            compact: true
            text: "Effacer"
            onClicked: field.picked("")
        }
        ActionButton {
            visible: field.value !== field.defaultValue && !field.recording
            compact: true
            text: field.defaultValue ? "Par défaut (" + Saturn.shortcutDisplay(field.defaultValue) + ")" : "Par défaut (aucun)"
            onClicked: field.resetRequested()
        }
        Item { Layout.fillWidth: true }
    }

    Text {
        visible: field.gnome && field.recording
        Layout.fillWidth: true
        text: field.hint || "Échap : annuler · Retour arrière : aucun raccourci"
        color: field.hint ? Theme.danger : Theme.textMuted
        font.family: Theme.displayFont
        font.pixelSize: 11
        wrapMode: Text.WordWrap
    }

    Text {
        visible: field.gnome && !field.recording && field.conflicts.length > 0
        Layout.fillWidth: true
        text: "Déjà utilisé par " + field.conflicts.join(", ") + ". Les deux ne peuvent pas marcher : changez l'un des deux."
        color: Theme.danger
        font.family: Theme.displayFont
        font.pixelSize: 11
        font.variableAxes: ({ "wght": 500 })
        wrapMode: Text.WordWrap
    }

    // Autres bureaux : la commande à lier.
    Text {
        visible: !field.gnome
        Layout.fillWidth: true
        text: field.command ? "Saturn ne peut pas poser de raccourci global sur ce bureau. Liez cette commande dans ses réglages clavier :"
                            : "Sous GNOME seulement."
        color: Theme.textMuted
        font.family: Theme.displayFont
        font.pixelSize: 11
        wrapMode: Text.WordWrap
    }
    RowLayout {
        visible: !field.gnome && field.command !== ""
        Layout.fillWidth: true
        spacing: 8
        TextInputField {
            Layout.fillWidth: true
            implicitHeight: 32
            readOnly: true
            text: field.command
        }
        ActionButton {
            compact: true
            text: "Copier"
            onClicked: Saturn.copyText(field.command)
        }
    }
}
