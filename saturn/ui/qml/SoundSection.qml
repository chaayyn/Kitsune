import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: section
    readonly property var audio: Saturn.state("audio", Saturn.statesRevision)
    spacing: 8
    Component.onCompleted: Saturn.loadState("audio")
    LevelSlider { Layout.fillWidth: true; kind: "volume" }
    DeviceList { Layout.fillWidth: true; kind: "output" }
    MediaCard { visible: Saturn.running("media", Saturn.modulesRevision); art: 44; radius: 12; color: Qt.rgba(0, 0, 0, 0.25) }
    MixerList { Layout.fillWidth: true; visible: (section.audio.streams || []).length > 0 }
    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
    LevelSlider { Layout.fillWidth: true; kind: "mic" }
    DeviceList { Layout.fillWidth: true; kind: "input" }
}
