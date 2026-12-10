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

import {EXTENSION_FOLDER, LOADED_BUILD} from './build.js';
import {CommandBar} from './commandbar.js';
import {DimOverlays} from './displays.js';
import {RadialMenu} from './radial.js';
import {SuperTap} from './keyboard.js';
import {ShortcutSync} from './shortcuts.js';
import {Core} from './core.js';
import {CloseGuard, DockWatcher, QuitOnClose} from './dock.js';
import {PinKeeper, ShelfEdge} from './shelf.js';
import {Recorder} from './recorder.js';
import {Island} from './island.js';
import {SaturnIndicator} from './menu.js';
import {WindowSwitcher} from './switcher.js';
import {setIconRoot} from './ui.js';
import {WindowPlacer, targetWindow} from './windows.js';

const WINDOW_KEYS = ['left', 'right', 'maximize', 'center', 'top-left', 'top-right', 'bottom-left', 'bottom-right',
    'third-left', 'third-center', 'third-right'];
const SHELL_BUS_NAME = 'org.saturn.Shell';
const SHELL_XML = `<node><interface name="org.saturn.Shell1">
  <method name="OpenIsland"><arg type="s" name="page" direction="in"/></method>
  <method name="SuspendShortcuts"><arg type="b" name="suspend" direction="in"/></method>
  <property name="BuildId" type="s" access="read"/>
  <property name="Folder" type="s" access="read"/>
</interface></node>`;

export default class SaturnExtension extends Extension {
    enable() {
        setIconRoot(`${this.path}/icons/ui`);
        this._core = new Core();
        this._indicator = new SaturnIndicator(this, this._core);
        this._island = new Island(this._core);
        this._command = new CommandBar(this._core, item => this._island.runDetached(item));
        this._radial = new RadialMenu(this._core, item => this._island.runDetached(item));
        this._switcher = new WindowSwitcher(this._core);
        this._placer = new WindowPlacer(this._core);
        this._core.connectObject('place-window', (_core, id) => this._placeWindow(id), this);
        Main.panel.addToStatusArea(this.uuid, this._indicator);
        // Pour l'interface Qt : elle ne peut pas ouvrir l'îlot du Shell elle-même.
        this._exported = Gio.DBusExportedObject.wrapJSObject(SHELL_XML, {
            OpenIsland: page => this._island.openAt(page),
            SuspendShortcuts: on => this._shortcuts?.suspend(on),
            BuildId: LOADED_BUILD,
            Folder: EXTENSION_FOLDER,
        });
        this._exported.export(Gio.DBus.session, '/org/saturn/Shell');
        this._nameId = Gio.bus_own_name(Gio.BusType.SESSION, SHELL_BUS_NAME,
            Gio.BusNameOwnerFlags.NONE, null, null, null);

        // Raccourcis (modifiables dans le schéma GSettings de l'extension).
        this._settings = this.getSettings();
        this._keys = {
            'clipboard-history': () => this._core.open('clipboard'),
            'scratchpad': () => this._core.open('scratchpad'),
            'shelf': () => this._core.open('shelf'),
            'color-picker': () => this._core.pickColor(),
            'island': () => this._island.toggle(),
            'capture-area': () => this._core.call('capture', 'area'),
            'capture-text': () => this._core.call('capture', 'text'),
            'capture-window': () => this._core.call('capture', 'window'),
            'capture-screen': () => this._core.call('capture', 'screen'),
            'record-area': () => this._core.call('recorder', 'area'),
            'keep-awake': () => this._core.call('keep_awake', 'toggle'),
            'cleaning': () => this._core.startCleaning(),
            'window-switcher': () => this._switcher.toggle(),
            'window-restore': () => this._placer.restore(),
            'window-next-monitor': () => this._placer.nextMonitor(),
            ...Object.fromEntries(WINDOW_KEYS.map(id => [`window-${id}`, () => this._placer.shortcut(id)])),
            'command-bar': () => this._command.toggle(),
            'next-output': () => this._core.call('audio', 'next_output'),
            'paste-plain': () => this._core.pastePlain(),
            'paste-image': () => this._core.call('paste_plain', 'save_image'),
            'record-screen': () => this._core.call('recorder', 'toggle'),
            'radial': () => this._radial.toggle(),
        };
        Object.keys(this._keys).forEach(key => this._bindKey(key));
        this._shortcuts = new ShortcutSync(this._core, this._settings,
            key => this._bindKey(key), key => Main.wm.removeKeybinding(key));
        this._dock = new DockWatcher(this._core, this._placer);
        this._guard = new CloseGuard(this._core, this._settings);
        this._quitter = new QuitOnClose(this._core);
        this._shelfEdge = new ShelfEdge(this._core);
        this._pins = new PinKeeper();
        this._recorder = new Recorder(this._core);
        this._dim = new DimOverlays(this._core);
        this._superTap = new SuperTap(this._core, {
            apps: () => (Main.overview.visible ? Main.overview.hide() : Main.overview.showApps()),
            command: () => this._command.toggle(),
            island: () => this._island.toggle(),
            radial: () => this._radial.toggle(),
            none: () => {},
        });
    }

    _bindKey(key) {
        Main.wm.addKeybinding(key, this._settings, Meta.KeyBindingFlags.NONE,
            Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW, this._keys[key]);
    }

    /** Depuis le menu ou l'îlot : ils se ferment d'abord, la fenêtre reprend le clavier. */
    _placeWindow(id) {
        const window = targetWindow();
        this._core.emit('close-surfaces');
        if (id === 'restore')
            this._placer.restore(window);
        else
            this._placer.apply(id, window);
    }

    disable() {
        for (const part of ['_shortcuts', '_superTap', '_dock', '_guard', '_quitter', '_shelfEdge', '_pins', '_recorder', '_dim']) {
            this[part]?.destroy();
            this[part] = null;
        }
        Object.keys(this._keys).forEach(key => Main.wm.removeKeybinding(key));
        this._settings = null;
        if (this._nameId) {
            Gio.bus_unown_name(this._nameId);
            this._nameId = 0;
        }
        this._exported?.unexport();
        this._exported = null;
        this._core?.disconnectObject(this);
        this._switcher?.destroy();
        this._switcher = null;
        this._placer?.destroy();
        this._placer = null;
        this._command?.destroy();
        this._command = null;
        this._radial?.destroy();
        this._radial = null;
        this._island?.destroy();
        this._island = null;
        this._indicator?.destroy();
        this._indicator = null;
        this._core?.destroy();
        this._core = null;
    }
}
