// L'îlot : surface noire en haut au centre, boutons ronds autour, pages au milieu.
//
// Au survol, il s'ouvre sans prendre le clavier et se referme quand la souris s'en
// va. Au clic, au raccourci ou dans la recherche, il prend une prise modale : Échap
// ou un clic ailleurs le ferme.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {DeviceChips, LevelSlider, MediaCard, Mixer, MonitorGrid} from './cards.js';
import {roundTool} from './sections.js';
import {CameraCard} from './camera.js';
import {AgentsDashboard} from './agents.js';
import {CalendarCard} from './calendar.js';
import {NetworkCard, SensorsCard} from './system.js';
import {WindowsCard} from './windows.js';
import {QuitAppsCard} from './quitapps.js';
import {TimerCard} from './timer.js';
import {COLORS, EASE, KeyedChildren, button, column, icon, label, row} from './ui.js';

const DWELL_MS = 140;
const LEAVE_MS = 450;
const OPEN_MS = 420;
const CLOSE_MS = 260;
const REFRESH_MS = 1500;

const BUTTON = 44;
const GAP = 10;
const SIDE_TOP = 29;
const BELOW = 12;
const WIDTHS = {home: 408, media: 408, clipboard: 440, system: 532, tools: 532, panel: 532, mixer: 440, timer: 408, calendar: 440, agents: 560, camera: 532, network: 440,
    sensors: 408, windows: 408, quit: 408};
const PANEL_COLUMNS = 5;
const TOOL_COLUMNS = 5;

/** Répartit des acteurs en rangées d'au plus `size`. */
function rowsOf(actors, size, styleClass, homogeneous) {
    const box = column(`${styleClass}-rows`);
    for (let start = 0; start < actors.length; start += size) {
        const line = row(styleClass);
        line.layout_manager.homogeneous = homogeneous;
        actors.slice(start, start + size).forEach(actor => line.add_child(actor));
        // Dernière rangée d'une grille : des cases vides gardent l'alignement.
        for (let k = actors.length - start; homogeneous && k < size; k++)
            line.add_child(new St.Widget({x_expand: true}));
        box.add_child(line);
    }
    return box;
}

// -- pages --------------------------------------------------------------------------------

class HomePage {
    constructor(island) {
        this._island = island;
        const {core} = island;
        this._sliders = [];
        this._levels = row('saturn-island-sliders');
        this._levels.layout_manager.homogeneous = true;
        for (const kind of core.state('island').sliders ?? []) {
            const level = new LevelSlider(core, kind);
            this._sliders.push(level);
            this._levels.add_child(level.actor);
        }
        this._media = new MediaCard(core, {art: 56});
        this._tiles = row('saturn-island-tiles');
        this._tiles.layout_manager.homogeneous = true;
        this._tools = new KeyedChildren(this._tiles, {
            key: item => `${item.id} ${item.label}`,
            create: item => roundTool(island.iconOf(item), item.label, () => island.run(item), {size: 20}),
            sync: (actor, item) => actor.setState(island.iconOf(item), island.isActive(item)),
        });
        this.actor = column('saturn-island-page', this._levels, this._media.actor, this._tiles);
        core.reload('audio');
        core.reload('brightness');
        this.update();
    }

    update() {
        const {core} = this._island;
        this._sliders.forEach(level => level.update());
        this._levels.visible = this._sliders.some(level => level.actor.visible);
        this._media.update();
        this._media.actor.visible = Boolean(core.state('island').media);
        const tiles = this._island.zone('tiles');
        this._tiles.visible = tiles.length > 0;
        this._tools.update(tiles);
    }

}

class MediaPage {
    constructor(island) {
        this._media = new MediaCard(island.core, {art: 92, styleClass: 'saturn-media saturn-media-large'});
        this._volume = new LevelSlider(island.core, 'volume');
        this.actor = column('saturn-island-page', this._media.actor, this._volume.actor);
        this._core = island.core;
    }

    update() {
        this._media.update();
        this._volume.update();
    }

}

class MixerPage {
    constructor(island) {
        this._volume = new LevelSlider(island.core, 'volume');
        this._outputs = new DeviceChips(island.core, 'output');
        this._mixer = new Mixer(island.core, {onBuilt: () => island.relayout()});
        this.actor = column('saturn-island-page', this._volume.actor, this._outputs.actor, this._mixer.actor);
        island.core.reload('audio');
    }

