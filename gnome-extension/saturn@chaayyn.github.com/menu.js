// Menu de la barre du haut : logo, onglets d'icônes, une section, Réglages et Quitter.
// Un onglet n'existe que si au moins une de ses fonctions tourne.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {outdated} from './build.js';
import {BarValues} from './bar.js';
import {SECTIONS} from './sections.js';
import {COLORS, EASE, button, column, label, row, wrapped} from './ui.js';

export const SaturnIndicator = GObject.registerClass(
class SaturnIndicator extends PanelMenu.Button {
    _init(extension, core) {
        super._init(0.5, 'Saturn');
        this._core = core;
        this._tab = '';
        this._section = null;
        this._tickId = 0;

        const logo = new Gio.FileIcon({file: Gio.File.new_for_path(`${extension.path}/icons/saturn-symbolic.svg`)});
        this._icon = new St.Icon({gicon: logo, style_class: 'system-status-icon saturn-panel-icon'});
        this._bar = new BarValues(core);
        const box = new St.BoxLayout({style_class: 'panel-status-indicators-box'});
        box.add_child(this._icon);
        box.add_child(this._bar.actor);
        this.add_child(box);
        this.menu.actor.add_style_class_name('saturn-menu');

        const item = new PopupMenu.PopupBaseMenuItem({reactive: false, can_focus: false, style_class: 'saturn-root'});
        this._root = column('saturn-root-box');
        item.add_child(this._root);
        this.menu.addMenuItem(item);

        this._root.add_child(new St.Icon({gicon: logo, icon_size: 44, style_class: 'saturn-logo',
            x_align: Clutter.ActorAlign.CENTER}));
        this._tabs = row('saturn-tabs');
        this._root.add_child(this._tabs);
        this._update = wrapped('Saturn a été mis à jour : fermez la session et reconnectez-vous.', 'saturn-update');
        this._update.visible = false;
        this._root.add_child(this._update);
        this._title = label('', 'saturn-section-title');
        this._root.add_child(this._title);
        // Une section ne peut pas élargir le menu : sa largeur minimale ne compte pas, et ce qui
        // dépasserait encore est coupé au bord plutôt que de sortir du fond. Trop haute pour
        // l'écran, elle défile.
        this._holder = new St.Bin({x_expand: true, min_width: 0});
        const content = column('', this._holder);
        this._scroll = new St.ScrollView({hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true,
            x_expand: true, min_width: 0, clip_to_allocation: true, child: content});
        // Le contenu défilant prend la largeur du menu, pas sa largeur naturelle.
        this._scroll.connect('notify::width', () => {
            if (this._scroll.width > 0 && content.width !== this._scroll.width)
                content.width = this._scroll.width;
        });
        this._root.add_child(this._scroll);
        this.menu.connectObject('open-state-changed', (_menu, open) => open && this._fitHeight(), this);
        this._quit = button({text: 'Quitter', iconName: 'power', color: COLORS.muted,
            styleClass: 'saturn-btn saturn-btn-large', expand: true}, () => core.quit());
        this._root.add_child(row('saturn-footer',
            button({text: 'Réglages', iconName: 'settings', color: COLORS.muted,
                styleClass: 'saturn-btn saturn-btn-large', expand: true}, () => core.open('settings')),
            this._quit));

        core.connectObject(
            'changed', (_core, id) => this._onChanged(id),
            'close-surfaces', () => this.menu.close(),
            'module-event', (_core, id, event) => this.menu.isOpen && this._section?.onEvent?.(id, event),
            this);
        this.menu.connect('open-state-changed', (_menu, open) => this._onOpen(open));
        // Aussi émis quand GNOME Shell détruit l'indicateur lui-même (fermeture de session).
        this.connect('destroy', () => this._teardown());
        this._onChanged('');
    }

    get _available() {
        return SECTIONS.filter(section => section.modules.some(id => this._core.running(id)) &&
            (section.shown?.(this._core) ?? true));
    }

    selectTab(id, animate = true) {
        this._tab = id;
        this._buildTabs();
        this._buildSection(animate);
    }

    _onOpen(open) {
        if (!open) {
            this._stopTick();
            return;
        }
        if (this._core.online)
            this._core.refresh();
        this._update.visible = outdated();
        this._buildSection(false);
        this._tickId ||= GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 1, () => {
            this._section?.tick?.();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stopTick() {
        if (this._tickId)
            GLib.source_remove(this._tickId);
        this._tickId = 0;
    }

    _onChanged(id) {
        const online = this._core.online;
        this._bar.update(id);
        this._icon.opacity = online ? 255 : 140;
        if (this._core.state('keep_awake').active)
            this._icon.add_style_class_name('saturn-panel-icon-awake');
        else
            this._icon.remove_style_class_name('saturn-panel-icon-awake');
        this._quit.visible = online;

        const ids = `${online} ${this._available.map(section => section.id).join()}`;
        if (ids !== this._known) {
            this._known = ids;
            if (!this._available.some(section => section.id === this._tab))
                this._tab = this._available[0]?.id ?? '';
            this._buildTabs();
            this._buildSection(false);
        } else if (!online) {
            this._buildSection(false);
        } else if (this.menu.isOpen) {
            this._section?.update?.(id);
        }
    }

    _buildTabs() {
        this._tabs.destroy_all_children();
        const sections = this._available;
        this._tabs.visible = sections.length > 1;
        for (const section of sections) {
            const active = section.id === this._tab;
            this._tabs.add_child(button({iconName: section.icon, size: 17,
                color: active ? COLORS.accent : COLORS.muted, accessible: section.title, expand: true,
                styleClass: active ? 'saturn-tab saturn-tab-active' : 'saturn-tab',
            }, () => this.selectTab(section.id)));
        }
    }

    _buildSection(animate) {
        this._section?.destroy?.();
        this._section = null;
        const spec = this._core.online ? this._available.find(section => section.id === this._tab) : null;
        this._title.visible = Boolean(spec);
        if (!spec) {
            this._setContent(this._core.online ? this._empty() : this._offline());
            return;
        }
        this._title.text = spec.title.toUpperCase();
        this._section = new spec.Section(this._core);
        const {actor} = this._section;
        this._setContent(actor);
        if (animate) {
            actor.set({opacity: 0, translation_y: 6});
            actor.ease({opacity: 255, translation_y: 0, duration: 320, mode: EASE});
        }
    }

    _setContent(actor) {
        const previous = this._holder.get_child();
        this._holder.set_child(actor);
        previous?.destroy();
        this._fitHeight();
    }

    /** Hauteur de la section : ce qui reste de l'écran une fois le logo, les onglets et le bas placés. */
    _fitHeight() {
        const monitor = Main.layoutManager.findMonitorForActor(this) ?? Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;
        const work = Main.layoutManager.getWorkAreaForMonitor(monitor.index);
        const [, rootHeight] = this._root.get_preferred_height(-1);
        const [, sectionHeight] = this._holder.get_preferred_height(-1);
        const available = Math.max(160, work.height - (rootHeight - sectionHeight) - 48);
        const style = `max-height: ${Math.round(available)}px;`;
        if (this._scroll.style !== style)
            this._scroll.style = style;
    }

    _empty() {
        return column('saturn-card', wrapped('Aucune fonction active. Choisissez-les dans les Réglages.', 'saturn-hint'));
    }

    _offline() {
        return column('saturn-card saturn-offline',
            label('Saturn est arrêté', 'saturn-headline'),
            wrapped('Ses fonctions reprendront dès que saturnd tournera.', 'saturn-hint'),
            button({text: this._core.starting ? 'Démarrage…' : 'Démarrer', iconName: 'power', color: COLORS.white,
                styleClass: 'saturn-btn saturn-btn-primary'}, () => this._core.startDaemon(true)));
    }

    _teardown() {
        this._stopTick();
        this._bar.destroy();
        this._section?.destroy?.();
        this._section = null;
        this._core?.disconnectObject(this);
    }
});
