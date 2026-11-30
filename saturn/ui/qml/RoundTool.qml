import QtQuick
import QtQuick.Layouts

// Icône ronde et libellé dessous.
Item {
    id: tool
    property string icon: ""
    property string text: ""
    property bool active: false
    property int disc: 38
    property int labelSize: 12
    signal clicked()

    Layout.fillWidth: true
    implicitWidth: 84
    implicitHeight: disc + 8 + caption.implicitHeight + 12
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: text
    Keys.onSpacePressed: clicked()
    Keys.onReturnPressed: clicked()

    Rectangle {
        id: circle
        anchors.horizontalCenter: parent.horizontalCenter
        y: 6
        width: tool.disc
        height: width
        radius: width / 2
        color: tool.active ? Theme.accent : (hover.hovered ? Theme.surfaceHover : Theme.surfaceRaised)
        border.width: tool.activeFocus ? 1 : 0
        border.color: Theme.accent
        scale: tap.pressed ? 0.92 : (hover.hovered ? 1.05 : 1)
        Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
        Behavior on scale { NumberAnimation { duration: Theme.durationBase; easing.type: Easing.OutExpo } }
        Icon { anchors.centerIn: parent; name: tool.icon; size: Math.round(tool.disc * 0.48); tint: tool.active ? Theme.onAccent : "#C9CACF" }
    }
    Text {
        id: caption
        anchors.top: circle.bottom
        anchors.topMargin: 7
        anchors.horizontalCenter: parent.horizontalCenter
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        text: tool.text
        color: Theme.text
        font.family: Theme.displayFont
        font.variableAxes: ({ "wght": 500 })
        font.pixelSize: tool.labelSize
        wrapMode: Text.WordWrap
        maximumLineCount: 2
        elide: Text.ElideRight
    }
    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler { id: tap; gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: tool.clicked() }
}
