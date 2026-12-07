import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls.Basic as C

// Éditeur de capture : flèches, cadres, texte, flou, masques, recadrage ; puis copier, enregistrer, épingler.
Window {
    id: win
    property string path: ""
    property var ops: []
    property var crop: null
    property var draft: null
    property string tool: "arrow"
    property color ink: "#FF5F52"
    property string rendered: ""
    property string message: ""
    readonly property real ratio: preview.paintedWidth > 0 && preview.sourceSize.width > 0 ? preview.paintedWidth / preview.sourceSize.width : 1
    readonly property var tools: [["arrow", "arrow-up-right", "Flèche"], ["rect", "square", "Cadre"], ["text", "type", "Texte"],
                                  ["blur", "scan", "Flou"], ["hide", "eye-off", "Masque"], ["crop", "crop", "Recadrer"]]

    width: 1040
    height: 720
    minimumWidth: 640
    minimumHeight: 420
    title: "Saturn — Éditeur de capture"
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.Window

    function open(argument) {
        path = argument
        ops = []
        crop = null
        draft = null
        message = ""
        refresh()
        show()
        raise()
        requestActivate()
    }
    function refresh() { rendered = path ? Saturn.renderEdit(path, JSON.stringify(ops), "") : "" }
    function push(op) { ops = ops.concat([op]); refresh() }
    function undo() {
        if (crop !== null && (ops.length === 0 || win.lastWasCrop)) { crop = null; win.lastWasCrop = false; return }
        if (ops.length) { ops = ops.slice(0, -1); refresh() }
    }
    property bool lastWasCrop: false
    // Pointeur → pixels de l'image.
    function toImage(x, y) {
        const ox = (preview.width - preview.paintedWidth) / 2, oy = (preview.height - preview.paintedHeight) / 2
        return { x: Math.max(0, Math.min(preview.sourceSize.width, (x - ox) / ratio)),
                 y: Math.max(0, Math.min(preview.sourceSize.height, (y - oy) / ratio)) }
    }
    function finish(mode) {
        const result = Saturn.exportEdit(path, JSON.stringify(ops), crop ? JSON.stringify(crop) : "", mode)
        message = !result ? "Image illisible" : mode === "copy" ? "Image copiée" : mode === "pin" ? "Épinglée à l'écran" : "Enregistrée : " + result.split("/").pop()
        if (mode === "pin") win.close()
    }

    Shortcut { sequences: ["Escape", StandardKey.Close]; onActivated: textInput.visible ? textInput.visible = false : win.close() }
    Shortcut { sequences: [StandardKey.Undo]; onActivated: win.undo() }
    Shortcut { sequences: [StandardKey.Copy]; onActivated: win.finish("copy") }
    Shortcut { sequences: [StandardKey.Save]; onActivated: win.finish("save") }
    Shortcut { sequence: "Ctrl+P"; onActivated: win.finish("pin") }

    Rectangle {
        anchors.fill: parent
        radius: 16
        color: Theme.background
        border.width: 1
        border.color: Theme.border

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Item { implicitWidth: 6 }
                Repeater {
                    model: win.tools
                    delegate: Chip { required property var modelData; Layout.fillWidth: false; icon: modelData[1]; text: modelData[2]; checked: win.tool === modelData[0]; onClicked: win.tool = modelData[0] }
                }
                Item { implicitWidth: 10 }
                Repeater {
                    model: ["#FF5F52", "#3478F6", "#FFD23F", "#FFFFFF"]
                    delegate: Rectangle {
                        required property string modelData
                        implicitWidth: 20; implicitHeight: 20; radius: 10
                        color: modelData
                        border.width: win.ink.toString().toUpperCase() === modelData.toUpperCase() ? 2 : 1
                        border.color: border.width === 2 ? "#FFFFFF" : Qt.rgba(1, 1, 1, 0.25)
                        TapHandler { onTapped: win.ink = parent.modelData }
                    }
                }
                Item { Layout.fillWidth: true
                       DragHandler { target: null; onActiveChanged: if (active) win.startSystemMove() } }
                IconButton { icon: "undo"; label: "Annuler"; onClicked: win.undo() }
                IconButton { icon: "x"; label: "Fermer"; onClicked: win.close() }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: 12
                color: "#0A0B0D"
                clip: true

                Image {
                    id: preview
                    anchors.fill: parent
                    anchors.margins: 10
                    fillMode: Image.PreserveAspectFit
                    source: win.rendered
                    smooth: true
                    cache: false
                }

                // Brouillon et recadrage, par-dessus l'aperçu.
                Canvas {
                    id: overlay
                    anchors.fill: preview
                    property var draft: win.draft
                    property var crop: win.crop
                    onDraftChanged: requestPaint()
                    onCropChanged: requestPaint()
                    onPaint: {
                        const ctx = getContext("2d")
                        ctx.reset()
                        const ox = (width - preview.paintedWidth) / 2, oy = (height - preview.paintedHeight) / 2, r = win.ratio
                        const box = (o) => [ox + Math.min(o.x, o.x + o.w) * r, oy + Math.min(o.y, o.y + o.h) * r, Math.abs(o.w) * r, Math.abs(o.h) * r]
                        if (win.crop) {
                            const [x, y, w, h] = box(win.crop)
                            ctx.fillStyle = "rgba(0,0,0,0.55)"
                            ctx.fillRect(ox, oy, preview.paintedWidth, y - oy)
                            ctx.fillRect(ox, y + h, preview.paintedWidth, oy + preview.paintedHeight - y - h)
                            ctx.fillRect(ox, y, x - ox, h)
                            ctx.fillRect(x + w, y, ox + preview.paintedWidth - x - w, h)
                            ctx.strokeStyle = "#FFFFFF"; ctx.lineWidth = 1.5; ctx.strokeRect(x, y, w, h)
                        }
                        const d = win.draft
                        if (!d) return
                        ctx.strokeStyle = d.color || "#FFFFFF"; ctx.fillStyle = "rgba(255,255,255,0.18)"; ctx.lineWidth = 3
                        if (d.type === "arrow") {
                            ctx.beginPath(); ctx.moveTo(ox + d.x1 * r, oy + d.y1 * r); ctx.lineTo(ox + d.x2 * r, oy + d.y2 * r); ctx.stroke()
                        } else {
                            const [x, y, w, h] = box(d)
                            if (d.type !== "rect") ctx.fillRect(x, y, w, h)
                            ctx.setLineDash(d.type === "crop" ? [6, 4] : [])
                            ctx.strokeRect(x, y, w, h)
                        }
                    }
                }

                MouseArea {
                    anchors.fill: preview
                    cursorShape: win.tool === "text" ? Qt.IBeamCursor : Qt.CrossCursor
                    property var start: null
                    onPressed: (mouse) => {
                        start = win.toImage(mouse.x, mouse.y)
                        if (win.tool === "text") {
                            textInput.anchor = start
                            textInput.x = mouse.x + preview.x; textInput.y = mouse.y + preview.y - 18
                            textInput.text = ""; textInput.visible = true; textInput.forceActiveFocus()
                            start = null
                        }
                    }
                    onPositionChanged: (mouse) => {
                        if (!start) return
                        const p = win.toImage(mouse.x, mouse.y)
                        win.draft = win.tool === "arrow" ? { type: "arrow", x1: start.x, y1: start.y, x2: p.x, y2: p.y, color: win.ink.toString() }
                                                         : { type: win.tool, x: start.x, y: start.y, w: p.x - start.x, h: p.y - start.y, color: win.ink.toString() }
                    }
                    onReleased: {
                        const d = win.draft
                        win.draft = null
                        start = null
                        if (!d) return
                        const big = d.type === "arrow" ? Math.hypot(d.x2 - d.x1, d.y2 - d.y1) > 6 : Math.abs(d.w) > 4 && Math.abs(d.h) > 4
                        if (!big) return
                        if (d.type === "crop") { win.crop = d; win.lastWasCrop = true }
                        else { win.push(d); win.lastWasCrop = false }
                    }
                }

                C.TextField {
                    id: textInput
                    property var anchor: null
                    visible: false
                    width: 260
                    color: win.ink
                    font.family: Theme.displayFont
                    font.pixelSize: 18
                    placeholderText: "Texte, puis Entrée"
                    background: Rectangle { radius: 8; color: Qt.rgba(0, 0, 0, 0.7); border.color: Theme.borderStrong }
                    onAccepted: {
                        if (text.trim() && anchor) { win.push({ type: "text", x: anchor.x, y: anchor.y + 28, text: text, size: 28, color: win.ink.toString() }); win.lastWasCrop = false }
                        visible = false
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text { Layout.fillWidth: true; text: win.message || (win.ops.length + (win.ops.length > 1 ? " annotations" : " annotation") + (win.crop ? " · recadrée" : "")); elide: Text.ElideRight; color: Theme.textMuted; font.family: Theme.displayFont; font.pixelSize: 12 }
                ActionButton { compact: true; icon: "pin"; text: "Épingler"; onClicked: win.finish("pin") }
                ActionButton { compact: true; icon: "download"; text: "Enregistrer"; onClicked: win.finish("save") }
                ActionButton { compact: true; variant: "primary"; icon: "copy"; text: "Copier"; onClicked: win.finish("copy") }
            }
        }
    }
}
