// Placer les fenêtres : raccourcis, menu et aimantation aux bords.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {LAYOUTS, next, place, snapZone} from './layouts.js';
import {EASE, button, column, label, row} from './ui.js';

const MODULE = 'windows';
const POLL_MS = 40;
const SETTLE_MS = 60;
const MOVES = new Set([Meta.GrabOp.MOVING, Meta.GrabOp.KEYBOARD_MOVING]);
// Drapeaux « sans contrainte » (0x400) et « inconnu » (0x200) : GNOME 50 ne les nomme pas tous.
const GRAB_FLAGS = (Meta.GrabOp.WINDOW_FLAG_UNCONSTRAINED ?? 0x400) | (Meta.GrabOp.WINDOW_FLAG_UNKNOWN ?? 0x200);
const KEY_MASKS = {none: 0, ctrl: Clutter.ModifierType.CONTROL_MASK, shift: Clutter.ModifierType.SHIFT_MASK,
    super: Clutter.ModifierType.MOD4_MASK | Clutter.ModifierType.SUPER_MASK};

/** Fenêtre à placer : l'active, sinon la dernière utilisée de cet espace de travail. */
export function targetWindow() {
    const focused = global.display.focus_window;
    if (focused && focused.window_type === Meta.WindowType.NORMAL)
        return focused;
    return global.display.get_tab_list(Meta.TabList.NORMAL, global.workspace_manager.get_active_workspace())[0] ?? null;
}

export class WindowPlacer {
    constructor(core) {
        this._core = core;
        this._last = new WeakMap();
        this._before = new WeakMap();
        this._poll = 0;
        this._settle = 0;
        this._preview = null;
        global.display.connectObject(
            'grab-op-begin', (_display, window, op) => this._onGrab(window, op),
            'grab-op-end', (_display, window, op) => this._onRelease(window, op), this);
    }

    get _gap() {
        return Number(this._core.setting(MODULE, 'gap') ?? 8);
    }

    /** Raccourci : le répéter change de taille. */
    shortcut(id) {
        const window = targetWindow();
        if (!window || !this._core.running(MODULE))
            return;
        const last = this._core.setting(MODULE, 'cycle') === false ? null : this._last.get(window);
        this.apply(next(id, last), window);
    }

    apply(id, window = targetWindow()) {
        if (!window || !LAYOUTS[id] || !this._core.running(MODULE))
            return;
        // Agrandie, une fenêtre se dit immobile : c'est en la réduisant qu'on le saura.
        const free = !window.get_maximize_flags() && !window.is_fullscreen();
        if (free && (!window.allows_move() || (id !== 'center' && !window.allows_resize())))
            return;
        if (!this._before.has(window))
            this._before.set(window, window.get_frame_rect());
        this._last.set(window, id);
        if (id === 'maximize') {
            window.maximize();
            return;
        }
        this._unmaximize(window);
        const area = window.get_work_area_current_monitor();
        let rect = place(area, LAYOUTS[id].rect, this._gap);
        if (id === 'center') {
            // Centrer garde la taille.
            const frame = window.get_frame_rect();
            const width = Math.min(frame.width, area.width);
            const height = Math.min(frame.height, area.height);
            rect = {x: Math.round(area.x + (area.width - width) / 2), y: Math.round(area.y + (area.height - height) / 2), width, height};
        }
        window.move_resize_frame(true, rect.x, rect.y, rect.width, rect.height);
    }

    restore(window = targetWindow()) {
        const before = window ? this._before.get(window) : null;
        if (!before)
            return;
        this._unmaximize(window);
        window.move_resize_frame(true, before.x, before.y, before.width, before.height);
        this._before.delete(window);
        this._last.delete(window);
    }

    nextMonitor(window = targetWindow()) {
        const count = global.display.get_n_monitors();
        if (!window || count < 2 || !this._core.running(MODULE))
            return;
        window.move_to_monitor((window.get_monitor() + 1) % count);
        const last = this._last.get(window);
        if (last && last !== 'maximize')
            this.apply(last, window);
    }

    _unmaximize(window) {
        if (window.is_fullscreen())
            window.unmake_fullscreen();
        if (window.get_maximize_flags())
            window.unmaximize();
    }

    // -- aimantation -------------------------------------------------------------------------

    _onGrab(window, op) {
        this._stop();
        // Une fenêtre reprise à la souris n'est plus « à gauche » ni « au tiers ».
        if (window && MOVES.has(op & ~GRAB_FLAGS))
            this._last.delete(window);
        if (!window || (op & ~GRAB_FLAGS) !== Meta.GrabOp.MOVING ||
            !this._core.running(MODULE) || this._core.setting(MODULE, 'drag') !== true || !window.allows_resize())
            return;
        this._poll = GLib.timeout_add(GLib.PRIORITY_DEFAULT, POLL_MS, () => {
            this._track(window);
            return GLib.SOURCE_CONTINUE;
        });
    }

