// Agents IA : sessions, jetons et limites, dans le menu et dans l'îlot.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as BarLevel from 'resource:///org/gnome/shell/ui/barLevel.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {COLORS, EASE, KeyedChildren, button, clockTime, column, icon, label, row} from './ui.js';

const MAX_SESSIONS = 5;
const REFRESH_MS = 10000;

/** « 950 », « 16 k », « 1,2 M », « 456 M », « 1,6 Md », « 12 Md » : quatre chiffres au plus. */
export function tokens(value) {
    const amount = Number(value) || 0;
    const short = (number, unit) => `${number.toLocaleString('fr-FR', {maximumFractionDigits: number >= 100 ? 0 : 1})} ${unit}`;
    if (amount >= 1e9)
        return short(amount / 1e9, 'Md');
    if (amount >= 1e6)
        return short(amount / 1e6, 'M');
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
            // Trois colonnes de même largeur : un texte trop long se termine par « … » au lieu
            // d'élargir le menu.
            stats.add_child(column('saturn-agents-stat', label(name, 'saturn-tile-name', {x_expand: true}),
                label(tokens(Number(total.input) + Number(total.output)), 'saturn-agents-value', {x_expand: true}),
                label(`cache ${tokens(total.cache)}`, 'saturn-agents-cache', {x_expand: true})));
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

// -- tableau de bord de l'îlot -----------------------------------------------------------

const PERIODS = [['today', 'Aujourd\'hui'], ['week', '7 jours'], ['month', '30 jours']];
const WEEKDAYS = ['dim.', 'lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.'];
const TREND_HEIGHT = 92;
const DASH_REFRESH_MS = 10000;
/** Largeur utile du volet (560 moins ses marges et la barre de défilement) : le contenu ne doit pas l'élargir. */
const DASH_WIDTH = 522;
const GRID_GAP = 10;

/** « $2,00 » : valeur API, en dollars comme les prix publics. */
export function money(value) {
    return `$${(Number(value) || 0).toLocaleString('fr-FR', {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
}

/** « à l'instant », « il y a 12 min », « il y a 3 h », « il y a 2 j », « il y a 2 sem. ». */
export function ago(unix) {
    if (!unix)
        return 'jamais';
    const minutes = Math.floor((Date.now() / 1000 - unix) / 60);
    if (minutes < 1)
        return 'à l\'instant';
    if (minutes < 60)
        return `il y a ${minutes} min`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24)
        return `il y a ${hours} h`;
    const days = Math.floor(hours / 24);
    return days < 14 ? `il y a ${days} j` : `il y a ${Math.floor(days / 7)} sem.`;
}

/** « 22h 27min » avant la remise à zéro. */
function countdown(unix) {
    const minutes = Math.max(0, Math.floor((unix - Date.now() / 1000) / 60));
    const hours = Math.floor(minutes / 60);
    if (hours >= 48)
        return `${Math.floor(hours / 24)} j ${hours % 24}h`;
    return hours > 0 ? `${hours}h ${String(minutes % 60).padStart(2, '0')}min` : `${minutes}min`;
}

let iconTheme = null;

/** L'icône de l'appli installée, lue dans le thème d'icônes ; à défaut, celle de Saturn. */
function toolIcon(tool, size) {
    iconTheme ??= new St.IconTheme();
    const name = (tool.icons ?? []).find(candidate => iconTheme.has_icon(candidate));
    if (name)
        return new St.Icon({icon_name: name, icon_size: size, y_align: Clutter.ActorAlign.CENTER});
    return icon('agents', size, COLORS.muted);
}

/** Texte qui ne change l'acteur que si le texte change. */
function setText(actor, text) {
    if (actor.text !== text)
        actor.text = text;
}

function card(styleClass, iconActor, title, ...rest) {
    const head = row('saturn-dash-head', iconActor, label(title, 'saturn-dash-title', {x_expand: true}), ...rest);
    return column(`saturn-dash-card ${styleClass}`, head);
}

/** Carte d'un outil : formule, limite de la semaine, ou à défaut ses jetons. */
class ToolCard {
    constructor(tool) {
        this._badge = label('', 'saturn-dash-badge', {visible: false});
        this.actor = card('saturn-dash-tool', toolIcon(tool, 18), tool.name, this._badge);
        this.actor.get_first_child().get_child_at_index(1).clutter_text.ellipsize = 3;
        this._limitName = label('', 'saturn-dash-muted');
        // Le compte à rebours se raccourcit plutôt que le reste.
        this._reset = label('', 'saturn-dash-faint', {x_expand: true});
        this._left = label('', 'saturn-dash-strong');
        this._bar = new BarLevel.BarLevel({value: 0, style_class: 'saturn-dash-bar', x_expand: true});
        this._limit = column('saturn-dash-limit',
            row('saturn-dash-line', this._limitName, icon('refresh-cw', 11, COLORS.faint), this._reset, this._left),
            this._bar);
        this._value = label('', 'saturn-dash-amount');
        this._detail = label('', 'saturn-dash-muted');
        this._usage = column('saturn-dash-usage', this._value, this._detail,
            label('Limite non disponible localement', 'saturn-dash-faint'));
        this._updated = label('', 'saturn-dash-faint');
        this.actor.add_child(this._limit);
        this.actor.add_child(this._usage);
        this.actor.add_child(this._updated);
    }

    sync(tool, period) {
        this._tool = tool;
        setText(this._badge, tool.plan || '');
        this._badge.visible = Boolean(tool.plan);
        // La plus longue fenêtre, comme « Semaine ».
        const limit = [...tool.limits].sort((a, b) => b.label === 'Semaine' ? 1 : a.label === 'Semaine' ? -1 : 0)[0];
        this._limit.visible = Boolean(limit);
        this._usage.visible = !limit;
        if (limit) {
            const left = Math.max(0, 100 - limit.percent);
            setText(this._limitName, limit.label);
            setText(this._left, `${Math.round(left)} % restant`);
            this._bar.value = left / 100;
            this._resets = limit.resets;
        } else {
            const total = tool.periods?.[period] ?? {tokens: 0, messages: 0};
            setText(this._value, `${tokens(total.tokens)} jetons`);
            setText(this._detail, `${total.messages} réponse${total.messages > 1 ? 's' : ''}`);
        }
        this.refresh();
    }

    refresh() {
        if (!this._tool)
            return;
        if (this._limit.visible)
            setText(this._reset, this._resets > Date.now() / 1000 ? countdown(this._resets) : '');
        // Sans limite lue, la date est celle de la dernière réponse de l'outil.
        setText(this._updated, `${this._limit.visible ? 'Mis à jour' : 'Dernière réponse'} ${ago(this._tool.updated)}`);
    }
}

/** Valeur API estimée, jetons et part servie par le cache. */
class SpendCard {
    constructor() {
        this._amount = label('', 'saturn-dash-money');
        this._bar = new BarLevel.BarLevel({value: 0, style_class: 'saturn-dash-bar', x_expand: true});
        this._detail = label('', 'saturn-dash-muted');
        this._note = label('', 'saturn-dash-faint');
        this._note.clutter_text.line_wrap = true;
        this.actor = card('saturn-dash-spend', icon('coins', 16, COLORS.muted), 'Dépenses');
        this.actor.add_child(row('saturn-dash-line', this._amount,
            label('valeur API estimée', 'saturn-dash-muted', {y_align: Clutter.ActorAlign.END})));
        this.actor.add_child(this._bar);
        this.actor.add_child(this._detail);
        this.actor.add_child(this._note);
    }

    sync(spend, date) {
        const read = Number(spend.cache) || 0;
        const share = read + Number(spend.input) > 0 ? read / (read + Number(spend.input)) : 0;
        setText(this._amount, money(spend.cost));
        this._bar.value = share;
        setText(this._detail, `${tokens(spend.tokens)} jetons · ${Math.round(share * 100)} % depuis le cache`);
        const [year, month, day] = (date || '').split('-');
        const unpriced = spend.unpriced?.length ? ` ${spend.unpriced.join(', ')} non chiffré.` : '';
        setText(this._note, `Estimation aux prix publics du ${Number(day)}/${month}/${year}, pas une facture.${unpriced}`);
    }
}

/** Dernière activité de chaque outil. */
class RunningCard {
    constructor() {
        this._list = column('saturn-dash-list');
        this._rows = new KeyedChildren(this._list, {
            key: tool => tool.id,
            create: tool => {
                const state = label('', 'saturn-dash-faint');
                const actor = row('saturn-dash-item', toolIcon(tool, 15), label(tool.name, 'saturn-dash-name', {x_expand: true}), state);
                actor.state = state;
                return actor;
            },
            sync: (actor, tool) => {
                actor.tool = tool;
                this._state(actor);
            },
        });
        this.actor = card('saturn-dash-running', icon('activity', 16, COLORS.muted), 'En cours');
        this.actor.add_child(this._list);
    }

    sync(tools) {
        this._rows.update(tools);
    }

    _state(actor) {
        const busy = Number(actor.tool.busy);
        setText(actor.state, busy > 0 ? `${busy} en cours` : ago(actor.tool.last_active));
        if (busy > 0)
            actor.state.add_style_class_name('saturn-dash-on');
        else
            actor.state.remove_style_class_name('saturn-dash-on');
    }

    refresh() {
        this._rows.actors.forEach(actor => this._state(actor));
    }
}

/** Histogramme : par heure aujourd'hui, par jour sinon. */
class TrendCard {
    constructor() {
        this._total = label('', 'saturn-dash-muted');
        this._bars = row('saturn-dash-bars');
        this._bars.layout_manager.homogeneous = true;
        this._axis = row('saturn-dash-axis');
        this._axis.layout_manager.homogeneous = true;
        this.actor = card('saturn-dash-trend', icon('chart-column', 16, COLORS.muted), 'Tendance', this._total);
        this.actor.add_child(this._bars);
        this.actor.add_child(this._axis);
    }

    sync(bars, period, cost) {
        const name = PERIODS.find(([id]) => id === period)[1];
        setText(this._total, `${name} · ${money(cost)}`);
        const byCost = bars.some(bar => bar.cost > 0);
        const values = bars.map(bar => byCost ? bar.cost : bar.tokens);
        const top = Math.max(...values, 0);
        if (this._shape !== `${period}:${bars.length}`) {
            this._shape = `${period}:${bars.length}`;
            this._bars.destroy_all_children();
            this._axis.destroy_all_children();
            bars.forEach((bar, index) => {
                const column_ = new St.Widget({layout_manager: new Clutter.BinLayout(), x_expand: true, height: TREND_HEIGHT});
                const fill = new St.Widget({style_class: 'saturn-dash-fill', x_expand: true, y_align: Clutter.ActorAlign.END,
                    x_align: Clutter.ActorAlign.CENTER});
                column_.add_child(fill);
                column_.fill = fill;
                this._bars.add_child(column_);
                this._axis.add_child(label(this._tick(bar.start, index, bars.length), 'saturn-dash-tick',
                    {x_align: Clutter.ActorAlign.CENTER}));
            });
        }
        this._bars.get_children().forEach((column_, index) => {
            const height = top > 0 ? Math.max(values[index] > 0 ? 3 : 0, Math.round(values[index] / top * TREND_HEIGHT)) : 0;
            if (column_.fill.height !== height)
                column_.fill.ease({height, duration: 450, mode: EASE});
        });
    }

    _tick(start, index, count) {
        const date = new Date(start * 1000);
        if (count === 24)
            return index % 6 === 0 ? `${index}h` : '';
        if (count === 7)
            return WEEKDAYS[date.getDay()];
        return index % 5 === 4 || index === 0 ? `${date.getDate()}/${date.getMonth() + 1}` : '';
    }
}

/**
 * Volet « Agents IA » de l'îlot : période, une carte par outil, dépenses, activité et
 * tendance. Tout est mis à jour sur place : le volet garde son défilement et ses boutons.
 */
export class AgentsDashboard {
    constructor(core, {onBuilt = null} = {}) {
        this._core = core;
        this._onBuilt = onBuilt;
        this._period = 'today';
        this._loadedAt = Date.now();
        this._toolCards = new Map();
        this._choice = button({text: PERIODS[0][1], iconName: 'chevron-down', size: 14, color: COLORS.text,
            styleClass: 'saturn-dash-period', accessible: 'Période'}, () => this._toggleMenu());
        // Le texte avant le chevron.
        this._choice.child.set_child_at_index(this._choice.caption, 0);
        this._menu = row('saturn-dash-menu', ...PERIODS.map(([id, name]) => {
            const chip = button({text: name, styleClass: 'saturn-chip saturn-chip-small'}, () => this._choose(id));
            chip.periodId = id;
            return chip;
        }));
        this._menu.visible = false;
        this._grid = column('saturn-dash-grid');
        this._spend = new SpendCard();
        this._running = new RunningCard();
        this._trend = new TrendCard();
        this._empty = label('Aucun agent IA trouvé sur cet ordinateur', 'saturn-hint');
        const content = column('saturn-dash', this._grid, this._running.actor, this._trend.actor, this._empty);
        this._scroll = new St.ScrollView({hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true,
            x_expand: true, child: content});
        this._content = content;
        [this._running.actor, this._trend.actor].forEach(actor => {
            actor.width = DASH_WIDTH;
        });
        this.actor = column('saturn-dash-page', row('saturn-dash-top', this._choice), this._menu, this._scroll);
        content.width = DASH_WIDTH;
        core.reload('agents');
        this._paintPeriod();
        this.update('agents');
    }

    _toggleMenu() {
        this._menu.visible = !this._menu.visible;
        this._fit();
    }

    _choose(period) {
        this._period = period;
        this._menu.visible = false;
        this._paintPeriod();
        this._key = null;
        this.update('agents');
    }

    _paintPeriod() {
        this._choice.caption.text = PERIODS.find(([id]) => id === this._period)[1];
        for (const chip of this._menu.get_children())
            chip.checked = chip.periodId === this._period;
    }

    update(id) {
        if (id && id !== 'agents')
            return;
        const state = this._core.state('agents');
        const key = JSON.stringify(state);
        if (key === this._key)
            return;
        this._key = key;
        const tools = state.tools ?? [];
        const period = this._period;
        // Un outil installé mais jamais utilisé n'apprend rien.
        const used = tools.filter(tool => tool.sessions?.length || tool.limits?.length || tool.periods?.month?.messages);
        this._layoutGrid(used);
        used.forEach(tool => this._toolCards.get(tool.id).sync(tool, period));
        const spend = state.spend?.[period];
        this._spend.actor.visible = Boolean(spend);
        if (spend)
            this._spend.sync(spend, state.prices_date);
        const active = tools.filter(tool => tool.last_active > 0 || Number(tool.busy) > 0)
            .sort((a, b) => Number(b.busy) - Number(a.busy) || b.last_active - a.last_active);
        this._running.actor.visible = active.length > 0;
        this._running.sync(active);
        const bars = state.trend?.[period] ?? [];
        this._trend.actor.visible = bars.length > 0 && Boolean(spend);
        if (bars.length && spend)
            this._trend.sync(bars, period, spend.cost);
        this._empty.visible = tools.length === 0;
        this._fit();
    }

    /** Cartes des outils et des dépenses, deux par ligne ; refaites seulement si la liste change. */
    _layoutGrid(tools) {
        const ids = tools.map(tool => tool.id).join();
        if (ids === this._ids)
            return;
        this._ids = ids;
        for (const [toolId, toolCard] of this._toolCards) {
            if (!tools.some(tool => tool.id === toolId)) {
                toolCard.actor.destroy();
                this._toolCards.delete(toolId);
            }
        }
        for (const tool of tools) {
            if (!this._toolCards.has(tool.id))
                this._toolCards.set(tool.id, new ToolCard(tool));
        }
        const cards = [...tools.map(tool => this._toolCards.get(tool.id).actor), this._spend.actor];
        cards.forEach(actor => actor.get_parent()?.remove_child(actor));
        this._grid.destroy_all_children();
        // Largeurs fixes : un texte long ne doit pas pousser la carte voisine hors du volet.
        const half = Math.floor((DASH_WIDTH - GRID_GAP) / 2);
        for (let start = 0; start < cards.length; start += 2) {
            const pair = cards.slice(start, start + 2);
            pair.forEach(actor => {
                actor.width = pair.length === 2 ? half : DASH_WIDTH;
            });
            this._grid.add_child(row('saturn-dash-row', ...pair));
        }
    }

    /** Hauteur du volet : son contenu, sans dépasser un peu plus de la moitié de l'écran. */
    _fit() {
        const [, natural] = this._content.get_preferred_height(DASH_WIDTH);
        const limit = Math.round((Main.layoutManager.primaryMonitor?.height ?? 900) * 0.56);
        const height = Math.min(natural + 2, limit);
        if (this._scroll.height !== height)
            this._scroll.height = height;
        this._onBuilt?.();
    }

    refresh() {
        this._toolCards.forEach(toolCard => toolCard.refresh());
        this._running.refresh();
        if (Date.now() - this._loadedAt > DASH_REFRESH_MS) {
            this._loadedAt = Date.now();
            this._core.reload('agents');
        }
    }
}
