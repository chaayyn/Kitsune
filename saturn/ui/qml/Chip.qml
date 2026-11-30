import QtQuick
import QtQuick.Layouts

// Puce arrondie (durée, bascule…).
Item {
    id: chip
    property string text: ""
    property string icon: ""
    property bool checked: false
    signal clicked()

    Layout.fillWidth: true
    implicitWidth: content.implicitWidth + 16
    implicitHeight: 26
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: text
    Keys.onSpacePressed: clicked()
    Keys.onReturnPressed: clicked()

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: chip.checked ? (hover.hovered ? Theme.accentHover : Theme.accent)
                            : (hover.hovered ? Theme.surfaceHover : Theme.surfaceRaised)
        border.width: chip.activeFocus ? 1 : 0
        border.color: Theme.accent
        scale: tap.pressed ? 0.95 : 1
        Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
        Behavior on scale { NumberAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
    }
    Row {
        id: content
        anchors.centerIn: parent
        spacing: 5
        Icon { visible: chip.icon.length > 0; anchors.verticalCenter: parent.verticalCenter; name: chip.icon; size: 12; tint: Theme.text }
        Text {
            visible: chip.text.length > 0
            text: chip.text
            color: chip.checked ? Theme.onAccent : Theme.text
            font.family: Theme.displayFont
            font.variableAxes: ({ "wght": 600 })
            font.pixelSize: 12
        }
    }
    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler { id: tap; gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: chip.clicked() }
}
