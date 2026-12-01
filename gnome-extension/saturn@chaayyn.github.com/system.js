// Réseau et températures, dans le menu et dans l'îlot. Rien n'est refait à chaque
// mesure : les lignes sont mises à jour sur place.

import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as BarLevel from 'resource:///org/gnome/shell/ui/barLevel.js';

import {MonitorGrid, bytes} from './cards.js';
import {COLORS, KeyedChildren, button, column, icon, label, row} from './ui.js';

const HISTORY = 48;
const PERIOD_MS = 1500;
const KIND_ICONS = {wifi: 'wifi', ethernet: 'ethernet-port', vpn: 'shield', virtual: 'network'};

/** Relit `module.status` tant que l'acteur est à l'écran. */
class Polled {
    constructor(core, module, actor, {onBuilt = null} = {}) {
        this._core = core;
        this._module = module;
        this._onBuilt = onBuilt;
        this.actor = actor;
        actor.connect('notify::mapped', () => this._watch());
        actor.connect('destroy', () => {
            this._gone = true;
            this._stop();
        });
    }

    _watch() {
        this._stop();
        if (!this.actor.mapped)
            return;
        this._poll();
        this._id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, PERIOD_MS, () => {
            this._poll();
            return GLib.SOURCE_CONTINUE;
        });
    }

    async _poll() {
        if (this._busy || !this._core.running(this._module))
            return;
        this._busy = true;
        const state = await this._core.call(this._module, 'status', {}, true);
        this._busy = false;
        if (state && !this._gone)
            this.show(state);
    }

    _stop() {
        if (this._id)
            GLib.source_remove(this._id);
        this._id = 0;
    }
}

export class NetworkCard extends Polled {
    constructor(core, options = {}) {
        const actor = column('saturn-network');
        super(core, 'network', actor, options);
        this._history = [];
        this._kind = icon('network', 15, COLORS.muted);
        this._name = label('', 'saturn-agents-name', {x_expand: true});
        this._interface = label('', 'saturn-mono');
        this._down = label('', 'saturn-network-down');
        this._up = label('', 'saturn-network-up');
        this._graph = new St.DrawingArea({style_class: 'saturn-network-graph', x_expand: true, height: 44});
        this._graph.connect('repaint', area => this._paint(area));
        this._rows = column('saturn-list');
        this._addresses = new KeyedChildren(this._rows, {
            key: entry => entry.what,
            create: entry => this._address(entry),
            sync: (line, entry) => {
                if (line.value.text !== entry.value)
                    line.value.text = entry.value;
            },
        });
        this._rates = row('saturn-network-rates', this._down, this._up);
        actor.add_child(row('saturn-row', this._kind, this._name, this._interface));
        actor.add_child(this._graph);
        actor.add_child(this._rates);
        actor.add_child(this._rows);
    }

    show(state) {
        const on = Boolean(state.connected);
        this._kind.setIcon(on ? KIND_ICONS[state.kind] ?? 'network' : 'unplug', COLORS.muted);
        this._name.text = on ? state.name || {wifi: 'Wi-Fi', ethernet: 'Filaire', vpn: 'VPN'}[state.kind] || 'Réseau' : 'Hors ligne';
        this._interface.text = state.interface;
        this._down.text = `↓ ${bytes(state.down, '/s')}`;
        this._up.text = `↑ ${bytes(state.up, '/s')}`;
        this._history.push([Number(state.down), Number(state.up)]);
        this._history.splice(0, this._history.length - HISTORY);
        this._graph.queue_repaint();
        const shown = [['ipv4', 'Adresse locale', state.ipv4], ['ipv6', 'IPv6', state.ipv6], ['gateway', 'Passerelle', state.gateway]]
            .filter(([, , value]) => value).map(([what, name, value]) => ({what, name, value}));
        this._addresses.update(shown);
        const shape = `${on} ${shown.map(each => each.what).join()}`;
        this._graph.visible = this._rates.visible = on;
        if (shape !== this._shape) {
            this._shape = shape;
            this._onBuilt?.();
        }
    }

    _address({what, name, value}) {
        const text = label(value, 'saturn-mono', {x_expand: true, x_align: Clutter.ActorAlign.END});
        text.clutter_text.ellipsize = Pango.EllipsizeMode.MIDDLE;
        const line = new St.Button({style_class: 'saturn-entry', x_expand: true, can_focus: true,
            accessible_name: `Copier : ${name}`,
            child: row('saturn-entry-box', label(name, 'saturn-entry-label'), text,
                icon('copy', 12, COLORS.faint))});
        line.value = text;
        line.connect('clicked', () => this._core.copied(this._core.call('network', 'copy', {what})));
        return line;
    }

