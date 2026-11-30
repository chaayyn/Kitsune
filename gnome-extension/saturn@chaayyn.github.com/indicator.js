// Bouton Saturn dans la barre du haut et son menu ancré.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {AwakeItem, MODULE_ID as AWAKE_ID, STOP_MESSAGES} from './awake.js';
import {CleaningOverlay, MODULE_ID as CLEANING_ID} from './cleaning.js';
import {MODULE_ID as PASTE_ID, PlainPaster} from './paste.js';
import {MODULE_ID as QUICK_ID, QuickItem} from './quick.js';
import {ToolsItem, swatchIcon} from './tools.js';

const PICKER_ID = 'color_picker';
import {ClipboardClearer, MODULE_ID as CLEAR_ID} from './clear.js';
import {ClipboardBridge} from './clipboard.js';
import {DaemonClient, openClipboard, openScratchpad, openSettings} from './daemon.js';

const CATEGORIES = [
    ['clipboard', 'Presse-papiers'],
    ['tools', 'Outils'],
    ['system', 'Système'],
    ['sound', 'Son'],
    ['windows', 'Fenêtres'],
    ['energy', 'Énergie'],
    ['capture', 'Capture'],
];

const STATUS_LABELS = {
    running: 'Actif',
    off: 'Désactivé',
    starting: 'Démarrage',
    error: 'Erreur',
    unavailable: 'Indisponible',
};

/** Même règle que l'interface Qt (saturn/ui/models.py). */
export function moduleStatus(module) {
    if (module.enabled) {
        if (module.running)
            return 'running';
        if (!module.available)
            return 'unavailable';
        return module.error ? 'error' : 'starting';
    }
    return module.available ? 'off' : 'unavailable';
}

function categoryLabel(category) {
    return CATEGORIES.find(([key]) => key === category)?.[1] ??
        (category ? category[0].toUpperCase() + category.slice(1) : 'Autres');
}

function categoryRank(category) {
    const index = CATEGORIES.findIndex(([key]) => key === category);
    return index < 0 ? CATEGORIES.length : index;
}

// St calcule la largeur sans l'espacement des lettres : sans ceci, les libellés
// mono espacés seraient coupés par des « … ».
function noEllipsis(actor) {
    actor.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
    return actor;
}

function label(text, styleClass, params = {}) {
    return noEllipsis(new St.Label({text, style_class: styleClass, y_align: Clutter.ActorAlign.CENTER, ...params}));
}

/** Point coloré + libellé mono. */
const StatusPill = GObject.registerClass(
class StatusPill extends St.BoxLayout {
    _init() {
        super._init({style_class: 'saturn-status', y_align: Clutter.ActorAlign.CENTER});
        this._dot = new St.Widget({style_class: 'saturn-dot', y_align: Clutter.ActorAlign.CENTER});
        this._label = label('', 'saturn-status-label');
        this.add_child(this._dot);
        this.add_child(this._label);
    }

    set(status, text = STATUS_LABELS[status] ?? status) {
        for (const name of Object.keys(STATUS_LABELS))
            this.remove_style_class_name(`saturn-status-${name}`);
        this.add_style_class_name(`saturn-status-${status}`);
        this._label.text = text.toUpperCase();
    }
});

