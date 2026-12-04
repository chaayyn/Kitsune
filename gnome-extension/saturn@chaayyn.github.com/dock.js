// Le dock : aperçus au survol, clic sur l'appli active, protection contre Ctrl+Q / Ctrl+W et
// fermeture des applis à leur dernière fenêtre.
//
// Saturn ne remplace aucun dock et ne touche pas à leurs réglages : il reconnaît les icônes de
// tous ceux qui reposent sur le dash de GNOME (le dash d'origine, Dash to Dock, Dash2Dock…).

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Dash from 'resource:///org/gnome/shell/ui/dash.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {COLORS, EASE, KeyedChildren, button, column, defaultSeat, icon, label, row} from './ui.js';

const MODULE = 'windows';
const DWELL_MS = 380;
const LEAVE_MS = 300;
const RESCAN_MS = 400;
const THUMB_W = 196;
const THUMB_H = 118;
const DOUBLE_MS = 1500;
const HOLD_MS = 700;
const REPEAT_GAP_MS = 260;
const PASS_DELAY_MS = 180;
const QUIT_DELAY_MS = 1500;
const DASH_TO_DOCK = 'dash-to-dock@micxgx.gmail.com';
const DASH2DOCK = 'dash2dock-lite@icedman.github.com';
const TILING = ['tiling-assistant@leleat-on-github', 'tilingshell@ferrarodomenico.com', 'gtile@vibou', 'pop-shell@system76.com'];

/** « firefox-esr », sans « .desktop ». */
export function appKey(app) {
    return (app?.get_id() ?? '').replace(/\.desktop$/, '');
}

function listed(core, key, app) {
    const id = appKey(app);
    return Boolean(id) && (core.setting(MODULE, key) ?? []).includes(id);
}

/** Fenêtres d'une appli qu'un dock montrerait : tous les espaces de travail. */
export function appWindows(app) {
    return app.get_windows().filter(window => !window.skip_taskbar &&
        [Meta.WindowType.NORMAL, Meta.WindowType.DIALOG].includes(window.window_type))
        .sort((a, b) => a.get_stable_sequence() - b.get_stable_sequence());
}

function extensionActive(uuid) {
    return Main.extensionManager.lookup(uuid)?.state === 1;  // ExtensionState.ACTIVE
}

/** Réglages d'une autre extension, en lecture : son schéma est dans son dossier. */
function extensionSettings(uuid, schema) {
    try {
        return Main.extensionManager.lookup(uuid)?.stateObj?.getSettings?.(schema) ?? null;
    } catch {
        return null;
    }
}

// -- icônes des docks ------------------------------------------------------------------------

/** Icônes d'appli des docks : hors aperçu des activités et hors fenêtres. */
function dockIcons() {
    const found = [];
    const skip = new Set([global.window_group, Main.layoutManager.overviewGroup].filter(Boolean));
    const walk = actor => {
        for (const child of actor.get_children()) {
            if (skip.has(child))
                continue;
            if (child instanceof Dash.DashIcon && child.app)
                found.push(child);
            else
                walk(child);
        }
    };
    walk(Main.layoutManager.uiGroup);
    return found;
}

// -- aperçu ------------------------------------------------------------------------------------

class Preview {
    constructor(owner) {
        this._owner = owner;
        this.actor = null;
        this._app = null;
    }

    get visible() {
        return this.actor !== null;
    }

    get hovered() {
        return this.actor?.hover ?? false;
    }

