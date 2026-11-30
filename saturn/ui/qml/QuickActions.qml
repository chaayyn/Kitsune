import QtQuick

// Raccourcis rapides : puces à bascule, et actions. La corbeille demande deux clics.
Flow {
    id: quick

    spacing: 6

    Repeater {
        model: Saturn.quickActions
        delegate: Item {
            id: chip

            required property var modelData
            readonly property bool danger: modelData.kind === "danger"
            readonly property bool counted: danger || modelData.id === "eject"
            property bool armed: false

            implicitWidth: label.implicitWidth + 24
            implicitHeight: 28
            enabled: !counted || modelData.count > 0
            opacity: enabled ? 1 : 0.35
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: modelData.label

            function trigger() {
                if (danger && !armed) {
                    armed = true
                    disarm.restart()
                    return
                }
                Saturn.runQuick(modelData.id, armed)
                armed = false
            }

            Keys.onSpacePressed: trigger()
            Keys.onReturnPressed: trigger()
            Timer { id: disarm; interval: 4000; onTriggered: chip.armed = false }

            Rectangle {
                anchors.fill: parent
                radius: 8
                color: chip.modelData.active ? Theme.accent : (hover.hovered ? Theme.surfaceHover : "transparent")
                border.width: chip.modelData.active ? 0 : 1
                border.color: chip.armed ? Theme.danger
                              : (hover.hovered || chip.activeFocus ? Theme.borderStrong : Theme.border)
                scale: tap.pressed ? 0.95 : 1
                Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
                Behavior on scale { NumberAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
            }
            Text {
                id: label
                anchors.centerIn: parent
                text: chip.armed ? "Supprimer définitivement " + chip.modelData.count + " ?"
                      : chip.modelData.label + (chip.counted && chip.modelData.count > 0 ? "  " + chip.modelData.count : "")
                color: chip.armed ? Theme.danger : (chip.modelData.active ? Theme.background : Theme.text)
                font.family: Theme.monoFont
                font.pixelSize: 10
                font.weight: Font.Medium
                font.letterSpacing: 0.3
            }
            HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
            TapHandler {
                id: tap
                gesturePolicy: TapHandler.ReleaseWithinBounds
                onTapped: chip.trigger()
            }
        }
    }
}
