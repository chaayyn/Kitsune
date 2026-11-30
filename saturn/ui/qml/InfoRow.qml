import QtQuick
import QtQuick.Layouts

// Ligne d'une carte : libellé à gauche, valeur à droite.
Item {
    id: row
    property string label: ""
    property string value: ""
    property string icon: ""
    property bool first: false

    Layout.fillWidth: true
    implicitHeight: 42
    Rectangle { visible: !row.first; x: 16; width: parent.width - 32; height: 1; color: Theme.border }
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 16
        anchors.rightMargin: 16
        spacing: 12
        Icon { visible: row.icon.length > 0; name: row.icon; tint: Theme.accent }
        Text { text: row.label; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 13 }
        Text {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignRight
            text: row.value
            color: Theme.textMuted
            font.family: Theme.monoFont
            font.pixelSize: 11
            elide: Text.ElideMiddle
        }
    }
}
