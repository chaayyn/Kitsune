import QtQuick
import QtQuick.Layouts

// Contenu de la page courante : page d'application ou page d'un module.
ColumnLayout {
    id: pages

    readonly property string page: Saturn.currentPage
    readonly property var module: Saturn.currentModule
    // Modules dont la page a un contenu à eux, au-dessus des réglages.
    readonly property var special: ({ island: "IslandEditor.qml", audio: "AudioSettings.qml", menubar: "MenubarPreview.qml", alerts: "AlertsSettings.qml", snippets: "SnippetsSettings.qml",
        apps: "AppsSettings.qml", cleaner: "CleanerSettings.qml", ports: "PortsSettings.qml", displays: "DisplaysSettings.qml", radial: "RadialSettings.qml" })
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
    readonly property bool onFeatures: page === "app:features"
    property string featureQuery: ""
    readonly property var preview: Saturn.profilePreview
    readonly property var shownFeatures: {
        if (!onFeatures) return []
        const words = featureQuery.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").split(/\s+/).filter(w => w)
        return Saturn.features.filter(f => {
            const text = (f.name + " " + f.description + " " + f.categoryLabel).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "")
            return words.every(w => text.includes(w))
        })
    }
    onOnFeaturesChanged: if (onFeatures) { Saturn.loadPresets(); featureQuery = "" } else Saturn.cancelProfile()
    // Paquets d'après « binaire (paquet) » : Saturn n'installe rien, il donne la commande.
    function installCommand(missing) {
        const packages = []
        for (const item of missing) {
            const match = /\(([^)]+)\)/.exec(item)
            const name = match ? match[1] : item
            if (/^[a-z0-9.+-]+$/.test(name) && !packages.includes(name)) packages.push(name)
        }
        return packages.length ? "sudo apt install " + packages.join(" ") : ""
    }

    PageHeader {
        visible: pages.onFeatures
        title: "Fonctions"
        description: "Activer une fonction l'installe : elle se charge, apparaît dans le menu et l'îlot. La désactiver la décharge complètement ; ses réglages sont gardés."
    }
    Card {
        padding: 16
        spacing: 8
        visible: pages.onFeatures
        Text {
            Layout.fillWidth: true
            text: "Profils de départ"
            color: Theme.text; font.family: Theme.displayFont; font.pixelSize: 13; font.variableAxes: ({ "wght": 600 })
        }
        Text {
            Layout.fillWidth: true
            text: "Un profil choisit les fonctions actives. Celles qui changent un comportement (vidage du presse-papiers, Bluetooth en veille…) restent comme vous les avez laissées."
            color: Theme.textMuted; font.family: Theme.displayFont; font.pixelSize: 11; wrapMode: Text.WordWrap
        }
        Flow {
            Layout.fillWidth: true
            spacing: 6
            Repeater {
                model: Saturn.presets
                delegate: Chip {
                    required property var modelData
                    text: modelData.name
                    checked: pages.preview.kind === "preset" && pages.preview.id === modelData.id
                    onClicked: Saturn.previewPreset(modelData.id)
                }
            }
        }
        Text {
            Layout.fillWidth: true
            visible: pages.preview.kind === "preset"
            text: (Saturn.presets.find(p => p.id === pages.preview.id) || {}).description || ""
            color: Theme.textMuted; font.family: Theme.displayFont; font.pixelSize: 11; wrapMode: Text.WordWrap
        }
    }
    Card {
        padding: 16
        spacing: 8
        visible: pages.onFeatures
        Text {
            Layout.fillWidth: true
            text: "Sauvegarde des réglages"
            color: Theme.text; font.family: Theme.displayFont; font.pixelSize: 13; font.variableAxes: ({ "wght": 600 })
        }
        Text {
            Layout.fillWidth: true
            text: "Un fichier JSON avec les fonctions actives et les réglages modifiés, à garder avec vos dotfiles. Il ne contient ni historique, ni notes, ni données. En ligne de commande : saturn --export-settings FICHIER."
            color: Theme.textMuted; font.family: Theme.displayFont; font.pixelSize: 11; wrapMode: Text.WordWrap
        }
        RowLayout {
            spacing: 8
            ActionButton { compact: true; icon: "download"; text: "Exporter…"; onClicked: Saturn.exportSettings() }
            ActionButton { compact: true; icon: "folder"; text: "Importer…"; onClicked: Saturn.importSettings() }
        }
    }
    // Aperçu d'un profil ou d'un import : rien ne change avant « Appliquer ».
    Card {
        padding: 16
        spacing: 8
        id: previewCard
        visible: pages.onFeatures && pages.preview.kind !== undefined
        readonly property var enable: pages.preview.enable || []
        readonly property var disable: pages.preview.disable || []
        readonly property var skipped: pages.preview.skipped || []
        Text {
            Layout.fillWidth: true
            text: (pages.preview.kind === "import" ? "Importer " : "Profil ") + (pages.preview.name || "")
                  + (pages.preview.changes ? " : " + pages.preview.changes + " changement(s)" : " : rien ne change")
            color: Theme.text; font.family: Theme.displayFont; font.pixelSize: 13; font.variableAxes: ({ "wght": 600 })
            elide: Text.ElideRight
        }
        Text {
            Layout.fillWidth: true
            visible: previewCard.enable.length > 0
            text: "Activées : " + previewCard.enable.join(", ")
            color: Theme.text; font.family: Theme.displayFont; font.pixelSize: 11; wrapMode: Text.WordWrap
        }
        Text {
            Layout.fillWidth: true
            visible: previewCard.disable.length > 0
            text: "Désactivées : " + previewCard.disable.join(", ")
            color: Theme.text; font.family: Theme.displayFont; font.pixelSize: 11; wrapMode: Text.WordWrap
        }
        Text {
            Layout.fillWidth: true
            visible: (pages.preview.settings || 0) > 0
            text: pages.preview.settings + " réglage(s) modifié(s)"
            color: Theme.text; font.family: Theme.displayFont; font.pixelSize: 11
        }
        Text {
            Layout.fillWidth: true
            visible: previewCard.skipped.length > 0
            text: "Ignoré : " + previewCard.skipped.slice(0, 6).join(" · ") + (previewCard.skipped.length > 6 ? " · …" : "")
            color: Theme.textMuted; font.family: Theme.displayFont; font.pixelSize: 11; wrapMode: Text.WordWrap
        }
        RowLayout {
            spacing: 8
            ConfirmButton { label: "Appliquer"; ask: "Confirmer"; enabled: (pages.preview.changes || 0) > 0; onConfirmed: Saturn.confirmProfile() }
            ActionButton { compact: true; text: "Annuler"; onClicked: Saturn.cancelProfile() }
        }
    }
    TextInputField {
        visible: pages.onFeatures
        Layout.fillWidth: true
        placeholderText: "Chercher une fonction"
        font.family: Theme.displayFont
        text: pages.featureQuery
        onTextEdited: pages.featureQuery = text
    }
    Card {
        visible: pages.onFeatures && pages.shownFeatures.length > 0
        Repeater {
            model: pages.shownFeatures
            delegate: ColumnLayout {
                id: feature
                required property var modelData
                required property int index
                readonly property bool newGroup: index === 0 || pages.shownFeatures[index - 1].category !== modelData.category
                readonly property string command: modelData.available ? "" : pages.installCommand(modelData.missing)
                Layout.fillWidth: true
                spacing: 0

                Text {
                    visible: feature.newGroup
                    Layout.fillWidth: true
                    Layout.leftMargin: 16
                    Layout.topMargin: feature.index > 0 ? 14 : 4
                    Layout.bottomMargin: 2
                    text: feature.modelData.categoryLabel.toUpperCase()
                    color: Theme.textFaint; font.family: Theme.monoFont; font.pixelSize: 10; font.letterSpacing: 1
                }
                Item {
                    Layout.fillWidth: true
                    implicitHeight: 58

                    Rectangle { visible: !feature.newGroup; x: 16; width: parent.width - 32; height: 1; color: Theme.border }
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
                                Layout.fillWidth: true
                                text: feature.modelData.name
                                color: feature.modelData.available ? Theme.text : Theme.textMuted
                                font.family: Theme.displayFont
                                font.pixelSize: 13
                                font.weight: Font.Medium
                                font.variableAxes: ({ "wght": 500 })
                                elide: Text.ElideRight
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
                        ActionButton {
                            visible: feature.command !== ""
                            compact: true
                            icon: "copy"
                            text: "Commande"
                            onClicked: Saturn.copyText(feature.command)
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
    }
    Text {
        visible: pages.onFeatures && pages.shownFeatures.length === 0
        text: "Aucune fonction ne correspond."
        color: Theme.textMuted; font.family: Theme.displayFont; font.pixelSize: 12
    }

    // -- Raccourcis clavier ---------------------------------------------------------------
    property string shortcutQuery: ""
    readonly property var shownShortcuts: {
        if (page !== "app:shortcuts")
            return []
        const words = Saturn.foldText(shortcutQuery).split(/\s+/).filter(w => w.length > 0)
        return Saturn.shortcuts.filter(s => {
            const text = Saturn.foldText(s.label + " " + s.moduleName + " " + s.display + " " + s.command)
            return words.every(w => text.includes(w))
        })
    }
    PageHeader {
        visible: pages.page === "app:shortcuts"
        title: "Raccourcis clavier"
        description: Saturn.desktop === "gnome"
                     ? "Actifs partout sous GNOME, grâce à l'extension. Cliquez une combinaison pour en taper une autre : elle s'applique tout de suite."
                     : "Saturn ne peut pas poser de raccourci global sur ce bureau : liez ces commandes dans ses réglages clavier."
    }
    TextInputField {
        visible: pages.page === "app:shortcuts"
        Layout.fillWidth: true
        objectName: "shortcutSearch"
        placeholderText: "Chercher un raccourci, une fonction, une touche…"
        text: pages.shortcutQuery
        onTextChanged: pages.shortcutQuery = text
    }
    Card {
        visible: pages.page === "app:shortcuts" && pages.shownShortcuts.length > 0
        Repeater {
            model: pages.shownShortcuts
            delegate: Item {
                id: shortcutRow
                required property var modelData
                required property int index
                readonly property bool newGroup: index === 0 || pages.shownShortcuts[index - 1].module !== modelData.module
                Layout.fillWidth: true
                implicitHeight: shortcutLayout.implicitHeight + 20

                Rectangle { visible: shortcutRow.index > 0; x: 16; width: parent.width - 32; height: 1; color: Theme.border }
                ColumnLayout {
                    id: shortcutLayout
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.margins: 16
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 8
                    RowLayout {
                        visible: shortcutRow.newGroup
                        spacing: 8
                        Icon { name: shortcutRow.modelData.icon; size: 14; tint: Theme.textMuted }
                        Text {
                            text: shortcutRow.modelData.moduleName + (shortcutRow.modelData.enabled ? "" : " · désactivé")
                            color: Theme.textMuted
                            font.family: Theme.monoFont
                            font.pixelSize: 10
                            font.capitalization: Font.AllUppercase
                            font.letterSpacing: 0.6
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: shortcutRow.modelData.label
                        color: Theme.text
                        font.family: Theme.displayFont
                        font.pixelSize: 13
                        font.variableAxes: ({ "wght": 500 })
                        elide: Text.ElideRight
                    }
                    ShortcutField {
                        Layout.fillWidth: true
                        value: shortcutRow.modelData.value
                        defaultValue: shortcutRow.modelData.defaultValue
                        conflicts: shortcutRow.modelData.conflicts
                        command: shortcutRow.modelData.command
                        onPicked: (accel) => Saturn.setShortcut(shortcutRow.modelData.module, shortcutRow.modelData.key, accel)
                        onResetRequested: Saturn.resetShortcut(shortcutRow.modelData.module, shortcutRow.modelData.key)
                    }
                }
            }
        }
    }
    Text {
        visible: pages.page === "app:shortcuts" && pages.shownShortcuts.length === 0
        text: "Aucun raccourci ne correspond."
        color: Theme.textMuted; font.family: Theme.displayFont; font.pixelSize: 12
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
