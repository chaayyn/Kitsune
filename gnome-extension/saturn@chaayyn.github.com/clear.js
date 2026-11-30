// Vidage automatique sous GNOME : signale les copies au démon (jamais leur contenu)
// et vide le presse-papiers à sa demande.

import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

export const MODULE_ID = 'clipboard_clear';

export class ClipboardClearer {
    /** @param {() => object} getClient renvoie le DaemonClient */
    constructor(getClient) {
        this._getClient = getClient;
        this._changedId = 0;
        this._onLock = true;
        this._clearing = false;
    }

    setActive(active) {
        const selection = global.display.get_selection();
        if (active && !this._changedId) {
            this._changedId = selection.connect('owner-changed', (_s, type, source) => {
                if (type === Meta.SelectionType.SELECTION_CLIPBOARD && source && !this._clearing)
                    this._call('touched');
            });
            this._call('hello');
            this._load();
        } else if (!active && this._changedId) {
            selection.disconnect(this._changedId);
            this._changedId = 0;
        }
    }

    async _load() {
        try {
            const settings = await this._getClient().getSettings(MODULE_ID);
            this._onLock = settings.on_lock;
        } catch (error) {
            logError(error, 'Saturn : réglages du vidage automatique');
        }
    }

    settingChanged(key, value) {
        if (key === 'on_lock')
            this._onLock = value;
    }

    clear(reason = 'daemon') {
        this._clearing = true;
        St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, '');
        this._clearing = false;
        this._call('cleared', {reason: new GLib.Variant('s', reason)});
    }

    _call(action, params = {}) {
        this._getClient()?.callAction(MODULE_ID, action, params)
            .catch(error => logError(error, `Saturn : vidage automatique (${action})`));
    }

    // GNOME désactive les extensions en verrouillant : c'est la dernière occasion de vider.
    destroy() {
        if (this._changedId && this._onLock && Main.sessionMode.isLocked)
            this.clear('lock');
        this.setActive(false);
    }
}
