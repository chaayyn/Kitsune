import QtQuick
import QtQuick.Window
import QtQuick.Layouts

// Menu de Saturn hors GNOME : logo, onglets d'icônes, une section, Réglages et Quitter.
// Un onglet n'existe que si au moins une de ses fonctions tourne.
Window {
    id: panel

    property real reveal: 0
    property real lastAutoHide: 0
    property string tab: ""
    readonly property var allTabs: [
        { id: "awake", icon: "moon", title: "Rester éveillé", modules: ["keep_awake"], source: "AwakeSection.qml" },
        { id: "display", icon: "sun", title: "Écran", modules: ["brightness"], source: "DisplaySection.qml", state: "brightness" },
        { id: "sound", icon: "volume", title: "Son", modules: ["audio", "media"], source: "SoundSection.qml" },
        { id: "system", icon: "cpu", title: "Système", modules: ["monitor", "network", "sensors"], source: "SystemSection.qml", bare: true },
        { id: "timer", icon: "timer", title: "Minuteur", modules: ["timer"], source: "TimerCard.qml" },
        { id: "calendar", icon: "calendar", title: "Calendrier", modules: ["calendar"], source: "CalendarCard.qml" },
        { id: "agents", icon: "agents", title: "Agents IA", modules: ["agents"], source: "AgentsCard.qml", shown: s => (s.tools || []).length > 0 },
        { id: "clipboard", icon: "clipboard", title: "Presse-papiers", modules: ["clipboard", "paste_plain", "clipboard_clear", "snippets"], source: "ClipboardSection.qml" },
        { id: "tools", icon: "wrench", title: "Outils", modules: ["color_picker", "capture", "cleaning", "scratchpad", "camera"], source: "ToolsSection.qml" },
        { id: "quick", icon: "toggles", title: "Raccourcis rapides", modules: ["quick_actions"], source: "QuickSection.qml" }
    ]
    readonly property string tabIds: allTabs.filter(t => t.modules.some(m => Saturn.running(m, Saturn.modulesRevision))
                                                        && (!t.state || Saturn.state(t.state, Saturn.statesRevision).available === true)
                                                        && (!t.shown || t.shown(Saturn.state(t.id, Saturn.statesRevision)))).map(t => t.id).join()
    readonly property var tabs: { const ids = tabIds.split(","); return allTabs.filter(t => ids.includes(t.id)) }
    readonly property var current: tabs.find(t => t.id === tab) || tabs[0] || null

    width: 344
    height: Math.round(body.implicitHeight + 44)
    title: "Saturn"
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint

    function open() {
        if (Saturn.canPosition) {
            const point = Saturn.panelPosition(width, height)
            x = point.x
            y = point.y
        }
        hideAnim.stop()
        show()
        raise()
        requestActivate()
        revealAnim.restart()
        Saturn.refreshQuick()
        Saturn.refreshRecent()
    }
    function dismiss() {
        if (visible && !hideAnim.running)
            hideAnim.restart()
    }
    function toggle() {
        if (visible)
            dismiss()
        else if (Date.now() - lastAutoHide > 350)  // le clic sur l'icône vient de fermer le panneau
            open()
    }

    onActiveChanged: {
        if (!active && visible) {
            lastAutoHide = Date.now()
            dismiss()
        }
    }
    NumberAnimation { id: revealAnim; target: panel; property: "reveal"; from: 0; to: 1; duration: Theme.durationSlow; easing.type: Easing.OutExpo }
    SequentialAnimation {
        id: hideAnim
        NumberAnimation { target: panel; property: "reveal"; to: 0; duration: Theme.durationFast; easing.type: Easing.OutExpo }
        ScriptAction { script: panel.hide() }
    }
    Shortcut { sequence: "Escape"; onActivated: panel.dismiss() }

    Rectangle {
        id: card
        anchors.fill: parent
        anchors.margins: 6
        radius: 20
        color: "#17181C"
        border.width: 1
        border.color: Qt.rgba(1, 1, 1, 0.12)
        clip: true
        opacity: panel.reveal
        transform: Translate { y: (1 - panel.reveal) * -10 }

        ColumnLayout {
            id: body
            x: 12
            y: 16
            width: parent.width - 24
            spacing: 0

            Image {
                Layout.alignment: Qt.AlignHCenter
                source: SaturnIcon
                sourceSize.width: 88
                sourceSize.height: 88
                Layout.preferredWidth: 44
                Layout.preferredHeight: 44
            }
            Rectangle {
                visible: panel.tabs.length > 1
                Layout.fillWidth: true
                Layout.topMargin: 14
                implicitHeight: 38
                radius: 13
                color: "#202126"
                border.width: 1
                border.color: Theme.border
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 4
                    spacing: 2
                    Repeater {
                        model: panel.tabs
                        delegate: Item {
                            id: tabItem
                            required property var modelData
                            readonly property bool active: panel.current && panel.current.id === modelData.id
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            activeFocusOnTab: true
                            Accessible.role: Accessible.PageTab
                            Accessible.name: modelData.title
                            Keys.onSpacePressed: panel.tab = modelData.id
                            Keys.onReturnPressed: panel.tab = modelData.id
                            Rectangle {
                                anchors.fill: parent
                                radius: 9
                                color: tabItem.active ? Qt.alpha(Theme.accent, 0.24) : (tabHover.hovered ? Qt.rgba(1, 1, 1, 0.07) : "transparent")
                                border.width: tabItem.activeFocus ? 1 : 0
                                border.color: Theme.accent
                                Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
                            }
                            Icon { anchors.centerIn: parent; size: 17; name: tabItem.modelData.icon; tint: tabItem.active ? Theme.accent : Theme.textMuted }
                            HoverHandler { id: tabHover; cursorShape: Qt.PointingHandCursor }
                            TapHandler { onTapped: panel.tab = tabItem.modelData.id }
                        }
                    }
                }
            }
            Text {
                visible: Saturn.connected && panel.current !== null
                Layout.topMargin: 13
                Layout.bottomMargin: 8
                text: panel.current ? panel.current.title : ""
                color: "#8E8F96"
                font.family: Theme.displayFont
                font.variableAxes: ({ "wght": 700 })
                font.pixelSize: 11
                font.letterSpacing: 0.6
                font.capitalization: Font.AllUppercase
            }
            Card {
                visible: Saturn.connected && panel.current !== null
                padding: panel.current && panel.current.bare ? 0 : 11
                color: panel.current && panel.current.bare ? "transparent" : Theme.surface
                border.width: panel.current && panel.current.bare ? 0 : 1
                Loader {
                    id: loader
                    Layout.fillWidth: true
                    source: panel.current ? panel.current.source : ""
                    onLoaded: if (item.used) item.used.connect(panel.dismiss)
                }
            }
            OfflineState {
                visible: !Saturn.connected
                Layout.fillWidth: true
                Layout.topMargin: 16
                implicitHeight: 200
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 16
                spacing: 8
                ActionButton { Layout.fillWidth: true; compact: true; icon: "settings"; text: "Réglages"; onClicked: Saturn.openSettings("") }
                ActionButton { Layout.fillWidth: true; compact: true; icon: "power"; text: "Quitter"; onClicked: Saturn.quit() }
            }
        }
        Toast { id: toast }
    }
    Connections {
        target: Saturn
        function onNotify(message, level) { if (panel.visible) toast.show(message, level) }
    }
}
