// Captures d'écran demandées par saturnd : zone au choix, fenêtre active ou écran.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {label} from './ui.js';

// Laisse l'îlot ou le menu finir de se fermer : ils ne doivent pas être sur l'image.
const SETTLE_MS = 320;
const MIN_SIZE = 4;

const wait = ms => new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
    resolve();
    return GLib.SOURCE_REMOVE;
}));

/** Rectangle tracé à la souris, sur tous les écrans. Échap ou un clic simple annule. */
export class AreaSelector {
    constructor() {
        this._promise = new Promise(resolve => {
            this._resolve = resolve;
        });
        const {width, height} = global.stage;
        const root = this._root = new St.Widget({style_class: 'saturn-capture', reactive: true, can_focus: true,
            layout_manager: new Clutter.FixedLayout(), x: 0, y: 0, width, height});
        // Quatre bandes sombres autour de la zone choisie.
        this._shades = [0, 1, 2, 3].map(() => new St.Widget({style_class: 'saturn-capture-shade'}));
        this._shades.forEach(shade => root.add_child(shade));
        this._frame = new St.Widget({style_class: 'saturn-capture-frame', visible: false});
        this._size = label('', 'saturn-capture-size');
        this._size.visible = false;
        root.add_child(this._frame);
        root.add_child(this._size);
        Main.layoutManager.addTopChrome(root);
        this._draw(0, 0, 0, 0);
        const grab = Main.pushModal(root, {actionMode: Shell.ActionMode.POPUP});
        if (grab.is_revoked?.()) {
            Main.popModal(grab);
            this._finish(null);
            return;
        }
        this._grab = grab;
        root.grab_key_focus();
        root.connect('key-press-event', (_actor, event) => {
            if (event.get_key_symbol() === Clutter.KEY_Escape)
                this._finish(null);
            return Clutter.EVENT_STOP;
        });
        root.connect('button-press-event', (_actor, event) => {
            if (event.get_button() !== Clutter.BUTTON_PRIMARY) {
                this._finish(null);
                return Clutter.EVENT_STOP;
            }
            this._start = event.get_coords();
            return Clutter.EVENT_STOP;
        });
        root.connect('motion-event', (_actor, event) => {
            if (this._start)
                this._update(event.get_coords());
            return Clutter.EVENT_STOP;
        });
        root.connect('button-release-event', (_actor, event) => {
            if (!this._start)
                return Clutter.EVENT_STOP;
            this._update(event.get_coords());
            const {w, h} = this._area;
            this._finish(w >= MIN_SIZE && h >= MIN_SIZE ? this._area : null);
            return Clutter.EVENT_STOP;
        });
    }

    select() {
        return this._promise;
    }

    _update([x, y]) {
        const [sx, sy] = this._start;
        const area = this._area = {x: Math.round(Math.min(sx, x)), y: Math.round(Math.min(sy, y)),
            w: Math.round(Math.abs(x - sx)), h: Math.round(Math.abs(y - sy))};
        this._draw(area.x, area.y, area.w, area.h);
        this._frame.visible = this._size.visible = area.w > 0 && area.h > 0;
        this._frame.set({x: area.x - 1, y: area.y - 1, width: area.w + 2, height: area.h + 2});
        this._size.text = `${area.w} × ${area.h}`;
        const below = area.y + area.h + 10;
        this._size.set_position(area.x, below + 30 < this._root.height ? below : Math.max(0, area.y - 34));
    }

    _draw(x, y, w, h) {
        const {width, height} = this._root;
        const [top, bottom, left, right] = this._shades;
        top.set({x: 0, y: 0, width, height: y});
        bottom.set({x: 0, y: y + h, width, height: height - y - h});
        left.set({x: 0, y, width: x, height: h});
        right.set({x: x + w, y, width: width - x - w, height: h});
    }

    _finish(area) {
        if (!this._root)
            return;
        if (this._grab)
            Main.popModal(this._grab);
        this._grab = null;
        this._root.destroy();
        this._root = null;
        this._resolve(area);
    }

    destroy() {
        this._finish(null);
    }
}

export class Capturer {
    constructor(core) {
        this._core = core;
        this._busy = false;
    }

    async run({mode, path, token, copy}) {
        const reply = (action, params) => this._core?.call('capture', action, {token, ...params}, true);
        reply('ack', {});
        if (this._busy) {
            reply('taken', {status: 'cancelled'});
            return;
        }
        this._busy = true;
        // La fenêtre active, avant que notre propre interface ne prenne le clavier.
        const focused = global.display.focus_window;
        let result = {status: 'cancelled'};
        try {
            this._core.emit('close-surfaces');
            await wait(SETTLE_MS);
            if (this._core)
                result = await this._take(mode, path, focused);
            if (result.status === 'ok' && copy)
                this._copy(path);
        } catch (error) {
            logError(error, 'Saturn : capture');
            result = {status: 'error', message: error.message};
        } finally {
            this._busy = false;
        }
        await reply('taken', result);
    }

    async _take(mode, path, focused) {
        let area = null;
        if (mode === 'area') {
            this._selector = new AreaSelector();
            area = await this._selector.select();
            this._selector = null;
            if (!area)
                return {status: 'cancelled'};
            await wait(60);  // le voile a quitté l'écran
        } else if (mode === 'window' && (!focused || focused.minimized)) {
            return {status: 'error', message: 'Aucune fenêtre active'};
        }
        const file = Gio.File.new_for_path(path);
        const stream = file.create(Gio.FileCreateFlags.PRIVATE, null);
        try {
            const shooter = new Shell.Screenshot();
            if (mode === 'area')
                await shooter.screenshot_area(area.x, area.y, area.w, area.h, stream);
            else if (mode === 'window')
                await shooter.screenshot_window(true, false, stream);
            else
                await shooter.screenshot(false, stream);
        } finally {
            stream.close(null);
        }
        return {status: 'ok'};
    }

    _copy(path) {
        const [, bytes] = GLib.file_get_contents(path);
        St.Clipboard.get_default().set_content(St.ClipboardType.CLIPBOARD, 'image/png', new GLib.Bytes(bytes));
    }

    destroy() {
        this._core = null;
        this._selector?.destroy();
        this._selector = null;
    }
}
