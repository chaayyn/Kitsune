// Appui seul sur Super : l'action choisie dans Saturn à la place de la vue d'ensemble.
// Les gestionnaires du Shell pour ce signal sont mis en pause, jamais retirés, et reprennent dès que
// l'action redevient « Vue d'ensemble », que Saturn s'arrête ou que l'extension est désactivée.
// Si une autre extension écoute aussi ce signal, Saturn n'y touche pas et le signale dans les Réglages.

import Gio from 'gi://Gio';
import GObject from 'gi://GObject';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const MODULE = 'keyboard';
const SIGNAL = {signalId: 'overlay-key'};
//: Module dont dépend chaque action ; s'il ne tourne pas, la vue d'ensemble garde l'appui.
const NEEDS = {command: 'command_bar', island: 'island', radial: 'radial'};

export class SuperTap {
    constructor(core, actions) {
        this._core = core;
        this._actions = actions;
        this._handler = 0;
        this._paused = 0;
        this._conflict = null;
        this._a11y = new Gio.Settings({schema_id: 'org.gnome.desktop.a11y.keyboard'});
        core.connectObject('changed', (_core, id) => (id === MODULE || id === '') && this._sync(), this);
        this._sync();
    }

    _wanted() {
        if (!this._core.running(MODULE))
            return null;
        const action = this._core.setting(MODULE, 'tap_action') ?? 'overview';
        if (action === 'overview' || !(action in this._actions))
            return null;
        const needs = NEEDS[action];
        return needs && !this._core.running(needs) ? null : action;
    }

    _sync() {
        const action = this._wanted();
        if (action && !this._handler)
            this._take();
        else if (!action && this._handler)
            this._release();
    }

    _take() {
        const count = GObject.signal_handlers_block_matched(global.display, SIGNAL);
        if (count > 1) {
            // Le Shell plus quelqu'un d'autre : on laisse tout comme avant.
            GObject.signal_handlers_unblock_matched(global.display, SIGNAL);
            this._report(true);
            return;
        }
        this._paused = count;
        this._handler = global.display.connect('overlay-key', () => this._run());
        this._report(false);
    }

    _release() {
        if (this._handler)
            global.display.disconnect(this._handler);
        this._handler = 0;
        if (this._paused)
            GObject.signal_handlers_unblock_matched(global.display, SIGNAL);
        this._paused = 0;
    }

    _run() {
        // Comme le Shell : avec les touches rémanentes, Super seul sert à les verrouiller.
        if (this._a11y.get_boolean('stickykeys-enable'))
            return;
        const action = this._wanted();
        if (action)
            this._actions[action]();
        else
            Main.overview.toggle();
    }

    _report(conflict) {
        if (conflict === this._conflict)
            return;
        this._conflict = conflict;
        this._core.call(MODULE, 'environment', {tap_conflict: conflict}, true);
    }

    destroy() {
        this._core.disconnectObject(this);
        this._release();
    }
}
