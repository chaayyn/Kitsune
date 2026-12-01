// Sélecteur de fenêtres : aperçus vivants, filtre au clavier.

import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {COLORS, EASE, column, icon, label, row} from './ui.js';

const CARD = 236;
const PREVIEW_HEIGHT = 140;
const GAP = 12;
const OPEN_MS = 260;

const fold = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

export class WindowSwitcher {
    constructor(core) {
        this._core = core;
        this._root = null;
        this._grab = null;
        core.connectObject(
            'open-switcher', () => this.open(),
            'close-surfaces', () => this.close(),
            'changed', () => !core.running('windows') && this.close(), this);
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
        if (this.isOpen || !this._core.running('windows'))
            return;
        this._core.emit('close-surfaces');
        Main.overview.hide();
        const monitor = Main.layoutManager.currentMonitor ?? Main.layoutManager.primaryMonitor;
        const root = this._root = new St.Widget({style_class: 'saturn-switcher-root', reactive: true, can_focus: true,
            layout_manager: new Clutter.BinLayout(), x: monitor.x, y: monitor.y, width: monitor.width, height: monitor.height});
        this._monitor = monitor;
        this._entry = new St.Entry({style_class: 'saturn-command-entry', hint_text: 'Fenêtre', can_focus: true, x_expand: true});
        this._entry.set_primary_icon(icon('search', 18, COLORS.muted));
        this._holder = new St.Bin({x_expand: true});
        this._scroll = new St.ScrollView({hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true, x_expand: true,
            child: column('', this._holder)});
        this._hint = label('↵ ouvrir   ·   Suppr fermer la fenêtre   ·   Échap annuler', 'saturn-command-hint');
        this._box = column('saturn-command saturn-switcher', this._entry, this._scroll, this._hint);
        this._box.set({x_expand: true, y_expand: true, x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER, reactive: true});
        root.add_child(this._box);
        root.connect('button-press-event', () => {
            if (!this._box.has_pointer)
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
        this._entry.clutter_text.connect('text-changed', () => this._fill());
        this._entry.clutter_text.connect('key-press-event', (_actor, event) => this._onKey(event));
        this._entry.grab_key_focus();
        const workspace = this._core.setting('windows', 'all_workspaces') === false
            ? global.workspace_manager.get_active_workspace() : null;
        this._windows = global.display.get_tab_list(Meta.TabList.NORMAL_ALL, workspace);
        this._windows.forEach(window => window.connectObject('unmanaged', () => this._gone(window), this));
        // Comme Alt+Tab : la fenêtre d'avant est déjà choisie.
        this._fill(1);
        this._box.set({opacity: 0, scale_x: 0.97, scale_y: 0.97});
        this._box.set_pivot_point(0.5, 0.5);
        this._box.ease({opacity: 255, scale_x: 1, scale_y: 1, duration: OPEN_MS, mode: EASE});
    }

    close() {
        if (!this._root)
            return;
        this._windows.forEach(window => window.disconnectObject(this));
        if (this._grab)
            Main.popModal(this._grab);
        this._grab = null;
        const root = this._root;
        this._root = null;
        root.reactive = false;
        root.ease({opacity: 0, duration: 160, mode: EASE, onStopped: () => root.destroy()});
    }

    _gone(window) {
        this._windows = this._windows.filter(each => each !== window);
        this._fill(this._selected);
    }

    // -- grille --------------------------------------------------------------------------------

    _fill(selected = 0) {
        if (!this._root)
            return;
        const words = fold(this._entry.text).split(/\s+/).filter(word => word);
        const tracker = Shell.WindowTracker.get_default();
        this._shown = this._windows.filter(window => {
            const text = fold(`${window.get_title() ?? ''} ${tracker.get_window_app(window)?.get_name() ?? ''}`);
            return words.every(word => text.includes(word));
        });
        this._columns = Math.max(1, Math.min(this._shown.length || 1, 5, Math.floor((this._monitor.width - 80) / (CARD + GAP))));
        const grid = column('saturn-switcher-rows');
        this._cards = this._shown.map((window, index) => this._card(window, index, tracker));
        for (let start = 0; start < this._cards.length; start += this._columns) {
            const line = row('saturn-switcher-row', ...this._cards.slice(start, start + this._columns));
            line.x_expand = false;
            grid.add_child(line);
        }
        if (this._cards.length === 0)
            grid.add_child(label(this._windows.length ? 'Aucun résultat' : 'Aucune fenêtre ouverte', 'saturn-hint'));
        const previous = this._holder.get_child();
        this._holder.set_child(grid);
        previous?.destroy();
        this._box.width = Math.max(360, this._columns * (CARD + GAP) + 16 - GAP + 8);
        const [, natural] = grid.get_preferred_height(-1);
        this._scroll.height = Math.min(natural + 4, this._monitor.height * 0.72);
        this._select(selected);
    }

    _card(window, index, tracker) {
        const actor = window.get_compositor_private();
        const frame = window.get_frame_rect();
        const buffer = window.get_buffer_rect();
        const scale = Math.min((CARD - 20) / Math.max(1, frame.width), PREVIEW_HEIGHT / Math.max(1, frame.height), 1);
        const preview = new St.Widget({style_class: 'saturn-switcher-preview', width: CARD - 20, height: PREVIEW_HEIGHT,
            clip_to_allocation: true, layout_manager: new Clutter.FixedLayout()});
        if (actor) {
            // Le tampon dépasse du cadre (ombres) : on le décale pour centrer le cadre.
            const clone = new Clutter.Clone({source: actor});
            clone.set({
                width: buffer.width * scale, height: buffer.height * scale,
                x: (CARD - 20 - frame.width * scale) / 2 - (frame.x - buffer.x) * scale,
                y: (PREVIEW_HEIGHT - frame.height * scale) / 2 - (frame.y - buffer.y) * scale,
            });
            preview.add_child(clone);
        }
        const app = tracker.get_window_app(window);
        const image = app?.create_icon_texture(18) ?? icon('app-window', 16, COLORS.muted);
        const card = new St.Button({style_class: 'saturn-switcher-card', track_hover: true, width: CARD,
            accessible_name: window.get_title() ?? '',
            child: column('saturn-switcher-card-box', preview,
                row('saturn-entry-box', image, label(window.get_title() ?? '', 'saturn-row-title', {x_expand: true})))});
        card.connect('clicked', () => this._activate(index));
        card.connect('notify::hover', () => card.hover && this._select(index));
        return card;
    }

    _select(index) {
        this._cards[this._selected]?.remove_style_class_name('saturn-switcher-card-active');
        this._selected = Math.max(0, Math.min(this._cards.length - 1, index));
        this._cards[this._selected]?.add_style_class_name('saturn-switcher-card-active');
    }

    _activate(index) {
        const window = this._shown[index];
        this.close();
        if (window)
            Main.activateWindow(window);
    }

    _onKey(event) {
        const moves = {[Clutter.KEY_Right]: 1, [Clutter.KEY_Left]: -1, [Clutter.KEY_Tab]: 1, [Clutter.KEY_ISO_Left_Tab]: -1,
            [Clutter.KEY_Down]: this._columns, [Clutter.KEY_Up]: -this._columns};
        const symbol = event.get_key_symbol();
        const step = moves[symbol];
        // Avec du texte, gauche et droite déplacent le curseur.
        if (step !== undefined && !(this._entry.text && Math.abs(step) === 1 && [Clutter.KEY_Left, Clutter.KEY_Right].includes(symbol))) {
            const count = Math.max(1, this._cards.length);
            this._select(Math.abs(step) === 1 ? (this._selected + step + count) % count : this._selected + step);
            return Clutter.EVENT_STOP;
        }
        switch (symbol) {
        case Clutter.KEY_Escape:
            this.close();
            return Clutter.EVENT_STOP;
        case Clutter.KEY_Return:
        case Clutter.KEY_KP_Enter:
            this._activate(this._selected);
            return Clutter.EVENT_STOP;
        case Clutter.KEY_Delete:
            if (this._entry.text)
                return Clutter.EVENT_PROPAGATE;
            // Fermer comme le ferait sa croix : l'application peut demander d'enregistrer.
            this._shown[this._selected]?.delete(global.get_current_time());
            return Clutter.EVENT_STOP;
        default:
            return Clutter.EVENT_PROPAGATE;
        }
    }

    destroy() {
        this._core.disconnectObject(this);
        this._windows?.forEach(window => window.disconnectObject(this));
        if (this._grab)
            Main.popModal(this._grab);
        this._grab = null;
        this._root?.destroy();
        this._root = null;
    }
}
