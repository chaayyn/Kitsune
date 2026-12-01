import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls.Basic as C

// Barre de commande hors GNOME : une saisie, des résultats, tout au clavier.
Window {
    id: win

    property var islandWindow: null
    property real reveal: 0
    property var results: []
    readonly property var kinds: ({ app: "Application", file: "Fichier", clip: "Historique", snippet: "Extrait" })

    title: "Saturn — Barre de commande"
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
    width: 652
    height: 520

    function toggle() { visible ? dismiss() : open() }
    function open() {
        if (Saturn.canPosition) {
            x = Screen.virtualX + Math.round((Screen.width - width) / 2)
            y = Screen.virtualY + Math.round(Screen.height * 0.16)
        }
        hideAnim.stop()
        query.text = ""
        results = []
        show()
        raise()
        requestActivate()
        query.forceActiveFocus()
        revealAnim.restart()
        Saturn.searchCommands("")
    }
    function dismiss() { if (visible && !hideAnim.running) hideAnim.restart() }
    function run(index, alternate) {
        const result = results[index]
        if (!result) return
        dismiss()
        if (result.kind === "item") { islandWindow.runItem(result.item); return }
        // Un extrait est collé dans la fenêtre d'avant : elle doit avoir repris le clavier.
        pending.result = result
        pending.alternate = alternate
        pending.interval = result.kind === "snippet" ? 320 : 1
        pending.restart()
    }
    Timer { id: pending; property var result: null; property bool alternate: false; onTriggered: Saturn.runCommand(result, alternate) }

    onActiveChanged: if (!active && visible) dismiss()
    NumberAnimation { id: revealAnim; target: win; property: "reveal"; from: 0; to: 1; duration: Theme.durationBase; easing.type: Easing.OutExpo }
    SequentialAnimation {
        id: hideAnim
        NumberAnimation { target: win; property: "reveal"; to: 0; duration: Theme.durationFast; easing.type: Easing.OutExpo }
        ScriptAction { script: win.hide() }
    }
    Shortcut { sequence: "Escape"; onActivated: win.dismiss() }
    Connections {
        target: Saturn
        // Une réponse à une saisie déjà dépassée ne remplace pas la plus récente.
        function onCommandResults(asked, found) {
            if (asked !== query.text.trim()) return
            win.results = found
            list.currentIndex = 0
            list.positionViewAtBeginning()
        }
    }

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: 6
        y: 6 - (1 - win.reveal) * 10
        height: column.implicitHeight + 16
        radius: 22
        color: "#101113"
        border.width: 1
        border.color: Theme.borderStrong
        opacity: win.reveal

        ColumnLayout {
            id: column
            x: 8; y: 8
            width: parent.width - 16
            spacing: 6
            RowLayout {
                Layout.leftMargin: 12
                Layout.rightMargin: 12
                spacing: 10
                Icon { name: "search"; size: 18; tint: Theme.textMuted }
                C.TextField {
                    id: query
                    Layout.fillWidth: true
                    implicitHeight: 44
                    placeholderText: "Rechercher, calculer, convertir…"
                    placeholderTextColor: Theme.textFaint
                    color: "#FFFFFF"
                    selectionColor: Theme.accent
                    selectedTextColor: Theme.onAccent
                    font.family: Theme.displayFont
                    font.variableAxes: ({ "wght": 450 })
                    font.pixelSize: 20
                    background: null
                    padding: 0
                    onTextChanged: debounce.restart()
                    Keys.onDownPressed: list.currentIndex = Math.min(list.count - 1, list.currentIndex + 1)
                    Keys.onUpPressed: list.currentIndex = Math.max(0, list.currentIndex - 1)
                    Keys.onTabPressed: list.currentIndex = Math.min(list.count - 1, list.currentIndex + 1)
                    Keys.onReturnPressed: (e) => win.run(list.currentIndex, (e.modifiers & Qt.ControlModifier) !== 0)
                    Keys.onEnterPressed: (e) => win.run(list.currentIndex, (e.modifiers & Qt.ControlModifier) !== 0)
                }
                Timer { id: debounce; interval: 45; onTriggered: Saturn.searchCommands(query.text.trim()) }
            }
            ListView {
                id: list
                visible: count > 0
                Layout.fillWidth: true
                implicitHeight: Math.min(396, contentHeight)
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: win.results
                highlightMoveDuration: 0
                delegate: Item {
                    id: entry
                    required property var modelData
                    required property int index
                    width: list.width
                    height: 47
                    Accessible.role: Accessible.ListItem
                    Accessible.name: modelData.title
                    readonly property string appIcon: modelData.gicon ? Saturn.appIcon(modelData.gicon) : ""
                    Rectangle { anchors.fill: parent; radius: 12; color: list.currentIndex === entry.index ? "#26272B" : "transparent" }
                    Image { x: 12; anchors.verticalCenter: parent.verticalCenter; visible: entry.appIcon.length > 0; width: 26; height: 26; sourceSize.width: 52; sourceSize.height: 52; source: entry.appIcon }
                    Rectangle {
                        x: 12; anchors.verticalCenter: parent.verticalCenter
                        visible: entry.appIcon.length === 0
                        width: 26; height: 26; radius: 8
                        color: Qt.rgba(1, 1, 1, 0.07)
                        Icon { anchors.centerIn: parent; size: 15; name: entry.modelData.icon || "app-window"; tint: "#C9CACF" }
                    }
                    Column {
                        x: 50
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - 150
                        Text { width: parent.width; text: entry.modelData.title; textFormat: Text.PlainText; elide: Text.ElideRight; maximumLineCount: 1; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 15 }
                        Text { width: parent.width; visible: text.length > 0; text: entry.modelData.subtitle; textFormat: Text.PlainText; elide: Text.ElideMiddle; maximumLineCount: 1; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }
                    }
                    Text { anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: win.kinds[entry.modelData.kind] || ""; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }
                    HoverHandler { onHoveredChanged: if (hovered) list.currentIndex = entry.index; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: win.run(entry.index, false) }
                }
            }
            Text { visible: list.count === 0 && query.text.trim().length > 0; Layout.leftMargin: 12; text: "Aucun résultat"; color: Theme.textFaint; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }
            Text { Layout.leftMargin: 12; Layout.bottomMargin: 2; text: "↵ ouvrir   ·   Ctrl ↵ dossier ou copie   ·   Échap fermer"; color: Theme.textFaint; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12 }
        }
    }
}
