import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls.Basic as C

// Outils médias : couper, compresser ou transformer en GIF une vidéo ; convertir des images, filigrane.
Window {
    id: win
    property string tab: "video"
    property string video: ""
    property var pictures: []
    property string quality: "medium"
    property string format: "jpeg"
    property string position: "bottom-right"
    readonly property var info: Saturn.state("media_tools", Saturn.statesRevision) || ({})
    readonly property var results: info.results || []
    readonly property var recorder: Saturn.state("recorder", Saturn.statesRevision)

    width: 620
    height: 440
    minimumWidth: 480
    minimumHeight: 400
    title: "Saturn — Outils médias"
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.Window

    function open(argument) {
        Saturn.loadState("media_tools")
        Saturn.loadState("recorder")
        if (argument) {
            if (/\.(png|jpe?g|webp|bmp|gif|tiff?)$/i.test(argument)) { tab = "images"; pictures = [argument] }
            else { tab = "video"; video = argument }
        }
        show(); raise(); requestActivate()
    }
    function name(path) { return path ? path.split("/").pop() : "" }
    function run(action, params) { Saturn.ask("media_tools", action, params) }

    Shortcut { sequences: ["Escape", StandardKey.Close]; onActivated: win.close() }

    component Label: Text {
        property int size: 12
        color: Theme.textMuted; elide: Text.ElideRight; textFormat: Text.PlainText
        font.family: Theme.displayFont; font.pixelSize: size
    }
    component Field: C.TextField {
        implicitWidth: 90
        color: Theme.text
        font.family: Theme.monoFont; font.pixelSize: 13
        background: Rectangle { radius: 8; color: Theme.surface; border.width: 1; border.color: parent.activeFocus ? Theme.accent : Theme.border }
    }

    Rectangle {
        anchors.fill: parent
        radius: 16
        color: Theme.background
        border.width: 1
        border.color: Theme.border

        DropArea {
            anchors.fill: parent
            keys: ["text/uri-list"]
            onDropped: (drop) => {
                const files = drop.urls.map(url => decodeURIComponent(url.toString().replace("file://", "")))
                const pics = files.filter(f => /\.(png|jpe?g|webp|bmp|gif|tiff?)$/i.test(f))
                if (pics.length) { win.tab = "images"; win.pictures = pics }
                else if (files.length) { win.tab = "video"; win.video = files[0] }
                drop.acceptProposedAction()
            }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 16
            spacing: 14

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Icon { name: "sliders"; size: 18; tint: Theme.textMuted }
                Text { text: "Outils médias"; color: "#FFFFFF"; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 700 }); font.pixelSize: 16 }
                Item { Layout.fillWidth: true; implicitHeight: 24
                       DragHandler { target: null; onActiveChanged: if (active) win.startSystemMove() } }
                Chip { Layout.fillWidth: false; icon: "video"; text: "Vidéo"; checked: win.tab === "video"; onClicked: win.tab = "video" }
                Chip { Layout.fillWidth: false; icon: "file"; text: "Images"; checked: win.tab === "images"; onClicked: win.tab = "images" }
                IconButton { icon: "x"; label: "Fermer"; onClicked: win.close() }
            }

            // -- vidéo --------------------------------------------------------------------------
            ColumnLayout {
                visible: win.tab === "video"
                Layout.fillWidth: true
                spacing: 12
                Card {
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Label { Layout.fillWidth: true; size: 13; color: win.video ? Theme.text : Theme.textFaint; text: win.video ? win.name(win.video) : "Déposez une vidéo ici, ou choisissez-la" }
                        ActionButton { compact: true; icon: "folder"; text: "Choisir"; onClicked: { const f = Saturn.pickFiles(false); if (f.length) win.video = f[0] } }
                        ActionButton { compact: true; icon: "video"; text: "Dernier enregistrement"; visible: !!(win.recorder && win.recorder.last); onClicked: win.video = win.recorder.last }
                    }
                }
                Card {
                    Label { text: "Couper (en secondes, vide = jusqu'au bout)" }
                    RowLayout {
                        spacing: 8
                        Label { text: "Début" }
                        Field { id: start; placeholderText: "0" }
                        Label { text: "Fin" }
                        Field { id: end; placeholderText: "fin" }
                        Item { Layout.fillWidth: true }
                        ActionButton { compact: true; text: "Couper"; enabled: !!win.video && !win.info.busy; onClicked: win.run("trim", { path: win.video, start: Number(start.text) || 0, end: Number(end.text) || 0 }) }
                        ActionButton { compact: true; text: "GIF"; enabled: !!win.video && !win.info.busy; onClicked: win.run("gif", { path: win.video, start: Number(start.text) || 0, end: Number(end.text) || 0 }) }
                    }
                }
                Card {
                    Label { text: "Compresser" }
                    RowLayout {
                        spacing: 6
                        Repeater {
                            model: [["light", "Légère · 1080p"], ["medium", "Moyenne · 720p"], ["strong", "Forte · 480p"]]
                            delegate: Chip { required property var modelData; Layout.fillWidth: false; text: modelData[1]; checked: win.quality === modelData[0]; onClicked: win.quality = modelData[0] }
                        }
                        Item { Layout.fillWidth: true }
                        ActionButton { compact: true; variant: "primary"; text: "Compresser"; enabled: !!win.video && !win.info.busy; onClicked: win.run("compress", { path: win.video, quality: win.quality }) }
                    }
                }
            }

            // -- images -------------------------------------------------------------------------
            ColumnLayout {
                visible: win.tab === "images"
                Layout.fillWidth: true
                spacing: 12
                Card {
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Label { Layout.fillWidth: true; size: 13; color: win.pictures.length ? Theme.text : Theme.textFaint
                                text: win.pictures.length === 0 ? "Déposez des images ici, ou choisissez-les" : win.pictures.length === 1 ? win.name(win.pictures[0]) : win.pictures.length + " images" }
                        ActionButton { compact: true; icon: "folder"; text: "Choisir"; onClicked: { const f = Saturn.pickFiles(true); if (f.length) win.pictures = f } }
                    }
                }
                Card {
                    Label { text: "Convertir" }
                    RowLayout {
                        spacing: 6
                        Repeater {
                            model: [["jpeg", "JPEG"], ["png", "PNG"], ["webp", "WebP"]]
                            delegate: Chip { required property var modelData; Layout.fillWidth: false; text: modelData[1]; checked: win.format === modelData[0]; onClicked: win.format = modelData[0] }
                        }
                        Label { text: "  Largeur max." }
                        Field { id: maxWidth; placeholderText: "aucune"; implicitWidth: 80 }
                        Item { Layout.fillWidth: true }
                        ActionButton { compact: true; text: "Convertir"; enabled: win.pictures.length > 0 && !win.info.busy; onClicked: win.run("convert", { paths: win.pictures, format: win.format, max_width: Number(maxWidth.text) || 0 }) }
                    }
                }
                Card {
                    Label { text: "Filigrane" }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Field { id: mark; Layout.fillWidth: true; placeholderText: "Texte du filigrane"; font.family: Theme.displayFont }
                        Repeater {
                            model: [["top-left", "↖"], ["top-right", "↗"], ["center", "•"], ["bottom-left", "↙"], ["bottom-right", "↘"]]
                            delegate: Chip { required property var modelData; Layout.fillWidth: false; text: modelData[1]; checked: win.position === modelData[0]; onClicked: win.position = modelData[0] }
                        }
                        ActionButton { compact: true; text: "Appliquer"; enabled: win.pictures.length > 0 && !win.info.busy; onClicked: win.run("watermark", { paths: win.pictures, text: mark.text, position: win.position }) }
                    }
                }
            }

            Item { Layout.fillHeight: true }

            // -- résultat --------------------------------------------------------------------
            Card {
                visible: !!(win.info.busy || win.info.error || win.results.length)
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Label { Layout.fillWidth: true; size: 13; color: win.info.error ? Theme.danger : Theme.text
                            text: win.info.busy ? "Traitement en cours…" : win.info.error ? win.info.error
                                  : (win.results.length === 1 ? "Prêt : " + win.name(win.results[0]) : win.results.length + " fichiers prêts") }
                    ActionButton { compact: true; icon: "folder"; text: "Montrer"; visible: !win.info.busy && win.results.length > 0; onClicked: Saturn.revealFile(win.results[0]) }
                }
            }
        }
    }
}