    update() {
        [this._volume, this._outputs, this._mixer].forEach(part => part.update());
    }
}

/** Page faite d'une seule carte, commune avec le menu. */
function cardPage(Card) {
    return class {
        constructor(island) {
            this._card = new Card(island.core, {onBuilt: () => island.relayout(), island});
            this.actor = column('saturn-island-page', this._card.actor);
        }

        update(id) {
            this._card.update?.(id);
        }

        onEvent(id, event, data) {
            this._card.onEvent?.(id, event, data);
        }

        refresh() {
            this._card.refresh?.();
        }

        destroy() {
            this._card.destroy?.();
        }
    };
}

class SystemPage {
    constructor(island) {
        this._grid = new MonitorGrid(island.core, {onBuilt: () => island.relayout()});
        this.actor = column('saturn-island-page', this._grid.actor);
    }

    refresh() {
        this._grid.refresh();
    }

    destroy() {
        this._grid.destroy();
    }
}

class ToolsPage {
    constructor(island) {
        this._island = island;
        this._holder = new St.Bin({x_expand: true});
        const edit = button({iconName: 'sliders', size: 15, color: COLORS.muted, styleClass: 'saturn-island-corner',
            accessible: 'Réglages de l\'îlot'}, () => island.core.open('settings', 'island'));
        edit.x_align = Clutter.ActorAlign.END;
        this.actor = column('saturn-island-page saturn-island-page-top', edit, this._holder);
        this.update();
    }

    update() {
        const items = this._island.zone('tools');
        const key = items.map(item => item.id).join();
        if (key === this._key) {
            items.forEach((item, k) => this._tools[k].setState(this._island.iconOf(item), this._island.isActive(item)));
            return;
        }
        this._key = key;
        const tools = this._tools = items.map(item => {
            const tool = roundTool(this._island.iconOf(item), item.label, () => this._island.run(item),
                {active: this._island.isActive(item), size: 16});
            tool.add_style_class_name('saturn-tool-grid');
            tool.x_expand = false;
            return tool;
        });
        const grid = rowsOf(tools, TOOL_COLUMNS, 'saturn-island-tools', false);
        grid.get_children().forEach(line => {
            line.x_expand = false;
            line.x_align = Clutter.ActorAlign.CENTER;
        });
        const previous = this._holder.get_child();
        this._holder.set_child(grid);
        previous?.destroy();
    }
}

class ClipboardPage {
    constructor(island) {
        this._island = island;
        this._list = column('saturn-list');
        this.actor = column('saturn-island-page', this._list,
            button({text: 'Tout l\'historique', expand: true}, () => island.core.open('clipboard')));
        this._load();
    }

    onEvent(id, event) {
        if (id === 'clipboard' && event === 'history-changed')
            this._load();
    }

    async _load() {
        const {core} = this._island;
        const result = await core.call('clipboard', 'list', {limit: 7}, true);
        if (!result || !this._list)
            return;
        this._list.destroy_all_children();
        if (result.items.length === 0)
            this._list.add_child(label('L\'historique est vide', 'saturn-hint'));
        for (const item of result.items) {
            const entry = new St.Button({style_class: 'saturn-entry', x_expand: true, can_focus: true,
                accessible_name: item.preview || item.kind,
                child: row('saturn-entry-box', icon('paste-text', 14, COLORS.faint),
                    label(item.preview || '—', 'saturn-entry-label', {x_expand: true}))});
            entry.connect('clicked', () => {
                this._island.close();
                core.call('clipboard', 'copy', {id: Number(item.id)});
            });
            this._list.add_child(entry);
        }
        this._island.relayout();
    }

    destroy() {
        this._list = null;
    }
}

