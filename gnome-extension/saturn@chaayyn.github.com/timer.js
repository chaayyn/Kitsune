// Minuteur et chronomètre, dans le menu et dans l'îlot.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';

import {COLORS, button, column, duration, label, row} from './ui.js';

const TICK_MS = 100;

/** « 1:05,3 » : minutes, secondes, dixièmes. */
export function stopwatchTime(seconds) {
    const whole = Math.floor(seconds + 1e-6);
    return `${duration(whole)},${Math.floor((seconds - whole) * 10 + 1e-6)}`;
}

export class TimerCard {
    constructor(core, {onBuilt = null} = {}) {
        this._core = core;
        this._onBuilt = onBuilt;
        this._minutes = 5;
        this._tickId = 0;
        const state = core.state('timer');
        this._mode = state.sw_running && !state.running && !state.paused ? 'stopwatch' : 'timer';
        this._modes = ['timer', 'stopwatch'].map(mode => {
            const chip = button({text: mode === 'timer' ? 'Minuteur' : 'Chronomètre', iconName: mode, size: 13,
                styleClass: 'saturn-chip', expand: true}, () => {
                this._mode = mode;
                this._key = null;
                this.update();
            });
            return [mode, chip];
        });
        this._time = label('', 'saturn-big-time', {x_align: Clutter.ActorAlign.CENTER});
        this._time.x_expand = true;
        this._name = label('', 'saturn-hint', {x_align: Clutter.ActorAlign.CENTER});
        this._controls = column('saturn-buttons-column');
        this._laps = column('saturn-list');
        this.actor = column('saturn-timer', row('saturn-chips', ...this._modes.map(([, chip]) => chip)),
            this._time, this._name, this._controls, this._laps);
        // Rien ne tourne quand la carte n'est pas à l'écran.
        this.actor.connect('notify::mapped', () => this._watch());
        this.actor.connect('destroy', () => this._stop());
        this.update();
    }

    update() {
        const state = this._core.state('timer');
        this._modes.forEach(([mode, chip]) => {
            chip.checked = mode === this._mode;
        });
        const key = JSON.stringify([this._mode, Boolean(state.running), Boolean(state.paused), state.label, state.presets,
            Boolean(state.sw_running), state.sw_elapsed > 0, state.laps?.length]);
        if (key !== this._key) {
            this._key = key;
            this._build(state);
            this._onBuilt?.();
        }
        this._tick();
    }

    _do(action, params = {}) {
        return this._core.update('timer', action, params);
    }

    _build(state) {
        this._controls.destroy_all_children();
        this._laps.destroy_all_children();
        const go = (text, iconName, action) => button({text, iconName, size: 13, color: COLORS.white, expand: true,
            styleClass: 'saturn-btn saturn-btn-go'}, action);
        const plain = (text, iconName, action) => button({text, iconName, size: 13, color: COLORS.muted, expand: true}, action);
        if (this._mode === 'stopwatch') {
            const used = state.sw_running || state.sw_elapsed > 0;
            this._controls.add_child(row('saturn-buttons',
                state.sw_running ? plain('Pause', 'pause', () => this._do('sw_toggle'))
                    : go(used ? 'Reprendre' : 'Démarrer', 'play', () => this._do('sw_toggle')),
                ...state.sw_running ? [plain('Tour', 'lap', () => this._do('sw_lap'))] : [],
                ...used ? [plain('Zéro', 'reset', () => this._do('sw_reset'))] : []));
            const laps = state.laps ?? [];
            laps.slice(-4).reverse().forEach((at, k) => {
                const index = laps.length - k;
                this._laps.add_child(row('saturn-row', label(`Tour ${index}`, 'saturn-row-title', {x_expand: true}),
                    label(stopwatchTime(at - (laps[index - 2] ?? 0)), 'saturn-mono')));
            });
            this._name.visible = false;
        } else if (state.running || state.paused) {
            this._controls.add_child(row('saturn-buttons',
                plain('−1 min', '', () => this._do('add', {seconds: -60})),
                state.running ? plain('Pause', 'pause', () => this._do('pause')) : go('Reprendre', 'play', () => this._do('resume')),
                plain('+1 min', '', () => this._do('add', {seconds: 60}))));
            this._controls.add_child(row('saturn-buttons', plain('Arrêter', 'x', () => this._do('stop'))));
            this._name.text = state.label ?? '';
            this._name.visible = Boolean(state.label);
        } else {
            const presets = (state.presets ?? []).map(Number);
            for (let start = 0; start < presets.length; start += 4) {
                this._controls.add_child(row('saturn-chips', ...presets.slice(start, start + 4).map(minutes =>
                    button({text: minutes >= 60 && minutes % 60 === 0 ? `${minutes / 60} h` : `${minutes} min`,
                        styleClass: 'saturn-chip', expand: true}, () => this._do('start', {seconds: minutes * 60})))));
            }
            const step = (text, minutes) => button({text, styleClass: 'saturn-chip saturn-chip-small'}, () => {
                this._minutes = Math.max(1, Math.min(1440, this._minutes + minutes));
                this._tick();
            });
            this._controls.add_child(row('saturn-chips', step('−5', -5), step('−1', -1),
                go('Démarrer', 'play', () => this._do('start', {seconds: this._minutes * 60})), step('+1', 1), step('+5', 5)));
            this._name.visible = false;
        }
        this._laps.visible = this._laps.get_n_children() > 0;
    }

    _tick() {
        const state = this._core.state('timer');
        const now = Date.now() / 1000;
        if (this._mode === 'stopwatch')
            this._time.text = stopwatchTime(Math.max(0, Number(state.sw_elapsed ?? 0) + (state.sw_running ? now - state.sw_started : 0)));
        else if (state.running)
            this._time.text = duration(Math.ceil(state.until - now));
        else
            this._time.text = duration(state.paused ? Math.ceil(state.left) : this._minutes * 60);
        this._time.opacity = state.paused && this._mode === 'timer' ? 140 : 255;
    }

    _watch() {
        this._stop();
        if (this.actor.mapped) {
            this._tickId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, TICK_MS, () => {
                this._tick();
                return GLib.SOURCE_CONTINUE;
            });
        }
    }

    _stop() {
        if (this._tickId)
            GLib.source_remove(this._tickId);
        this._tickId = 0;
    }
}

export class TimerSection {
    constructor(core) {
        this._card = new TimerCard(core);
        this.actor = column('saturn-card', this._card.actor);
    }

    update() {
        this._card.update();
    }
}
