import QtQuick
import QtQuick.Layouts

// Réseau : débits, courbe et adresses à copier.
ColumnLayout {
    id: card
    readonly property var info: Saturn.state("network", Saturn.statesRevision)
    readonly property bool on: info.connected === true
    readonly property string shape: [["ipv4", "Adresse locale"], ["ipv6", "IPv6"], ["gateway", "Passerelle"]].filter(a => info[a[0]]).map(a => a.join("=")).join(";")
    readonly property int history: 48
    property var samples: []
    spacing: 6

    function bytes(v) {
        const units = ["o", "ko", "Mo", "Go"]
        let i = 0
        while (v >= 1000 && i < 3) { v /= 1000; i++ }
        return Number(v || 0).toLocaleString(Qt.locale("fr_FR"), "f", v < 10 && i > 1 ? 1 : 0) + " " + units[i] + "/s"
    }
    Component.onCompleted: Saturn.loadState("network")
    Timer {
        interval: 1500; repeat: true; running: card.visible
        onTriggered: {
            Saturn.loadState("network")
            card.samples = card.samples.concat([[card.info.down || 0, card.info.up || 0]]).slice(-card.history)
            graph.requestPaint()
        }
    }

    RowLayout {
        spacing: 8
        Icon { size: 15; name: card.on ? ({ wifi: "wifi", ethernet: "ethernet-port", vpn: "shield" })[card.info.kind] || "network" : "unplug"; tint: Theme.textMuted }
        Text { Layout.fillWidth: true; text: card.on ? card.info.name || ({ wifi: "Wi-Fi", ethernet: "Filaire", vpn: "VPN" })[card.info.kind] || "Réseau" : "Hors ligne"; textFormat: Text.PlainText; elide: Text.ElideRight; color: "#FFFFFF"; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 700 }); font.pixelSize: 14 }
        Text { text: card.info.interface || ""; color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 11 }
    }
    Canvas {
        id: graph
        visible: card.on
        Layout.fillWidth: true
        implicitHeight: 44
        onPaint: {
            const c = getContext("2d"), s = card.samples
            c.reset()
            if (s.length < 2) return
            const peak = Math.max(20000, ...s.map(v => Math.max(v[0], v[1]))), step = width / (card.history - 1), x0 = width - (s.length - 1) * step
            const y = (k, i) => height - 2 - s[k][i] / peak * (height - 4)
            const line = i => { c.beginPath(); c.moveTo(x0, y(0, i)); for (let k = 1; k < s.length; k++) c.lineTo(x0 + k * step, y(k, i)) }
            line(0); c.lineTo(width, height); c.lineTo(x0, height); c.fillStyle = Qt.rgba(0.2, 0.47, 0.96, 0.16); c.fill()
            line(1); c.strokeStyle = "#9C9DA3"; c.lineWidth = 1.5; c.stroke()
            line(0); c.strokeStyle = Theme.accent; c.stroke()
        }
    }
    RowLayout {
        visible: card.on
        Text { Layout.fillWidth: true; text: "↓ " + card.bytes(card.info.down); color: "#7FB0FF"; font.family: Theme.monoFont; font.pixelSize: 12 }
        Text { text: "↑ " + card.bytes(card.info.up); color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 12 }
    }
    Repeater {
        model: card.shape ? card.shape.split(";") : []
        delegate: Item {
            id: line
            required property string modelData
            readonly property string what: modelData.split("=")[0]
            Layout.fillWidth: true
            implicitHeight: 28
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: "Copier : " + modelData.split("=")[1]
            Keys.onReturnPressed: copy()
            function copy() { Saturn.copyAddress(line.what) }
            Rectangle { anchors.fill: parent; radius: 8; color: hover.hovered || line.activeFocus ? Theme.surfaceHover : "transparent"; Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } } }
            Text { x: 8; anchors.verticalCenter: parent.verticalCenter; text: line.modelData.split("=")[1]; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }
            Text { anchors.right: glyph.left; anchors.rightMargin: 8; anchors.left: parent.left; anchors.leftMargin: 110; horizontalAlignment: Text.AlignRight; anchors.verticalCenter: parent.verticalCenter; text: card.info[line.what] || ""; elide: Text.ElideMiddle; color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 11 }
            Icon { id: glyph; anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; name: "copy"; size: 12; tint: Theme.textFaint }
            HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: line.copy() }
        }
    }
}