    show(dockIcon) {
        const app = dockIcon.app;
        if (this._app === app && this.actor) {
            this._place(dockIcon);
            return;
        }
        this.hide(false);
        this._app = app;
        const core = this._owner.core;
        this._protect = button({iconName: 'shield', size: 14, color: COLORS.muted, styleClass: 'saturn-dock-toggle',
            accessible: 'Protéger contre Ctrl+Q'}, () => this._toggle('protect_apps'));
        this._quit = button({iconName: 'power', size: 14, color: COLORS.muted, styleClass: 'saturn-dock-toggle',
            accessible: 'Quitter à la fermeture de la dernière fenêtre'}, () => this._toggle('quit_apps'));
        const head = row('saturn-dock-head', app.create_icon_texture(16),
            label(app.get_name(), 'saturn-dock-app', {x_expand: true}), this._protect, this._quit);
        this._cards = row('saturn-dock-cards');
        this._empty = label('Aucune fenêtre ouverte', 'saturn-hint');
        this._windows = new KeyedChildren(this._cards, {
            key: window => window.get_stable_sequence(),
            create: window => this._card(window),
            sync: (card, window) => this._syncCard(card, window),
        });
        this.actor = column('saturn-dock-preview', head, this._cards, this._empty);
        this.actor.set({reactive: true, track_hover: true, opacity: 0});
        this.actor.connect('notify::hover', () => this._owner.pointerMoved());
        Main.layoutManager.addTopChrome(this.actor);
        app.connectObject('windows-changed', () => this._refresh(), this);
        core.connectObject('changed', (_core, id) => id === MODULE && this._syncToggles(), this);
        this._refresh();
        this._syncToggles();
        this._place(dockIcon);
        this.actor.ease({opacity: 255, duration: 220, mode: EASE});
    }

    _refresh() {
        if (!this.actor)
            return;
        const windows = appWindows(this._app);
        this._windows.update(windows);
        this._cards.visible = windows.length > 0;
        this._empty.visible = windows.length === 0;
    }

    _syncToggles() {
        const core = this._owner.core;
        for (const [actor, key] of [[this._protect, 'protect_apps'], [this._quit, 'quit_apps']]) {
            const on = listed(core, key, this._app);
            actor.checked = on;
            actor.image?.setIcon(key === 'protect_apps' ? 'shield' : 'power', on ? COLORS.accent : COLORS.muted);
        }
        this._protect.visible = core.setting(MODULE, 'protect') !== 'off';
    }

    _toggle(list) {
        this._owner.core.call(MODULE, 'toggle_app', {list, app: appKey(this._app)});
    }

    _card(window) {
        const holder = new St.Widget({style_class: 'saturn-dock-thumb', layout_manager: new Clutter.BinLayout(),
            width: THUMB_W, height: THUMB_H});
        const source = window.get_compositor_private();
        if (source) {
            // Vignette vivante, aux proportions de la fenêtre.
            const frame = window.get_frame_rect();
            const scale = Math.min(THUMB_W / Math.max(1, frame.width), THUMB_H / Math.max(1, frame.height), 1);
            const clone = new Clutter.Clone({source, width: Math.round(source.width * scale),
                height: Math.round(source.height * scale), x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER, x_expand: true, y_expand: true});
            holder.add_child(clone);
        }
        const title = label('', 'saturn-dock-title', {x_expand: true});
        const where = label('', 'saturn-dock-where');
        const tools = row('saturn-dock-tools',
            this._tool('minus', 'Réduire', () => window.minimize()),
            this._tool('panel-left', 'Moitié gauche', () => this._place_(window, 'left')),
            this._tool('panel-right', 'Moitié droite', () => this._place_(window, 'right')),
            this._tool('maximize', 'Agrandir', () => this._place_(window, 'maximize')),
            this._tool('x', 'Fermer', () => window.delete(global.get_current_time())));
        tools.opacity = 0;
        const body = column('saturn-dock-card-body', holder, row('', title, where), tools);
        const card = new St.Button({style_class: 'saturn-dock-card', child: body, can_focus: true, track_hover: true,
            accessible_name: window.get_title() ?? ''});
        card.connect('clicked', () => {
            Main.activateWindow(window);
            this._owner.hidePreview();
        });
        card.connect('notify::hover', () => tools.ease({opacity: card.hover ? 255 : 0, duration: 180, mode: EASE}));
        Object.assign(card, {title, where});
        return card;
    }