    _paint(area) {
        const cr = area.get_context();
        const [width, height] = area.get_surface_size();
        const peak = Math.max(20000, ...this._history.flat());
        const step = width / (HISTORY - 1);
        const start = width - (this._history.length - 1) * step;
        [[0, '#3478f6'], [1, '#9c9da3']].forEach(([index, color]) => {
            if (this._history.length < 2)
                return;
            const [, tint] = Cogl.Color.from_string(color);
            const y = k => height - 2 - this._history[k][index] / peak * (height - 4);
            cr.setSourceRGBA(tint.red / 255, tint.green / 255, tint.blue / 255, 1);
            cr.setLineWidth(1.5);
            cr.moveTo(start, y(0));
            for (let k = 1; k < this._history.length; k++)
                cr.lineTo(start + k * step, y(k));
            cr.stroke();
            if (index === 0) {
                cr.setSourceRGBA(tint.red / 255, tint.green / 255, tint.blue / 255, 0.16);
                cr.moveTo(start, height);
                for (let k = 0; k < this._history.length; k++)
                    cr.lineTo(start + k * step, y(k));
                cr.lineTo(width, height);
                cr.fill();
            }
        });
        cr.$dispose();
    }
}

export class SensorsCard extends Polled {
    constructor(core, options = {}) {
        const actor = column('saturn-sensors');
        super(core, 'sensors', actor, options);
        this._heat = column('saturn-sensors');
        this._fans = column('saturn-list');
        this._empty = label('Aucun capteur lisible', 'saturn-hint');
        this._empty.visible = false;
        this._temperatures = new KeyedChildren(this._heat, {
            key: entry => entry.id,
            create: entry => {
                const value = label('', 'saturn-mono');
                const bar = new BarLevel.BarLevel({value: 0, style_class: 'saturn-tile-bar', x_expand: true});
                const line = column('', row('saturn-row saturn-sensor-row', label(entry.label, 'saturn-row-title', {x_expand: true}), value), bar);
                Object.assign(line, {value, bar});
                return line;
            },
            sync: (line, entry) => {
                line.value.text = `${Math.round(entry.value)} °C`;
                line.bar.value = Math.max(0, Math.min(1, (entry.value - 20) / 80));
                const hot = entry.value >= (entry.critical > 0 ? entry.critical - 10 : 85);
                line.value.style = hot ? 'color: #ff9f43;' : '';
            },
        });
        this._speeds = new KeyedChildren(this._fans, {
            key: entry => entry.id,
            create: entry => {
                const value = label('', 'saturn-mono');
                const line = row('saturn-row saturn-sensor-row', icon('fan', 14, COLORS.muted),
                    label(entry.label, 'saturn-row-title', {x_expand: true}), value);
                line.value = value;
                return line;
            },
            sync: (line, entry) => {
                line.value.text = entry.rpm > 0 ? `${Math.round(entry.rpm)} tr/min` : 'Arrêté';
            },
        });
        [this._heat, this._fans, this._empty].forEach(each => actor.add_child(each));
    }

    show({temperatures, fans}) {
        this._temperatures.update(temperatures);
        this._speeds.update(fans);
        this._heat.visible = temperatures.length > 0;
        this._fans.visible = fans.length > 0;
        this._empty.visible = !this._heat.visible && !this._fans.visible;
        const shape = [...temperatures, ...fans].map(each => each.id).join();
        if (shape !== this._shape) {
            this._shape = shape;
            this._onBuilt?.();
        }
    }
}

const PARTS = [['monitor', 'Moniteur'], ['network', 'Réseau'], ['sensors', 'Températures']];

/** Un volet à la fois : les trois ensemble dépasseraient l'écran. */
export class SystemSection {
    constructor(core) {
        this._core = core;
        this._holder = new St.Bin({x_expand: true});
        this._chips = new Map();
        const chips = row('saturn-chips');
        for (const [id, text] of PARTS.filter(([module]) => core.running(module))) {
            const chip = button({text, styleClass: 'saturn-chip', expand: true}, () => this._show(id));
            this._chips.set(id, chip);
            chips.add_child(chip);
        }
        chips.visible = this._chips.size > 1;
        this.actor = column('saturn-section', chips, this._holder);
        this._show(this._chips.keys().next().value);
    }

    _show(id) {
        if (id === this._shown)
            return;
        this._shown = id;
        this._chips.forEach((chip, key) => {
            chip.checked = key === id;
        });
        this._grid?.destroy();
        this._grid = id === 'monitor' ? new MonitorGrid(this._core, {compact: true}) : null;
        const previous = this._holder.get_child();
        this._holder.set_child(this._grid?.actor ??
            column('saturn-card', new (id === 'network' ? NetworkCard : SensorsCard)(this._core).actor));
        previous?.destroy();
    }

    tick() {
        this._grid?.refresh();
    }

    destroy() {
        this._grid?.destroy();
    }
}