/** Grille de tous les éléments, avec retour et recherche. */
class PanelPage {
    constructor(island) {
        this._island = island;
        this._entry = new St.Entry({style_class: 'saturn-island-search', hint_text: 'Rechercher', can_focus: true,
            visible: false, y_align: Clutter.ActorAlign.CENTER});
        this._entry.clutter_text.connect('text-changed', () => this.update());
        this._entry.clutter_text.connect('activate', () => {
            const first = this._items()[0];
            if (first)
                island.run(first);
        });
        const header = row('saturn-island-header',
            button({iconName: 'chevron-left', size: 15, color: COLORS.muted, styleClass: 'saturn-island-corner',
                accessible: 'Retour'}, () => island.show('home')),
            button({iconName: 'search', size: 15, color: COLORS.muted, styleClass: 'saturn-island-corner',
                accessible: 'Rechercher'}, () => this.search()),
            this._entry);
        this._holder = new St.Bin({x_expand: true});
        // Beaucoup de tuiles : elles défilent plutôt que de dépasser l'écran.
        this._scroll = new St.ScrollView({hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true, x_expand: true,
            child: column('', this._holder)});
        this.actor = column('saturn-island-page saturn-island-page-top', header, this._scroll);
        this.update();
    }

    search() {
        this._entry.visible = true;
        this._island.grab();
        this._entry.grab_key_focus();
    }

    _items() {
        const fold = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
        const words = fold(this._entry.text).split(/\s+/).filter(word => word);
        return this._island.zone('panel').filter(item => words.every(word => fold(item.label).includes(word)));
    }

    update() {
        const items = this._items();
        const key = items.map(item => item.id).join();
        if (key === this._key) {
            items.forEach((item, k) => this._tiles[k].setState(item));
            return;
        }
        this._key = key;
        this._tiles = items.map(item => this._tile(item));
        const grid = items.length ? rowsOf(this._tiles, PANEL_COLUMNS, 'saturn-panel-row', true)
            : label('Aucun résultat', 'saturn-hint');
        const previous = this._holder.get_child();
        this._holder.set_child(grid);
        previous?.destroy();
        const [, natural] = grid.get_preferred_height(WIDTHS.panel - 30);
        this._scroll.height = Math.min(natural + 2, Math.round(Main.layoutManager.primaryMonitor.height * 0.56));
        this._island.relayout();
    }

    _tile(item) {
        const caption = label(item.label, 'saturn-panel-label', {x_align: Clutter.ActorAlign.CENTER});
        caption.clutter_text.line_wrap = true;
        caption.clutter_text.line_alignment = 1;
        caption.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        const image = icon(this._island.iconOf(item), 22, '#d4d5d9');
        image.x_align = Clutter.ActorAlign.CENTER;
        const middle = new St.Bin({child: caption, y_expand: true, x_expand: true});
        const shortcut = label(item.shortcut || ' ', 'saturn-panel-shortcut', {x_align: Clutter.ActorAlign.CENTER});
        shortcut.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        const tile = new St.Button({style_class: 'saturn-panel-tile', can_focus: true, track_hover: true, x_expand: true,
            accessible_name: item.label,
            child: column('', image, middle, shortcut)});
        tile.setState = next => {
            const active = next.kind === 'page' && next.target === this._island.previousPage || this._island.isActive(next);
            const name = this._island.iconOf(next);
            if (tile.shown === `${name} ${active}`)
                return;
            tile.shown = `${name} ${active}`;
            image.setIcon(name, '#d4d5d9');
            if (active)
                tile.add_style_class_name('saturn-panel-tile-active');
            else
                tile.remove_style_class_name('saturn-panel-tile-active');
        };
        tile.setState(item);
        tile.connect('clicked', () => this._island.run(item));
        return tile;
    }
}

const PAGES = {home: HomePage, media: MediaPage, system: SystemPage, tools: ToolsPage, clipboard: ClipboardPage,
    panel: PanelPage, mixer: MixerPage, timer: cardPage(TimerCard), calendar: cardPage(CalendarCard),
    agents: cardPage(AgentsDashboard), camera: cardPage(CameraCard),
    network: cardPage(NetworkCard), sensors: cardPage(SensorsCard), windows: cardPage(WindowsCard),
    quit: cardPage(QuitAppsCard)};

// -- îlot -----------------------------------------------------------------------------------

