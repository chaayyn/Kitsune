import QtQuick
import QtQuick.Layouts

// Libellé (et sous-texte) à gauche, interrupteur à droite.
RowLayout {
    id: row
    property string title: ""
    property string subtitle: ""
    property bool checked: false
    signal toggled(bool value)

    Layout.fillWidth: true
    Layout.minimumHeight: 30
    spacing: 12
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 1
        Text { Layout.fillWidth: true; text: row.title; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 13; elide: Text.ElideRight }
        Text { Layout.fillWidth: true; visible: text.length > 0; text: row.subtitle; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 11; wrapMode: Text.WordWrap }
    }
    Toggle { label: row.title; checked: row.checked; onToggled: (value) => row.toggled(value) }
}
