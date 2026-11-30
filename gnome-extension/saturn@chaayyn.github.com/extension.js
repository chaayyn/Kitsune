// Extension GNOME Shell de Saturn.
//
// Remplace l'icône de la zone de notification (qui exige l'extension
// AppIndicator) par un vrai bouton de la barre du haut, avec un menu ancré.
// Le nom org.saturn.Shell signale sa présence à l'interface Qt, qui masque
// alors sa propre icône.

import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Core} from './core.js';
import {Island} from './island.js';
import {SaturnIndicator} from './menu.js';
import {setIconRoot} from './ui.js';

const SHELL_BUS_NAME = 'org.saturn.Shell';

export default class SaturnExtension extends Extension {
    enable() {
        setIconRoot(`${this.path}/icons/ui`);
        this._core = new Core();
        this._indicator = new SaturnIndicator(this, this._core);
        this._island = new Island(this._core);
        Main.panel.addToStatusArea(this.uuid, this._indicator);
        this._nameId = Gio.bus_own_name(Gio.BusType.SESSION, SHELL_BUS_NAME,
            Gio.BusNameOwnerFlags.NONE, null, null, null);

        // Raccourcis (modifiables dans le schéma GSettings de l'extension).
        this._settings = this.getSettings();
        this._keys = {
            'clipboard-history': () => this._core.open('clipboard'),
            'scratchpad': () => this._core.open('scratchpad'),
            'color-picker': () => this._core.pickColor(),
            'island': () => this._island.toggle(),
            'next-output': () => this._core.call('audio', 'next_output'),
            'paste-plain': () => this._core.pastePlain(),
        };
        for (const [key, run] of Object.entries(this._keys)) {
            Main.wm.addKeybinding(key, this._settings, Meta.KeyBindingFlags.NONE,
                Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW, run);
        }
    }

    disable() {
        Object.keys(this._keys).forEach(key => Main.wm.removeKeybinding(key));
        this._settings = null;
        if (this._nameId) {
            Gio.bus_unown_name(this._nameId);
            this._nameId = 0;
        }
        this._island?.destroy();
        this._island = null;
        this._indicator?.destroy();
        this._indicator = null;
        this._core?.destroy();
        this._core = null;
    }
}