export class Island {
    constructor(core) {
        this.core = core;
        core.islandPages = Object.keys(PAGES);
        this.page = 'home';
        this.previousPage = 'home';
        this._content = null;
        this._root = null;
        this._grab = null;
        this._timers = {};

        this._handle = new St.Button({style_class: 'saturn-island-handle', track_hover: true,
            accessible_name: 'Ouvrir l\'îlot', child: new St.Widget({style_class: 'saturn-island-grip'})});
        this._handle.connect('notify::hover', () => this._onHandleHover());
        this._handle.connect('clicked', () => this.open({grab: true}));
        Main.layoutManager.addTopChrome(this._handle, {trackFullscreen: true});

        // Aussi émis quand GNOME Shell détruit la languette lui-même (fermeture de session).
        this._handle.connect('destroy', () => this._dispose());

        Main.layoutManager.connectObject('monitors-changed', () => this._placeHandle(), this);
        Main.overview.connectObject('showing', () => this.close(), this);
        core.connectObject(
            'changed', (_core, id) => this._onChanged(id),
            'close-surfaces', () => this.close(),
            'open-island', (_core, page) => this.openAt(page),
            'module-event', (_core, id, event) => this._content?.onEvent?.(id, event), this);
        this._placeHandle();
        this._onChanged('');
    }

    get isOpen() {
        return this._root !== null;
    }

    get _scale() {
        return Number(this.core.state('island').scale ?? 1);
    }

    // -- catalogue -----------------------------------------------------------------------

    _item(id) {
        return (this.core.state('island').items ?? []).find(item => item.id === id);
    }

    zone(name) {
        return (this.core.state('island')[name] ?? []).map(id => this._item(id)).filter(item => item);
    }

    isActive(item) {
        switch (item.kind) {
        case 'awake': return Boolean(this.core.state('keep_awake').active);
        case 'mute': return Boolean(this.core.state('audio').muted);
        case 'quick': return Boolean(this.core.quick(item.target)?.active);
        case 'page': return item.target === 'timer' && Boolean(this.core.state('timer').running);
        default: return false;
        }
    }

    iconOf(item) {
        return item.kind === 'mute' && this.isActive(item) ? 'volume-off' : item.icon;
    }

    /** Depuis la barre de commande : une page ouvre l'îlot. */
    runDetached(item) {
        if (item.kind === 'page')
            this.openAt(item.target);
        else
            this.run(item);
    }

    /** Exécute un élément du catalogue. */
    run(item) {
        const {core} = this;
        switch (item.kind) {
        case 'page':
            this.show(this.page === item.target && item.target !== 'home' ? 'home' : item.target);
            break;
        case 'open':
            core.open(item.target);
            break;
        case 'settings':
            core.open('settings', item.target);
            break;
        case 'awake':
            core.update('keep_awake', this.isActive(item) ? 'stop' : 'start');
            break;
        case 'mute':
            core.update('audio', 'set', {muted: !this.isActive(item)});
            break;
        case 'quick':
            if (item.target === 'lock')
                this.close();
            core.runQuick(item.target);
            break;
        case 'call': {
            const [module, action] = item.target.split('.');
            const direct = {color_picker: () => core.pickColor(), cleaning: () => core.startCleaning(),
                paste_plain: () => core.pastePlain()}[module];
            if (direct)
                direct();
            else
                core.call(module, action);
            break;
        }
        }
    }

    // -- ouverture ---------------------------------------------------------------------------

    toggle() {
        if (this.isOpen)
            this.close();
        else
            this.open({grab: true});
    }

    open({grab = false, page = 'home'} = {}) {
        if (!this.core.running('island') || Main.overview.visible)
            return;
        if (this.isOpen) {
            if (grab)
                this.grab();
            return;
        }
        this.page = page;
        this.previousPage = 'home';
        this._build();
        this.core.reload('quick_actions');
        if (grab)
            this.grab();
        this._every('refresh', REFRESH_MS, () => this._content?.refresh?.());
    }

    /** Ouvre à une page (l'accueil si elle est inconnue). */
    openAt(page) {
        const known = PAGES[page] ? page : 'home';
        if (this.isOpen)
            this.show(known);
        this.open({grab: true, page: known});
    }

    close() {
        if (!this.isOpen)
            return;
        this._stop('leave');
        this._stop('refresh');
        this._ungrab();
        this._content?.destroy?.();
        this._content = null;
        const root = this._root;
        this._root = null;
        root.reactive = false;
        this._surface.ease({translation_y: -this._surface.height, duration: CLOSE_MS, mode: EASE});
        root.ease({opacity: 0, duration: CLOSE_MS, mode: EASE, onStopped: () => root.destroy()});
        this._handle.ease({opacity: 255, duration: CLOSE_MS, mode: EASE});
    }

