// Valeurs à côté de l'icône, dans la barre du haut.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';

import {bytes} from './cards.js';
import {COLORS, duration, icon, label} from './ui.js';

const MEASURES = {
    cpu: ['cpu', sample => `${Math.round(sample.cpu * 100)}%`],
    memory: ['memory', sample => `${Math.round(sample.memory * 100)}%`],
    network: ['globe', sample => `↓${bytes(sample.down)} ↑${bytes(sample.up)}`],
    battery: ['battery', sample => sample.battery === undefined ? '' : `${Math.round(sample.battery * 100)}%`],
};

export class BarValues {
    constructor(core) {
        this._core = core;
        this._cells = new Map();
        this._sample = null;
        this._timers = {};
        this.actor = new St.BoxLayout({style_class: 'saturn-bar', y_align: Clutter.ActorAlign.CENTER});
        this.update('');
    }

    update(id) {
        if (id && !['menubar', 'monitor', 'timer', 'agents'].includes(id))
            return;
        const {items = [], interval = 3} = this._core.state('menubar');
        const key = `${items.join()} ${interval}`;
        if (key !== this._key) {
            this._key = key;
            this._build(items);
            this._stop('sample');
            if (items.some(item => MEASURES[item])) {
                this._measure();
                this._every('sample', Number(interval) * 1000, () => this._measure());
            }
        }
        this._show();
    }

    _build(items) {
        this.actor.destroy_all_children();
        this._cells.clear();
        for (const item of items) {
            const name = MEASURES[item]?.[0] ?? item;
            const text = label('', 'saturn-bar-value');
            const box = new St.BoxLayout({style_class: 'saturn-bar-cell', visible: false});
            box.add_child(icon(name, 13, COLORS.text));
            box.add_child(text);
            this.actor.add_child(box);
            this._cells.set(item, [box, text]);
        }
    }

    async _measure() {
        if (this._busy)
            return;
        this._busy = true;
        const sample = await this._core.call('monitor', 'sample', {}, true);
        this._busy = false;
        if (this._gone)
            return;
        this._sample = sample;
        this._show();
    }

    _text(item) {
        if (MEASURES[item])
            return this._sample ? MEASURES[item][1](this._sample) : '';
        if (item === 'timer') {
            const {running, until} = this._core.state('timer');
            return running ? duration(Math.ceil(until - Date.now() / 1000)) : '';
        }
        const busy = Number(this._core.state('agents').busy ?? 0);
        return busy > 0 ? `${busy}` : '';
    }

    _show() {
        for (const [item, [box, text]] of this._cells) {
            const value = this._text(item);
            box.visible = value !== '';
            if (text.text !== value)
                text.text = value;
        }
        this.actor.visible = [...this._cells.values()].some(([box]) => box.visible);
        // Une seconde par seconde, seulement pendant un minuteur.
        const ticking = this._cells.has('timer') && Boolean(this._core.state('timer').running);
        if (ticking && !this._timers.tick)
            this._every('tick', 1000, () => this._show());
        else if (!ticking)
            this._stop('tick');
    }

    _every(name, ms, action) {
        this._stop(name);
        this._timers[name] = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            action();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stop(name) {
        if (this._timers[name])
            GLib.source_remove(this._timers[name]);
        delete this._timers[name];
    }

    destroy() {
        this._gone = true;
        Object.keys(this._timers).forEach(name => this._stop(name));
    }
}
