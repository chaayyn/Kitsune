import QtQuick
import org.kde.layershell 1.0 as LayerShell

// Chargé seulement si LayerShellQt est installé : colle l'îlot en haut de l'écran.
QtObject {
    function attach(window) {
        window.LayerShell.Window.anchors = LayerShell.Window.AnchorTop
        window.LayerShell.Window.layer = LayerShell.Window.LayerOverlay
        window.LayerShell.Window.keyboardInteractivity = LayerShell.Window.KeyboardInteractivityOnDemand
        window.LayerShell.Window.exclusionZone = -1
        window.LayerShell.Window.scope = "saturn-island"
    }
}