    _track() {
        const [px, py, mods] = global.get_pointer();
        const monitor = Main.layoutManager.monitors.find(each => px >= each.x && py >= each.y &&
            px < each.x + each.width && py < each.y + each.height);
        // Avec une touche à maintenir : la zone de l'écran sous le pointeur, et seulement touche enfoncée.
        const key = KEY_MASKS[this._core.setting(MODULE, 'drag_key') ?? 'none'];
        let zone = null;
        if (monitor && !key)
            zone = snapZone(monitor, px, py);
        else if (monitor && (mods & key))
            zone = snapZone(monitor, px, py, {edge: monitor.width / 3, corner: monitor.height / 3, top: monitor.height / 4});
        if (zone === this._zone)
            return;
        this._zone = zone;
        if (!zone) {
            this._hidePreview();
            return;
        }
        const area = Main.layoutManager.getWorkAreaForMonitor(monitor.index);
        const rect = place(area, LAYOUTS[zone].rect, zone === 'maximize' ? 0 : this._gap);
        if (!this._preview) {
            this._preview = new St.Widget({style_class: 'saturn-snap-preview', opacity: 0});
            this._preview.set({x: px, y: py, width: 1, height: 1});
            global.window_group.add_child(this._preview);
        }
        this._preview.ease({...rect, opacity: 255, duration: 220, mode: EASE});
    }

    _onRelease(window, _op) {
        const zone = this._zone;
        this._stop();
        // Le Shell termine d'abord son déplacement, qui l'emporterait sur le nôtre.
        if (zone && window) {
            this._settle = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SETTLE_MS, () => {
                this._settle = 0;
                if (window.get_compositor_private())
                    this.apply(zone, window);
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    _hidePreview() {
        const preview = this._preview;
        this._preview = null;
        preview?.ease({opacity: 0, duration: 160, mode: EASE, onStopped: () => preview.destroy()});
    }

    _stop() {
        if (this._poll)
            GLib.source_remove(this._poll);
        this._poll = 0;
        this._zone = null;
        this._hidePreview();
    }

    destroy() {
        global.display.disconnectObject(this);
        if (this._poll)
            GLib.source_remove(this._poll);
        this._poll = 0;
        if (this._settle)
            GLib.source_remove(this._settle);
        this._settle = 0;
        this._preview?.destroy();
        this._preview = null;
    }
}

const GRID = [
    ['left', 'right', 'top', 'bottom'],
    ['top-left', 'top-right', 'bottom-left', 'bottom-right'],
    ['third-left', 'third-center', 'third-right', 'two-thirds-left'],
    ['two-thirds-right', 'center', 'maximize', 'restore'],
];

/** Petit écran avec la place occupée, pour le menu et l'îlot. */
function miniature(id) {
    const [width, height] = [40, 25];
    const screen = new St.Widget({style_class: 'saturn-mini', width, height});
    const [x, y, w, h] = id === 'restore' ? [0.3, 0.25, 0.4, 0.5] : LAYOUTS[id].rect;
    screen.add_child(new St.Widget({style_class: id === 'restore' ? 'saturn-mini-empty' : 'saturn-mini-fill',
        x: Math.round(2 + x * (width - 4)), y: Math.round(2 + y * (height - 4)),
        width: Math.round(w * (width - 4)), height: Math.round(h * (height - 4))}));
    return screen;
}

export class WindowsCard {
    constructor(core) {
        this._core = core;
        this._name = label('', 'saturn-hint', {x_expand: true});
        const grid = column('saturn-mini-rows');
        for (const ids of GRID) {
            const line = row('saturn-mini-row');
            line.layout_manager.homogeneous = true;
            for (const id of ids) {
                const actor = new St.Button({style_class: 'saturn-mini-button', can_focus: true, track_hover: true, x_expand: true,
                    accessible_name: id === 'restore' ? 'Remettre en place' : LAYOUTS[id].label,
                    child: new St.Bin({child: miniature(id), x_align: 2, y_align: 2})});
                actor.connect('clicked', () => core.emit('place-window', id));
                actor.connect('notify::hover', () => {
                    this._name.text = actor.hover ? actor.accessible_name : this._window;
                });
                line.add_child(actor);
            }
            grid.add_child(line);
        }
        this.actor = column('saturn-windows', this._name, grid,
            button({text: 'Sélecteur de fenêtres', iconName: 'layout-grid', size: 13, expand: true}, () => core.emit('open-switcher')));
        this._window = targetWindow()?.get_title() ?? 'Aucune fenêtre';
        this._name.text = this._window;
    }

    update() {}
}

export class WindowsSection {
    constructor(core) {
        this.actor = column('saturn-card', new WindowsCard(core).actor);
    }
}
