import QtQuick
import QtQuick.Layouts
import Saturn.Camera

// Miroir. La caméra ne reste allumée que tant que cette carte est à l'écran.
ColumnLayout {
    id: card
    readonly property var info: Saturn.state("camera", Saturn.statesRevision)
    readonly property var devices: info.devices || []
    readonly property bool ready: info.ready === true
    readonly property bool shown: visible && Window.visibility !== Window.Hidden
    spacing: 10

    function start(params) { Saturn.act("camera", "start", params || {}) }
    onShownChanged: if (shown) start(); else Saturn.act("camera", "stop", {})
    Component.onCompleted: if (shown) start()
    Component.onDestruction: Saturn.act("camera", "stop", {})
    Timer { interval: 2000; repeat: true; running: card.shown; onTriggered: card.start() }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: width * (card.ready ? card.info.height / card.info.width : 9 / 16)
        radius: 20
        color: "#0C0C0D"
        Text { anchors.centerIn: parent; visible: !card.ready; width: parent.width - 40; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; text: card.info.error || "Ouverture de la caméra…"; color: Theme.textFaint; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }
        CameraFrame {
            anchors.fill: parent
            visible: card.ready
            path: card.ready && card.shown ? card.info.path : ""
            frameSize: Qt.size(card.info.width || 0, card.info.height || 0)
            transform: Scale { origin.x: card.width / 2; xScale: card.info.mirror === false ? 1 : -1 }
        }
    }
    RowLayout {
        spacing: 8
        ActionButton { Layout.fillWidth: true; compact: true; icon: "flip-vertical-2"; text: "Inverser"; onClicked: Saturn.setModuleSetting("camera", "mirror", card.info.mirror === false) }
        ActionButton {
            readonly property int at: card.devices.findIndex(d => d.id === card.info.device)
            visible: card.devices.length > 1
            Layout.fillWidth: true
            compact: true
            icon: "camera"
            text: card.devices.length ? card.devices[Math.max(0, at)].label : ""
            onClicked: card.start({ device: card.devices[(at + 1) % card.devices.length].id })
        }
        ActionButton { visible: (card.info.error || "").length > 0; Layout.fillWidth: true; compact: true; icon: "reset"; text: "Réessayer"; onClicked: card.start({ retry: true }) }
    }
}
