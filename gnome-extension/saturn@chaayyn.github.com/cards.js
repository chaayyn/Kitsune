// Cartes communes au menu et à l'îlot : média, curseurs, moniteur.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as BarLevel from 'resource:///org/gnome/shell/ui/barLevel.js';

import {COLORS, button, column, icon, label, row, slider} from './ui.js';

const THROTTLE_MS = 60;

/** Envoie la dernière valeur, au plus toutes les 60 ms. */
export function throttle(send) {
    let id = 0, pending = null;
    const flush = () => {
        id = 0;
        if (pending !== null) {
            const value = pending;
            pending = null;
            send(value);
            id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, THROTTLE_MS, () => {
                flush();
                return GLib.SOURCE_REMOVE;
            });
        }
    };
    return value => {
        pending = value;
        if (!id)
            flush();
    };
}

// -- curseurs ------------------------------------------------------------------------------

/** Icône et curseur ; `kind` : volume, display ou keyboard. */
export class LevelSlider {
    constructor(core, kind) {
        this._core = core;
        this._kind = kind;
        const names = {volume: 'Volume', display: 'Luminosité', keyboard: 'Éclairage du clavier'};
        this._icon = icon({volume: 'volume', display: 'sun', keyboard: 'keyboard'}[kind], 16, COLORS.text);
        const image = kind === 'volume'
            ? button({styleClass: 'saturn-slider-icon', accessible: 'Couper le son'},
                () => core.update('audio', 'set', {muted: !core.state('audio').muted}))
            : new St.Bin({style_class: 'saturn-slider-icon'});
        image.set_child(this._icon);
        this._slider = slider(throttle(value => this._send(value)), names[kind]);
        this.actor = row('saturn-slider-row', image, this._slider);
        this.update();
    }

    static available(core, kind) {
        const state = core.state(kind === 'volume' ? 'audio' : 'brightness');
        return Boolean(state.available) && (kind === 'volume' || Number(state[kind]) >= 0);
    }

    _send(value) {
        if (this._kind === 'volume')
            this._core.update('audio', 'set', {volume: value});
        else
            this._core.update('brightness', 'set', {target: this._kind, value});
    }

    update() {
        this.actor.visible = LevelSlider.available(this._core, this._kind);
        if (!this.actor.visible)
            return;
        if (this._kind === 'volume') {
            const {volume, muted} = this._core.state('audio');
            this._slider.setValue(Number(volume));
            this._slider.opacity = muted ? 110 : 255;
            this._icon.setIcon(muted ? 'volume-off' : 'volume', muted ? COLORS.muted : COLORS.text);
        } else {
            this._slider.setValue(Number(this._core.state('brightness')[this._kind]));
        }
    }
}

// -- mélangeur --------------------------------------------------------------------------------

/** Pastilles : une sortie ou un micro, celle en cours est bleue. */
export class DeviceChips {
    constructor(core, kind) {
        this._core = core;
        this._kind = kind;
        this.actor = column('saturn-devices');
        this.update();
    }

    update() {
        const devices = this._core.state('audio')[this._kind === 'output' ? 'outputs' : 'inputs'] ?? [];
        const key = devices.map(each => `${each.id}${each.default}${each.label}`).join();
        this.actor.visible = devices.length > (this._kind === 'output' ? 1 : 0);
        if (key === this._key)
            return;
        this._key = key;
        this.actor.destroy_all_children();
        for (const device of devices) {
            const entry = new St.Button({style_class: 'saturn-entry', x_expand: true, can_focus: true,
                accessible_name: device.label, child: row('saturn-entry-box',
                    icon(this._kind === 'output' ? 'speaker' : 'mic', 13, device.default ? COLORS.accent : COLORS.faint),
                    label(device.label, 'saturn-entry-label', {x_expand: true}),
                    ...device.default ? [icon('check', 13, COLORS.accent)] : [])});
            entry.connect('clicked', () => this._core.update('audio', 'select', {kind: this._kind, target: device.id}));
            this.actor.add_child(entry);
        }
    }
}

