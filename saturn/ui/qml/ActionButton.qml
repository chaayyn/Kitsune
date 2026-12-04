import QtQuick

// Bouton : "primary" (accent plein) ou "ghost" (bordure 1 px).
Item {
    id: control

    property string text: ""
    property string variant: "ghost"
    property bool busy: false
    property bool compact: false
    property bool danger: false
    property string icon: ""
    signal clicked()

    readonly property bool primary: variant === "primary"
    readonly property bool hovered: hover.hovered

    implicitWidth: label.implicitWidth + (icon ? 23 : 0) + (compact ? 24 : 36)
    implicitHeight: compact ? 30 : 40
    opacity: enabled ? 1 : 0.4
    activeFocusOnTab: true

    Accessible.role: Accessible.Button
    Accessible.name: text

    Keys.onSpacePressed: if (enabled && !busy) clicked()
    Keys.onReturnPressed: if (enabled && !busy) clicked()

    Rectangle {
        id: background
        anchors.fill: parent
        radius: 10
        color: control.primary
               ? (control.hovered ? Theme.accentHover : Theme.accent)
               : (control.hovered ? Theme.surfaceHover : "transparent")
        border.width: control.primary ? 0 : 1
        border.color: control.danger ? Theme.danger : control.hovered || control.activeFocus ? Theme.borderStrong : Theme.border
        scale: tap.pressed ? 0.97 : 1

        Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
        Behavior on scale { NumberAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
    }

    Text {
        id: label
        anchors.centerIn: parent
        // Plus étroit que son texte, le bouton le termine par « … » au lieu de déborder.
        width: Math.max(0, Math.min(implicitWidth, control.width - (control.icon ? 23 : 0) - (control.compact ? 24 : 36)))
        elide: Text.ElideRight
        anchors.horizontalCenterOffset: control.icon ? 11 : 0
        text: control.busy ? "…" : control.text
        color: control.danger ? Theme.danger : control.primary ? Theme.onAccent : Theme.text
        font.family: Theme.displayFont
        font.pixelSize: control.compact ? 12 : 13
        font.weight: Font.Medium
        font.variableAxes: ({ "wght": 500 })

        Behavior on anchors.horizontalCenterOffset {
            NumberAnimation { duration: Theme.durationBase; easing.type: Easing.OutExpo }
        }
    }

    Icon {
        visible: control.icon.length > 0
        anchors.right: label.left
        anchors.rightMargin: 7
        anchors.verticalCenter: parent.verticalCenter
        name: control.icon
        size: 14
        tint: Theme.textMuted
    }

    HoverHandler {
        id: hover
        cursorShape: control.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
    }

    TapHandler {
        id: tap
        enabled: control.enabled && !control.busy
        gesturePolicy: TapHandler.ReleaseWithinBounds
        onTapped: control.clicked()
    }
}
