// Barre de commande : une saisie, des résultats, tout au clavier. Les fenêtres sont
// cherchées ici ; le reste par saturnd.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {COLORS, EASE, column, icon, label, row} from './ui.js';

const WIDTH = 640;
const LIST_HEIGHT = 396;
const DEBOUNCE_MS = 45;
const OPEN_MS = 260;
const KINDS = {app: 'Application', window: 'Fenêtre', file: 'Fichier', clip: 'Historique', snippet: 'Extrait',
    text: '', timer: '', item: '', settings: ''};

const fold = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

/** Même esprit que `match` de saturnd : tous les mots, le début d'abord. */
function score(text, words) {
    const name = fold(text);
    const parts = name.split(/[\s\-_.]+/);
    let total = 0;
    for (const word of words) {
        if (name.startsWith(word))
            total += 30;
        else if (parts.some(part => part.startsWith(word)))
            total += 22;
        else if (name.includes(word))
            total += 10;
        else
            return 0;
    }
    return total / words.length;
}

export class CommandBar {
    /** @param {(item: object) => void} runItem exécute un élément du catalogue de l'îlot */
    constructor(core, runItem) {
        this._core = core;
        this._runItem = runItem;
        this._root = null;
        this._grab = null;
        this._timers = {};
        core.connectObject(
            'close-surfaces', () => this.close(),
            'open-command', () => this.open(),
            'changed', () => !core.running('command_bar') && this.close(), this);
    }

    get isOpen() {
        return this._root !== null;
    }

    toggle() {
        if (this.isOpen)
            this.close();
        else
            this.open();
    }

    open() {
        if (this.isOpen || !this._core.running('command_bar') || Main.sessionMode.isLocked)
            return;
        this._core.emit('close-surfaces');
        Main.overview.hide();
        const monitor = Main.layoutManager.currentMonitor ?? Main.layoutManager.primaryMonitor;
        const root = new St.Widget({style_class: 'saturn-command-root', reactive: true, can_focus: true,
            layout_manager: new Clutter.FixedLayout(), x: monitor.x, y: monitor.y, width: monitor.width, height: monitor.height});
        this._root = root;
        this._entry = new St.Entry({style_class: 'saturn-command-entry', hint_text: 'Rechercher, calculer, convertir…',
            can_focus: true, x_expand: true});
        this._entry.set_primary_icon(icon('search', 18, COLORS.muted));
        this._list = column('saturn-command-list');
        this._scroll = new St.ScrollView({style_class: 'saturn-command-scroll', x_expand: true,
            hscrollbar_policy: St.PolicyType.NEVER, vscrollbar_policy: St.PolicyType.AUTOMATIC, overlay_scrollbars: true,
            child: this._list, visible: false});
        this._hint = label('↵ ouvrir   ·   Ctrl ↵ dossier ou copie   ·   Échap fermer', 'saturn-command-hint');
        const width = Math.min(WIDTH, monitor.width - 32);
        this._box = column('saturn-command', this._entry, this._scroll, this._hint);
        this._box.set({x: Math.round((monitor.width - width) / 2), y: Math.round(monitor.height * 0.16), width, reactive: true});
        root.add_child(this._box);
        // Un clic à côté ferme la barre.
        root.connect('button-press-event', (_actor, event) => {
            if (global.stage.get_event_actor(event) === root)
                this.close();
            return Clutter.EVENT_PROPAGATE;
        });
        Main.layoutManager.addTopChrome(root);
        const grab = Main.pushModal(root, {actionMode: Shell.ActionMode.POPUP});
        if (grab.is_revoked?.()) {
            Main.popModal(grab);
            this._root = null;
            root.destroy();
            return;
        }
        this._grab = grab;
        this._results = [];
        this._rows = [];
        this._selected = 0;
        this._entry.clutter_text.connect('text-changed', () => this._after('search', DEBOUNCE_MS, () => this._search()));
        this._entry.clutter_text.connect('key-press-event', (_actor, event) => this._onKey(event));
        this._entry.grab_key_focus();
        this._box.set({opacity: 0, translation_y: -10});
        this._box.ease({opacity: 255, translation_y: 0, duration: OPEN_MS, mode: EASE});
        this._core.call('command_bar', 'prepare', {}, true);
        this._search();
    }

    close() {
        if (!this._root)
            return;
        this._stop('search');
        if (this._grab)
            Main.popModal(this._grab);
        this._grab = null;
        const root = this._root;
        this._root = null;
        root.reactive = false;
        root.ease({opacity: 0, duration: 160, mode: EASE, onStopped: () => root.destroy()});
    }

    // -- recherche -----------------------------------------------------------------------------

    async _search() {
        const query = this._entry.text.trim();
        const answer = await this._core.call('command_bar', 'search', {query}, true);
        // Une réponse à une saisie déjà dépassée ne remplace pas la plus récente.
        if (!this._root || query !== this._entry.text.trim())
            return;
        const results = [...answer?.results ?? [], ...this._windows(query)];
        results.sort((a, b) => b.score - a.score);
        this._show(results);
    }

    _windows(query) {
        const words = fold(query).split(/\s+/).filter(word => word);
        if (words.length === 0)
            return [];
        const tracker = Shell.WindowTracker.get_default();
        return global.display.get_tab_list(Meta.TabList.NORMAL_ALL, null).map(window => {
            const app = tracker.get_window_app(window);
            const title = window.get_title() ?? '';
            const points = Math.max(score(title, words), score(app?.get_name() ?? '', words) * 0.9);
            return {id: `window:${window.get_id()}`, kind: 'window', title, subtitle: app?.get_name() ?? '', window,
                gicon: app?.get_icon() ?? null, score: points ? 62 + points : 0};
        }).filter(result => result.score > 0);
    }

