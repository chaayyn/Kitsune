import QtQuick
import QtQuick.Layouts

// Un réglage, rendu selon son type (schéma fourni par le démon).
Item {
    id: row

    required property string key
    required property string type
    required property string label
    required property string description
    required property var value
    required property var defaultValue
    required property bool isDefault
    required property var choices
    required property var choiceLabels
    required property int index
    required property real minimum
    required property real maximum
    required property bool hasMinimum
    required property bool hasMaximum

    property bool first: index === 0
    readonly property bool numeric: type === "int" || type === "float"

    implicitHeight: layout.implicitHeight + 24

    Rectangle { visible: !row.first; x: 16; width: parent.width - 32; height: 1; color: Theme.border }

    ColumnLayout {
        id: layout
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: 16
        anchors.rightMargin: 16
        anchors.verticalCenter: parent.verticalCenter
        spacing: 10

        RowLayout {
            Layout.fillWidth: true
            spacing: 16

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    Layout.fillWidth: true
                    text: row.label
                    color: Theme.text
                    font.family: Theme.displayFont
                    font.pixelSize: 13
                    font.weight: Font.Medium
                    font.variableAxes: ({ "wght": 500 })  // Space Grotesk est variable
                }
                Text {
                    Layout.fillWidth: true
                    visible: row.description.length > 0
                    text: row.description
                    color: Theme.textMuted
                    font.family: Theme.displayFont
                    font.variableAxes: ({ "wght": 450 })
                    font.pixelSize: 11
                    wrapMode: Text.WordWrap
                }
            }

            Text {
                visible: !row.isDefault && row.type !== "shortcut"
                text: "Rétablir"
                color: resetHover.hovered ? Theme.accent : Theme.textMuted
                font.family: Theme.displayFont
                font.variableAxes: ({ "wght": 450 })
                font.pixelSize: 11
                font.underline: resetHover.hovered
                Accessible.role: Accessible.Button
                Accessible.name: "Rétablir " + row.label
                HoverHandler { id: resetHover; cursorShape: Qt.PointingHandCursor }
                TapHandler { onTapped: Saturn.resetSetting(row.key) }
            }

            Text {
                visible: row.numeric && (row.hasMinimum || row.hasMaximum)
                text: (row.hasMinimum ? row.minimum : "−∞") + " – " + (row.hasMaximum ? row.maximum : "∞")
                color: Theme.textFaint
                font.family: Theme.monoFont
                font.pixelSize: 10
            }
            TextInputField {
                id: numberField
                visible: row.numeric
                Layout.preferredWidth: 84
                implicitHeight: 30
                horizontalAlignment: TextInput.AlignRight
                text: row.value !== undefined && row.value !== null ? String(row.value) : ""
                inputMethodHints: Qt.ImhFormattedNumbersOnly
                validator: row.type === "int" ? intValidator : doubleValidator
                onEditingFinished: if (acceptableInput && text !== String(row.value)) Saturn.setSetting(row.key, Number(text))
                IntValidator { id: intValidator; bottom: row.hasMinimum ? row.minimum : -2147483647; top: row.hasMaximum ? row.maximum : 2147483647 }
                DoubleValidator { id: doubleValidator; bottom: row.hasMinimum ? row.minimum : -1e12; top: row.hasMaximum ? row.maximum : 1e12; notation: DoubleValidator.StandardNotation }
            }

            Toggle {
                visible: row.type === "bool"
                label: row.label
                checked: row.type === "bool" && row.value === true
                onToggled: (value) => Saturn.setSetting(row.key, value)
            }
        }

        // Texte
        TextInputField {
            visible: row.type === "string"
            Layout.fillWidth: true
            text: row.type === "string" ? row.value : ""
            onEditingFinished: if (text !== row.value) Saturn.setSetting(row.key, text)
        }

        // Choix
        Flow {
            visible: row.type === "choice"
            Layout.fillWidth: true
            spacing: 6
            Repeater {
                model: row.type === "choice" ? row.choices : []
                delegate: ActionButton {
                    required property string modelData
                    required property int index
                    text: row.choiceLabels[index] || modelData
                    compact: true
                    variant: row.value === modelData ? "primary" : "ghost"
                    onClicked: Saturn.setSetting(row.key, modelData)
                }
            }
        }

        // Raccourci clavier
        ShortcutField {
            visible: row.type === "shortcut"
            Layout.fillWidth: true
            value: row.type === "shortcut" ? row.value : ""
            defaultValue: row.type === "shortcut" ? row.defaultValue : ""
            // Saturn.shortcuts : relit les conflits quand un raccourci change.
            conflicts: row.type === "shortcut" && Saturn.shortcuts ? Saturn.shortcutConflicts(row.key) : []
            command: row.type === "shortcut" ? Saturn.shortcutCommand(row.key) : ""
            onPicked: (accel) => Saturn.setSetting(row.key, accel)
            onResetRequested: Saturn.resetSetting(row.key)
        }

        // Liste de textes
        ListEditor {
            visible: row.type === "string_list"
            Layout.fillWidth: true
            values: row.type === "string_list" && row.value ? row.value : []
            onCommitted: (values) => Saturn.setSetting(row.key, values)
        }
    }
}
