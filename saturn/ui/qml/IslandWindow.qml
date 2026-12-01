import QtQuick
import QtQuick.Window

// Îlot hors GNOME. Sous Wayland, le compositeur doit accepter layer-shell pour le coller
// en haut (module QML org.kde.layershell) ; à défaut c'est une fenêtre qu'il place.
Window {
    id: win

    readonly property real islandScale: view.layout.scale || 1
    property real reveal: 0

    title: "Saturn — Îlot"
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
    width: Math.round((532 + view.side * 2) * islandScale)
    height: Math.round(620 * islandScale)

    Loader { active: Saturn.hasLayerShell; source: "IslandLayer.qml"; onLoaded: item.attach(win) }

    function toggle() { visible ? dismiss() : open() }
    function open(page) {
        if (!Saturn.running("island", Saturn.modulesRevision))
            return
        view.page = page || "home"
        view.previousPage = "home"
        if (Saturn.canPosition) {
            x = Screen.virtualX + Math.round((Screen.width - width) / 2)
            y = Screen.virtualY
        }
        Saturn.refreshQuick()
        hide.stop()
        show()
        raise()
        requestActivate()
        appear.restart()
    }
    // Depuis la barre de commande : une page ouvre l'îlot.
    function runItem(item) { if (item.kind === "page") { if (visible) view.show(item.target); else open(item.target) } else view.run(item) }
    function dismiss() { if (visible && !hide.running) hide.restart() }

    onActiveChanged: if (!active && visible) dismiss()
    NumberAnimation { id: appear; target: win; property: "reveal"; from: 0; to: 1; duration: Theme.durationSlow; easing.type: Easing.OutExpo }
    SequentialAnimation {
        id: hide
        NumberAnimation { target: win; property: "reveal"; to: 0; duration: Theme.durationFast; easing.type: Easing.OutExpo }
        ScriptAction { script: win.visible = false }
    }
    Shortcut { sequence: "Escape"; onActivated: view.page === "home" ? win.dismiss() : view.show("home") }

    // Un clic à côté de l'îlot le ferme.
    MouseArea { anchors.fill: parent; onClicked: win.dismiss() }
    IslandView {
        id: view
        anchors.horizontalCenter: parent.horizontalCenter
        transformOrigin: Item.Top
        scale: win.islandScale
        width: implicitWidth
        height: implicitHeight
        reveal: win.reveal
        onUsed: win.dismiss()
    }
    Connections {
        target: Saturn
        function onIslandRequested() { win.toggle() }
        function onIslandPageRequested(page) { if (win.visible) view.show(page); else win.open(page) }
    }
}