    grab() {
        if (this._grab || !this._root)
            return;
        const grab = Main.pushModal(this._root, {actionMode: Shell.ActionMode.POPUP});
        if (grab.is_revoked?.()) {
            Main.popModal(grab);
            return;
        }
        this._grab = grab;
        this._stop('leave');
        this._root.grab_key_focus();
    }

    _ungrab() {
        if (this._grab)
            Main.popModal(this._grab);
        this._grab = null;
    }

    show(page) {
        if (!this.isOpen || page === this.page || !PAGES[page])
            return;
        this.previousPage = this.page;
        this.page = page;
        this._fill(true);
        this._buildButtons();
        this.relayout();
    }

    // -- construction -----------------------------------------------------------------------------

    _build() {
        const root = new St.Widget({style_class: 'saturn-island-root', reactive: true, track_hover: true, can_focus: true,
            layout_manager: new Clutter.FixedLayout(), opacity: 0});
        this._root = root;
        this._surface = new St.Bin({style_class: 'saturn-island', reactive: true, x_expand: true, clip_to_allocation: true});
        root.add_child(this._surface);
        this._buttons = {left: [], right: [], bottom: []};
        root.connect('notify::hover', () => this._onLeave());
        root.connect('key-press-event', (_actor, event) => {
            if (event.get_key_symbol() !== Clutter.KEY_Escape)
                return Clutter.EVENT_PROPAGATE;
            if (this.page === 'home')
                this.close();
            else
                this.show('home');
            return Clutter.EVENT_STOP;
        });
        // Avec la prise modale, les clics hors de l'îlot arrivent ici aussi.
        root.connect('captured-event', (_actor, event) => {
            if (!this._grab || ![Clutter.EventType.BUTTON_PRESS, Clutter.EventType.TOUCH_BEGIN].includes(event.type()))
                return Clutter.EVENT_PROPAGATE;
            const target = global.stage.get_event_actor(event);
            if (target !== root && root.contains(target))
                return Clutter.EVENT_PROPAGATE;
            this.close();
            return Clutter.EVENT_STOP;
        });
        Main.layoutManager.addTopChrome(root, {trackFullscreen: true});
        this._fill(false);
        this._buildButtons();
        this.relayout(false);
        this._surface.translation_y = -this._surface.height;
        this._surface.ease({translation_y: 0, duration: OPEN_MS, mode: EASE});
        root.ease({opacity: 255, duration: OPEN_MS, mode: EASE});
        this._handle.ease({opacity: 0, duration: CLOSE_MS, mode: EASE});
    }

    _fill(animate) {
        this._content?.destroy?.();
        this._content = null;  // une page en construction ne doit pas être mesurée
        const previous = this._surface.get_child();
        this._content = new PAGES[this.page](this);
        const {actor} = this._content;
        actor.y_align = Clutter.ActorAlign.START;
        this._surface.set_child(actor);
        previous?.destroy();
        if (animate) {
            actor.opacity = 0;
            actor.ease({opacity: 255, duration: OPEN_MS, mode: EASE});
        }
    }

    _buildButtons() {
        for (const zone of ['left', 'right', 'bottom']) {
            const items = this.zone(zone);
            const key = items.map(item => item.id).join();
            if (key !== this._buttons[zone].key) {
                this._buttons[zone].forEach(each => each.destroy());
                this._buttons[zone] = items.map(item => this._button(item));
                this._buttons[zone].key = key;
            }
            this._buttons[zone].forEach((actor, k) => this._syncButton(actor, items[k], zone));
        }
    }

    _button(item) {
        const actor = button({iconName: item.icon, size: 20, color: COLORS.white, styleClass: 'saturn-island-button',
            accessible: item.label}, () => this.run(item));
        this._root.add_child(actor);
        return actor;
    }

    _syncButton(actor, item, zone) {
        const here = item.kind === 'page' && item.target === this.page;
        const active = this.isActive(item);
        const name = here && zone !== 'right' ? 'undo' : this.iconOf(item);
        if (actor.shown === `${name} ${active} ${here}`)
            return;
        actor.shown = `${name} ${active} ${here}`;
        actor.image.setIcon(name, active ? '#7fb0ff' : COLORS.white);
        if (here || active)
            actor.add_style_class_name('saturn-island-button-active');
        else
            actor.remove_style_class_name('saturn-island-button-active');
    }

