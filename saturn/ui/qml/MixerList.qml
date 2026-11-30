import QtQuick
import QtQuick.Layouts

// Une ligne par application qui joue : volume (amplifiable) et sortie.
ColumnLayout {
    id: mixer
    readonly property var audio: Saturn.state("audio", Saturn.statesRevision)
    readonly property var streams: audio.streams || []
    readonly property var outputs: audio.outputs || []
    readonly property string shape: streams.map(s => s.id).join()
    property var ids: []
    onShapeChanged: ids = streams.map(s => s.id)
    spacing: 6

    Text { visible: mixer.streams.length === 0; text: "Aucune application ne joue de son"; color: Theme.textFaint; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }
    Repeater {
        model: mixer.ids
        delegate: ColumnLayout {
            id: line
            required property string modelData
            readonly property var stream: mixer.streams.find(s => s.id === modelData) || ({})
            readonly property var output: mixer.outputs.find(o => o.id === stream.output)
            Layout.fillWidth: true
            spacing: 0
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text { Layout.fillWidth: true; text: (line.stream.app || "") + (line.stream.title ? "  ·  " + line.stream.title : ""); color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 12; elide: Text.ElideRight; textFormat: Text.PlainText }
                Chip {
                    visible: mixer.outputs.length > 1
                    Layout.fillWidth: false
                    implicitHeight: 22
                    text: line.output ? line.output.label : "Par défaut"
                    onClicked: {
                        const all = [""].concat(mixer.outputs.map(o => o.id))
                        Saturn.act("audio", "route", { target: line.modelData, output: all[(all.indexOf(line.stream.output) + 1) % all.length] })
                    }
                }
                Text { Layout.preferredWidth: 42; horizontalAlignment: Text.AlignRight; text: Math.round((line.stream.volume || 0) * 100) + "%"; color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 11 }
            }
            LevelSlider { Layout.fillWidth: true; kind: "stream"; target: line.modelData; maximum: mixer.audio.boost || 1 }
        }
    }
}
