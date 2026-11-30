import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls.Basic as C

// Fenêtre Réglages : barre latérale (recherche, groupes repliables) et page.
// Les boutons et le cadre de la fenêtre sont ceux du gestionnaire de fenêtres.
Window {
    id: win

    property real reveal: 0
    property bool sidebarShown: true
    property var collapsed: ({})

    width: 820
    height: 700
    minimumWidth: 620
    minimumHeight: 480
    title: "Réglages de Saturn"
    color: Theme.background

    function openFor(_moduleId) {
        show()
        raise()
        requestActivate()
        revealAnim.restart()
    }

    NumberAnimation {
        id: revealAnim
        target: win; property: "reveal"; from: 0; to: 1
        duration: Theme.durationSlow; easing.type: Easing.OutExpo
    }
    NumberAnimation {
        id: pageAnim
        target: content; property: "shift"; from: 1; to: 0
        duration: Theme.durationBase; easing.type: Easing.OutExpo
    }
    Connections {
        target: Saturn
        function onPageChanged() { detail.contentY = 0; pageAnim.restart() }
        function onNotify(message, level) { if (win.visible) toast.show(message, level) }
    }

    Shortcut { sequences: ["Escape", StandardKey.Close]; onActivated: win.close() }
    Shortcut { sequences: [StandardKey.Find]; onActivated: { win.sidebarShown = true; search.forceActiveFocus() } }
    Shortcut { sequences: [StandardKey.Back]; onActivated: Saturn.goBack() }
    Shortcut { sequences: [StandardKey.Forward]; onActivated: Saturn.goForward() }

    // -- barre d'outils ---------------------------------------------------------------------
    Rectangle {
        id: toolbar
        width: parent.width
        height: 46
        color: Theme.sidebar

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 16
            spacing: 2

            Rectangle {
                implicitWidth: nav.implicitWidth + 8
                implicitHeight: 32
                radius: 16
                color: Theme.surfaceRaised
                border.width: 1
                border.color: Theme.border
                RowLayout {
                    id: nav
                    anchors.centerIn: parent
                    spacing: 2
                    IconButton { implicitHeight: 26; icon: "sidebar"; label: "Barre latérale"; onClicked: win.sidebarShown = !win.sidebarShown }
                    IconButton { implicitHeight: 26; icon: "chevron-left"; label: "Précédent"; enabled: Saturn.canGoBack; onClicked: Saturn.goBack() }
                    IconButton { implicitHeight: 26; icon: "chevron-right"; label: "Suivant"; enabled: Saturn.canGoForward; onClicked: Saturn.goForward() }
                }
            }
            Text {
                Layout.leftMargin: 10
                text: "Réglages de Saturn"
                color: Theme.text
                font.family: Theme.displayFont
                font.pixelSize: 15
                font.weight: Font.DemiBold
                font.variableAxes: ({ "wght": 600 })
                font.letterSpacing: -0.2
            }
            Item { Layout.fillWidth: true }
            StatusPill {
                visible: !Saturn.connected
                status: "error"
                pending: Saturn.starting
                labels: ({ "error": "Hors ligne" })
            }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
    }

    // -- barre latérale ---------------------------------------------------------------------
    Rectangle {
        id: sidebar
        anchors.top: toolbar.bottom
        anchors.bottom: parent.bottom
        width: 210
        x: win.sidebarShown ? 0 : -width
        color: Theme.sidebar
        Behavior on x { NumberAnimation { duration: Theme.durationBase; easing.type: Easing.OutExpo } }

        C.TextField {
            id: search
            x: 10
            y: 10
            width: parent.width - 20
            height: 30
            leftPadding: 32
            rightPadding: text ? 28 : 12
            placeholderText: "Rechercher"
            placeholderTextColor: Theme.textMuted
            color: Theme.text
            selectionColor: Theme.accent
            selectedTextColor: Theme.onAccent
            selectByMouse: true
            font.family: Theme.displayFont
            font.variableAxes: ({ "wght": 450 })
            font.pixelSize: 13
            onTextChanged: Saturn.searchSettings(text)
            Keys.onEscapePressed: (event) => { if (text) text = ""; else event.accepted = false }
            background: Rectangle {
                radius: 15
                color: search.activeFocus || search.hovered ? Theme.surfaceHover : Theme.surfaceRaised
                border.width: 1
                border.color: search.activeFocus ? Theme.accent : Theme.borderStrong
                Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
            }
            Icon { x: 10; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 15; tint: Theme.textMuted }
            IconButton {
                visible: search.text.length > 0
                anchors.right: parent.right
                anchors.rightMargin: 3
                anchors.verticalCenter: parent.verticalCenter
                implicitWidth: 24
                implicitHeight: 24
                icon: "x"
                label: "Effacer la recherche"
                onClicked: search.text = ""
            }
        }

        Flickable {
            id: list
            anchors.top: search.bottom
            anchors.topMargin: 8
            anchors.bottom: parent.bottom
            width: parent.width
            contentHeight: groups.implicitHeight + 16
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            C.ScrollBar.vertical: C.ScrollBar { width: 8 }

            Column {
                id: groups
                width: list.width

                Repeater {
                    model: Saturn.connected ? Saturn.settingsNav : []
                    delegate: Column {
                        id: group
                        required property var modelData
                        readonly property bool folded: !search.text && win.collapsed[modelData.group] === true
                        width: groups.width

                        Item {
                            width: parent.width
                            height: 34
                            Accessible.role: Accessible.Button
                            Accessible.name: (group.folded ? "Déplier " : "Replier ") + group.modelData.label
                            Icon {
                                x: 13
                                anchors.verticalCenter: groupLabel.verticalCenter
                                name: "chevron-down"
                                size: 11
                                tint: Theme.textFaint
                                rotation: group.folded ? -90 : 0
                                Behavior on rotation { NumberAnimation { duration: Theme.durationBase; easing.type: Easing.OutExpo } }
                            }
                            Text {
                                id: groupLabel
                                x: 32
                                anchors.bottom: parent.bottom
                                anchors.bottomMargin: 5
                                text: group.modelData.label
                                color: groupHover.hovered ? Theme.textMuted : Theme.textFaint
                                font.family: Theme.displayFont
                                font.pixelSize: 12
                                font.weight: Font.DemiBold
                                font.variableAxes: ({ "wght": 600 })
                            }
                            HoverHandler { id: groupHover; cursorShape: Qt.PointingHandCursor }
                            TapHandler {
                                onTapped: {
                                    const next = Object.assign({}, win.collapsed)
                                    next[group.modelData.group] = !group.folded
                                    win.collapsed = next
                                }
                            }
                        }

                        Item {
                            width: parent.width
                            height: group.folded ? 0 : items.implicitHeight
                            clip: true
                            Behavior on height { NumberAnimation { duration: Theme.durationBase; easing.type: Easing.OutExpo } }
                            Column {
                                id: items
                                width: parent.width
                                Repeater {
                                    model: group.modelData.items
                                    delegate: Item {
                                        id: entry
                                        required property var modelData
                                        readonly property bool selected: Saturn.currentPage === modelData.page
                                        width: items.width
                                        height: 32
                                        activeFocusOnTab: true
                                        Accessible.role: Accessible.Button
                                        Accessible.name: modelData.label
                                        Keys.onReturnPressed: Saturn.openPage(modelData.page)
                                        Keys.onSpacePressed: Saturn.openPage(modelData.page)

                                        Rectangle {
                                            x: 10
                                            width: parent.width - 28
                                            height: parent.height
                                            radius: 8
                                            color: entry.selected ? Theme.accent : (entryHover.hovered ? Theme.surfaceRaised : "transparent")
                                            border.width: entry.activeFocus && !entry.selected ? 1 : 0
                                            border.color: Theme.accent
                                            Behavior on color { ColorAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } }
                                        }
                                        Icon {
                                            x: 17
                                            anchors.verticalCenter: parent.verticalCenter
                                            name: entry.modelData.icon
                                            tint: entry.selected ? Theme.onAccent : (entry.modelData.enabled ? Theme.accent : Theme.textFaint)
                                        }
                                        Text {
                                            x: 43
                                            width: parent.width - 66
                                            anchors.verticalCenter: parent.verticalCenter
                                            text: entry.modelData.label
                                            color: entry.selected ? Theme.onAccent : (entry.modelData.enabled ? Theme.text : Theme.textMuted)
                                            font.family: Theme.displayFont
                                            font.variableAxes: ({ "wght": 450 })
                                            font.pixelSize: 13
                                            elide: Text.ElideRight
                                        }
                                        HoverHandler { id: entryHover; cursorShape: Qt.PointingHandCursor }
                                        TapHandler { onTapped: Saturn.openPage(entry.modelData.page) }
                                    }
                                }
                            }
                        }
                    }
                }
                Text {
                    visible: search.text.length > 0 && Saturn.settingsNav.length === 0
                    x: 20
                    topPadding: 18
                    text: "Aucun résultat"
                    color: Theme.textMuted
                    font.family: Theme.displayFont
                    font.variableAxes: ({ "wght": 450 })
                    font.pixelSize: 13
                }
            }
        }
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.border }
    }

    // -- page ---------------------------------------------------------------------------------
    Item {
        anchors.top: toolbar.bottom
        anchors.bottom: parent.bottom
        anchors.left: sidebar.right
        anchors.right: parent.right
        clip: true

        OfflineState {
            visible: !Saturn.connected
            large: true
            anchors.fill: parent
            anchors.margins: 48
        }
        Flickable {
            id: detail
            visible: Saturn.connected
            anchors.fill: parent
            contentHeight: content.implicitHeight + 56
            boundsBehavior: Flickable.StopAtBounds
            C.ScrollBar.vertical: C.ScrollBar { width: 8 }

            SettingsPages {
                id: content
                property real shift: 0
                x: 24
                y: 24 + shift * 10
                opacity: win.reveal * (1 - shift * 0.6)
                width: Math.min(detail.width - 48, 720)
            }
        }
        Toast { id: toast }
    }
}
