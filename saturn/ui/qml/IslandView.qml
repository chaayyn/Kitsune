import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as C

// L'îlot : surface noire, boutons ronds autour, pages au milieu. Sert à l'îlot des
// bureaux autres que GNOME et à l'aperçu de l'éditeur (`editing`).
Item {
    id: view

    property bool editing: false
    property string page: "home"
    property string previousPage: "home"
    property real reveal: 1
    // Relu à l'identique, il ne doit rien refaire : comparé par son texte.
    readonly property string layoutText: JSON.stringify(Saturn.state("island", Saturn.statesRevision))
    readonly property var layout: JSON.parse(layoutText)
    readonly property var items: layout.items || []
    readonly property var widths: ({ home: 408, media: 408, clipboard: 440, system: 532, tools: 532, panel: 532, mixer: 440, timer: 408, calendar: 440, agents: 560, camera: 532, network: 440, sensors: 408 })
    readonly property int buttonSize: 44
    readonly property int gap: 10
    readonly property int side: buttonSize + gap
    readonly property var zones: ({ left: zone("left"), right: zone("right"), bottom: zone("bottom"), tiles: zone("tiles") })
    readonly property alias surface: surface
    signal used()
    signal picked(var item, string zone, var anchor)
    signal dropped(var item, string zone, int index)
    signal addRequested(string zone, var anchor)

    implicitWidth: surface.width + side * 2
    implicitHeight: Math.max(surface.height + 12 + buttonSize, 29 + Math.max(zones.left.length, zones.right.length) * side)

    function zone(name) { return (layout[name] || []).map(id => items.find(i => i.id === id)).filter(i => i) }
    function active(item) {
        if (item.kind === "awake") return Saturn.awakeActive
        if (item.kind === "mute") return Saturn.state("audio", Saturn.statesRevision).muted === true
        if (item.kind === "page") return item.target === "timer" && Saturn.state("timer", Saturn.statesRevision).running === true
        if (item.kind === "quick") { const a = Saturn.quickActions.find(q => q.id === item.target); return a ? a.active : false }
        return false
    }
    function glyph(item) { return item.kind === "mute" && active(item) ? "volume-off" : item.icon }
    function show(next) { if (next !== page) { previousPage = page; page = next } }
    function run(item) {
        switch (item.kind) {
        case "page": show(page === item.target && item.target !== "home" ? "home" : item.target); return
        case "awake": Saturn.toggleAwake(); return
        case "mute": Saturn.act("audio", "set", { muted: !active(item) }); return
        case "quick": if (item.target === "lock") used(); Saturn.runQuick(item.target, false); return
        }
        used()
        if (item.kind === "settings") Saturn.openSettings(item.target)
        else if (item.kind === "open") {
            if (item.target === "settings") Saturn.openSettings("")
            else if (item.target === "scratchpad") Saturn.openScratchpad()
            else if (item.target === "command") Saturn.openCommandBar()
        } else if (item.target === "color_picker.pick") Saturn.pickColor()
        else if (item.target === "cleaning.start") Saturn.startCleaning()
        else Saturn.runAction(item.target.split(".")[0], item.target.split(".")[1])
    }
    // Zone et position d'un bouton lâché en (x, y), dans le repère de la vue.
    function zoneAt(x, y) { return y > surface.height - 6 ? "bottom" : x < width / 2 ? "left" : "right" }
    function indexAt(name, x, y, exceptId) {
        const list = zones[name].filter(i => i.id !== exceptId)
        if (name !== "bottom")
            return Math.max(0, Math.min(list.length, Math.ceil((y - 29 - buttonSize / 2) / side)))
        const start = width / 2 - ((list.length + 1) * side - gap) / 2  // le + compte aussi
        return Math.max(0, Math.min(list.length, Math.ceil((x - start - buttonSize / 2) / side)))
    }

    // -- surface --------------------------------------------------------------------------
    Rectangle {
        id: surface
        x: view.side
        y: (view.reveal - 1) * height
        width: view.widths[view.page]
        height: Math.max(150, loader.implicitHeight)
        topLeftRadius: 0
        topRightRadius: 0
        bottomLeftRadius: 30
        bottomRightRadius: 30
        border.width: 1
        border.color: Qt.rgba(1, 1, 1, 0.12)
        clip: true
        gradient: Gradient {
            GradientStop { position: 0; color: "#000000" }
            GradientStop { position: 0.5; color: "#020203" }
            GradientStop { position: 1; color: "#17181B" }
        }
        Behavior on width { enabled: !view.editing; NumberAnimation { duration: Theme.durationSlow; easing.type: Easing.OutExpo } }
        Behavior on height { enabled: !view.editing; NumberAnimation { duration: Theme.durationSlow; easing.type: Easing.OutExpo } }

        Loader {
            id: loader
            width: parent.width
            sourceComponent: ({ home: homePage, media: mediaPage, system: systemPage, tools: toolsPage, clipboard: clipboardPage, panel: panelPage, mixer: mixerPage, timer: timerPage, calendar: calendarPage, agents: agentsPage, camera: cameraPage, network: networkPage, sensors: sensorsPage })[view.page]
        }
    }

    // -- boutons ronds ----------------------------------------------------------------------
    component RoundButton: Item {
        id: round
        property var item: null
        property string zoneName: ""
        property int slot: 0
        property bool dragging: drag.active
        readonly property bool here: !view.editing && item && item.kind === "page" && item.target === view.page
        readonly property bool on: !view.editing && item !== null && view.active(item)

        width: view.buttonSize
        height: view.buttonSize
        z: dragging ? 10 : 1
        x: zoneName === "left" ? 0 : zoneName === "right" ? view.width - width
           : view.width / 2 - ((view.zones.bottom.length + (view.editing ? 1 : 0)) * view.side - view.gap) / 2 + slot * view.side
        y: zoneName === "bottom" ? surface.height + 12 : 29 + slot * view.side
        opacity: view.reveal
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: item ? item.label : ""
        Keys.onReturnPressed: trigger()
        Keys.onSpacePressed: trigger()
        function trigger() {
            if (view.editing) view.picked(item, zoneName, round)
            else view.run(item)
        }
        Behavior on x { enabled: !round.dragging; NumberAnimation { duration: Theme.durationSlow; easing.type: Easing.OutExpo } }
        Behavior on y { enabled: !round.dragging; NumberAnimation { duration: Theme.durationSlow; easing.type: Easing.OutExpo } }

        Rectangle {
            id: disc
            // Pas d'ancres : le glisser déplace ce disque.
            width: parent.width
            height: parent.height
            radius: width / 2
            color: hover.hovered ? "#202126" : "#050506"
            border.width: 1
            border.color: round.dragging ? Theme.accent : round.here || round.on ? Qt.rgba(1, 1, 1, 0.6) : hover.hovered || round.activeFocus ? Qt.rgba(1, 1, 1, 0.35) : Qt.rgba(1, 1, 1, 0.14)
            scale: tap.pressed ? 0.93 : round.dragging ? 1.12 : 1
            Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
            Behavior on scale { NumberAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
            Icon { anchors.centerIn: parent; size: 20; name: round.item ? (round.here && round.zoneName !== "right" ? "undo" : view.glyph(round.item)) : ""; tint: round.on ? "#7FB0FF" : "#FFFFFF" }
        }
        HoverHandler { id: hover; cursorShape: view.editing ? Qt.OpenHandCursor : Qt.PointingHandCursor }
        TapHandler { id: tap; onTapped: round.trigger() }
        DragHandler {
            id: drag
            enabled: view.editing
            target: disc
            onActiveChanged: {
                if (active) return
                const cx = round.x + disc.x + disc.width / 2, cy = round.y + disc.y + disc.height / 2
                disc.x = 0
                disc.y = 0
                const name = view.zoneAt(cx, cy)
                view.dropped(round.item, name, view.indexAt(name, cx, cy, round.item.id))
            }
        }
    }
    Repeater { model: view.zones.left; delegate: RoundButton { required property var modelData; required property int index; item: modelData; zoneName: "left"; slot: index } }
    Repeater { model: view.zones.right; delegate: RoundButton { required property var modelData; required property int index; item: modelData; zoneName: "right"; slot: index } }
    Repeater { model: view.zones.bottom; delegate: RoundButton { required property var modelData; required property int index; item: modelData; zoneName: "bottom"; slot: index } }

    // Ajouter un bouton (éditeur).
    DashedCircle {
        id: addButton
        visible: view.editing && view.zones.bottom.length < 6
        size: view.buttonSize
        x: view.width / 2 - ((view.zones.bottom.length + 1) * view.side - view.gap) / 2 + view.zones.bottom.length * view.side
        y: surface.height + 12
        icon: "plus"
        label: "Ajouter un bouton"
        onClicked: view.addRequested("bottom", addButton)
    }

    // -- pages --------------------------------------------------------------------------------
    Component {
        id: homePage
        ColumnLayout {
            spacing: 12
            Item { implicitHeight: 26 }
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: 14
                Layout.rightMargin: 16
                spacing: 16
                Component.onCompleted: Saturn.loadState("brightness")
                Repeater {
                    model: view.layout.sliders || []
                    delegate: LevelSlider { required property string modelData; Layout.fillWidth: true; kind: modelData; spacing: 5; enabled: !view.editing }
                }
            }
            MediaCard { visible: view.layout.media === true; Layout.leftMargin: 14; Layout.rightMargin: 14; enabled: !view.editing }
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: 10
                Layout.rightMargin: 10
                uniformCellSizes: true
                spacing: 0
                Repeater {
                    model: view.zones.tiles
                    delegate: RoundTool {
                        id: tileItem
                        required property var modelData
                        disc: 40
                        labelSize: 12
                        icon: view.glyph(modelData)
                        text: modelData.label
                        active: !view.editing && view.active(modelData)
                        onClicked: view.editing ? view.picked(modelData, "tiles", tileItem) : view.run(modelData)
                    }
                }
                Item {
                    visible: view.editing && view.zones.tiles.length < 5
                    Layout.fillWidth: true
                    implicitHeight: 60
                    DashedCircle { id: addTile; anchors.horizontalCenter: parent.horizontalCenter; y: 0; size: 40; icon: "plus"; label: "Ajouter une tuile"; onClicked: view.addRequested("tiles", addTile) }
                }
            }
            Item { implicitHeight: 2 }
        }
    }
    Component {
        id: mediaPage
        ColumnLayout {
            spacing: 12
            Item { implicitHeight: 24 }
            MediaCard { art: 92; Layout.leftMargin: 14; Layout.rightMargin: 14 }
            LevelSlider { Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 16; Layout.bottomMargin: 18; kind: "volume" }
        }
    }
    Component {
        id: mixerPage
        ColumnLayout {
            spacing: 8
            LevelSlider { Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 16; Layout.topMargin: 38; kind: "volume" }
            DeviceList { Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14; kind: "output" }
            MixerList { Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 16; Layout.bottomMargin: 18 }
        }
    }
    Component {
        id: timerPage
        ColumnLayout {
            TimerCard { Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 38; Layout.bottomMargin: 18 }
        }
    }
    Component {
        id: calendarPage
        ColumnLayout {
            CalendarCard { Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 38; Layout.bottomMargin: 18 }
        }
    }
    Component {
        id: agentsPage
        ColumnLayout {
            AgentsDashboard { Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 38; Layout.bottomMargin: 18 }
        }
    }
    Component {
        id: cameraPage
        ColumnLayout {
            CameraCard { Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 38; Layout.bottomMargin: 18 }
        }
    }
    Component {
        id: networkPage
        ColumnLayout {
            NetworkCard { Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 38; Layout.bottomMargin: 18 }
        }
    }
    Component {
        id: sensorsPage
        ColumnLayout {
            SensorsCard { Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 38; Layout.bottomMargin: 18 }
        }
    }
    Component {
        id: systemPage
        ColumnLayout {
            MonitorGrid { Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 38; Layout.bottomMargin: 18 }
        }
    }
    Component {
        id: toolsPage
        ColumnLayout {
            spacing: 4
            IconButton { Layout.alignment: Qt.AlignRight; Layout.topMargin: 8; Layout.rightMargin: 14; icon: "sliders"; label: "Réglages de l'îlot"; onClicked: { view.used(); Saturn.openSettings("island") } }
            Flow {
                readonly property int cell: 100
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: cell * 5
                Layout.bottomMargin: 16
                spacing: 0
                Repeater {
                    model: view.zone("tools")
                    delegate: RoundTool { required property var modelData; width: 100; disc: 32; icon: view.glyph(modelData); text: modelData.label; active: view.active(modelData); onClicked: view.run(modelData) }
                }
            }
        }
    }
    Component {
        id: clipboardPage
        ColumnLayout {
            ClipboardSection { Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 36; onUsed: view.used() }
        }
    }
    Component {
        id: panelPage
        ColumnLayout {
            id: panelColumn
            property bool searching: false
            readonly property var found: {
                const fold = t => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
                const words = fold(query.text).split(/\s+/).filter(w => w)
                return view.zone("panel").filter(i => words.every(w => fold(i.label).includes(w)))
            }
            spacing: 8
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 8
                Layout.leftMargin: 14
                Layout.rightMargin: 14
                spacing: 6
                IconButton { icon: "chevron-left"; label: "Retour"; onClicked: view.show("home") }
                IconButton { icon: "search"; label: "Rechercher"; onClicked: { panelColumn.searching = true; query.forceActiveFocus() } }
                TextInputField { id: query; visible: panelColumn.searching; Layout.preferredWidth: 210; implicitHeight: 28; placeholderText: "Rechercher"; font.family: Theme.displayFont; onAccepted: if (panelColumn.found.length) view.run(panelColumn.found[0]) }
                Item { Layout.fillWidth: true }
            }
            // Beaucoup de tuiles : elles défilent plutôt que de dépasser l'écran.
            Flickable {
                Layout.fillWidth: true
                Layout.leftMargin: 14
                Layout.rightMargin: 14
                Layout.bottomMargin: 16
                implicitHeight: Math.min(contentHeight, 470)
                contentHeight: panelGrid.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                C.ScrollBar.vertical: C.ScrollBar { width: 6 }
                GridLayout {
                    id: panelGrid
                    width: parent.width
                    columns: 5
                    rowSpacing: 9
                    columnSpacing: 9
                    Repeater {
                        model: panelColumn.found
                        delegate: Item {
                            id: tile
                            required property var modelData
                            readonly property bool on: view.active(modelData) || (modelData.kind === "page" && modelData.target === view.previousPage)
                            Layout.preferredWidth: (532 - 28 - 36) / 5
                            implicitHeight: 92
                            activeFocusOnTab: true
                            Accessible.role: Accessible.Button
                            Accessible.name: modelData.label
                            Keys.onReturnPressed: view.run(modelData)
                            Rectangle { anchors.fill: parent; radius: 17; color: tile.on ? "#2A2A2D" : tileHover.hovered ? "#26262A" : "#151517"; border.width: 1; border.color: tile.on ? Qt.rgba(1, 1, 1, 0.55) : tileHover.hovered || tile.activeFocus ? Qt.rgba(1, 1, 1, 0.2) : Theme.border; Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } } }
                            Icon { anchors.horizontalCenter: parent.horizontalCenter; y: 10; size: 22; name: view.glyph(tile.modelData); tint: "#D4D5D9" }
                            Text { x: 5; y: 36; width: parent.width - 10; height: 36; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; text: tile.modelData.label; color: "#FFFFFF"; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 600 }); font.pixelSize: 12; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight }
                            HoverHandler { id: tileHover; cursorShape: Qt.PointingHandCursor }
                            TapHandler { onTapped: view.run(tile.modelData) }
                        }
                    }
                }
            }
        }
    }
}
