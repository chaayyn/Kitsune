import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: section
    readonly property var mic: Saturn.quickActions.find(a => a.id === "mic_mute")
    spacing: 8
    Component.onCompleted: Saturn.refreshQuick()
    Timer { interval: 1500; repeat: true; running: section.visible; triggeredOnStart: true; onTriggered: Saturn.loadState("audio") }
    LevelSlider { Layout.fillWidth: true; kind: "volume" }
    MediaCard { visible: Saturn.running("media", Saturn.modulesRevision); art: 44; radius: 12; color: Qt.rgba(0, 0, 0, 0.25) }
    SwitchRow { visible: section.mic !== undefined; title: "Couper le micro"; checked: section.mic ? section.mic.active : false; onToggled: Saturn.runQuick("mic_mute", false) }
}
