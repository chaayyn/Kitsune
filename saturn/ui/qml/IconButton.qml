import QtQuick

// Petit bouton carré à icône.
Item {
    id: control

    property string icon: ""
    property string label: ""
    property bool flat: true
    signal clicked()

    implicitWidth: 30
    implicitHeight: 30
    opacity: enabled ? 1 : 0.3
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: label
    Keys.onSpacePressed: clicked()
    Keys.onReturnPressed: clicked()

    Rectangle {
        anchors.fill: parent
        radius: 8
        color: hover.hovered && control.enabled ? Theme.surfaceHover : (control.flat ? "transparent" : Theme.surfaceRaised)
        border.width: control.activeFocus ? 1 : 0
        border.color: Theme.accent
        scale: tap.pressed ? 0.92 : 1
        Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
        Behavior on scale { NumberAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
    }
    Icon {
        anchors.centerIn: parent
        name: control.icon
        tint: hover.hovered ? Theme.text : Theme.textMuted
    }
    HoverHandler { id: hover; enabled: control.enabled; cursorShape: Qt.PointingHandCursor }
    TapHandler { id: tap; gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: control.clicked() }
}