/** Ligne d'un module : nom, description, état et interrupteur. */
const ModuleItem = GObject.registerClass(
class ModuleItem extends PopupMenu.PopupBaseMenuItem {
    _init(module, onToggle) {
        super._init({style_class: 'saturn-module'});
        this._onToggle = onToggle;
        this._syncing = false;

        const text = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            style_class: 'saturn-module-text',
        });
        this._name = label('', 'saturn-module-name');
        this._description = label('', 'saturn-module-description');
        this._description.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this._status = new StatusPill();
        text.add_child(this._name);
        text.add_child(this._description);
        text.add_child(this._status);
        this.add_child(text);

        this._switch = new PopupMenu.Switch(false);
        this._switch.add_style_class_name('saturn-switch');
        this._switch.connect('notify::state', () => {
            if (!this._syncing)
                this._onToggle(this.moduleId, this._switch.state);
        });
        this.add_child(this._switch);

        this.update(module);
    }

    update(module) {
        this.moduleId = module.id;
        this.module = module;
        const status = moduleStatus(module);
        this._name.text = module.name;
        this._description.text = status === 'error' && module.error ? module.error : module.description;
        this._status.set(status);
        this.setPending(false);
        this._syncing = true;
        this._switch.state = Boolean(module.enabled);
        this._syncing = false;
        this._switch.reactive = module.available || module.enabled;
        this.accessible_name = `${module.name} : ${STATUS_LABELS[status] ?? status}`;
    }

    setPending(pending) {
        if (pending) {
            this.add_style_pseudo_class('insensitive');
            this._status.set('starting', '…');
        } else {
            this.remove_style_pseudo_class('insensitive');
        }
    }

    revert() {
        this.update(this.module);
    }

    // Cliquer sur la ligne bascule l'interrupteur sans fermer le menu.
    activate(_event) {
        if (this._switch.reactive)
            this._switch.toggle();
    }
});

function makeButton(text, primary, onClicked) {
    // Libellé fourni par nous (et non `label:`) pour maîtriser sa largeur.
    const buttonLabel = label(text.toUpperCase(), 'saturn-button-label');
    const button = new St.Button({
        child: buttonLabel,
        style_class: primary ? 'saturn-button saturn-button-primary' : 'saturn-button',
        can_focus: true,
        y_align: Clutter.ActorAlign.CENTER,
        accessible_name: text,
    });
    button.setText = value => {
        buttonLabel.text = value.toUpperCase();
    };
    button.connect('clicked', onClicked);
    return button;
}