    /** Place la surface et les boutons ; appelé aussi quand une page change de hauteur. */
    relayout(animate = true) {
        if (!this.isOpen || !this._content)
            return;
        const monitor = Main.layoutManager.primaryMonitor;
        const side = BUTTON + GAP;
        const width = WIDTHS[this.page];
        // Le contenu, pas la surface : celle-ci a déjà une hauteur imposée.
        const [, natural] = this._content.actor.get_preferred_height(width - 2);
        const columns = Math.max(this._buttons.left.length, this._buttons.right.length) * (BUTTON + GAP) + SIDE_TOP;
        const height = Math.round(Math.max(natural + 1, 150));
        const total = Math.max(height + BELOW + BUTTON + 4, columns);
        const move = (actor, values) => {
            if (animate)
                actor.ease({...values, duration: OPEN_MS, mode: EASE});
            else
                actor.set(values);
        };
        this._root.set_position(monitor.x + Math.round((monitor.width - width) / 2) - side, monitor.y);
        this._root.set_size(width + side * 2, total);
        // Tout grandit ensemble, comme dans l'aperçu des Réglages.
        const fit = Math.min(this._scale, (monitor.width - 24) / (width + side * 2));
        this._root.set_pivot_point(0.5, 0);
        this._root.set_scale(fit, fit);
        move(this._surface, {x: side, y: 0, width, height});
        this._buttons.left.forEach((actor, k) => move(actor, {x: 0, y: SIDE_TOP + k * (BUTTON + GAP)}));
        this._buttons.right.forEach((actor, k) => move(actor, {x: width + side + GAP, y: SIDE_TOP + k * (BUTTON + GAP)}));
        const count = this._buttons.bottom.length;
        const start = side + (width - count * BUTTON - (count - 1) * GAP) / 2;
        this._buttons.bottom.forEach((actor, k) => move(actor, {x: Math.round(start + k * (BUTTON + GAP)), y: height + BELOW}));
    }

    // -- survol ------------------------------------------------------------------------------------

    _placeHandle() {
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;
        this._handle.set_position(monitor.x + Math.round((monitor.width - 132) / 2), monitor.y + Main.panel.height);
    }

    _onHandleHover() {
        this._stop('dwell');
        if (!this._handle.hover || this.core.state('island').trigger !== 'hover')
            return;
        this._after('dwell', DWELL_MS, () => this._handle.hover && this.open());
    }

    _onLeave() {
        this._stop('leave');
        if (this._root?.hover || this._grab)
            return;
        this._after('leave', LEAVE_MS, () => {
            if (this._root && !this._root.hover && !this._grab)
                this.close();
        });
    }

    _onChanged(id) {
        const running = this.core.running('island');
        this._handle.visible = running && this.core.state('island').trigger !== 'shortcut' &&
            this.core.states.island !== undefined;
        if (!running) {
            this.close();
            return;
        }
        if (!this.isOpen)
            return;
        this._content?.update?.(id);
        if (['island', 'keep_awake', 'audio', 'quick_actions', 'timer'].includes(id))
            this._buildButtons();
        this.relayout(false);
    }

    // -- minuteurs ------------------------------------------------------------------------------------

    _after(name, ms, callback) {
        this._stop(name);
        this._timers[name] = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            delete this._timers[name];
            callback();
            return GLib.SOURCE_REMOVE;
        });
    }

    _every(name, ms, callback) {
        this._stop(name);
        this._timers[name] = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            callback();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stop(name) {
        if (this._timers[name])
            GLib.source_remove(this._timers[name]);
        delete this._timers[name];
    }

    destroy() {
        this._dispose();
        const root = this._root;
        this._root = null;
        root?.destroy();
        this._handle.destroy();
    }

    _dispose() {
        if (this._disposed)
            return;
        this._disposed = true;
        this.core.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        Main.overview.disconnectObject(this);
        Object.keys(this._timers).forEach(name => this._stop(name));
        this._ungrab();
        this._content?.destroy?.();
        this._content = null;
    }
}
