import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls.Basic as C

// Étagère : on y dépose fichiers, textes et liens, on les reprend en les faisant glisser ailleurs.
Window {
    id: win
    readonly property string itemsText: JSON.stringify((Saturn.state("shelf", Saturn.statesRevision).items) || [])
    readonly property var items: JSON.parse(itemsText)
    // Les délégués ne suivent que les identifiants : relus à l'identique, rien n'est refait.
    readonly property string idsText: JSON.stringify(items.map(item => item.id))
    property bool hovering: false

    width: 380
    height: 520
    minimumWidth: 300
    minimumHeight: 260
    title: "Saturn — Étagère"
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.Window

    function item(id) { return items.find(each => each.id === id) || null }
    function uriOf(entry) { return "file://" + entry.value.split("/").map(encodeURIComponent).join("/") }
    function open(argument) {
        Saturn.loadState("shelf")
        show()
        raise()
        if (argument !== "drag")
            requestActivate()
    }

    Shortcut { sequences: ["Escape", StandardKey.Close]; onActivated: win.close() }

    Rectangle {
        anchors.fill: parent
        radius: 16
        color: Theme.background
        border.width: 1
        border.color: win.hovering ? Theme.accent : Theme.border
        Behavior on border.color { ColorAnimation { duration: Theme.durationBase; easing.type: Easing.OutExpo } }

        DropArea {
            anchors.fill: parent
            keys: ["text/uri-list", "text/plain"]
            onEntered: win.hovering = true
            onExited: win.hovering = false
            onDropped: (drop) => {
                win.hovering = false
                const uris = drop.hasUrls ? drop.urls.map(url => url.toString()) : []
                Saturn.ask("shelf", "add", { uris: uris, text: !drop.hasUrls && drop.hasText ? drop.text : "" })
                drop.acceptProposedAction()
            }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 14
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Icon { name: "shelf"; size: 18; tint: Theme.textMuted }
                Text { Layout.fillWidth: true; text: "Étagère"; color: "#FFFFFF"; elide: Text.ElideRight; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 700 }); font.pixelSize: 16
                    DragHandler { target: null; onActiveChanged: if (active) win.startSystemMove() } }
                Text { text: win.items.length ? win.items.length + (win.items.length > 1 ? " éléments" : " élément") : ""; color: Theme.textFaint; font.family: Theme.monoFont; font.pixelSize: 11 }
                IconButton { icon: "trash"; label: "Tout retirer"; visible: win.items.length > 0; onClicked: Saturn.ask("shelf", "clear", {}) }
                IconButton { icon: "x"; label: "Fermer"; onClicked: win.close() }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: 12
                color: win.hovering ? Qt.rgba(0.2, 0.47, 0.96, 0.10) : "transparent"
                border.width: win.items.length ? 0 : 1
                border.color: Theme.border

                Column {
                    anchors.centerIn: parent
                    visible: win.items.length === 0
                    spacing: 8
                    width: parent.width - 40
                    Icon { anchors.horizontalCenter: parent.horizontalCenter; name: "shelf"; size: 34; tint: Theme.textFaint }
                    Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; text: "Déposez ici des fichiers, du texte ou des liens"; color: Theme.textMuted; font.family: Theme.displayFont; font.pixelSize: 13 }
                    Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; text: "Faites-les glisser vers une appli pour les reprendre."; color: Theme.textFaint; font.family: Theme.displayFont; font.pixelSize: 11 }
                }

                ListView {
                    anchors.fill: parent
                    clip: true
                    spacing: 6
                    boundsBehavior: Flickable.StopAtBounds
                    model: JSON.parse(win.idsText)
                    C.ScrollBar.vertical: C.ScrollBar {}
                    delegate: Rectangle {
                        id: card
                        required property string modelData
                        readonly property var entry: win.item(modelData)
                        readonly property bool file: entry !== null && entry.kind === "file"
                        width: ListView.view.width
                        height: 54
                        radius: 12
                        color: hover.hovered ? Theme.surfaceHover : Theme.surface
                        border.width: 1
                        border.color: Theme.border
                        opacity: file && !entry.exists ? 0.5 : 1

                        // Glisser l'élément vers une autre appli.
                        Drag.active: dragger.active
                        Drag.dragType: Drag.Automatic
                        Drag.supportedActions: Qt.CopyAction
                        Drag.mimeData: !entry ? ({}) : file ? ({ "text/uri-list": win.uriOf(entry) + "\r\n", "text/plain": entry.value })
                                                           : ({ "text/plain": entry.value })
                        DragHandler { id: dragger; target: null }
                        HoverHandler { id: hover }

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 12
                            anchors.rightMargin: 8
                            spacing: 10
                            Item {
                                implicitWidth: 26; implicitHeight: 26
                                readonly property string image: card.file ? (card.entry.icons || []).map(n => Saturn.appIcon(n)).find(u => u) || "" : ""
                                Image { anchors.fill: parent; visible: parent.image !== ""; source: parent.image; sourceSize.width: 52; sourceSize.height: 52 }
                                Icon { anchors.centerIn: parent; visible: parent.image === ""; size: 18; tint: Theme.textMuted
                                       name: !card.entry ? "file" : card.entry.kind === "link" ? "link" : card.entry.kind === "text" ? "text-quote" : card.entry.folder ? "folder" : "file" }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 1
                                Text { Layout.fillWidth: true; text: card.entry ? card.entry.name : ""; textFormat: Text.PlainText; elide: Text.ElideMiddle; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 13 }
                                Text { Layout.fillWidth: true; textFormat: Text.PlainText; elide: Text.ElideMiddle; color: Theme.textFaint; font.family: Theme.monoFont; font.pixelSize: 10
                                       text: !card.entry ? "" : card.file ? (card.entry.exists ? card.entry.value : "introuvable · " + card.entry.value) : card.entry.kind === "link" ? "lien" : "texte" }
                            }
                            IconButton { icon: "copy"; label: "Copier"; visible: hover.hovered; onClicked: Saturn.ask("shelf", "copy", { id: card.modelData }) }
                            IconButton { icon: card.file ? "folder" : "external-link"; label: card.file ? "Montrer dans le dossier" : "Ouvrir"; visible: hover.hovered && card.entry && card.entry.kind !== "text"
                                         onClicked: Saturn.ask("shelf", card.file ? "reveal" : "open", { id: card.modelData }) }
                            IconButton { icon: "x"; label: "Retirer"; visible: hover.hovered; onClicked: Saturn.ask("shelf", "remove", { id: card.modelData }) }
                        }
                        TapHandler { acceptedButtons: Qt.LeftButton; onDoubleTapped: if (card.entry && card.entry.kind !== "text") Saturn.ask("shelf", "open", { id: card.modelData }) }
                    }
                }
            }
        }
    }
}
