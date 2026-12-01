import QtQuick
import QtQuick.Layouts

// Ce qui joue : pochette, titre, commandes.
Rectangle {
    id: card

    property int art: 56
    property bool preview: false
    readonly property var media: preview ? ({}) : Saturn.state("media", Saturn.statesRevision)
    readonly property bool on: media.available === true

    Layout.fillWidth: true
    implicitHeight: Math.max(art, texts.implicitHeight) + 24
    radius: 18
    color: "#1B1B1D"
    border.width: 1
    border.color: Qt.rgba(1, 1, 1, 0.07)

    component Control: Item {
        id: control
        property string icon: ""
        property string label: ""
        property int glyph: 19
        property bool allowed: true
        signal clicked()
        implicitWidth: Math.round(card.art * 0.6)
        implicitHeight: implicitWidth
        opacity: allowed ? 1 : 0.35
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: label
        Keys.onSpacePressed: clicked()
        Rectangle { anchors.fill: parent; radius: width / 2; color: hover.hovered || control.activeFocus ? Qt.rgba(1, 1, 1, 0.12) : "transparent"; scale: tap.pressed ? 0.9 : 1; Behavior on scale { NumberAnimation { duration: Theme.durationFast; easing.type: Easing.OutExpo } } }
        Icon { anchors.centerIn: parent; name: control.icon; size: control.glyph }
        HoverHandler { id: hover; enabled: control.allowed; cursorShape: Qt.PointingHandCursor }
        TapHandler { id: tap; enabled: control.allowed; onTapped: control.clicked() }
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: Math.round(card.art * 0.23)

        Rectangle {
            implicitWidth: card.art
            implicitHeight: card.art
            radius: Math.round(card.art * 0.2)
            color: "#0C0C0D"
            border.width: 1
            border.color: Qt.rgba(1, 1, 1, 0.08)
            clip: true
            Image { id: appIcon; anchors.centerIn: parent; visible: !cover.visible && status === Image.Ready; width: Math.round(card.art * 0.6); height: width; sourceSize.width: 128; sourceSize.height: 128; source: card.on && card.media.icon ? Saturn.appIcon(card.media.icon) : "" }
            Icon { anchors.centerIn: parent; visible: !cover.visible && !appIcon.visible; name: "music"; size: Math.round(card.art * 0.36); tint: Theme.textFaint }
            Image { id: cover; anchors.fill: parent; visible: status === Image.Ready; fillMode: Image.PreserveAspectCrop; asynchronous: true; sourceSize.width: 200; source: card.media.art ? "file://" + encodeURI(card.media.art) : "" }
        }
        ColumnLayout {
            id: texts
            Layout.fillWidth: true
            spacing: 1
            Text { Layout.fillWidth: true; text: card.on ? card.media.title : "Aucune lecture"; color: "#FFFFFF"; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 600 }); font.pixelSize: Math.min(15, Math.max(8, Math.round(card.art * 0.25))); elide: Text.ElideRight; textFormat: Text.PlainText }
            Text { Layout.fillWidth: true; text: card.on ? (card.media.artist || card.media.album || card.media.app || card.media.player) : "Votre musique et ses commandes apparaissent ici."; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: Math.min(13, Math.max(7, Math.round(card.art * 0.21))); elide: Text.ElideRight; textFormat: Text.PlainText }
            // L'image existe en ligne, mais rien n'est téléchargé sans accord.
            Text {
                visible: card.on && card.media.art_blocked === true
                Layout.fillWidth: true
                text: "Voir la pochette  ›"
                elide: Text.ElideRight
                color: linkHover.hovered ? "#B5D1FF" : "#7FB0FF"
                font.family: Theme.displayFont
                font.variableAxes: ({ "wght": 500 })
                font.pixelSize: 11
                Accessible.role: Accessible.Link
                Accessible.name: "Pochettes en ligne : ouvrir les réglages"
                HoverHandler { id: linkHover; cursorShape: Qt.PointingHandCursor }
                TapHandler { onTapped: Saturn.openSettings("media") }
            }
        }
        Row {
            visible: card.on
            Control { icon: "previous"; label: "Précédent"; allowed: card.media.can_previous !== false; onClicked: Saturn.act("media", "previous", {}) }
            Control { icon: card.media.playing ? "pause" : "play"; label: card.media.playing ? "Pause" : "Lecture"; glyph: 22; onClicked: Saturn.act("media", "play_pause", {}) }
            Control { icon: "next"; label: "Suivant"; allowed: card.media.can_next !== false; onClicked: Saturn.act("media", "next", {}) }
        }
    }
}