/** Niveau du micro en cours. */
export class MicLevel {
    constructor(core) {
        this._core = core;
        this._icon = icon('mic', 16, COLORS.text);
        const mute = button({styleClass: 'saturn-slider-icon', accessible: 'Couper le micro'},
            () => core.update('audio', 'set', {kind: 'input', muted: !core.state('audio').mic_muted}));
        mute.set_child(this._icon);
        this._slider = slider(throttle(volume => core.update('audio', 'set', {kind: 'input', volume})), 'Niveau du micro');
        this.actor = row('saturn-slider-row', mute, this._slider);
        this.update();
    }

    update() {
        const {mic_volume: volume, mic_muted: muted} = this._core.state('audio');
        this.actor.visible = Number(volume ?? -1) >= 0;
        if (!this.actor.visible)
            return;
        this._slider.setValue(Number(volume));
        this._slider.opacity = muted ? 110 : 255;
        this._icon.setIcon(muted ? 'mic-off' : 'mic', muted ? COLORS.muted : COLORS.text);
    }
}

/** Une ligne par application qui joue : volume (amplifiable) et sortie. */
export class Mixer {
    constructor(core, {onBuilt = null} = {}) {
        this._core = core;
        this._onBuilt = onBuilt;
        this._rows = new Map();
        this.actor = column('saturn-mixer');
        this.update();
    }

    update() {
        const state = this._core.state('audio');
        const streams = state.streams ?? [];
        const key = `${streams.map(each => each.id).join()} ${(state.outputs ?? []).length} ${state.boost}`;
        if (key !== this._key) {
            this._key = key;
            this._build(streams, state);
            this._onBuilt?.();
        }
        for (const stream of streams) {
            const line = this._rows.get(stream.id);
            line.slider.setValue(Number(stream.volume));
            line.slider.opacity = stream.muted ? 110 : 255;
            line.mute.setIcon(stream.muted ? 'volume-off' : 'volume', stream.muted ? COLORS.muted : COLORS.text);
            line.percent.text = `${Math.round(stream.volume * 100)}%`;
            const output = (state.outputs ?? []).find(each => each.id === stream.output);
            line.output.caption.text = output ? output.label : 'Par défaut';
        }
    }

    _build(streams, state) {
        this.actor.destroy_all_children();
        this._rows.clear();
        if (streams.length === 0)
            this.actor.add_child(label('Aucune application ne joue de son', 'saturn-hint'));
        for (const stream of streams) {
            const set = params => this._core.update('audio', 'set', {kind: 'stream', target: stream.id, ...params});
            const current = () => (this._core.state('audio').streams ?? []).find(each => each.id === stream.id) ?? stream;
            const line = {
                mute: icon('volume', 16, COLORS.text),
                slider: slider(throttle(volume => set({volume})), stream.app, Number(state.boost ?? 1)),
                percent: label('', 'saturn-percent'),
                output: button({text: 'Par défaut', styleClass: 'saturn-chip saturn-chip-small', accessible: 'Changer de sortie'},
                    () => this._cycle(current())),
            };
            line.output.visible = (state.outputs ?? []).length > 1;
            line.output.x_expand = false;
            const mute = button({styleClass: 'saturn-slider-icon', accessible: `Couper ${stream.app}`},
                () => set({muted: !current().muted}));
            mute.set_child(line.mute);
            const title = stream.title ? `${stream.app}  ·  ${stream.title}` : stream.app;
            this.actor.add_child(column('saturn-mixer-line',
                row('saturn-mixer-head', label(title, 'saturn-row-title', {x_expand: true}), line.output, line.percent),
                row('saturn-slider-row', mute, line.slider)));
            this._rows.set(stream.id, line);
        }
    }