    _syncCard(card, window) {
        const text = window.get_title() || this._app.get_name();
        if (card.title.text !== text)
            card.title.text = text;
        const workspace = window.get_workspace();
        const active = global.workspace_manager.get_active_workspace();
        const where = window.minimized ? 'réduite'
            : workspace && workspace !== active ? `espace ${workspace.index() + 1}` : '';
        if (card.where.text !== where)
            card.where.text = where;
    }

    _tool(name, accessible, run) {
        return button({iconName: name, size: 13, color: COLORS.text, styleClass: 'saturn-dock-tool', accessible}, run);
    }

    _place_(window, id) {
        Main.activateWindow(window);
        this._owner.placer?.apply(id, window);
        this._owner.hidePreview();
    }

    /** Au-dessus d'une icône en bas de l'écran, à côté d'une icône sur un bord. */
    _place(dockIcon) {
        const [ix, iy] = dockIcon.get_transformed_position();
        const [iw, ih] = dockIcon.get_transformed_size();
        const monitor = Main.layoutManager.findMonitorForActor(dockIcon) ?? Main.layoutManager.primaryMonitor;
        const [, , width, height] = this.actor.get_preferred_size();
        const cx = ix + iw / 2;
        const cy = iy + ih / 2;
        const edges = {
            bottom: monitor.y + monitor.height - cy, top: cy - monitor.y,
            left: cx - monitor.x, right: monitor.x + monitor.width - cx,
        };
        const side = Object.entries(edges).sort((a, b) => a[1] - b[1])[0][0];
        const gap = 10;
        let x = cx - width / 2;
        let y = cy - height / 2;
        if (side === 'bottom')
            y = iy - height - gap;
        else if (side === 'top')
            y = iy + ih + gap;
        else if (side === 'left')
            x = ix + iw + gap;
        else
            x = ix - width - gap;
        x = Math.max(monitor.x + 8, Math.min(x, monitor.x + monitor.width - width - 8));
        y = Math.max(monitor.y + 8, Math.min(y, monitor.y + monitor.height - height - 8));
        this.actor.set_position(Math.round(x), Math.round(y));
    }

    hide(animate = true) {
        const actor = this.actor;
        if (!actor)
            return;
        this._app?.disconnectObject(this);
        this._owner.core.disconnectObject(this);
        this.actor = null;
        this._app = null;
        if (!animate) {
            actor.destroy();
            return;
        }
        actor.ease({opacity: 0, duration: 160, mode: EASE, onComplete: () => actor.destroy()});
    }
}

// -- docks -------------------------------------------------------------------------------------

export class DockWatcher {
    constructor(core, placer) {
        this.core = core;
        this.placer = placer;
        this._icons = new Map();
        this._boxes = new Set();
        this._preview = new Preview(this);
        this._dwell = 0;
        this._leave = 0;
        this._rescan = 0;
        this._pressed = null;
        this._hovered = null;
        Main.extensionManager.connectObject('extension-state-changed', () => this.scheduleScan(), this);
        Main.layoutManager.connectObject('monitors-changed', () => this.scheduleScan(), this);
        core.connectObject('changed', (_core, id) => id === MODULE && this._report(), this);
        // Les docks peuvent arriver après Saturn.
        this.scheduleScan(1500);
    }

    get _enabled() {
        return this.core.running(MODULE);
    }

    scheduleScan(delay = RESCAN_MS) {
        if (this._rescan)
            GLib.source_remove(this._rescan);
        this._rescan = GLib.timeout_add(GLib.PRIORITY_DEFAULT_IDLE, delay, () => {
            this._rescan = 0;
            this._scan();
            return GLib.SOURCE_REMOVE;
        });
    }

