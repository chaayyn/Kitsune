// Cœur de l'extension : état des modules, évènements et actions de saturnd.
// Le menu et l'îlot ne font que lire cet état et appeler ces actions.

import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as Signals from 'resource:///org/gnome/shell/misc/signals.js';

import {Capturer} from './capture.js';
import {CleaningOverlay, MODULE_ID as CLEANING} from './cleaning.js';
import {ClipboardClearer, MODULE_ID as CLEAR} from './clear.js';
import {ClipboardBridge, getContent} from './clipboard.js';
import {DaemonClient, openClipboard, openScratchpad, openSettings, openWindow} from './daemon.js';
import {MODULE_ID as PASTE, PlainPaster} from './paste.js';
import {gicon, swatchIcon} from './ui.js';

const STOP_MESSAGES = {
    timer: 'Durée écoulée : la mise en veille est de nouveau permise.',
    battery: 'Batterie faible : « Rester éveillé » s\'est arrêté.',
    error: '« Rester éveillé » s\'est arrêté : plus aucun service ne bloque la veille.',
};

/** Modules dont l'état est gardé ici : [action de lecture, évènement qui le change]. */
const STATES = {
    keep_awake: ['status', 'state-changed'],
    quick_actions: ['list', 'changed'],
    color_picker: ['list', 'history-changed'],
    media: ['status', 'changed'],
    audio: ['status', 'changed'],
    brightness: ['status', 'changed'],
    displays: ['status', 'changed'],
    timer: ['status', 'changed'],
    calendar: ['upcoming', 'changed'],
    agents: ['status', 'changed'],
    camera: ['status', 'changed'],
    menubar: ['layout', 'changed'],
    snippets: ['list', 'changed'],
    windows: ['status', 'changed'],
    island: ['layout', 'changed', core => ({pages: core.islandPages, opens: OPENS, kinds: ITEM_KINDS})],
    shelf: ['list', 'changed'],
    recorder: ['status', 'changed'],
};

/** Fenêtres et genres d'éléments connus ici ; un démon plus récent n'en proposera pas d'autres. */
const OPENS = ['settings', 'scratchpad', 'command', 'switcher', 'shelf', 'media'];
const ITEM_KINDS = ['page', 'open', 'call', 'quick', 'awake', 'mute', 'settings'];

export function toVariant(value) {
    if (value instanceof GLib.Variant)
        return value;
    if (typeof value === 'boolean')
        return new GLib.Variant('b', value);
    if (typeof value === 'number')
        return Number.isInteger(value) ? new GLib.Variant('x', value) : new GLib.Variant('d', value);
    if (Array.isArray(value))
        return new GLib.Variant('as', value);
    return new GLib.Variant('s', String(value));
}

const IMAGE_MIMES = ['image/png', 'image/webp', 'image/jpeg', 'image/bmp', 'image/gif', 'image/tiff'];

const variants = params => Object.fromEntries(Object.entries(params).map(([k, v]) => [k, toVariant(v)]));

