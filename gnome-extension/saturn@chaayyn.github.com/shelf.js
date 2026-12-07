// L'étagère sous GNOME : elle apparaît quand on amène un objet glissé contre le bord droit de
// l'écran, se range contre ce bord au-dessus des fenêtres, et repart si rien n'y a été posé.

import GLib from 'gi://GLib';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {openWindow} from './daemon.js';

const MODULE = 'shelf';
const TITLE = 'Étagère';

/** La fenêtre Qt de l'étagère (Qt peut ajouter « — Saturn » au titre). */
function isShelf(window) {
    const app = `${window.get_wm_class() ?? ''} ${window.get_gtk_application_id?.() ?? ''}`.toLowerCase();
    return (window.get_title() ?? '').includes(TITLE) && app.includes('saturn');
}
const EDGE = 3;
const CLOSE_UNUSED_MS = 1500;

export class ShelfEdge {
    constructor(core) {
        this._core = core;
        this._dragging = false;
        this._opened = false;
        this._count = 0;
        this._closeId = 0;
        this._dnd = global.backend?.get_dnd?.() ?? null;
        this._dnd?.connectObject(
            'dnd-enter', () => this._begin(),
            'dnd-position-change', (_dnd, x, y) => this._moved(x, y),
            'dnd-leave', () => this._end(), this);
        global.display.connectObject('window-created', (_display, window) => this._placeWhenTitled(window), this);
    }

    get _wanted() {
        return this._core.running(MODULE) && this._core.setting(MODULE, 'show_on_drag') !== false;
    }

    _items() {
        return (this._core.state(MODULE).items ?? []).length;
    }

    _begin() {
        this._dragging = true;
        this._opened = false;
    }

    /** Seulement pendant un glisser-déposer : on vérifie le bord droit de l'écran sous le pointeur. */
    _moved(x, y) {
        if (!this._dragging || this._opened || !this._wanted)
            return;
        const monitor = Main.layoutManager.monitors.find(each => x >= each.x && x < each.x + each.width &&
            y >= each.y && y < each.y + each.height);
        if (!monitor || x < monitor.x + monitor.width - EDGE)
            return;
        this._opened = true;
        this._count = this._items();
        const existing = this._window();
        if (existing)
            this._place(existing);
        openWindow(MODULE, 'drag').catch(error => logError(error, 'Saturn : étagère'));
    }

    _end() {
        this._dragging = false;
        if (!this._opened)
            return;
        // Ouverte pour ce glisser et laissée vide : elle repart.
        this._clearClose();
        this._closeId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, CLOSE_UNUSED_MS, () => {
            this._closeId = 0;
            if (this._items() === this._count)
                this._window()?.delete(global.get_current_time());
            return GLib.SOURCE_REMOVE;
        });
    }

    _window() {
        return global.get_window_actors().map(actor => actor.meta_window).find(isShelf) ?? null;
    }

    _placeWhenTitled(window) {
        if (!this._opened)
            return;
        // Le titre et l'identifiant d'appli arrivent après la création, puis la première image.
        const check = () => {
            if (!isShelf(window))
                return;
            window.disconnectObject(this);
            const actor = window.get_compositor_private();
            if (actor && !actor.visible)
                actor.connectObject('first-frame', () => this._place(window), this);
            else
                this._place(window);
        };
        window.connectObject('notify::title', check, 'notify::wm-class', check, 'unmanaged', () => window.disconnectObject(this), this);
        check();
    }

    /** Contre le bord droit de l'écran sous le pointeur, au milieu, au-dessus des fenêtres. */
    _place(window) {
        const [px, py] = global.get_pointer();
        const monitor = Main.layoutManager.monitors.find(each => px >= each.x && px < each.x + each.width &&
            py >= each.y && py < each.y + each.height) ?? Main.layoutManager.primaryMonitor;
        const area = Main.layoutManager.getWorkAreaForMonitor(monitor.index);
        const frame = window.get_frame_rect();
        window.make_above();
        window.move_frame(true, area.x + area.width - frame.width - 12, Math.round(area.y + (area.height - frame.height) / 2));
    }

    _clearClose() {
        if (this._closeId) {
            GLib.source_remove(this._closeId);
            this._closeId = 0;
        }
    }

    destroy() {
        this._clearClose();
        this._dnd?.disconnectObject(this);
        global.display.disconnectObject(this);
    }
}

/** Les images épinglées par l'éditeur de capture : au-dessus des fenêtres, sur tous les espaces. */
export class PinKeeper {
    constructor() {
        global.display.connectObject('window-created', (_display, window) => this._watch(window), this);
    }

    _watch(window) {
        const check = () => {
            const app = `${window.get_wm_class() ?? ''}`.toLowerCase();
            if (!(window.get_title() ?? '').includes('Épingle') || !app.includes('saturn'))
                return;
            window.disconnectObject(this);
            window.make_above();
            window.stick();
        };
        window.connectObject('notify::title', check, 'notify::wm-class', check, 'unmanaged', () => window.disconnectObject(this), this);
        check();
    }

    destroy() {
        global.display.disconnectObject(this);
    }
}