export const SaturnIndicator = GObject.registerClass(
class SaturnIndicator extends PanelMenu.Button {
    _init(extension) {
        super._init(0.5, 'Saturn');
        this._extension = extension;
        this._items = new Map();
        this._version = '';
        this._environment = {};
        this._startTried = false;
        this._awakeState = {};
        this._awakeKnown = false;

        const iconFile = Gio.File.new_for_path(`${extension.path}/icons/saturn-symbolic.svg`);
        this._icon = new St.Icon({
            gicon: new Gio.FileIcon({file: iconFile}),
            style_class: 'system-status-icon saturn-panel-icon',
        });
        this.add_child(this._icon);

        this.menu.actor.add_style_class_name('saturn-menu');
        this._buildMenu();

        this._clipboard = new ClipboardBridge();
        this._cleaning = new CleaningOverlay(() => this._exitCleaning());
        this._paster = new PlainPaster(() => this._client);
        this._clearer = new ClipboardClearer(() => this._client);
        this._client = new DaemonClient({
            onAvailableChanged: available => this._onAvailableChanged(available),
            onModuleChanged: (id, module) => this._upsert(module),
            onModuleEvent: (id, event, data) => this._onModuleEvent(id, event, data),
            onSettingChanged: (id, key, value) => id === CLEAR_ID && this._clearer?.settingChanged(key, value),
        });
        this._sync();

        // À l'activation de l'extension, saturnd est démarré s'il est activable.
        this._autoStartId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 2, () => {
            this._autoStartId = 0;
            if (!this._client.available)
                this._client.isActivatable()
                    .then(activatable => activatable && this._startDaemon(false))
                    .catch(logError);
            return GLib.SOURCE_REMOVE;
        });

        this.connect('destroy', () => this._teardown());

        this.menu.connect('open-state-changed', (_menu, open) => {
            this._awakeItem.setOpen(open);
            if (open && this._client.available)
                this._refresh();
        });
    }

    // -- construction -----------------------------------------------------------

    _buildMenu() {
        // En-tête : titre, état du démon, version / bureau.
        const header = new PopupMenu.PopupBaseMenuItem({
            reactive: false, can_focus: false, style_class: 'saturn-header',
        });
        const headerBox = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, x_expand: true});
        const titleRow = new St.BoxLayout({x_expand: true});
        titleRow.add_child(label('Saturn', 'saturn-title', {x_expand: true}));
        this._daemonStatus = new StatusPill();
        titleRow.add_child(this._daemonStatus);
        headerBox.add_child(titleRow);
        this._meta = label('', 'saturn-meta');
        headerBox.add_child(this._meta);
        header.add_child(headerBox);
        this.menu.addMenuItem(header);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        // Rester éveillé : en tête, c'est l'action la plus fréquente.
        this._awakeItem = new AwakeItem({
            onStart: minutes => this._awakeAction('start',
                minutes < 0 ? {} : {minutes: new GLib.Variant('x', minutes)}),
            onStop: () => this._awakeAction('stop'),
        });
        this.menu.addMenuItem(this._awakeItem);
        this._awakeSeparator = new PopupMenu.PopupSeparatorMenuItem();
        this.menu.addMenuItem(this._awakeSeparator);

        // Outils rapides : pipette et mode nettoyage côte à côte, puis le nuancier.
        this._tools = new ToolsItem({
            onPick: () => this.pickColor(),
            onClean: () => this._startCleaning(),
            onCopy: hex => this._copyColor(hex),
        });
        this.menu.addMenuItem(this._tools);
        this._toolsSeparator = new PopupMenu.PopupSeparatorMenuItem();
        this.menu.addMenuItem(this._toolsSeparator);

        this._quick = new QuickItem((id, confirm) => this._runQuick(id, confirm));
        this.menu.addMenuItem(this._quick);
        this._quickSeparator = new PopupMenu.PopupSeparatorMenuItem();
        this.menu.addMenuItem(this._quickSeparator);

        // Liste des modules.
        // Liste des modules dans une zone qui défile : le menu tient sur l'écran.
        this._modulesSection = new PopupMenu.PopupMenuSection();
        this._modulesScroll = new St.ScrollView({
            style_class: 'saturn-modules-scroll',
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
            overlay_scrollbars: true,
        });
        this._modulesScroll.set_child(this._modulesSection.actor);
        const modulesHolder = new PopupMenu.PopupMenuSection();
        modulesHolder.actor.add_child(this._modulesScroll);
        this.menu.addMenuItem(modulesHolder);
        this._modulesSection._setParent?.(this.menu);

        // État hors ligne.
        this._offline = new PopupMenu.PopupBaseMenuItem({
            reactive: false, can_focus: false, style_class: 'saturn-offline',
        });
        const offlineBox = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, x_expand: true});
        offlineBox.add_child(label('HORS LIGNE', 'saturn-eyebrow saturn-eyebrow-danger'));
        offlineBox.add_child(label('Le démon\nn\'est pas lancé.', 'saturn-offline-title'));
        const hint = label('Saturn a besoin de saturnd pour faire tourner ses modules.', 'saturn-offline-hint');
        hint.clutter_text.line_wrap = true;
        offlineBox.add_child(hint);
        this._startButton = makeButton('Démarrer saturnd', true, () => this._startDaemon(true));
        this._startButton.x_align = Clutter.ActorAlign.START;
        offlineBox.add_child(this._startButton);
        this._offline.add_child(offlineBox);
        this.menu.addMenuItem(this._offline);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        // Pied : compteur et accès aux réglages.
        const footer = new PopupMenu.PopupBaseMenuItem({
            reactive: false, can_focus: false, style_class: 'saturn-footer',
        });
        this._counter = label('—', 'saturn-counter', {x_expand: true});
        footer.add_child(this._counter);
        this._historyButton = makeButton('Historique', false, () => {
            this.menu.close();
            openClipboard().catch(error => Main.notifyError('Saturn', error.message));
        });
        footer.add_child(this._historyButton);
        this._notesButton = makeButton('Notes', false, () => {
            this.menu.close();
            openScratchpad().catch(error => Main.notifyError('Saturn', error.message));
        });
        footer.add_child(this._notesButton);
        footer.add_child(makeButton('Réglages ↗', true, () => {
            this.menu.close();
            openSettings().catch(error => Main.notifyError('Saturn', error.message));
        }));
        this.menu.addMenuItem(footer);
    }

    // -- état -------------------------------------------------------------------

    _onAvailableChanged(available) {
        if (available) {
            this._startButton.reactive = true;
            this._refresh();
        } else {
            this._modulesSection.removeAll();
            this._items.clear();
            // Sans démon, plus personne ne lèverait le voile : on le retire tout de suite.
            this._cleaning.hide();
        }
        this._sync();
    }

    async _refresh() {
        try {
            const [modules, environment, version] = await Promise.all([
                this._client.listModules(),
                this._client.getEnvironment(),
                this._client.getVersion(),
            ]);
            this._environment = environment;
            this._version = version;
            this._rebuild(modules);
            this._syncCleaning();
            if (this._items.has(PICKER_ID))
                this._loadColors();
            this._loadQuick();
        } catch (error) {
            logError(error, 'Saturn : lecture des modules impossible');
        }
        this._sync();
    }

    _rebuild(modules) {
        this._modulesSection.removeAll();
        this._items.clear();
        const sorted = [...modules].sort((a, b) =>
            categoryRank(a.category) - categoryRank(b.category) || a.name.localeCompare(b.name));

        let currentCategory = null;
        for (const module of sorted) {
            if (module.category !== currentCategory) {
                currentCategory = module.category;
                const section = new PopupMenu.PopupBaseMenuItem({
                    reactive: false, can_focus: false, style_class: 'saturn-section',
                });
                section.add_child(label(categoryLabel(currentCategory).toUpperCase(), 'saturn-eyebrow'));
                this._modulesSection.addMenuItem(section);
            }
            const item = new ModuleItem(module, (id, enabled) => this._toggle(id, enabled));
            this._items.set(module.id, item);
            this._modulesSection.addMenuItem(item);
        }
    }

    _upsert(module) {
        const item = this._items.get(module.id);
        if (item)
            item.update(module);
        else
            this._refresh();
        this._sync();
    }

    async _toggle(id, enabled) {
        const item = this._items.get(id);
        item?.setPending(true);
        try {
            this._upsert(await this._client.setModuleEnabled(id, enabled));
        } catch (error) {
            item?.revert();
            Main.notifyError('Saturn', error.message);
        }
    }

    // -- rester éveillé ------------------------------------------------------------

    _onModuleEvent(id, event, data) {
        if (id === PICKER_ID) {
            this._onPickerEvent(event, data);
            return;
        }
        if (id === QUICK_ID) {
            if (event === 'changed')
                this._loadQuick();
            return;
        }
        if (id === CLEAR_ID) {
            if (event === 'clear')
                this._clearer?.clear();
            return;
        }
        if (id === PASTE_ID) {
            if (event === 'paste-request')
                this._paster?.run(data).catch(error => logError(error, 'Saturn : collage en texte brut'));
            else if (event === 'pasted' && data.message)
                Main.notify('Saturn', data.message);
            return;
        }
        if (id === CLEANING_ID && event === 'state-changed') {
            this._applyCleaning(data);
            return;
        }
        if (id !== AWAKE_ID || event !== 'state-changed')
            return;
        this._awakeState = data;
        this._awakeKnown = true;
        this._syncAwake();
        const message = STOP_MESSAGES[data.reason];
        if (message)
            Main.notify('Saturn', message);
    }

    async _awakeAction(action, params = {}) {
        try {
            this._awakeState = await this._client.callAction(AWAKE_ID, action, params);
            this._awakeKnown = true;
        } catch (error) {
            Main.notifyError('Saturn', error.message);
        }
        if (!online || !this._items.has(QUICK_ID) || moduleStatus(this._items.get(QUICK_ID).module) !== 'running') {
            this._quick.setActions([]);
            this._quickSeparator.visible = false;
        }
        this._syncAwake();
    }

    async _fetchAwake() {
        this._awakeKnown = true;
        try {
            this._awakeState = await this._client.callAction(AWAKE_ID, 'status');
        } catch (error) {
            this._awakeKnown = false;
            logError(error, 'Saturn : état de « Rester éveillé » illisible');
        }
        this._syncAwake();
    }

    _syncAwake() {
        const module = this._items.get(AWAKE_ID)?.module;
        const running = (this._client?.available ?? false) && module !== undefined &&
            moduleStatus(module) === 'running';
        if (!running) {
            this._awakeState = {};
            this._awakeKnown = false;
        } else if (!this._awakeKnown) {
            this._fetchAwake();
        }
        this._awakeItem.visible = running;
        this._awakeSeparator.visible = running;
        this._awakeItem.update(running ? {...this._awakeState, notice: module.notice ?? ''} : {});
        if (running && this._awakeState.active)
            this._icon.add_style_class_name('saturn-panel-icon-awake');
        else
            this._icon.remove_style_class_name('saturn-panel-icon-awake');
    }

    // -- raccourcis rapides ----------------------------------------------------------

    async _loadQuick() {
        const module = this._items.get(QUICK_ID)?.module;
        let actions = [];
        if (this._client?.available && module && moduleStatus(module) === 'running') {
            try {
                ({actions} = await this._client.callAction(QUICK_ID, 'list'));
            } catch (error) {
                logError(error, 'Saturn : raccourcis rapides illisibles');
            }
        }
        if (!this._client)
            return;  // détruit pendant l'attente
        this._quick.setActions(actions);
        this._quickSeparator.visible = actions.length > 0;
    }

    async _runQuick(id, confirm) {
        if (id === 'lock')
            this.menu.close();
        const params = {id: new GLib.Variant('s', id)};
        if (confirm)
            params.confirm = new GLib.Variant('b', true);
        try {
            const {message} = await this._client.callAction(QUICK_ID, 'run', params);
            if (message)
                Main.notify('Saturn', message);
        } catch (error) {
            Main.notifyError('Saturn', error.message);
        }
    }

    // -- coller en texte brut --------------------------------------------------------

    async pastePlain() {
        try {
            await this._client.callAction(PASTE_ID, 'paste');
        } catch (error) {
            Main.notifyError('Saturn', error.message);
        }
    }

    // -- pipette -------------------------------------------------------------------

    /** Lance un prélèvement (aussi appelé par le raccourci clavier). */
    async pickColor() {
        this.menu.close();
        try {
            await this._client.callAction(PICKER_ID, 'pick');
        } catch (error) {
            Main.notifyError('Saturn', error.message);
        }
    }

    async _copyColor(hex) {
        try {
            const {text} = await this._client.callAction(PICKER_ID, 'copy', {hex: new GLib.Variant('s', hex)});
            Main.osdWindowManager.showOne(Main.layoutManager.primaryIndex, swatchIcon(hex), `${text} copié`, null);
        } catch (error) {
            Main.notifyError('Saturn', error.message);
        }
    }

    _onPickerEvent(event, data) {
        if (event === 'history-changed') {
            this._loadColors();
        } else if (event === 'picked' && data.status === 'ok') {
            const label = data.copied ? `${data.text} copié` : data.hex;
            Main.osdWindowManager.showOne(Main.layoutManager.primaryIndex, swatchIcon(data.hex), label, null);
        } else if (event === 'picked' && data.status === 'error') {
            Main.notifyError('Saturn', data.message);
        }
    }

    async _loadColors() {
        try {
            const {colors} = await this._client.callAction(PICKER_ID, 'list');
            this._tools.setColors(colors);
        } catch (error) {
            logError(error, 'Saturn : nuancier illisible');
        }
    }

    // -- mode nettoyage ------------------------------------------------------------

    _applyCleaning(state) {
        if (state?.active && state.surface === 'shell')
            this._cleaning.show(state);
        else
            this._cleaning.hide();
    }

    async _startCleaning() {
        this.menu.close();
        try {
            this._applyCleaning(await this._client.callAction(CLEANING_ID, 'start'));
        } catch (error) {
            Main.notifyError('Saturn', error.message);
        }
    }

    async _exitCleaning() {
        try {
            await this._client?.callAction(CLEANING_ID, 'stop', {reason: new GLib.Variant('s', 'user')});
        } catch (error) {
            logError(error, 'Saturn : arrêt du mode nettoyage');
        } finally {
            this._cleaning?.hide();
        }
    }

    async _syncCleaning() {
        const module = this._items.get(CLEANING_ID)?.module;
        const running = (this._client?.available ?? false) && module !== undefined &&
            moduleStatus(module) === 'running';
        if (!running) {
            this._cleaning.hide();
            return;
        }
        try {
            const [state, settings] = await Promise.all([
                this._client.callAction(CLEANING_ID, 'status'),
                this._client.getSettings(CLEANING_ID),
            ]);
            this._applyCleaning(state);
            const pointer = settings.block_pointer ? 'CLAVIER ET SOURIS' : 'CLAVIER';
            this._tools.setCleaningHint(`${settings.duration} S  ·  ${pointer}`);
        } catch (error) {
            logError(error, 'Saturn : état du mode nettoyage illisible');
        }
    }

    async _startDaemon(userAsked) {
        if (this._client.available || this._startTried && !userAsked)
            return;
        this._startTried = true;
        this._startButton.reactive = false;
        this._startButton.setText('Démarrage…');
        try {
            await this._client.start();
        } catch (error) {
            if (userAsked)
                Main.notifyError('Saturn', `Impossible de lancer saturnd : ${error.message}`);
        } finally {
            this._startButton.reactive = true;
            this._startButton.setText('Démarrer saturnd');
        }
    }

    _sync() {
        const online = this._client?.available ?? false;
        this._daemonStatus.set(online ? 'running' : 'error', online ? 'En ligne' : 'Hors ligne');
        this._offline.visible = !online;
        this._modulesScroll.visible = online;
        this._meta.text = online
            ? [`v${this._version}`, this._environment.desktop, this._environment.session]
                .filter(part => part && part.length > 1).join('  ·  ').toUpperCase()
            : 'SATURND NE RÉPOND PAS';

        const modules = [...this._items.values()].map(item => item.module);
        const active = modules.filter(module => moduleStatus(module) === 'running').length;
        this._counter.text = online ? `${active} / ${modules.length} ACTIFS` : '—';
        this._icon.opacity = online ? 255 : 140;

        // Le presse-papiers ne passe par l'extension que sous Wayland (sous X11, saturnd le lit lui-même).
        const clipboard = this._items.get('clipboard')?.module;
        const clipboardOn = online && clipboard !== undefined && moduleStatus(clipboard) === 'running';
        this._historyButton.visible = clipboardOn;
        const notes = this._items.get('scratchpad')?.module;
        this._notesButton.visible = online && notes !== undefined && moduleStatus(notes) === 'running';
        this._clipboard?.setActive(clipboardOn && this._environment.session === 'wayland');
        const clearer = this._items.get(CLEAR_ID)?.module;
        this._clearer?.setActive(online && clearer !== undefined && moduleStatus(clearer) === 'running' &&
            this._environment.session === 'wayland');
        const cleaning = this._items.get(CLEANING_ID)?.module;
        const cleaningOn = online && cleaning !== undefined && moduleStatus(cleaning) === 'running';
        const picker = this._items.get(PICKER_ID)?.module;
        const pickerOn = online && picker !== undefined && moduleStatus(picker) === 'running';
        this._tools.setAvailable(pickerOn, cleaningOn);
        this._toolsSeparator.visible = pickerOn || cleaningOn;
        if (!cleaningOn)
            this._cleaning?.hide();
        this._syncAwake();
    }

    destroy() {
        this._teardown();
        super.destroy();
    }

    // Aussi appelé quand GNOME Shell détruit l'indicateur sans passer par destroy()
    // (fermeture de session) : plus aucun rappel D-Bus ne doit toucher aux widgets.
    _teardown() {
        if (this._autoStartId) {
            GLib.source_remove(this._autoStartId);
            this._autoStartId = 0;
        }
        this._clipboard?.destroy();
        this._clipboard = null;
        this._clearer?.destroy();  // avant le client : il peut encore prévenir le démon
        this._clearer = null;
        this._cleaning?.destroy();
        this._cleaning = null;
        this._paster?.destroy();
        this._paster = null;
        this._client?.destroy();
        this._client = null;
    }
});
