// Raccourcis : la valeur choisie dans les Réglages de Saturn est recopiée dans la clé GSettings de
// l'extension ; GNOME suit la clé et change le raccourci aussitôt, sans reconnexion.
// Même table que saturn/shortcuts.py (vérifié par les tests).

import GLib from 'gi://GLib';

const WINDOW = ['left', 'right', 'maximize', 'center', 'top-left', 'top-right', 'bottom-left', 'bottom-right',
    'third-left', 'third-center', 'third-right', 'restore', 'next-monitor'];

/** Clé GSettings -> [module, réglage]. */
export const SHORTCUT_SETTINGS = {
    'island': ['island', 'shortcut'],
    'command-bar': ['command_bar', 'shortcut'],
    'clipboard-history': ['clipboard', 'shortcut'],
    'paste-plain': ['paste_plain', 'shortcut'],
    'paste-image': ['paste_plain', 'shortcut_image'],
    'scratchpad': ['scratchpad', 'shortcut'],
    'shelf': ['shelf', 'shortcut'],
    'color-picker': ['color_picker', 'shortcut'],
    'capture-area': ['capture', 'shortcut_area'],
    'capture-window': ['capture', 'shortcut_window'],
    'capture-screen': ['capture', 'shortcut_screen'],
    'capture-text': ['capture', 'shortcut_text'],
    'record-screen': ['recorder', 'shortcut'],
    'record-area': ['recorder', 'shortcut_area'],
    'next-output': ['audio', 'shortcut_next_output'],
    'keep-awake': ['keep_awake', 'shortcut'],
    'cleaning': ['cleaning', 'shortcut'],
    'radial': ['radial', 'shortcut'],
    'window-switcher': ['windows', 'shortcut_switcher'],
    ...Object.fromEntries(WINDOW.map(id => [`window-${id}`, ['windows', `shortcut_${id.replace('-', '_')}`]])),
};

const MODULES = [...new Set(Object.values(SHORTCUT_SETTINGS).map(([module]) => module))];
/** Pendant qu'on tape une nouvelle combinaison dans les Réglages, au plus ce délai. */
const SUSPEND_MAX_S = 30;

export class ShortcutSync {
    /**
     * @param {object} core
     * @param {Gio.Settings} settings - schéma de l'extension
     * @param {Function} bind - (clé) => pose le raccourci
     * @param {Function} unbind - (clé) => le retire
     */
    constructor(core, settings, bind, unbind) {
        this._core = core;
        this._settings = settings;
        this._bind = bind;
        this._unbind = unbind;
        this._suspendId = 0;
        this._reading = false;
        core.connectObject('changed', (_core, id) => this._onChanged(id), this);
        this._readAll();
    }

    /** Le démon vient d'arriver, ou un réglage a changé. */
    _onChanged(id) {
        if (!this._core.online)
            this._read = false;  // au retour du démon, on relit tout
        else if (id && MODULES.includes(id))
            this._apply(id, this._core.settings[id]);
        else if (!this._read && this._core.online)
            this._readAll();
    }

    async _readAll() {
        if (this._reading || !this._core.online)
            return;
        this._reading = true;
        try {
            for (const id of MODULES)
                this._apply(id, await this._core.readSettings(id));
            this._read = true;
        } catch (error) {
            logError(error, 'Saturn : raccourcis');
        } finally {
            this._reading = false;
        }
    }

    _apply(id, values) {
        if (!values || !this._settings)
            return;
        for (const [key, [module, setting]] of Object.entries(SHORTCUT_SETTINGS)) {
            if (module !== id || typeof values[setting] !== 'string')
                continue;
            const wanted = values[setting] ? [values[setting]] : [];
            if (JSON.stringify(this._settings.get_strv(key)) !== JSON.stringify(wanted))
                this._settings.set_strv(key, wanted);
        }
    }

    /** Les Réglages écoutent une combinaison : nos raccourcis ne doivent pas la prendre. */
    suspend(on) {
        if (this._suspendId) {
            GLib.source_remove(this._suspendId);
            this._suspendId = 0;
        }
        if (on && !this._suspended) {
            Object.keys(SHORTCUT_SETTINGS).forEach(key => this._unbind(key));
            this._suspended = true;
        } else if (!on && this._suspended) {
            Object.keys(SHORTCUT_SETTINGS).forEach(key => this._bind(key));
            this._suspended = false;
        }
        if (on) {
            this._suspendId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, SUSPEND_MAX_S, () => {
                this._suspendId = 0;
                this.suspend(false);
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    destroy() {
        if (this._suspendId)
            GLib.source_remove(this._suspendId);
        this._suspendId = 0;
        this._suspended = false;  // disable() retire tous les raccourcis lui-même
        this._core?.disconnectObject(this);
        this._core = null;
        this._settings = null;
    }
}
