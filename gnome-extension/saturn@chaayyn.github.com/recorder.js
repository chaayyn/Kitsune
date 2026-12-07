// Enregistrement d'écran sous GNOME : l'image par le service d'enregistrement du Shell
// (org.gnome.Shell.Screencast), le son par le démon. Un voyant rouge dans la barre du haut
// montre la durée ; un clic arrête.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {AreaSelector} from './capture.js';
import {duration, label, row} from './ui.js';

const MODULE = 'recorder';
const SERVICE = 'org.gnome.Shell.Screencast';
const PATH = '/org/gnome/Shell/Screencast';
const XML = `<node><interface name="${SERVICE}">
  <method name="Screencast"><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/>
    <arg type="b" direction="out"/><arg type="s" direction="out"/></method>
  <method name="ScreencastArea"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="i" direction="in"/>
    <arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/>
    <arg type="b" direction="out"/><arg type="s" direction="out"/></method>
  <method name="StopScreencast"><arg type="b" direction="out"/></method>
</interface></node>`;

export class Recorder {
    constructor(core) {
        this._core = core;
        this._indicator = null;
        this._tick = 0;
        core.connectObject(
            'module-event', (_core, id, event, data) => id === MODULE && this._onEvent(event, data),
            'changed', (_core, id) => id === MODULE && this._sync(), this);
    }

    _onEvent(event, data) {
        if (event === 'record-request')
            this._start(data).catch(error => this._reply('started', {error: error.message}));
        else if (event === 'stop-request')
            this._stop().catch(error => logError(error, 'Saturn : arrêt de l\'enregistrement'));
        else if (event === 'changed')
            this._sync(data);
    }

    _reply(action, params) {
        return this._core.call(MODULE, action, params, true);
    }

    _call(method, params) {
        return new Promise((resolve, reject) => {
            Gio.DBus.session.call(SERVICE, PATH, SERVICE, method, params, null, Gio.DBusCallFlags.NONE, 15000, null,
                (connection, result) => {
                    try {
                        resolve(connection.call_finish(result).deepUnpack());
                    } catch (error) {
                        reject(error);
                    }
                });
        });
    }

    async _start({mode, path, cursor, framerate}) {
        // Un dictionnaire de variantes, pas une variante : il est emballé avec le reste de l'appel.
        const options = {
            'draw-cursor': new GLib.Variant('b', Boolean(cursor)),
            'framerate': new GLib.Variant('i', Number(framerate) || 30),
        };
        let answer;
        if (mode === 'area') {
            this._selector = new AreaSelector();
            const area = await this._selector.select();
            this._selector = null;
            if (!area || area.w < 8 || area.h < 8) {
                await this._reply('started', {cancelled: true});
                return;
            }
            // Le Shell exige des dimensions paires pour l'encodeur.
            answer = await this._call('ScreencastArea', new GLib.Variant('(iiiisa{sv})',
                [area.x, area.y, area.w - area.w % 2, area.h - area.h % 2, path, options]));
        } else {
            answer = await this._call('Screencast', new GLib.Variant('(sa{sv})', [path, options]));
        }
        const [success, used] = answer;
        await this._reply('started', success ? {path: used} : {error: 'Le Shell a refusé l\'enregistrement'});
    }

    async _stop() {
        try {
            await this._call('StopScreencast', null);
        } finally {
            await this._reply('stopped', {});
        }
    }

    // -- voyant ------------------------------------------------------------------------------

    _sync(data = null) {
        const state = data ?? this._core.state(MODULE);
        const recording = Boolean(state?.recording);
        if (recording && !this._indicator)
            this._show(state.since);
        else if (!recording && this._indicator)
            this._hide();
    }

    _show(since) {
        this._time = label('00:00', 'saturn-recording-time');
        const dot = new St.Widget({style_class: 'saturn-recording-dot', y_align: Clutter.ActorAlign.CENTER});
        this._indicator = new St.Button({style_class: 'saturn-recording', can_focus: true, track_hover: true,
            accessible_name: 'Arrêter l\'enregistrement', y_align: Clutter.ActorAlign.CENTER, child: row('saturn-recording-box', dot, this._time)});
        this._indicator.connect('clicked', () => this._core.call(MODULE, 'finish'));
        Main.panel._rightBox.insert_child_at_index(this._indicator, 0);
        const start = since > 0 ? since : Date.now() / 1000;
        // Une seconde, seulement pendant l'enregistrement.
        this._tick = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 1, () => {
            this._time.text = duration(Date.now() / 1000 - start);
            return GLib.SOURCE_CONTINUE;
        });
    }

    _hide() {
        if (this._tick)
            GLib.source_remove(this._tick);
        this._tick = 0;
        this._indicator?.destroy();
        this._indicator = null;
    }

    destroy() {
        this._selector?.destroy();
        this._hide();
        this._core.disconnectObject(this);
    }
}