    _scan() {
        const icons = new Set(dockIcons());
        for (const [dockIcon, ids] of this._icons) {
            if (!icons.has(dockIcon)) {
                ids.forEach(id => dockIcon.disconnect(id));
                this._icons.delete(dockIcon);
            }
        }
        for (const dockIcon of icons) {
            if (this._icons.has(dockIcon))
                continue;
            this._icons.set(dockIcon, [
                dockIcon.connect('notify::hover', () => this._onHover(dockIcon)),
                dockIcon.connect('button-press-event', (_actor, event) => this._onPress(dockIcon, event)),
                dockIcon.connect('button-release-event', (_actor, event) => this._onRelease(dockIcon, event)),
                dockIcon.connect('destroy', () => {
                    this._icons.delete(dockIcon);
                    if (this._hovered === dockIcon)
                        this.hidePreview();
                }),
            ]);
            // Une icône ajoutée plus tard (appli lancée) passe par la boîte de son dock.
            const box = dockIcon.get_parent()?.get_parent();
            if (box && !this._boxes.has(box)) {
                this._boxes.add(box);
                box.connectObject('child-added', () => this.scheduleScan(), 'destroy', () => this._boxes.delete(box), this);
            }
        }
        this._report();
    }

    /** Conflits avec les autres extensions, montrés dans les Réglages : Saturn ne les modifie pas. */
    _report() {
        if (!this._enabled)
            return;
        const conflicts = [];
        const dtd = extensionActive(DASH_TO_DOCK) ? extensionSettings(DASH_TO_DOCK, 'org.gnome.shell.extensions.dash-to-dock') : null;
        if (dtd && extensionActive(DASH2DOCK))
            conflicts.push('Deux docks sont actifs : Dash to Dock et Dash2Dock. Saturn suit les icônes des deux.');
        if (dtd && this.core.setting(MODULE, 'dock_previews') !== false && safeBoolean(dtd, 'show-windows-preview'))
            conflicts.push('Dash to Dock montre aussi ses aperçus au survol : désactivez ceux de Saturn ou les siens.');
        const click = dtd ? safeString(dtd, 'click-action') : '';
        if (click && click !== 'focus-or-previews' && click !== 'skip' && (this.core.setting(MODULE, 'dock_click') ?? 'default') !== 'default')
            conflicts.push(`Dash to Dock gère aussi le clic (${click}) : le réglage de Saturn passe devant sur l'appli active.`);
        const tiling = TILING.find(uuid => extensionActive(uuid));
        if (tiling && this.core.setting(MODULE, 'drag') === true && (this.core.setting(MODULE, 'drag_key') ?? 'none') === 'none')
            conflicts.push('Une autre extension aimante déjà les fenêtres : choisissez une touche à maintenir, ou désactivez l\'aimantation.');
        const key = conflicts.join('\n');
        if (key !== this._reported) {
            this._reported = key;
            this.core.call(MODULE, 'environment', {conflicts}, true);
        }
    }

    // -- survol --------------------------------------------------------------------------------

    _onHover(dockIcon) {
        if (dockIcon.hover) {
            this._hovered = dockIcon;
            this._clear('_leave');
            if (!this._enabled || this.core.setting(MODULE, 'dock_previews') === false)
                return;
            this._clear('_dwell');
            const delay = this._preview.visible ? 60 : DWELL_MS;
            this._dwell = GLib.timeout_add(GLib.PRIORITY_DEFAULT, delay, () => {
                this._dwell = 0;
                if (dockIcon.hover && !this._pressed)
                    this._preview.show(dockIcon);
                return GLib.SOURCE_REMOVE;
            });
        } else {
            this._clear('_dwell');
            this.pointerMoved();
        }
    }

    /** Le pointeur a quitté une icône ou l'aperçu : on ferme s'il n'est plus sur aucun des deux. */
    pointerMoved() {
        this._clear('_leave');
        this._leave = GLib.timeout_add(GLib.PRIORITY_DEFAULT, LEAVE_MS, () => {
            this._leave = 0;
            if (!this._preview.hovered && !(this._hovered?.hover))
                this.hidePreview();
            return GLib.SOURCE_REMOVE;
        });
    }

    hidePreview() {
        this._clear('_dwell');
        this._preview.hide();
    }

    _clear(name) {
        if (this[name]) {
            GLib.source_remove(this[name]);
            this[name] = 0;
        }
    }

