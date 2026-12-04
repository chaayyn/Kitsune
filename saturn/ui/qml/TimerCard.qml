import QtQuick
import QtQuick.Layouts

// Minuteur et chronomètre.
ColumnLayout {
    id: card
    readonly property var info: Saturn.state("timer", Saturn.statesRevision)
    property string mode: info.sw_running && !info.running && !info.paused ? "stopwatch" : "timer"
    property int minutes: 5
    property real now: Date.now() / 1000
    readonly property bool counting: info.running === true || info.paused === true
    readonly property var laps: info.laps || []
    readonly property var presets: info.presets || []
    spacing: 8

    function act(name, params) { Saturn.act("timer", name, params || {}) }
    function clock(seconds) {
        const t = Math.max(0, Math.round(seconds)), p = n => (n < 10 ? "0" : "") + n, h = Math.floor(t / 3600)
        return (h > 0 ? h + ":" : "") + p(Math.floor(t % 3600 / 60)) + ":" + p(t % 60)
    }
    function precise(seconds) {
        const whole = Math.floor(seconds + 1e-6)
        return clock(whole) + "," + Math.floor((seconds - whole) * 10 + 1e-6)
    }
    Timer { interval: 100; repeat: true; running: card.visible; onTriggered: card.now = Date.now() / 1000 }

    RowLayout {
        spacing: 4
        Chip { icon: "timer"; text: "Minuteur"; checked: card.mode === "timer"; onClicked: card.mode = "timer" }
        Chip { icon: "stopwatch"; text: "Chronomètre"; checked: card.mode === "stopwatch"; onClicked: card.mode = "stopwatch" }
    }
    Text {
        Layout.alignment: Qt.AlignHCenter
        Layout.topMargin: 4
        text: card.mode === "stopwatch" ? card.precise(Math.max(0, (card.info.sw_elapsed || 0) + (card.info.sw_running ? card.now - card.info.sw_started : 0)))
              : card.info.running ? card.clock(Math.ceil(card.info.until - card.now))
              : card.clock(card.info.paused ? Math.ceil(card.info.left) : card.minutes * 60)
        opacity: card.mode === "timer" && card.info.paused ? 0.55 : 1
        color: "#FFFFFF"
        font.family: Theme.monoFont
        font.weight: Font.DemiBold
        font.pixelSize: 40
        font.letterSpacing: -1
    }
    Text { visible: card.mode === "timer" && card.counting && text.length > 0; Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; text: card.info.label || ""; textFormat: Text.PlainText; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }

    // Minuteur arrêté
    GridLayout {
        visible: card.mode === "timer" && !card.counting
        Layout.fillWidth: true
        columns: 4
        rowSpacing: 4
        columnSpacing: 4
        uniformCellWidths: true
        Repeater {
            model: card.presets
            delegate: Chip { required property int modelData; text: modelData >= 60 && modelData % 60 === 0 ? modelData / 60 + " h" : modelData + " min"; onClicked: card.act("start", { seconds: modelData * 60 }) }
        }
    }
    RowLayout {
        visible: card.mode === "timer" && !card.counting
        spacing: 4
        Repeater {
            model: [-5, -1]
            delegate: Chip { required property int modelData; Layout.fillWidth: false; text: "−" + -modelData; onClicked: card.minutes = Math.max(1, card.minutes + modelData) }
        }
        Chip { icon: "play"; text: "Démarrer"; checked: true; onClicked: card.act("start", { seconds: card.minutes * 60 }) }
        Repeater {
            model: [1, 5]
            delegate: Chip { required property int modelData; Layout.fillWidth: false; text: "+" + modelData; onClicked: card.minutes = Math.min(1440, card.minutes + modelData) }
        }
    }
    // Minuteur en cours
    RowLayout {
        visible: card.mode === "timer" && card.counting
        spacing: 4
        uniformCellSizes: true
        Chip { text: "−1 min"; onClicked: card.act("add", { seconds: -60 }) }
        Chip { icon: card.info.running ? "pause" : "play"; text: card.info.running ? "Pause" : "Reprendre"; checked: card.info.paused === true; onClicked: card.act(card.info.running ? "pause" : "resume") }
        Chip { text: "+1 min"; onClicked: card.act("add", { seconds: 60 }) }
    }
    Chip { visible: card.mode === "timer" && card.counting; icon: "x"; text: "Arrêter"; onClicked: card.act("stop") }
    // Chronomètre
    RowLayout {
        visible: card.mode === "stopwatch"
        spacing: 4
        Chip { icon: card.info.sw_running ? "pause" : "play"; text: card.info.sw_running ? "Pause" : card.info.sw_elapsed > 0 ? "Reprendre" : "Démarrer"; checked: !card.info.sw_running; onClicked: card.act("sw_toggle") }
        Chip { visible: card.info.sw_running === true; icon: "lap"; text: "Tour"; onClicked: card.act("sw_lap") }
        Chip { visible: card.info.sw_running === true || card.info.sw_elapsed > 0; icon: "reset"; text: "Zéro"; onClicked: card.act("sw_reset") }
    }
    Repeater {
        model: card.mode === "stopwatch" ? Math.min(4, card.laps.length) : 0
        delegate: RowLayout {
            required property int index
            readonly property int at: card.laps.length - 1 - index
            Text { Layout.fillWidth: true; text: "Tour " + (parent.at + 1); color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 12 }
            Text { text: card.precise((card.laps[parent.at] || 0) - (parent.at > 0 ? card.laps[parent.at - 1] : 0)); color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 11 }
        }
    }
}
