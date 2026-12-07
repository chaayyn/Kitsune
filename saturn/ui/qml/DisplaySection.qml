import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: section
    spacing: 8
    readonly property var screens: (Saturn.state("displays", Saturn.statesRevision).monitors || []).filter(m => !m.builtin && m.method !== "none")
    // Les curseurs ne sont recréés que si la liste des écrans change, pas à chaque niveau.
    readonly property string screenKey: screens.map(m => m.id).join("\n")
    Component.onCompleted: { Saturn.loadState("brightness"); Saturn.loadState("displays"); Saturn.refreshQuick() }
    LevelSlider { Layout.fillWidth: true; kind: "display" }
    LevelSlider { Layout.fillWidth: true; kind: "keyboard" }
    Repeater {
        model: section.screenKey ? section.screenKey.split("\n") : []
        delegate: ColumnLayout {
            required property string modelData
            Layout.fillWidth: true
            spacing: 2
            Text {
                Layout.fillWidth: true
                text: (section.screens.find(m => m.id === modelData) || {}).name || ""
                color: Theme.textMuted; font.family: Theme.displayFont; font.pixelSize: 11; elide: Text.ElideRight
            }
            LevelSlider { Layout.fillWidth: true; kind: "monitor"; target: modelData }
        }
    }
    Repeater {
        model: Saturn.quickActions.filter(a => a.id === "dark_theme" || a.id === "night_light")
        delegate: SwitchRow { required property var modelData; title: modelData.label; checked: modelData.active; onToggled: Saturn.runQuick(modelData.id, false) }
    }
}
