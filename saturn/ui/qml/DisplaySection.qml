import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: section
    spacing: 8
    Component.onCompleted: { Saturn.loadState("brightness"); Saturn.refreshQuick() }
    LevelSlider { Layout.fillWidth: true; kind: "display" }
    LevelSlider { Layout.fillWidth: true; kind: "keyboard" }
    Repeater {
        model: Saturn.quickActions.filter(a => a.id === "dark_theme" || a.id === "night_light")
        delegate: SwitchRow { required property var modelData; title: modelData.label; checked: modelData.active; onToggled: Saturn.runQuick(modelData.id, false) }
    }
}
