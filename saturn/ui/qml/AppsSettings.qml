import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as C

// Mises à jour et applications installées. Rien ne démarre sans confirmation.
ColumnLayout {
    id: page
    property var groups: []
    property bool terminal: true
    property var apps: []
    property var plan: null
    property bool loading: true
    readonly property var found: {
        const fold = t => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
        const words = fold(query.text).split(/\s+/).filter(w => w)
        return apps.filter(a => words.every(w => fold(a.name + " " + a["package"]).includes(w)))
    }
    readonly property var sourceNames: ({ apt: "apt", flatpak: "Flatpak", snap: "Snap", user: "Dossier personnel" })
    spacing: 16

    function bytes(v) {
        if (!(v > 0)) return ""
        const units = ["o", "ko", "Mo", "Go"]
        let i = 0
        while (v >= 1000 && i < 3) { v /= 1000; i++ }
        return Number(v).toLocaleString(Qt.locale("fr_FR"), "f", v < 10 && i > 1 ? 1 : 0) + " " + units[i]
    }
    function reload() { loading = true; Saturn.ask("apps", "updates", {}); Saturn.ask("apps", "list", {}) }
    Component.onCompleted: reload()
    Connections {
        target: Saturn
        function onAnswered(module, action, result) {
            if (module !== "apps" || result.error) { if (module === "apps") page.loading = false; return }
            if (action === "updates") { page.groups = result.groups; page.terminal = result.terminal }
            else if (action === "list") { page.apps = result.apps; page.loading = false }
            else if (action === "preview") page.plan = result
        }
    }

    component Note: Text { Layout.fillWidth: true; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 12; wrapMode: Text.WordWrap; textFormat: Text.PlainText }
    component Title: Text { color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 600 }); font.pixelSize: 15 }

    Note { visible: !page.terminal; text: "Aucun terminal trouvé : les opérations ne peuvent pas s'ouvrir d'ici." }
    RowLayout {
        Title { Layout.fillWidth: true; text: "Mises à jour" }
        ConfirmButton { label: "Actualiser les listes"; ask: "sudo apt update ?"; onConfirmed: Saturn.ask("apps", "refresh", { confirm: true }) }
        ActionButton { compact: true; icon: "refresh-cw"; text: "Relire"; onClicked: page.reload() }
    }
    Card {
        Repeater {
            model: page.groups
            delegate: ColumnLayout {
                id: group
                required property var modelData
                required property int index
                readonly property int count: modelData.updates.length
                Layout.fillWidth: true
                spacing: 0
                Rectangle { visible: group.index > 0; Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; implicitHeight: 1; color: Theme.border }
                RowLayout {
                    Layout.margins: 14
                    spacing: 12
                    Icon { name: "package"; size: 18; tint: Theme.accent }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: group.modelData.name + "  ·  " + (group.count === 0 ? "à jour" : group.count === 1 ? "1 mise à jour" : group.count + " mises à jour"); color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 13 }
                        Note { visible: group.count > 0; maximumLineCount: 2; elide: Text.ElideRight; text: group.modelData.updates.slice(0, 12).map(u => u.name).join(", ") + (group.count > 12 ? "…" : "") }
                        Note { visible: group.modelData.age > 172800; text: "Listes lues il y a " + Math.floor(group.modelData.age / 86400) + " jours." }
                    }
                    ConfirmButton { visible: group.count > 0; label: "Mettre à jour"; ask: group.modelData.command + " ?"; onConfirmed: Saturn.ask("apps", "update", { source: group.modelData.id, confirm: true }) }
                }
            }
        }
        Note { visible: page.groups.length === 0; Layout.margins: 14; text: page.loading ? "Lecture…" : "Ni apt ni Flatpak sur cet ordinateur." }
    }

    RowLayout {
        Title { Layout.fillWidth: true; text: "Installées" }
        TextInputField { id: query; Layout.preferredWidth: 220; implicitHeight: 30; placeholderText: "Rechercher"; font.family: Theme.displayFont }
    }
    Card {
        visible: page.plan !== null
        padding: 14
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 8
            Text { Layout.fillWidth: true; text: page.plan ? "Désinstaller " + page.plan.name + " ?" : ""; textFormat: Text.PlainText; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 600 }); font.pixelSize: 14 }
            Note { visible: page.plan !== null && page.plan.removed.length > 1; text: page.plan ? "Retirerait aussi : " + page.plan.removed.filter(n => n !== page.plan["package"]).slice(0, 30).join(", ") + (page.plan.removed.length > 31 ? "…" : "") : "" }
            Note { visible: page.plan !== null && page.plan.many; color: Theme.danger; text: page.plan ? page.plan.removed.length + " paquets seraient retirés : une partie du bureau en dépend sans doute." : "" }
            Note { visible: page.plan !== null && page.plan["protected"].length > 0; color: Theme.danger; text: page.plan ? "Refusé : " + page.plan["protected"].join(", ") + " est nécessaire au système." : "" }
            Text { Layout.fillWidth: true; text: page.plan ? page.plan.command : ""; textFormat: Text.PlainText; color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 12; elide: Text.ElideRight }
            RowLayout {
                spacing: 8
                ActionButton { compact: true; danger: true; visible: page.plan !== null && page.plan["protected"].length === 0; text: "Ouvrir dans le terminal"; onClicked: { Saturn.ask("apps", "uninstall", { id: page.plan.id, confirm: true }); page.plan = null } }
                ActionButton { compact: true; text: "Annuler"; onClicked: page.plan = null }
            }
        }
    }
    Card {
        C.ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(440, list.contentHeight)
            ListView {
                id: list
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: page.found
                delegate: Item {
                    id: app
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    height: 52
                    readonly property string image: modelData.gicon ? Saturn.appIcon(modelData.gicon) : ""
                    Rectangle { visible: app.index > 0; x: 16; width: parent.width - 32; height: 1; color: Theme.border }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 16
                        anchors.rightMargin: 12
                        spacing: 12
                        Item {
                            implicitWidth: 26; implicitHeight: 26
                            Image { anchors.fill: parent; visible: app.image.length > 0; sourceSize.width: 52; sourceSize.height: 52; source: app.image }
                            Icon { anchors.centerIn: parent; visible: app.image.length === 0; name: "app-window"; size: 18; tint: Theme.textMuted }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1
                            Text { Layout.fillWidth: true; text: app.modelData.name; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.text; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 500 }); font.pixelSize: 13 }
                            Text { Layout.fillWidth: true; text: [page.sourceNames[app.modelData.source], app.modelData["package"], app.modelData.version].filter(t => t).join("  ·  "); textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.textMuted; font.family: Theme.displayFont; font.variableAxes: ({ "wght": 450 }); font.pixelSize: 11 }
                        }
                        Text { text: page.bytes(app.modelData.size); color: Theme.textMuted; font.family: Theme.monoFont; font.pixelSize: 11 }
                        ActionButton { compact: true; visible: app.modelData.removable; text: "Désinstaller…"; onClicked: Saturn.ask("apps", "preview", { id: app.modelData.id }) }
                    }
                }
            }
        }
        Note { visible: page.found.length === 0; Layout.margins: 14; text: page.loading ? "Lecture…" : "Aucune application" }
    }
}
