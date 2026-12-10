import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as C

// Éditeur de l'îlot : aperçu, ajout par +, glisser-déposer, poignée de taille.
ColumnLayout {
    id: editor

    // Relu à l'identique, il ne doit rien refaire : comparé par son texte.
    readonly property string layoutText: JSON.stringify(Saturn.state("island", Saturn.statesRevision))
    readonly property var layout: JSON.parse(layoutText)
    property real liveScale: -1
    readonly property real islandScale: liveScale > 0 ? liveScale : (layout.scale || 1)

    spacing: 12

    // Volets de la page ; chacun dit quels réglages montrer dessous.
    readonly property var panes: [
        { id: "layout", label: "Disposition", icon: "layout", keys: ["scale"] },
        { id: "content", label: "Contenu", icon: "sliders", keys: ["sliders", "media"] },
        { id: "behavior", label: "Comportement", icon: "settings", keys: ["trigger", "shortcut"] }
    ]
    property string pane: "layout"
    readonly property var currentPane: panes.find(p => p.id === pane)
    readonly property var shownKeys: currentPane.keys

    RowLayout {
        spacing: 8
        Item {
            id: selector
            implicitWidth: 168
            implicitHeight: 32
            activeFocusOnTab: true
            Accessible.role: Accessible.ComboBox
            Accessible.name: editor.currentPane.label
            Keys.onSpacePressed: paneMenu.open()
            Keys.onReturnPressed: paneMenu.open()
            Rectangle { anchors.fill: parent; radius: 10; color: selectorHover.hovered ? Theme.surfaceHover : Theme.surfaceRaised; border.width: 1; border.color: selector.activeFocus ? Theme.accent : Theme.border; Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } } }
            Text { x: 13; anchors.verticalCenter: parent.verticalCenter; text: editor.currentPane.label; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 13 }
            Icon { anchors.right: parent.right; anchors.rightMargin: 11; anchors.verticalCenter: parent.verticalCenter; name: "chevron-down"; size: 14; tint: Theme.textMuted }
            HoverHandler { id: selectorHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: paneMenu.open() }
            C.Popup {
                id: paneMenu
                y: selector.height + 6
                padding: 6
                background: Rectangle { radius: 12; color: Theme.surfaceRaised; border.width: 1; border.color: Theme.borderStrong }
                contentItem: Column {
                    Repeater {
                        model: editor.panes
                        delegate: MenuRow { required property var modelData; implicitWidth: 180; icon: modelData.icon; text: modelData.label; onChosen: { editor.pane = modelData.id; paneMenu.close() } }
                    }
                }
            }
        }
        IconButton { flat: false; implicitWidth: 44; implicitHeight: 32; icon: "external-link"; label: "Ouvrir l'îlot"; onClicked: Saturn.openIsland("home") }
        Item { Layout.fillWidth: true }
    }

    Rectangle {
        id: stage
        Layout.fillWidth: true
        implicitHeight: 400
        radius: 22
        color: Theme.surface
        border.width: 1
        border.color: Theme.border
        clip: true

        IslandView {
            id: view
            editing: true
            transformOrigin: Item.Top
            scale: Math.min(0.62, (stage.width - 60) / implicitWidth / 1.4) * editor.islandScale
            width: implicitWidth
            height: implicitHeight
            anchors.horizontalCenter: parent.horizontalCenter
            y: 22
            onDropped: (item, zone, index) => Saturn.act("island", "place", { id: item.id, zone: zone, index: index })
            onPicked: (item, zone, anchor) => menu.openFor(item, zone, anchor)
            onAddRequested: (zone, anchor) => adder.openFor(zone, anchor)
        }

        // Poignée de taille, au coin de la surface.
        Rectangle {
            id: handle
            readonly property point corner: view.mapToItem(stage, view.surface.x + view.surface.width, view.surface.height)
            x: view.x + view.width / 2 + (view.surface.x + view.surface.width - view.width / 2) * view.scale - width / 2 + 4
            y: view.y + view.surface.height * view.scale - height / 2 + 6
            width: 26
            height: 26
            radius: 13
            color: grip.containsMouse || grip.pressed ? Theme.accent : Theme.surface
            border.width: 1.5
            border.color: Theme.accent
            Accessible.role: Accessible.Slider
            Accessible.name: "Taille de l'îlot"
            Icon { anchors.centerIn: parent; name: "resize"; size: 13; tint: grip.containsMouse || grip.pressed ? Theme.onAccent : Theme.accent }
            MouseArea {
                id: grip
                property real startX: 0
                property real startScale: 1
                anchors.fill: parent
                hoverEnabled: true
                preventStealing: true
                cursorShape: Qt.SizeFDiagCursor
                onPressed: (m) => { startX = mapToItem(stage, m.x, m.y).x; startScale = editor.layout.scale || 1 }
                onPositionChanged: (m) => {
                    if (pressed)
                        editor.liveScale = Math.max(0.8, Math.min(1.4, startScale + (mapToItem(stage, m.x, m.y).x - startX) / 160))
                }
                onReleased: {
                    if (editor.liveScale > 0)
                        Saturn.setSetting("scale", Math.round(editor.liveScale * 100))
                    settle.restart()
                }
                Timer { id: settle; interval: 500; onTriggered: editor.liveScale = -1 }
            }
        }
        Text {
            visible: editor.liveScale > 0
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 14
            text: Math.round(editor.islandScale * 100) + "%"
            color: Theme.textMuted
            font.family: Theme.monoFont
            font.pixelSize: 12
        }
    }

    RowLayout {
        visible: editor.pane === "layout"
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true
            text: "Cliquez sur + pour ajouter. Faites glisser les boutons autour de l'îlot. Cliquez pour modifier."
            color: Theme.textMuted
            font.family: Theme.displayFont
            font.variableAxes: ({ "wght": 450 })
            font.pixelSize: 12
            wrapMode: Text.WordWrap
        }
        ActionButton { compact: true; text: "Rétablir"; onClicked: Saturn.act("island", "reset", {}) }
    }

    component MenuRow: Item {
        id: menuRow
        property string icon: ""
        property string text: ""
        property bool danger: false
        signal chosen()
        implicitWidth: 220
        implicitHeight: 32
        Accessible.role: Accessible.MenuItem
        Accessible.name: text
        Rectangle { anchors.fill: parent; radius: 8; color: rowHover.hovered ? Theme.accent : "transparent" }
        Icon { x: 9; anchors.verticalCenter: parent.verticalCenter; name: menuRow.icon; size: 15; tint: rowHover.hovered ? Theme.onAccent : menuRow.danger ? Theme.danger : Theme.textMuted }
        Text { x: 33; anchors.verticalCenter: parent.verticalCenter; text: menuRow.text; color: rowHover.hovered ? Theme.onAccent : menuRow.danger ? Theme.danger : Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 13 }
        HoverHandler { id: rowHover; cursorShape: Qt.PointingHandCursor }
        TapHandler { onTapped: menuRow.chosen() }
    }
    component Bubble: C.Popup {
        padding: 6
        modal: false
        closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
        background: Rectangle { radius: 12; color: Theme.surfaceRaised; border.width: 1; border.color: Theme.borderStrong }
        function place(anchor) {
            const p = anchor.mapToItem(stage, anchor.width / 2, anchor.height)
            parent = stage
            x = Math.max(8, Math.min(stage.width - implicitWidth - 8, p.x - implicitWidth / 2))
            y = Math.max(8, Math.min(stage.height - implicitHeight - 8, p.y + 8))
            open()
        }
    }
    Bubble {
        id: menu
        property var item: null
        property string zone: ""
        function openFor(i, z, anchor) { item = i; zone = z; place(anchor) }
        contentItem: Column {
            Text { leftPadding: 9; bottomPadding: 5; topPadding: 4; text: menu.item ? menu.item.label : ""; color: Theme.textFaint; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 600 }); font.pixelSize: 11 }
            Repeater {
                model: menu.zone === "tiles" ? [] : [["left", "À gauche", "chevron-left"], ["right", "À droite", "chevron-right"], ["bottom", "En dessous", "chevron-down"]].filter(z => z[0] !== menu.zone)
                delegate: MenuRow { required property var modelData; icon: modelData[2]; text: modelData[1]; onChosen: { Saturn.act("island", "place", { id: menu.item.id, zone: modelData[0] }); menu.close() } }
            }
            MenuRow { icon: "x"; text: "Retirer"; danger: true; onChosen: { Saturn.act("island", "remove", { id: menu.item.id, zone: menu.zone }); menu.close() } }
        }
    }
    Bubble {
        id: adder
        property string zone: "bottom"
        readonly property var choices: {
            const kind = zone === "tiles" ? "tile" : "button"
            const used = zone === "tiles" ? (editor.layout.tiles || []) : [].concat(editor.layout.left || [], editor.layout.right || [], editor.layout.bottom || [])
            return (editor.layout.items || []).filter(i => i.places.includes(kind) && !used.includes(i.id))
        }
        function openFor(z, anchor) { zone = z; place(anchor) }
        contentItem: Flickable {
            implicitWidth: 220
            implicitHeight: Math.min(300, choiceColumn.implicitHeight)
            contentHeight: choiceColumn.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            Column {
                id: choiceColumn
                Repeater {
                    model: adder.choices
                    delegate: MenuRow { required property var modelData; icon: modelData.icon; text: modelData.label; onChosen: { Saturn.act("island", "place", { id: modelData.id, zone: adder.zone }); adder.close() } }
                }
                Text { visible: adder.choices.length === 0; padding: 10; text: "Tout est déjà là."; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }
            }
        }
    }
}