    // -- clic ------------------------------------------------------------------------------------

    _onPress(dockIcon, event) {
        const mode = this.core.setting(MODULE, 'dock_click') ?? 'default';
        if (!this._enabled || mode === 'default' || event.get_button() !== Clutter.BUTTON_PRIMARY)
            return Clutter.EVENT_PROPAGATE;
        if (event.get_state() & (Clutter.ModifierType.SHIFT_MASK | Clutter.ModifierType.CONTROL_MASK))
            return Clutter.EVENT_PROPAGATE;
        const app = dockIcon.app;
        // Seulement pour l'appli active qui a des fenêtres ici : sinon le dock fait son travail.
        if (Shell.WindowTracker.get_default().focus_app !== app || this._here(app).length === 0)
            return Clutter.EVENT_PROPAGATE;
        this._pressed = dockIcon;
        this.hidePreview();
        return Clutter.EVENT_STOP;
    }

    _onRelease(dockIcon, event) {
        if (this._pressed !== dockIcon)
            return Clutter.EVENT_PROPAGATE;
        this._pressed = null;
        if (event.get_button() === Clutter.BUTTON_PRIMARY)
            this.clickActive(dockIcon.app, this.core.setting(MODULE, 'dock_click'));
        return Clutter.EVENT_STOP;
    }

    _here(app) {
        const active = global.workspace_manager.get_active_workspace();
        return appWindows(app).filter(window => window.get_workspace() === active || window.is_on_all_workspaces());
    }

    clickActive(app, mode) {
        const here = this._here(app);
        const focused = global.display.focus_window;
        if (mode === 'hide') {
            here.forEach(window => window.minimize());
        } else if (mode === 'cycle' && here.length > 1) {
            // Une seule fenêtre : rien à faire défiler, elle se réduit.
            Main.activateWindow(here[(here.indexOf(focused) + 1) % here.length]);
        } else if (focused && here.includes(focused)) {
            focused.minimize();
        } else {
            here[0]?.minimize();
        }
    }

    destroy() {
        this.hidePreview();
        ['_dwell', '_leave', '_rescan'].forEach(name => this._clear(name));
        for (const [dockIcon, ids] of this._icons)
            ids.forEach(id => dockIcon.disconnect(id));
        this._icons.clear();
        this._boxes.forEach(box => box.disconnectObject(this));
        this._boxes.clear();
        Main.extensionManager.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        this.core.disconnectObject(this);
    }
}

function safeBoolean(settings, key) {
    try {
        return settings.get_boolean(key);
    } catch {
        return false;
    }
}

function safeString(settings, key) {
    try {
        return settings.get_string(key);
    } catch {
        return '';
    }
}

// -- protection contre Ctrl+Q / Ctrl+W --------------------------------------------------------

/**
 * Les raccourcis ne sont pris que pendant qu'une appli protégée a le focus : les autres ne voient
 * aucune différence. Confirmé, Ctrl+W est renvoyé à l'appli (la touche Ctrl est encore enfoncée) ;
 * Ctrl+Q fait de même en double appui, et quitte l'appli en la priant de le faire en maintien.
 */
export class CloseGuard {
    constructor(core, settings) {
        this._core = core;
        this._settings = settings;
        this._grabbed = new Set();
        this._armed = null;
        this._hold = null;
        this._regrab = 0;
        this._keyboard = null;  // créé au premier renvoi d'un raccourci
        global.display.connectObject('notify::focus-window', () => this.sync(), this);
        core.connectObject('changed', (_core, id) => id === MODULE && this.sync(), this);
        this.sync();
    }

    _wanted() {
        const app = Shell.WindowTracker.get_default().focus_app;
        const mode = this._core.setting(MODULE, 'protect') ?? 'off';
        if (!this._core.running(MODULE) || mode === 'off' || !listed(this._core, 'protect_apps', app))
            return new Set();
        return new Set(this._core.setting(MODULE, 'protect_close') ? ['guard-quit', 'guard-close'] : ['guard-quit']);
    }

