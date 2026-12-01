import QtQuick

// Bouton en deux temps : le premier clic demande confirmation, le second agit.
ActionButton {
    id: control
    property string ask: "Confirmer"
    property string label: ""
    property bool armed: false
    signal confirmed()
    compact: true
    danger: armed
    text: armed ? ask : label
    onClicked: {
        if (!armed) { armed = true; disarm.restart(); return }
        armed = false
        disarm.stop()
        confirmed()
    }
    Timer { id: disarm; interval: 5000; onTriggered: control.armed = false }
}
