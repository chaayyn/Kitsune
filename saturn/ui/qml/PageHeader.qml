import QtQuick
import QtQuick.Layouts

// En-tête d'une page de réglages : titre, description, interrupteur principal.
RowLayout {
    id: header

    property string title: ""
    property string description: ""
    property bool switchable: false
    property bool checked: false
    property bool busy: false
    property bool switchEnabled: true
    signal toggled(bool value)

    Layout.fillWidth: true
    spacing: 32

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 5
        Text {
            Layout.fillWidth: true
            text: header.title
            color: Theme.text
            font.family: Theme.displayFont
            font.pixelSize: 20
            font.weight: Font.DemiBold
            font.variableAxes: ({ "wght": 650 })
            font.letterSpacing: -0.4
            wrapMode: Text.WordWrap
        }
        Text {
            Layout.fillWidth: true
            visible: text.length > 0
            text: header.description
            color: Theme.textMuted
            font.family: Theme.displayFont
            font.variableAxes: ({ "wght": 450 })
            font.pixelSize: 13
            lineHeight: 1.18
            wrapMode: Text.WordWrap
        }
    }
    Toggle {
        visible: header.switchable
        Layout.alignment: Qt.AlignVCenter
        implicitWidth: 50
        implicitHeight: 26
        label: header.title
        checked: header.checked
        busy: header.busy
        enabled: header.switchEnabled
        onToggled: (value) => header.toggled(value)
    }
}