    sync() {
        if (this._regrab)
            return;
        const wanted = this._wanted();
        for (const key of [...this._grabbed]) {
            if (!wanted.has(key))
                this._release(key);
        }
        for (const key of wanted) {
            if (!this._grabbed.has(key)) {
                Main.wm.addKeybinding(key, this._settings, Meta.KeyBindingFlags.NONE, Shell.ActionMode.NORMAL,
                    () => this._pressed(key));
                this._grabbed.add(key);
            }
        }
        this._armed = null;
    }

    _release(key) {
        Main.wm.removeKeybinding(key);
        this._grabbed.delete(key);
    }

    _pressed(key) {
        const now = GLib.get_monotonic_time() / 1000;
        const app = Shell.WindowTracker.get_default().focus_app;
        const mode = this._core.setting(MODULE, 'protect');
        const letter = key === 'guard-quit' ? 'Q' : 'W';
        // Ctrl+W se confirme toujours par un double appui : un maintien répèterait la fermeture.
        if (mode === 'hold' && key === 'guard-quit') {
            if (!this._hold || now - this._hold.last > REPEAT_GAP_MS)
                this._hold = {start: now, last: now, done: false};
            this._hold.last = now;
            if (this._hold.done)
                return;
            if (now - this._hold.start >= HOLD_MS) {
                this._hold.done = true;
                this._quit(app);
            } else if (now === this._hold.start) {
                this._osd(`Maintenez Ctrl+${letter} pour quitter ${app?.get_name() ?? ''}`);
            }
            return;
        }
        if (this._armed?.key === key && now - this._armed.at < DOUBLE_MS) {
            this._armed = null;
            this._pass(key);
            return;
        }
        this._armed = {key, at: now};
        this._osd(key === 'guard-quit' ? `Ctrl+Q encore une fois pour quitter ${app?.get_name() ?? ''}`
            : 'Ctrl+W encore une fois pour fermer');
    }

    /**
     * Rend le raccourci à l'appli : il est lâché, puis renvoyé en entier une fois la lettre
     * relâchée (GNOME ignore l'appui d'une touche encore enfoncée). Ctrl est renvoyé avec : s'il
     * est encore tenu, GNOME ignore aussi ce doublon, et la lettre ne part jamais seule.
     */
    _pass(key) {
        const keyval = key === 'guard-quit' ? Clutter.KEY_q : Clutter.KEY_w;
        [...this._grabbed].forEach(each => this._release(each));
        this._regrab = GLib.timeout_add(GLib.PRIORITY_DEFAULT, PASS_DELAY_MS, () => {
            const time = GLib.get_monotonic_time();
            this._keyboard ??= defaultSeat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
            const send = (value, state, offset) => this._keyboard.notify_keyval(time + offset, value, state);
            send(Clutter.KEY_Control_L, Clutter.KeyState.PRESSED, 0);
            send(keyval, Clutter.KeyState.PRESSED, 10);
            send(keyval, Clutter.KeyState.RELEASED, 20);
            send(Clutter.KEY_Control_L, Clutter.KeyState.RELEASED, 30);
            this._regrab = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 250, () => {
                this._regrab = 0;
                this.sync();
                return GLib.SOURCE_REMOVE;
            });
            return GLib.SOURCE_REMOVE;
        });
    }

    _quit(app) {
        if (!app)
            return;
        if (!app.request_quit())
            appWindows(app).forEach(window => window.delete(global.get_current_time()));
    }

    _osd(text) {
        Main.osdWindowManager.showOne(Main.layoutManager.primaryIndex, null, text, null);
    }

    destroy() {
        if (this._regrab)
            GLib.source_remove(this._regrab);
        this._regrab = 0;
        [...this._grabbed].forEach(key => this._release(key));
        global.display.disconnectObject(this);
        this._core.disconnectObject(this);
        this._keyboard?.run_dispose();
        this._keyboard = null;
    }
}

// -- quitter à la dernière fenêtre ---------------------------------------------------------------