export class Core extends Signals.EventEmitter {
    constructor() {
        super();
        this.modules = new Map();
        this.states = {};
        this.settings = {};
        this.environment = {};
        this.version = '';
        /** Pages que cet îlot sait montrer : un démon plus récent n'en propose pas d'autres. */
        this.islandPages = [];
        this.starting = false;
        this._startTried = false;

        this._capturer = new Capturer(this);
        this._clipboard = new ClipboardBridge();
        this._cleaning = new CleaningOverlay(() => this._exitCleaning());
        this._paster = new PlainPaster(() => this._client);
        this._clearer = new ClipboardClearer(() => this._client);
        this._client = new DaemonClient({
            onAvailableChanged: available => this._onAvailable(available),
            onModuleChanged: (_id, module) => this._onModule(module),
            onModuleEvent: (id, event, data) => this._onEvent(id, event, data),
            onSettingChanged: (id, key, value) => this._onSetting(id, key, value),
        });

        // À l'activation de l'extension, saturnd est démarré s'il est activable.
        this._autoStartId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 2, () => {
            this._autoStartId = 0;
            if (!this.online)
                this._client?.isActivatable().then(yes => yes && this.startDaemon(false)).catch(logError);
            return GLib.SOURCE_REMOVE;
        });
    }

    // -- lecture -------------------------------------------------------------------

    get online() {
        return this._client?.available ?? false;
    }

    running(id) {
        const module = this.modules.get(id);
        return this.online && Boolean(module?.enabled && module.running);
    }

    state(id) {
        return this.running(id) ? this.states[id] ?? {} : {};
    }

    setting(id, key) {
        return this.settings[id]?.[key];
    }

    /** Réglages d'un module, même arrêté (raccourcis). */
    readSettings(id) {
        return this._client.getSettings(id);
    }

    quick(actionId) {
        return (this.state('quick_actions').actions ?? []).find(action => action.id === actionId);
    }

    // -- actions -------------------------------------------------------------------

    /** Appelle une action ; une erreur est affichée (sauf `quiet`) et rend `null`. */
    async call(id, action, params = {}, quiet = false) {
        try {
            return await this._client.callAction(id, action, variants(params));
        } catch (error) {
            if (this._client && !quiet)
                Main.notifyError('Saturn', error.message);
            return null;
        }
    }

    /** Comme `call`, et garde le résultat comme nouvel état du module. */
    async update(id, action, params = {}) {
        const result = await this.call(id, action, params);
        if (result && this._client) {
            this.states[id] = result;
            this._changed(id);
        }
        return result;
    }

    async setSetting(id, key, value) {
        try {
            await this._client.setSetting(id, key, toVariant(value));
        } catch (error) {
            Main.notifyError('Saturn', error.message);
        }
    }

    async runQuick(id, confirm = false) {
        const result = await this.call('quick_actions', 'run', confirm ? {id, confirm} : {id});
        if (result?.message)
            Main.notify('Saturn', result.message);
    }

    /** Bulle « … copié » quand l'action a rendu un texte. */
    async copied(result) {
        const done = await result;
        if (done?.text)
            Main.osdWindowManager.showOne(Main.layoutManager.primaryIndex, gicon('copy', '#ffffff'), `${done.text} copié`, null);
    }

    pickColor() {
        this.emit('close-surfaces');
        return this.call('color_picker', 'pick');
    }

    async copyColor(hex) {
        const result = await this.call('color_picker', 'copy', {hex});
        if (result)
            this._osd(hex, `${result.text} copié`);
    }

    pastePlain() {
        this.emit('close-surfaces');
        return this.call(PASTE, 'paste');
    }

    async startCleaning() {
        this.emit('close-surfaces');
        this._applyCleaning(await this.call(CLEANING, 'start'));
    }

    /** Colle un extrait dans l'appli active ; sans « coller en texte brut », le copie. */
    async insertSnippet(id) {
        this.emit('close-surfaces');
        const done = await this.call('snippets', 'insert', {id});
        if (done?.copied)
            this.copied(done);
    }

    open(what, argument = '') {
        if (what === 'command' || what === 'switcher') {
            this.emit('close-surfaces');
            this.emit(`open-${what}`);
            return;
        }
        this.emit('close-surfaces');
        const openers = {settings: () => openSettings(argument), clipboard: openClipboard, scratchpad: openScratchpad,
            shelf: () => openWindow('shelf', argument), media: () => openWindow('media', argument)};
        openers[what]?.().catch(error => Main.notifyError('Saturn', error.message));
    }

    /** Ouvre l'îlot à une page. */
    openIsland(page) {
        this.emit('close-surfaces');
        this.emit('open-island', page);
    }

    async quit() {
        this.emit('close-surfaces');
        try {
            await this._client.quit();
        } catch (error) {
            Main.notifyError('Saturn', error.message);
        }
    }

    async startDaemon(userAsked) {
        if (this.online || this._startTried && !userAsked)
            return;
        this._startTried = true;
        this.starting = true;
        this._changed('');
        try {
            await this._client.start();
        } catch (error) {
            if (userAsked)
                Main.notifyError('Saturn', `Impossible de lancer saturnd : ${error.message}`);
        } finally {
            this.starting = false;
            this._changed('');
        }
    }

    // -- évènements du démon -----------------------------------------------------------

    _onAvailable(available) {
        if (available) {
            this.refresh();
            return;
        }
        this.modules.clear();
        this.states = {};
        // Sans démon, plus personne ne lèverait le voile : on le retire tout de suite.
        this._cleaning?.hide();
        this._syncBridges();
        this._changed('');
    }

    async refresh() {
        try {
            // Un changement arrivé pendant la lecture est plus récent que la liste : au démarrage
            // du démon, elle l'écraserait et un module actif passerait pour arrêté.
            const newer = this._newer = new Map();
            const [modules, environment, version] = await Promise.all([
                this._client.listModules(), this._client.getEnvironment(), this._client.getVersion(),
            ]);
            modules.push(...newer.values());
            if (!this._client)
                return;
            this.environment = environment;
            this.version = version;
            this.modules = new Map(modules.map(module => [module.id, module]));
        } catch (error) {
            logError(error, 'Saturn : lecture des modules impossible');
            return;
        }
        this._syncBridges();
        this._changed('');
        await Promise.all([...this.modules.keys()].map(id => this._load(id)));
    }

    /** Lit l'état et les réglages d'un module actif. */
    async _load(id) {
        if (!this.running(id))
            return;
        const before = JSON.stringify([this.states[id], this.settings[id]]);
        try {
            this.settings[id] = await this._client.getSettings(id);
            const read = STATES[id]?.[0];
            if (read)
                this.states[id] = await this._client.callAction(id, read, variants(STATES[id][2]?.(this) ?? {}));
            if (id === CLEANING)
                this._applyCleaning(await this._client.callAction(id, 'status'));
        } catch (error) {
            // Un module qui s'arrête pendant la lecture n'est pas une erreur.
            await new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, 400, () => {
                resolve();
                return GLib.SOURCE_REMOVE;
            }));
            if (this.running(id))
                logError(error, `Saturn : état de ${id} illisible`);
            return;
        }
        // Rien de neuf : les interfaces n'ont pas à se redessiner.
        if (this._client && JSON.stringify([this.states[id], this.settings[id]]) !== before)
            this._changed(id);
    }

    reload(id) {
        return this._load(id);
    }

    _onModule(module) {
        const before = this.running(module.id);
        this.modules.set(module.id, module);
        this._newer?.set(module.id, module);
        if (!this.running(module.id))
            delete this.states[module.id];
        else if (!before)
            this._load(module.id);
        this._syncBridges();
        // Leur contenu dépend des modules actifs.
        this._load('island');
        this._load('menubar');
        this._changed(module.id);
    }

    _onSetting(id, key, value) {
        (this.settings[id] ??= {})[key] = value;
        if (id === CLEAR)
            this._clearer?.settingChanged(key, value);
        this._changed(id);
    }

    _onEvent(id, event, data) {
        if (id === CLEANING && event === 'state-changed') {
            this._applyCleaning(data);
        } else if (id === CLEAR && event === 'clear') {
            this._clearer?.clear();
        } else if (id === PASTE && event === 'paste-request') {
            this._paster?.run(data).catch(error => logError(error, 'Saturn : collage en texte brut'));
        } else if (id === PASTE && event === 'read-image') {
            this._sendClipboardImage().catch(error => logError(error, 'Saturn : image copiée'));
        } else if (id === PASTE && event === 'pasted' && data.message) {
            Main.notify('Saturn', data.message);
        } else if (id === 'audio' && event === 'selected') {
            Main.osdWindowManager.showOne(Main.layoutManager.primaryIndex,
                gicon(data.kind === 'input' ? 'mic' : 'speaker', '#ffffff'), data.label, null);
        } else if (id === 'capture' && event === 'capture-request' && data.by !== 'ui') {
            this._capturer?.run(data).catch(error => logError(error, 'Saturn : capture'));
        } else if (id === 'capture' && event === 'captured' && data.status === 'error') {
            Main.notifyError('Saturn', data.message);
        } else if (id === 'color_picker' && event === 'picked') {
            this._onPicked(data);
        } else if (id === 'keep_awake' && STOP_MESSAGES[data.reason]) {
            Main.notify('Saturn', STOP_MESSAGES[data.reason]);
        }
        if (id === 'keep_awake' && event === 'state-changed') {
            this.states[id] = data;
            this._changed(id);
        } else if (STATES[id]?.[1] === event) {
            this._load(id);
        }
        this.emit('module-event', id, event, data);
    }

    _onPicked(data) {
        if (data.status === 'ok')
            this._osd(data.hex, data.copied ? `${data.text} copié` : data.hex);
        else if (data.status === 'error')
            Main.notifyError('Saturn', data.message);
    }

    _osd(hex, text) {
        Main.osdWindowManager.showOne(Main.layoutManager.primaryIndex, swatchIcon(hex), text, null);
    }

    /** Sous GNOME Wayland, seul le Shell lit le presse-papiers : il envoie l'image au démon. */
    async _sendClipboardImage() {
        const clipboard = St.Clipboard.get_default();
        const types = await new Promise(resolve => resolve(clipboard.get_mimetypes(St.ClipboardType.CLIPBOARD)));
        const mime = IMAGE_MIMES.find(type => types.includes(type));
        const data = mime ? await getContent(clipboard, mime) : null;
        await this.call(PASTE, 'save_image', {data: new GLib.Variant('ay', data ?? new Uint8Array())});
    }

    // -- mode nettoyage -----------------------------------------------------------------

    _applyCleaning(state) {
        if (state?.active && state.surface === 'shell')
            this._cleaning?.show(state);
        else
            this._cleaning?.hide();
    }

    async _exitCleaning() {
        try {
            await this._client?.callAction(CLEANING, 'stop', {reason: new GLib.Variant('s', 'user')});
        } catch (error) {
            logError(error, 'Saturn : arrêt du mode nettoyage');
        } finally {
            this._cleaning?.hide();
        }
    }

    // -- interne ----------------------------------------------------------------------------

    /** Le Shell ne relaie le presse-papiers que sous Wayland. */
    _syncBridges() {
        const wayland = this.environment.session === 'wayland';
        this._clipboard?.setActive(this.running('clipboard') && wayland);
        this._clearer?.setActive(this.running(CLEAR) && wayland);
        if (!this.running(CLEANING))
            this._cleaning?.hide();
    }

    _changed(id) {
        this.emit('changed', id);
    }

    destroy() {
        if (this._autoStartId) {
            GLib.source_remove(this._autoStartId);
            this._autoStartId = 0;
        }
        this._capturer?.destroy();
        this._capturer = null;
        this._clipboard?.destroy();
        this._clearer?.destroy();  // avant le client : il peut encore prévenir le démon
        this._cleaning?.destroy();
        this._paster?.destroy();
        this._client?.destroy();
        this._clipboard = this._clearer = this._cleaning = this._paster = this._client = null;
        this.disconnectAll();
    }
}
