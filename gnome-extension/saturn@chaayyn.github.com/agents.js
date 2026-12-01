// Agents IA : sessions, jetons et limites, dans le menu et dans l'îlot.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as BarLevel from 'resource:///org/gnome/shell/ui/barLevel.js';

import {clockTime, column, label, row} from './ui.js';

const MAX_SESSIONS = 5;
const REFRESH_MS = 10000;

/** « 950 », « 16 k », « 1,2 M ». */
export function tokens(value) {
    const amount = Number(value) || 0;
    if (amount >= 1e6)
        return `${(amount / 1e6).toLocaleString('fr-FR', {maximumFractionDigits: 1})} M`;
    return amount >= 1000 ? `${Math.round(amount / 1000)} k` : `${amount}`;
}

/** « 45 s », « 12 min », « 3 h 05 ». */
export function elapsed(seconds) {
    const minutes = Math.floor(Math.max(0, seconds) / 60);
    if (minutes < 1)
        return `${Math.max(0, Math.floor(seconds))} s`;
    if (minutes < 60)
        return `${minutes} min`;
    const hours = Math.floor(minutes / 60);
    return hours < 24 ? `${hours} h ${String(minutes % 60).padStart(2, '0')}` : `${Math.floor(hours / 24)} j`;
}

/** « à 13:15 », ou « le 4/12 » au-delà d'un jour. */
function resetTime(unix) {
    return unix - Date.now() / 1000 < 86400 ? `à ${clockTime(unix)}`
        : `le ${GLib.DateTime.new_from_unix_local(Math.round(unix)).format('%-d/%m')}`;
}

export class AgentsCard {
    constructor(core, {onBuilt = null} = {}) {
        this._core = core;
        this._onBuilt = onBuilt;
        this._clocks = [];
        this._loadedAt = Date.now();
        this.actor = column('saturn-agents');
        core.reload('agents');
        this.update('agents');
    }

    update(id) {
        if (id && id !== 'agents')
            return;
        const {tools = []} = this._core.state('agents');
        const key = JSON.stringify(tools);
        if (key === this._key)
            return;
        this._key = key;
        this._clocks = [];
        this.actor.destroy_all_children();
        // Un outil installé mais jamais utilisé n'apprend rien.
        const shown = tools.filter(tool => tool.sessions.length || tool.limits.length || tool.week.messages);
        if (shown.length === 0)
            this.actor.add_child(label('Aucune activité récente', 'saturn-hint'));
        shown.forEach((tool, index) => {
            if (index > 0)
                this.actor.add_child(new St.Widget({style_class: 'saturn-separator', x_expand: true}));
            this._tool(tool);
        });
        this.refresh();
        this._onBuilt?.();
    }

    _tool(tool) {
        const busy = Number(tool.busy);
        this.actor.add_child(row('saturn-row', label(tool.name, 'saturn-agents-name', {x_expand: true}),
            label(busy > 0 ? `${busy} en cours` : 'Au repos', busy > 0 ? 'saturn-agents-state saturn-agents-state-on' : 'saturn-agents-state')));
        for (const session of tool.sessions.slice(0, MAX_SESSIONS)) {
            const kind = session.busy ? 'busy' : session.waiting ? 'waiting' : 'idle';
            const dot = new St.Widget({style_class: `saturn-dot saturn-dot-${kind}`, y_align: Clutter.ActorAlign.CENTER});
            const clock = label('', 'saturn-mono');
            this._clocks.push([clock, session]);
            this.actor.add_child(row('saturn-agents-session', dot, label(session.label, 'saturn-row-title', {x_expand: true}), clock));
        }
        if (tool.sessions.length > MAX_SESSIONS)
            this.actor.add_child(label(`et ${tool.sessions.length - MAX_SESSIONS} de plus`, 'saturn-hint'));
        for (const limit of tool.limits) {
            const reset = limit.resets > Date.now() / 1000 ? `  ·  remise à zéro ${resetTime(limit.resets)}` : '';
            const bar = new BarLevel.BarLevel({value: limit.percent / 100, style_class: 'saturn-tile-bar', x_expand: true});
            this.actor.add_child(column('', row('saturn-row', label(`${limit.label}${reset}`, 'saturn-row-subtitle', {x_expand: true}),
                label(`${Math.round(limit.percent)}%`, 'saturn-mono')), bar));
        }
        const stats = row('saturn-agents-stats');
        stats.layout_manager.homogeneous = true;
        for (const [name, total] of [['5 heures', tool.five_hours], ['Aujourd\'hui', tool.today], ['7 jours', tool.week]]) {
            stats.add_child(column('saturn-agents-stat', label(name, 'saturn-tile-name'),
                label(tokens(Number(total.input) + Number(total.output)), 'saturn-agents-value'),
                label(`cache ${tokens(total.cache)}`, 'saturn-agents-cache')));
        }
        this.actor.add_child(stats);
    }

    refresh() {
        const now = Date.now();
        for (const [clock, session] of this._clocks)
            clock.text = session.since > 0 ? elapsed(now / 1000 - session.since) : '';
        if (now - this._loadedAt > REFRESH_MS) {
            this._loadedAt = now;
            this._core.reload('agents');
        }
    }
}

export class AgentsSection {
    constructor(core) {
        this._card = new AgentsCard(core);
        this.actor = column('saturn-card', this._card.actor);
    }

    update(id) {
        this._card.update(id);
    }

    tick() {
        this._card.refresh();
    }
}