    _show(results) {
        this._results = results;
        this._list.destroy_all_children();
        this._rows = results.map((result, index) => {
            const actor = this._row(result);
            actor.connect('clicked', () => this._run(index, false));
            actor.connect('notify::hover', () => actor.hover && this._select(index, false));
            this._list.add_child(actor);
            return actor;
        });
        const empty = results.length === 0 && this._entry.text.trim() !== '';
        if (empty)
            this._list.add_child(label('Aucun résultat', 'saturn-hint'));
        this._scroll.visible = results.length > 0 || empty;
        const [, natural] = this._list.get_preferred_height(-1);
        this._scroll.height = Math.min(LIST_HEIGHT, natural + 2);
        this._scroll.vadjustment.value = 0;
        this._select(0);
    }

    _row(result) {
        const gicon = typeof result.gicon === 'string' && result.gicon ? Gio.icon_new_for_string(result.gicon) : result.gicon;
        const image = gicon
            ? new St.Icon({gicon, icon_size: 26, fallback_icon_name: 'application-x-executable', y_align: Clutter.ActorAlign.CENTER})
            : new St.Bin({style_class: 'saturn-command-glyph', y_align: Clutter.ActorAlign.CENTER,
                child: icon(result.icon || 'app-window', 15, '#c9cacf')});
        const texts = column('', label(result.title, 'saturn-command-title', {x_expand: true}));
        texts.y_align = Clutter.ActorAlign.CENTER;
        if (result.subtitle)
            texts.add_child(label(result.subtitle, 'saturn-command-subtitle', {x_expand: true}));
        return new St.Button({style_class: 'saturn-command-row', x_expand: true, track_hover: true, can_focus: false,
            accessible_name: result.title,
            child: row('saturn-command-row-box', image, texts, label(KINDS[result.kind] ?? '', 'saturn-command-kind'))});
    }

    _select(index, reveal = true) {
        if (this._rows.length === 0)
            return;
        this._rows[this._selected]?.remove_style_class_name('saturn-command-row-active');
        this._selected = Math.max(0, Math.min(this._rows.length - 1, index));
        const actor = this._rows[this._selected];
        actor.add_style_class_name('saturn-command-row-active');
        if (reveal) {
            const {vadjustment} = this._scroll;
            const {y1, y2} = actor.get_allocation_box();
            if (y1 < vadjustment.value)
                vadjustment.value = y1;
            else if (y2 > vadjustment.value + vadjustment.page_size)
                vadjustment.value = y2 - vadjustment.page_size;
        }
    }

    _onKey(event) {
        const control = Boolean(event.get_state() & Clutter.ModifierType.CONTROL_MASK);
        switch (event.get_key_symbol()) {
        case Clutter.KEY_Escape:
            this.close();
            return Clutter.EVENT_STOP;
        case Clutter.KEY_Down:
        case Clutter.KEY_Tab:
            this._select(this._selected + 1);
            return Clutter.EVENT_STOP;
        case Clutter.KEY_Up:
        case Clutter.KEY_ISO_Left_Tab:
            this._select(this._selected - 1);
            return Clutter.EVENT_STOP;
        case Clutter.KEY_Return:
        case Clutter.KEY_KP_Enter:
            this._run(this._selected, control);
            return Clutter.EVENT_STOP;
        default:
            return Clutter.EVENT_PROPAGATE;
        }
    }

    // -- exécution ------------------------------------------------------------------------------

    _run(index, alternate) {
        const result = this._results[index];
        if (!result)
            return;
        this.close();
        const core = this._core;
        const used = () => core.call('command_bar', 'used', {id: result.id}, true);
        switch (result.kind) {
        case 'app': {
            const app = Shell.AppSystem.get_default().lookup_app(result.id.slice(4));
            if (app) {
                if (alternate)
                    app.open_new_window(-1);
                else
                    app.activate();
                used();
            } else {
                core.call('command_bar', 'run', {id: result.id});
            }
            break;
        }
        case 'window':
            Main.activateWindow(result.window);
            break;
        case 'file':
            this._openFile(result.id.slice(5), alternate);
            used();
            break;
        case 'clip':
            core.call('clipboard', 'copy', {id: result.clip});
            break;
        case 'snippet':
            used();
            if (alternate)
                core.copied(core.call('snippets', 'copy', {id: result.snippet}));
            else
                // Laisse la fenêtre d'avant reprendre le clavier.
                this._after('insert', 180, () => core.insertSnippet(result.snippet));
            break;
        case 'text':
            core.copied(core.call('command_bar', 'run', {id: result.id}));
            break;
        case 'timer':
            core.update('timer', 'start', {seconds: result.seconds, label: result.label});
            break;
        case 'item':
            used();
            this._runItem(result.item);
            break;
        case 'settings':
            core.open('settings', result.target);
            break;
        }
    }

    _openFile(path, folder) {
        const file = Gio.File.new_for_path(path);
        const target = folder ? file.get_parent() : file;
        try {
            Gio.AppInfo.launch_default_for_uri(target.get_uri(), global.create_app_launch_context(0, -1));
        } catch (error) {
            Main.notifyError('Saturn', error.message);
        }
    }

    _after(name, ms, action) {
        this._stop(name);
        this._timers[name] = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            delete this._timers[name];
            action();
            return GLib.SOURCE_REMOVE;
        });
    }

    _stop(name) {
        if (this._timers[name])
            GLib.source_remove(this._timers[name]);
        delete this._timers[name];
    }

    destroy() {
        this._core.disconnectObject(this);
        Object.keys(this._timers).forEach(name => this._stop(name));
        if (this._grab)
            Main.popModal(this._grab);
        this._grab = null;
        this._root?.destroy();
        this._root = null;
    }
}
