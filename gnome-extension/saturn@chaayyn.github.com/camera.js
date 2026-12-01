// Miroir : la caméra est capturée par un processus à part, qui écrit la dernière image
// dans un fichier en mémoire. Elle ne reste allumée que tant que cette page la réclame.

import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import GLib from 'gi://GLib';
import St from 'gi://St';

import {COLORS, button, column, label, row} from './ui.js';

const FRAME_MS = 33;
const KEEP_MS = 2000;
const WIDTH = 502;

export class CameraCard {
    constructor(core, {onBuilt = null} = {}) {
        this._core = core;
        this._onBuilt = onBuilt;
        this._timers = [];
        this._bytes = null;
        this._hint = label('', 'saturn-hint', {x_align: Clutter.ActorAlign.CENTER});
        this._hint.x_expand = true;
        this._image = new Clutter.Actor({width: WIDTH, height: Math.round(WIDTH * 9 / 16), visible: false});
        this._image.set_pivot_point(0.5, 0.5);
        this._view = new St.Widget({style_class: 'saturn-camera-view', x_expand: true,
            height: Math.round(WIDTH * 9 / 16), layout_manager: new Clutter.BinLayout()});
        this._hint.y_expand = true;
        this._view.add_child(this._hint);
        this._view.add_child(this._image);
        this._controls = row('saturn-buttons');
        this.actor = column('saturn-camera', this._view, this._controls);
        this.actor.connect('notify::mapped', () => this._watch());
        this.actor.connect('destroy', () => this._stop());
        this.update('camera');
    }

    update(id) {
        if (id && id !== 'camera')
            return;
        const state = this._core.state('camera');
        this._hint.text = state.error ? state.error : 'Ouverture de la caméra…';
        this._hint.visible = !state.ready;
        this._image.visible = Boolean(state.ready);
        this._image.scale_x = this._core.setting('camera', 'mirror') === false ? 1 : -1;
        if (!state.ready) {
            this._bytes = null;
        } else if (!this._bytes) {
            const height = Math.round(WIDTH * state.height / state.width);
            this._image.set_size(WIDTH, height);
            this._view.height = height;
            this._open(state);
            this._onBuilt?.();
        }
        const key = JSON.stringify([state.devices, state.device, state.error, this._image.scale_x]);
        if (key !== this._key) {
            this._key = key;
            this._buildControls(state);
        }
    }

    _buildControls(state) {
        this._controls.destroy_all_children();
        const add = (text, iconName, action) => this._controls.add_child(button({text, iconName, size: 13, color: COLORS.muted,
            expand: true}, action));
        add('Inverser', 'flip-vertical-2', () => this._core.setSetting('camera', 'mirror', this._image.scale_x > 0));
        const devices = state.devices ?? [];
        if (devices.length > 1) {
            const at = devices.findIndex(device => device.id === state.device);
            add(devices[Math.max(0, at)].label, 'camera', () => this._start({device: devices[(at + 1) % devices.length].id}));
        }
        if (state.error)
            add('Réessayer', 'reset', () => this._start({retry: true}));
    }

    _start(params = {}) {
        return this._core.update('camera', 'start', params);
    }

    /** Le fichier n'est projeté qu'une fois : son contenu change sous la même projection. */
    _open(state) {
        try {
            const bytes = GLib.MappedFile.new(state.path, false).get_bytes();
            if (bytes.get_size() !== state.width * state.height * 4)
                return;
            this._bytes = bytes;
            this._shape = [state.width, state.height];
            this._content = St.ImageContent.new_with_preferred_size(state.width, state.height);
            this._image.content = this._content;
        } catch {
            this._bytes = null;  // déjà éteinte
        }
    }

    _draw() {
        if (!this._bytes)
            return;
        const [width, height] = this._shape;
        this._content.set_bytes(global.stage.context.get_backend().get_cogl_context(), this._bytes,
            Cogl.PixelFormat.RGBA_8888_PRE, width, height, width * 4);
        this._image.queue_redraw();
    }

    _watch() {
        this._clear();
        if (!this.actor.mapped) {
            this._stop();
            return;
        }
        this._start();
        const every = (ms, action) => this._timers.push(GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            action();
            return GLib.SOURCE_CONTINUE;
        }));
        every(KEEP_MS, () => this._start());
        every(FRAME_MS, () => this._draw());
        this._on = true;
    }

    _clear() {
        this._timers.forEach(id => GLib.source_remove(id));
        this._timers = [];
    }

    _stop() {
        this._clear();
        this._bytes = null;
        if (this._on) {
            this._on = false;
            this._core.call('camera', 'stop', {}, true);
        }
    }
}