/** Les applis choisies sont priées de quitter quand leur dernière fenêtre se ferme. */
export class QuitOnClose {
    constructor(core) {
        this._core = core;
        this._watched = new Map();
        this._timers = new Map();
        Shell.AppSystem.get_default().connectObject('app-state-changed', () => this.sync(), this);
        core.connectObject('changed', (_core, id) => id === MODULE && this.sync(), this);
        this.sync();
    }

    sync() {
        const ids = this._core.running(MODULE) ? new Set(this._core.setting(MODULE, 'quit_apps') ?? []) : new Set();
        const system = Shell.AppSystem.get_default();
        const apps = new Set([...ids].map(id => system.lookup_app(`${id}.desktop`) ?? system.lookup_app(id)).filter(Boolean));
        for (const app of [...this._watched.keys()]) {
            if (!apps.has(app)) {
                app.disconnectObject(this);
                this._watched.delete(app);
            }
        }
        for (const app of apps) {
            if (this._watched.has(app))
                continue;
            this._watched.set(app, this._seen(app));
            app.connectObject('windows-changed', () => this._changed(app), this);
        }
    }

    /** Nombre de fenêtres et processus vus : une fois la dernière fermée, GNOME ne les donne plus. */
    _seen(app) {
        const windows = appWindows(app);
        const pids = new Set(windows.map(window => window.get_pid()).filter(pid => pid > 0));
        return {count: windows.length, pids: pids.size ? pids : this._watched.get(app)?.pids ?? new Set()};
    }

    _changed(app) {
        const before = this._watched.get(app) ?? {count: 0, pids: new Set()};
        const now = this._seen(app);
        this._watched.set(app, now);
        if (now.count > 0 || before.count === 0 || this._timers.has(app))
            return;
        // Une appli qui remplace sa fenêtre en ouvre une autre aussitôt : on attend un peu.
        this._timers.set(app, GLib.timeout_add(GLib.PRIORITY_DEFAULT, QUIT_DELAY_MS, () => {
            this._timers.delete(app);
            if (appWindows(app).length === 0)
                this.quit(app, before.pids);
            return GLib.SOURCE_REMOVE;
        }));
    }

    /**
     * Par l'appli elle-même si elle le permet (action « quit » de GApplication), sinon par un
     * signal de fin, que l'appli traite comme une demande de quitter. Jamais par un arrêt forcé.
     */
    quit(app, pids = new Set()) {
        if (app.state === Shell.AppState.RUNNING && app.request_quit())
            return 'request';
        const name = appKey(app);
        if (Gio.DBus.session && /^[A-Za-z_][\w-]*(\.[A-Za-z_][\w-]*)+$/.test(name)) {
            Gio.DBus.session.call(name, `/${name.replaceAll('.', '/').replaceAll('-', '_')}`, 'org.gtk.Actions',
                'Activate', new GLib.Variant('(sava{sv})', ['quit', [], {}]), null, Gio.DBusCallFlags.NO_AUTO_START,
                2000, null, (connection, result) => {
                    try {
                        connection.call_finish(result);
                    } catch {
                        this._terminate(pids);
                    }
                });
            return 'action';
        }
        return this._terminate(pids);
    }

    _terminate(pids) {
        const alive = [...pids].filter(pid => GLib.file_test(`/proc/${pid}`, GLib.FileTest.EXISTS));
        if (!alive.length)
            return 'none';
        try {
            GLib.spawn_async(null, ['kill', '-TERM', ...alive.map(String)], null, GLib.SpawnFlags.SEARCH_PATH, null);
        } catch (error) {
            logError(error, 'Saturn : fin de l\'appli');
        }
        return 'term';
    }

    destroy() {
        this._timers.forEach(id => GLib.source_remove(id));
        this._timers.clear();
        this._watched.forEach((_count, app) => app.disconnectObject(this));
        this._watched.clear();
        Shell.AppSystem.get_default().disconnectObject(this);
        this._core.disconnectObject(this);
    }
}
