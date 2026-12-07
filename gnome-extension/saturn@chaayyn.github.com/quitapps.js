// Quitter des applis : la liste des applis ouvertes, à fermer une par une ou en lot.
// Une demande normale (l'action « quit » de l'appli, sinon la fermeture de ses fenêtres) :
// une appli peut encore demander d'enregistrer. Jamais d'arrêt forcé.

import GLib from 'gi://GLib';
import Shell from 'gi://Shell';

import {appKey, appWindows} from './dock.js';
import {COLORS, KeyedChildren, button, column, label, row} from './ui.js';

const MODULE = 'quit_apps';
const ARMED_MS = 3000;
// Saturn lui-même et le Shell ne se ferment pas d'ici.
const NEVER = new Set(['saturn', 'org.gnome.Shell', 'gnome-shell']);

export function quitApp(app) {
    if (app.state === Shell.AppState.RUNNING && app.request_quit())
        return 'request';
    const windows = appWindows(app);
    windows.forEach(window => window.delete(global.get_current_time()));
    return windows.length ? 'close' : 'none';
}

/** Bouton qui demande un second clic avant d'agir. */
function armed(text, accessible, run) {
    let timer = 0;
    const actor = button({text, styleClass: 'saturn-btn saturn-btn-large', accessible, expand: true}, () => {
        if (timer) {
            GLib.source_remove(timer);
            timer = 0;
            actor.remove_style_class_name('saturn-btn-danger');
            actor.caption.text = actor.text0;
            run();
            return;
        }
        actor.add_style_class_name('saturn-btn-danger');
        actor.caption.text = 'Confirmer ?';
        timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ARMED_MS, () => {
            timer = 0;
            actor.remove_style_class_name('saturn-btn-danger');
            actor.caption.text = actor.text0;
            return GLib.SOURCE_REMOVE;
        });
    });
    actor.text0 = text;
    actor.connect('destroy', () => timer && GLib.source_remove(timer));
    return actor;
}

export class QuitAppsCard {
    constructor(core, {onBuilt = null} = {}) {
        this._core = core;
        this._onBuilt = onBuilt;
        this._list = column('saturn-quit-list');
        this._rows = new KeyedChildren(this._list, {
            key: app => app.get_id(),
            create: app => this._row(app),
            sync: (actor, app) => {
                const count = appWindows(app).length;
                const text = count === 0 ? 'en arrière-plan' : count === 1 ? '1 fenêtre' : `${count} fenêtres`;
                if (actor.detail.text !== text)
                    actor.detail.text = text;
            },
        });
        this._empty = label('Aucune appli ouverte', 'saturn-hint');
        this._all = armed('Tout quitter', 'Quitter toutes les applis', () => this._quitAll(false));
        this._others = armed('Tout sauf l\'appli active', 'Quitter toutes les applis sauf l\'appli active', () => this._quitAll(true));
        this.actor = column('saturn-quit', this._list, this._empty, row('saturn-footer', this._others, this._all));
        Shell.AppSystem.get_default().connectObject('app-state-changed', () => this.update(), this);
        global.display.connectObject('notify::focus-window', () => this._syncFooter(), this);
        this.update();
    }

    _apps() {
        // Les applis gardées restent dans la liste (on peut les fermer une à une) ; seul le lot les épargne.
        return Shell.AppSystem.get_default().get_running()
            .filter(app => !NEVER.has(appKey(app)))
            .sort((a, b) => a.get_name().localeCompare(b.get_name()));
    }

    _row(app) {
        const detail = label('', 'saturn-row-subtitle');
        const actor = row('saturn-quit-row', app.create_icon_texture(22),
            column('', label(app.get_name(), 'saturn-row-title', {x_expand: true}), detail),
            button({iconName: 'x', size: 14, color: COLORS.muted, styleClass: 'saturn-island-corner',
                accessible: `Quitter ${app.get_name()}`}, () => quitApp(app)));
        actor.detail = detail;
        return actor;
    }

    update(id) {
        if (id && id !== MODULE)
            return;
        const apps = this._apps();
        this._rows.update(apps);
        this._empty.visible = apps.length === 0;
        this._syncFooter();
        this._onBuilt?.();
    }

    _syncFooter() {
        const active = Shell.WindowTracker.get_default().focus_app;
        const others = this._apps().filter(app => app !== active);
        this._others.visible = Boolean(active) && others.length > 0;
        this._all.reactive = this._apps().length > 0;
    }

    _quitAll(keepActive) {
        const active = Shell.WindowTracker.get_default().focus_app;
        const keep = new Set(this._core.setting(MODULE, 'keep') ?? []);
        for (const app of this._apps()) {
            if ((keepActive && app === active) || keep.has(appKey(app)))
                continue;
            quitApp(app);
        }
    }

    destroy() {
        Shell.AppSystem.get_default().disconnectObject(this);
        global.display.disconnectObject(this);
    }
}