    /** Sortie par défaut, puis chacune des sorties. */
    _cycle(stream) {
        const outputs = ['', ...(this._core.state('audio').outputs ?? []).map(each => each.id)];
        const next = outputs[(outputs.indexOf(stream.output) + 1) % outputs.length];
        this._core.update('audio', 'route', {target: stream.id, output: next});
    }
}

// -- média -------------------------------------------------------------------------------------

export class MediaCard {
    constructor(core, {art = 56, styleClass = 'saturn-media'} = {}) {
        this._core = core;
        this._art = new St.Bin({style_class: 'saturn-art', width: art, height: art,
            y_align: Clutter.ActorAlign.CENTER, clip_to_allocation: true});
        this._size = art;
        this._title = label('', 'saturn-media-title', {x_expand: true});
        this._artist = label('', 'saturn-media-artist', {x_expand: true});
        // L'image existe en ligne, mais rien n'est téléchargé sans accord.
        this._blocked = new St.Button({style_class: 'saturn-media-link', can_focus: true, x_expand: true,
            accessible_name: 'Pochettes en ligne : ouvrir les réglages',
            child: label('Voir la pochette ›', 'saturn-media-link-label', {x_expand: true})});
        this._blocked.connect('clicked', () => core.open('settings', 'media'));
        const texts = column('', this._title, this._artist, this._blocked);
        texts.y_align = Clutter.ActorAlign.CENTER;
        const control = (name, size, accessible, action) => button({iconName: name, size, accessible,
            styleClass: 'saturn-media-btn'}, () => core.call('media', action));
        this._previous = control('previous', 19, 'Précédent', 'previous');
        this._play = control('play', 22, 'Lecture', 'play_pause');
        this._next = control('next', 19, 'Suivant', 'next');
        this._controls = row('saturn-media-controls', this._previous, this._play, this._next);
        this._controls.x_expand = false;
        this._controls.y_align = Clutter.ActorAlign.CENTER;
        this.actor = row(styleClass, this._art, texts, this._controls);
        this.update();
    }

    update() {
        const media = this._core.state('media');
        const on = Boolean(media.available);
        this._title.text = on ? media.title : 'Aucune lecture';
        this._artist.text = on ? media.artist || media.album || media.app || media.player : 'Votre musique et ses commandes apparaissent ici.';
        this._controls.visible = on;
        this._play.image.setIcon(media.playing ? 'pause' : 'play');
        this._play.accessible_name = media.playing ? 'Pause' : 'Lecture';
        for (const [control, allowed] of [[this._previous, media.can_previous], [this._next, media.can_next]]) {
            control.reactive = allowed !== false;
            control.opacity = control.reactive ? 255 : 90;
        }
        this._blocked.visible = Boolean(on && media.art_blocked);
        const shown = `${media.art ?? ''}|${on ? media.icon ?? '' : ''}`;
        if (shown !== this._shown) {
            this._shown = shown;
            if (media.art) {
                const uri = Gio.File.new_for_path(media.art).get_uri().replaceAll('"', '%22');
                this._art.style = `background-image: url("${uri}"); background-size: cover;`;
                this._art.set_child(null);
            } else {
                this._art.style = '';
                this._art.set_child(this._placeholder(on ? media.icon : ''));
            }
        }
    }

