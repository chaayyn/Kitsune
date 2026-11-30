import QtQuick
import QtQuick.Window

// Icône du jeu de Saturn (assets/icons/ui), nette quelle que soit l'échelle.
Image {
    property string name: ""
    property color tint: Theme.text
    property int size: 16

    width: size
    height: size
    sourceSize.width: Math.ceil(size * Screen.devicePixelRatio)
    sourceSize.height: Math.ceil(size * Screen.devicePixelRatio)
    source: name ? Theme.icon(name, tint.toString().length === 9 ? "#" + tint.toString().slice(3) : tint.toString()) : ""
}
