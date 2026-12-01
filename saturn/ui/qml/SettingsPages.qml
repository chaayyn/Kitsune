import QtQuick
import QtQuick.Layouts

// Contenu de la page courante : page d'application ou page d'un module.
ColumnLayout {
    id: pages

    readonly property string page: Saturn.currentPage
    readonly property var module: Saturn.currentModule
    // Modules dont la page a un contenu à eux, au-dessus des réglages.
    readonly property var special: ({ island: "IslandEditor.qml", audio: "AudioSettings.qml", menubar: "MenubarPreview.qml", alerts: "AlertsSettings.qml", snippets: "SnippetsSettings.qml",
        apps: "AppsSettings.qml", cleaner: "CleanerSettings.qml", ports: "PortsSettings.qml" })
    // Une page peut montrer ses réglages en plusieurs volets.
    readonly property var shownKeys: extra.item && extra.item.shownKeys !== undefined ? extra.item.shownKeys : null
    readonly property bool isModule: !page.startsWith("app:")

    spacing: 22

    // -- Extension restée chargée d'une version antérieure ---------------------------------
    Rectangle {
        visible: Saturn.shellOutdated
        Layout.fillWidth: true
        implicitHeight: outdated.implicitHeight + 24
        radius: 12
        color: Qt.rgba(1, 0.62, 0.26, 0.12)
        border.width: 1
        border.color: Qt.rgba(1, 0.62, 0.26, 0.45)
        Text {
            id: outdated
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.margins: 14
            text: "Saturn a été mis à jour. Fermez la session et reconnectez-vous : GNOME garde l'ancienne extension jusque-là."
            color: Theme.text
            font.family: Theme.displayFont
            font.variableAxes: ({ "wght": 500 })
            font.pixelSize: 12
            wrapMode: Text.WordWrap
        }
    }

    // -- Général ------------------------------------------------------------------------
    PageHeader {
        visible: pages.page === "app:general"
        title: "Général"
        description: "Saturn tourne en arrière-plan. Chaque fonction se règle dans sa page et ne consomme rien tant qu'elle est désactivée."
    }
    Card {
        visible: pages.page === "app:general"
        InfoRow { first: true; icon: "cpu"; label: "Démon"; value: "saturnd " + Saturn.version }
        InfoRow { icon: "display"; label: "Bureau"; value: Saturn.desktop + "  ·  " + Saturn.session }
        InfoRow { icon: "grid"; label: "Fonctions actives"; value: Saturn.modules.activeCount + " / " + Saturn.modules.count }
        InfoRow { icon: "disk"; label: "Données"; value: Saturn.dataFolder }
    }
    RowLayout {
        visible: pages.page === "app:general"
        spacing: 8
        ActionButton { text: "Ouvrir les données"; compact: true; onClicked: Saturn.openDataFolder() }
        ActionButton { text: "Choisir les fonctions"; compact: true; onClicked: Saturn.openPage("app:features") }
    }

    // -- Fonctions ----------------------------------------------------------------------
    PageHeader {
        visible: pages.page === "app:features"
        title: "Fonctions"
        description: "Une fonction désactivée disparaît du menu et de l'îlot."
    }
    Card {
        visible: pages.page === "app:features"
        Repeater {
            model: pages.page === "app:features" ? Saturn.features : []
            delegate: Item {
                id: feature
                required property var modelData
                required property int index
                Layout.fillWidth: true
                implicitHeight: 58

                Rectangle { visible: feature.index > 0; x: 16; width: parent.width - 32; height: 1; color: Theme.border }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 16
                    anchors.rightMargin: 16
                    spacing: 14
                    Icon {
                        name: feature.modelData.icon
                        size: 18
                        tint: feature.modelData.available ? Theme.accent : Theme.textFaint
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            text: feature.modelData.name
                            color: feature.modelData.available ? Theme.text : Theme.textMuted
                            font.family: Theme.displayFont
                            font.pixelSize: 13
                            font.weight: Font.Medium
                            font.variableAxes: ({ "wght": 500 })
                        }
                        Text {
                            Layout.fillWidth: true
                            text: feature.modelData.available
                                  ? (feature.modelData.error || feature.modelData.notice || feature.modelData.description)
                                  : "Il manque : " + feature.modelData.missing.join(", ")
                            color: feature.modelData.error || feature.modelData.notice ? Theme.danger : Theme.textMuted
                            font.family: Theme.displayFont
                            font.variableAxes: ({ "wght": 450 })
                            font.pixelSize: 11
                            elide: Text.ElideRight
                        }
                    }
                    IconButton {
                        visible: feature.modelData.available
                        icon: "chevron-right"
                        label: "Réglages de " + feature.modelData.name
                        onClicked: Saturn.openPage(feature.modelData.moduleId)
                    }
                    Toggle {
                        label: feature.modelData.name
                        checked: feature.modelData.isEnabled
                        busy: feature.modelData.pending
                        enabled: feature.modelData.available || feature.modelData.isEnabled
                        onToggled: (value) => Saturn.setModuleEnabled(feature.modelData.moduleId, value)
                    }
                }
            }
        }
    }

    // -- Raccourcis clavier ---------------------------------------------------------------
    PageHeader {
        visible: pages.page === "app:shortcuts"
        title: "Raccourcis clavier"
        description: Saturn.desktop === "gnome"
                     ? "Actifs partout sous GNOME, grâce à l'extension."
                     : "À lier dans les réglages clavier de votre bureau, avec ces commandes."
    }
    Card {
        visible: pages.page === "app:shortcuts"
        Repeater {
            model: pages.page === "app:shortcuts" ? Saturn.shortcuts : []
            delegate: InfoRow {
                required property var modelData
                required property int index
                first: index === 0
                icon: modelData.icon
                label: modelData.label
                value: Saturn.desktop === "gnome" && modelData.keys ? modelData.keys : modelData.command
            }
        }
    }

    // -- À propos -------------------------------------------------------------------------
    ColumnLayout {
        visible: pages.page === "app:about"
        Layout.alignment: Qt.AlignHCenter
        Layout.topMargin: 24
        spacing: 8
        Image { Layout.alignment: Qt.AlignHCenter; Layout.fillWidth: false; source: SaturnIcon; sourceSize.width: 144; sourceSize.height: 144; Layout.preferredWidth: 72; Layout.preferredHeight: 72 }
        Text { Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 8; text: "Saturn"; color: Theme.text; font.family: Theme.displayFont; font.pixelSize: 26; font.weight: Font.DemiBold; font.variableAxes: ({ "wght": 650 }); font.letterSpacing: -0.8 }
        Text { Layout.alignment: Qt.AlignHCenter; text: "Version " + Saturn.version; color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 11 }
    }
    Card {
        visible: pages.page === "app:about"
        InfoRow { first: true; label: "Licence"; value: "GPL-3.0-or-later" }
        InfoRow { label: "Icônes"; value: "Lucide (ISC)" }
        InfoRow { label: "Polices"; value: "Space Grotesk, JetBrains Mono (OFL)" }
    }

    // -- Page d'un module -----------------------------------------------------------------
    PageHeader {
        visible: pages.isModule && pages.module.moduleId !== undefined
        title: pages.module.name || ""
        description: pages.module.description || ""
        switchable: true
        checked: pages.module.isEnabled === true
        busy: pages.module.pending === true
        switchEnabled: pages.module.available === true || pages.module.isEnabled === true
        onToggled: (value) => Saturn.setModuleEnabled(pages.module.moduleId, value)
    }
    Rectangle {
        readonly property string message: pages.module.error || pages.module.notice || ""
        visible: pages.isModule && message.length > 0
        Layout.fillWidth: true
        implicitHeight: warning.implicitHeight + 24
        radius: 12
        color: Qt.alpha(Theme.danger, 0.1)
        border.width: 1
        border.color: Qt.alpha(Theme.danger, 0.45)
        Text {
            id: warning
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.margins: 14
            text: parent.message
            color: Theme.text
            font.family: Theme.displayFont
            font.variableAxes: ({ "wght": 450 })
            font.pixelSize: 12
            wrapMode: Text.WordWrap
        }
    }
    Loader {
        id: extra
        Layout.fillWidth: true
        visible: active
        active: pages.module.status === "running" && pages.special[pages.page] !== undefined
        source: active ? pages.special[pages.page] : ""
    }
    Card {
        visible: pages.isModule && Saturn.settings.count > 0 && (pages.shownKeys === null || pages.shownKeys.length > 0)
        Repeater {
            model: Saturn.settings
            delegate: SettingRow {
                Layout.fillWidth: true
                visible: pages.shownKeys === null || pages.shownKeys.includes(key)
                first: pages.shownKeys === null ? index === 0 : key === pages.shownKeys[0]
            }
        }
    }
}