    /** Sans pochette : l'icône de l'application qui joue, sinon une note. */
    _placeholder(name) {
        const gicon = name ? Gio.icon_new_for_string(name) : null;
        if (!gicon)
            return icon('music', Math.round(this._size * 0.36), COLORS.faint);
        return new St.Icon({gicon, icon_size: Math.round(this._size * 0.6), fallback_icon_name: 'audio-x-generic-symbolic',
            x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
    }
}

// -- moniteur -----------------------------------------------------------------------------------

const number = (value, digits) => value.toLocaleString('fr-FR', {maximumFractionDigits: digits, minimumFractionDigits: digits});

export function bytes(value, suffix = '') {
    const units = ['o', 'ko', 'Mo', 'Go', 'To'];
    let index = 0;
    let amount = Number(value) || 0;
    while (amount >= 1000 && index < units.length - 1) {
        amount /= 1000;
        index++;
    }
    return `${number(amount, amount < 10 && index > 1 ? 1 : 0)} ${units[index]}${suffix}`;
}

const percent = value => `${Math.round(value * 100)}%`;

/** Tuiles : une mesure absente fait disparaître sa tuile. [icône, nom, valeur, barre, sous-valeur] */
const TILES = [
    ['cpu', 'cpu', 'CPU', s => percent(s.cpu), s => s.cpu],
    ['gpu', 'gpu', 'GPU', s => percent(s.gpu), s => s.gpu],
    ['memory', 'memory', 'Mémoire', s => percent(s.memory), s => s.memory],
    ['battery', 'battery', 'Batterie', s => percent(s.battery), s => s.battery],
    ['down', 'globe', 'Réseau', s => `↓ ${bytes(s.down, '/s')}`, null, s => `↑ ${bytes(s.up, '/s')}`],
    ['disk_free', 'disk', 'Disponible', s => bytes(s.disk_free), s => 1 - s.disk_free / s.disk_total],
    ['power', 'plug', 'Énergie', s => `${number(s.power, 1)} W`, null, s => s.charging ? 'En charge' : 'Sur batterie'],
];

export class MonitorGrid {
    /** @param {number} width largeur utile, pour répartir les tuiles par rangées */
    constructor(core, {compact = false, onBuilt = null} = {}) {
        this._core = core;
        this._compact = compact;
        this._onBuilt = onBuilt;
        this._tiles = new Map();
        this._busy = false;
        this.actor = column(compact ? 'saturn-monitor saturn-monitor-compact' : 'saturn-monitor');
        this.refresh();
    }

    async refresh() {
        if (this._busy || !this._core.running('monitor'))
            return;
        this._busy = true;
        const sample = await this._core.call('monitor', 'sample', {}, true);
        this._busy = false;
        if (!sample || this._gone)
            return;
        const shown = TILES.filter(([key]) => sample[key] !== undefined);
        const keys = shown.map(([key]) => key).join();
        if (keys !== this._keys) {
            this._keys = keys;
            this._build(shown);
        }
        for (const [key, , , value, bar, sub] of shown) {
            const tile = this._tiles.get(key);
            tile.value.text = value(sample);
            if (tile.bar)
                tile.bar.value = Math.max(0, Math.min(1, bar(sample)));
            if (tile.sub)
                tile.sub.text = sub(sample);
        }
    }

    /** Rangées de la référence : 3, puis 2, puis 2 (menu : 2 par rangée). */
    _build(shown) {
        this.actor.destroy_all_children();
        this._tiles.clear();
        const rest = [...shown];
        let first = !this._compact && rest.filter(([key]) => ['cpu', 'gpu', 'memory'].includes(key)).length === 3;
        while (rest.length) {
            const line = row('saturn-monitor-row');
            line.layout_manager.homogeneous = true;
            for (const spec of rest.splice(0, first ? 3 : 2))
                line.add_child(this._tile(spec));
            first = false;
            this.actor.add_child(line);
        }
        this._onBuilt?.();
    }

    _tile([key, iconName, name, , bar, sub]) {
        const tile = {
            value: label('', sub ? 'saturn-tile-value saturn-tile-value-small' : 'saturn-tile-value'),
            bar: bar ? new BarLevel.BarLevel({value: 0, style_class: 'saturn-tile-bar', x_expand: true}) : null,
            sub: sub ? label('', 'saturn-tile-sub') : null,
        };
        const box = column('saturn-tile',
            row('saturn-tile-head', icon(iconName, 14, COLORS.muted), label(name, 'saturn-tile-name')), tile.value);
        if (tile.bar)
            box.add_child(tile.bar);
        if (tile.sub)
            box.add_child(tile.sub);
        this._tiles.set(key, tile);
        return box;
    }

    destroy() {
        this._gone = true;
    }
}
