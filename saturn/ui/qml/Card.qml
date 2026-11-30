import QtQuick
import QtQuick.Layouts

// Carte aux coins bien arrondis : ses lignes s'empilent dedans.
Rectangle {
    default property alias content: column.data
    property alias spacing: column.spacing
    property int padding: 0

    Layout.fillWidth: true
    implicitHeight: column.implicitHeight + padding * 2
    radius: 14
    color: Theme.surface
    border.width: 1
    border.color: Theme.border

    ColumnLayout {
        id: column
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: parent.padding
        spacing: 0
    }
}
