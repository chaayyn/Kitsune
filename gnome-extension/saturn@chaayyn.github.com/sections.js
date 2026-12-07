// Sections du menu. Chacune construit son contenu, puis se met à jour sans se refaire.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import {DeviceChips, LevelSlider, MediaCard, MicLevel, Mixer} from './cards.js';
import {MonitorLevels} from './displays.js';
import {AgentsSection} from './agents.js';
import {CalendarSection} from './calendar.js';
import {SystemSection} from './system.js';
import {WindowsSection} from './windows.js';
import {TimerSection} from './timer.js';
import {COLORS, EASE, KeyedChildren, Toggle, button, clockTime, column, duration, icon, label, row, wrapped} from './ui.js';

const separator = () => new St.Widget({style_class: 'saturn-separator', x_expand: true});

/** Ligne : texte (et sous-texte) à gauche, commande à droite. */
export function settingRow(title, subtitle, control) {
    const texts = column('', label(title, 'saturn-row-title', {x_expand: true}));
    texts.y_align = Clutter.ActorAlign.CENTER;
    if (subtitle)
        texts.add_child(wrapped(subtitle, 'saturn-row-subtitle'));
    return row('saturn-row', texts, control);
}

/** Icône ronde et libellé dessous. */
export function roundTool(iconName, text, onClicked, {active = false, size = 18} = {}) {
    const disc = new St.Bin({style_class: 'saturn-disc', x_align: Clutter.ActorAlign.CENTER,
        child: icon(iconName, size, active ? COLORS.white : '#c9cacf')});
    const caption = label(text, 'saturn-tool-label', {x_align: Clutter.ActorAlign.CENTER});
    caption.clutter_text.line_wrap = true;
    caption.clutter_text.line_alignment = Pango.Alignment.CENTER;
    const actor = new St.Button({child: column('saturn-tool-box', disc, caption), style_class: 'saturn-tool',
        can_focus: true, track_hover: true, x_expand: true, y_align: Clutter.ActorAlign.START, accessible_name: text});
    const image = disc.get_child();
    actor.setState = (nextIcon, on) => {
        if (actor.shown === `${nextIcon} ${on}`)
            return;
        actor.shown = `${nextIcon} ${on}`;
        image.setIcon(nextIcon, on ? COLORS.white : '#c9cacf');
        if (on)
            actor.add_style_class_name('saturn-tool-active');
        else
            actor.remove_style_class_name('saturn-tool-active');
    };
    actor.setState(iconName, active);
    actor.connect('clicked', () => onClicked());
    actor.caption = caption;
    return actor;
}

// -- rester éveillé --------------------------------------------------------------------------

const DURATIONS = [[15, '15 min'], [30, '30 min'], [60, '1 h'], [120, '2 h'], [240, '4 h'], [480, '8 h'], [0, '∞']];
const AWAKE_HINT = 'Cliquer sur une puce pour démarrer. Cliquer à nouveau pour arrêter.';

class AwakeSection {
    constructor(core) {
        this._core = core;
        this._until = 0;
        this._status = label('', 'saturn-status-text', {x_expand: true});
        this._switch = new Toggle(on => on ? this._start(-1) : this._stop(), {accessible: 'Rester éveillé'});
        this._chips = [];
        const rows = [row('saturn-chips'), row('saturn-chips')];
        DURATIONS.forEach(([minutes, text], index) => {
            const chip = button({text, styleClass: 'saturn-chip', expand: true},
                () => this._isCurrent(minutes) ? this._stop() : this._start(minutes));
            this._chips.push([minutes, chip]);
            rows[index < 4 ? 0 : 1].add_child(chip);
        });
        this._custom = button({text: 'Jusqu\'à…', iconName: 'clock', size: 12, styleClass: 'saturn-chip', expand: true},
            () => this._togglePicker());
        rows[1].add_child(this._custom);
        this._picker = this._buildPicker();
        this._hint = wrapped(AWAKE_HINT, 'saturn-hint');

        this._arrow = icon('chevron-right', 11, COLORS.muted);
        this._arrow.set_pivot_point(0.5, 0.5);
        const header = new St.Button({style_class: 'saturn-disclosure', can_focus: true, x_align: Clutter.ActorAlign.START,
            accessible_name: 'Options', child: row('saturn-btn-box', this._arrow, label('Options', 'saturn-disclosure-label'))});
        header.connect('clicked', () => this._toggleOptions());
        this._display = new Toggle(on => core.setSetting('keep_awake', 'keep_display_on', on),
            {small: true, accessible: 'Garder l\'écran allumé'});
        this._options = column('',
            settingRow('Garder l\'écran allumé', 'Sinon, seule la veille est empêchée', this._display));
        this._options.visible = false;
        this._lid = new Toggle(on => core.setSetting('keep_awake', 'prevent_lid_sleep', on),
            {small: true, accessible: 'Continuer capot fermé'});

        this.actor = column('saturn-card',
            row('saturn-row', this._status, this._switch), ...rows, this._picker, this._hint, header, this._options,
            separator(), settingRow('Continuer capot fermé', 'Appliqué dès que « Rester éveillé » est actif', this._lid));
        this.update();
    }

    get _state() {
        return this._core.state('keep_awake');
    }

    _isCurrent(minutes) {
        return Boolean(this._state.active) && Number(this._state.seconds) === minutes * 60;
    }

    _start(minutes) {
        return this._core.update('keep_awake', 'start', minutes < 0 ? {} : {minutes});
    }

    _stop() {
        return this._core.update('keep_awake', 'stop');
    }

    _toggleOptions() {
        this._options.visible = !this._options.visible;
        this._arrow.ease({rotation_angle_z: this._options.visible ? 90 : 0, duration: 320, mode: EASE});
    }

    // « Jusqu'à… » : une heure des prochaines 24 h, au quart d'heure près.
    _buildPicker() {
        this._time = label('', 'saturn-time', {x_align: Clutter.ActorAlign.CENTER});
        this._time.x_expand = true;
        const small = (text, minutes) => button({text, styleClass: 'saturn-chip saturn-chip-small'},
            () => this._step(minutes));
        const box = row('saturn-chips', small('−1 h', -60), small('−15', -15), this._time, small('+15', 15),
            small('+1 h', 60), button({iconName: 'check', size: 13, color: COLORS.white, accessible: 'Démarrer',
                styleClass: 'saturn-chip saturn-chip-small saturn-chip-go'}, () => this._startUntil()));
        box.visible = false;
        return box;
    }

    _step(minutes) {
        const now = GLib.DateTime.new_now_local().to_unix();
        this._until = Math.max(now + 300, Math.min(now + 24 * 3600 - 60, this._until + minutes * 60));
        this._time.text = clockTime(this._until);
    }

    _togglePicker() {
        this._picker.visible = !this._picker.visible;
        if (this._picker.visible) {
            this._until = Math.ceil((Date.now() / 1000 + 3600) / 900) * 900;
            this._step(0);
        }
    }

    _startUntil() {
        this._picker.visible = false;
        this._core.update('keep_awake', 'start', {seconds: Math.max(60, Math.round(this._until - Date.now() / 1000))});
    }

    update() {
        const state = this._state;
        this._switch.state = Boolean(state.active);
        this._lid.state = Boolean(this._core.setting('keep_awake', 'prevent_lid_sleep'));
        this._display.state = Boolean(this._core.setting('keep_awake', 'keep_display_on'));
        let preset = false;
        for (const [minutes, chip] of this._chips) {
            chip.checked = this._isCurrent(minutes);
            preset ||= chip.checked;
        }
        this._custom.checked = Boolean(state.active) && !preset;
        this._hint.text = this._core.modules.get('keep_awake')?.notice || AWAKE_HINT;
        this.tick();
    }

    tick() {
        const {active, until} = this._state;
        if (!active)
            this._status.text = 'Le PC suit ses règles d\'énergie';
        else if (until > 0)
            this._status.text = `Jusqu'à ${clockTime(until)}  ·  ${duration(until - Date.now() / 1000)}`;
        else
            this._status.text = 'Éveillé jusqu\'à nouvel ordre';
    }
}

// -- presse-papiers -----------------------------------------------------------------------------

const ENTRY_ICONS = {image: 'display', files: 'copy'};

class ClipboardSection {
    constructor(core) {
        this._core = core;
        this._list = column('saturn-list');
        this._buttons = row('saturn-buttons');
        this._snippets = column('saturn-list');
        this._entries = new KeyedChildren(this._snippets, {
            key: snippet => `${snippet.id} ${snippet.title}`,
            create: snippet => {
                const entry = new St.Button({style_class: 'saturn-entry', x_expand: true, can_focus: true,
                    accessible_name: `Insérer : ${snippet.title}`, child: row('saturn-entry-box', icon('text-quote', 13, COLORS.faint),
                        label(snippet.title, 'saturn-entry-label', {x_expand: true}), label(snippet.trigger, 'saturn-mono'))});
                entry.connect('clicked', () => this._insert(Number(snippet.id)));
                return entry;
            },
        });
        this.actor = column('saturn-card', this._list, this._buttons, this._snippets);
        this.update('clipboard');
    }

    onEvent(id, event) {
        if (id === 'clipboard' && event === 'history-changed')
            this._load();
    }

    update(id) {
        const snippets = (this._core.state('snippets').snippets ?? []).slice(0, 5);
        this._entries.update(snippets);
        this._snippets.visible = snippets.length > 0;
        if (!['', 'clipboard', 'paste_plain', 'clipboard_clear'].includes(id))
            return;
        const core = this._core;
        this._buttons.destroy_all_children();
        const add = (text, action) => this._buttons.add_child(button({text, expand: true}, action));
        if (core.running('clipboard'))
            add('Historique', () => core.open('clipboard'));
        if (core.running('paste_plain'))
            add('Coller brut', () => core.pastePlain());
        if (core.running('clipboard_clear'))
            add('Vider', () => core.call('clipboard_clear', 'clear'));
        this._load();
    }

    /** Le menu rend d'abord le clavier à la fenêtre d'avant. */
    _insert(id) {
        this._core.emit('close-surfaces');
        GLib.timeout_add(GLib.PRIORITY_DEFAULT, 250, () => {
            this._core.insertSnippet(id);
            return GLib.SOURCE_REMOVE;
        });
    }

    async _load() {
        if (!this._core.running('clipboard')) {
            this._list.visible = false;
            return;
        }
        const result = await this._core.call('clipboard', 'list', {limit: 5}, true);
        if (!this._list || !result)
            return;
        this._list.visible = true;
        this._list.destroy_all_children();
        if (result.items.length === 0)
            this._list.add_child(label('L\'historique est vide', 'saturn-hint'));
        for (const item of result.items) {
            const entry = new St.Button({style_class: 'saturn-entry', x_expand: true, can_focus: true,
                accessible_name: item.preview || item.kind,
                child: row('saturn-entry-box', icon(ENTRY_ICONS[item.kind] ?? 'paste-text', 13, COLORS.faint),
                    label(item.preview || '—', 'saturn-entry-label', {x_expand: true}))});
            entry.connect('clicked', () => {
                this._core.emit('close-surfaces');
                this._core.call('clipboard', 'copy', {id: Number(item.id)});
            });
            this._list.add_child(entry);
        }
    }

    destroy() {
        this._list = null;
    }
}

// -- outils ----------------------------------------------------------------------------------------

class ToolsSection {
    constructor(core) {
        this._core = core;
        this._grid = column('saturn-tools-rows');
        this._swatches = row('saturn-swatches');
        this.actor = column('saturn-card', this._grid, this._swatches);
        this.update();
    }

    update() {
        const core = this._core;
        const colors = core.state('color_picker').colors ?? [];
        const key = JSON.stringify([['color_picker', 'capture', 'cleaning', 'camera', 'scratchpad', 'island'].map(id => core.running(id)), colors]);
        if (key === this._key)
            return;
        this._key = key;
        this._grid.destroy_all_children();
        const tools = [];
        for (const [id, iconName, text, run] of [
            ['color_picker', 'pipette', 'Pipette', () => core.pickColor()],
            ['capture', 'crop', 'Capture', () => core.call('capture', 'area')],
            ['capture', 'scan-text', 'Texte', () => core.call('capture', 'text')],
            ['cleaning', 'sparkles', 'Nettoyage', () => core.startCleaning()],
            ['camera', 'camera', 'Miroir', () => core.openIsland('camera')],
            ['scratchpad', 'note', 'Bloc-notes', () => core.open('scratchpad')],
        ]) {
            if (core.running(id) && (id !== 'camera' || core.running('island')))
                tools.push(roundTool(iconName, text, run));
        }
        // Trois par rangée, toutes alignées.
        for (let start = 0; start < tools.length; start += 3) {
            const line = row('saturn-tools', ...tools.slice(start, start + 3));
            line.layout_manager.homogeneous = true;
            for (let k = tools.length - start; k < 3 && tools.length > 3; k++)
                line.add_child(new St.Widget({x_expand: true}));
            this._grid.add_child(line);
        }
        this._swatches.destroy_all_children();
        this._swatches.visible = colors.length > 0;
        for (const {hex} of colors.slice(0, 9)) {
            const swatch = new St.Button({style_class: 'saturn-swatch', style: `background-color: ${hex};`,
                can_focus: true, accessible_name: `Copier ${hex}`});
            swatch.connect('clicked', () => core.copyColor(hex));
            this._swatches.add_child(swatch);
        }
    }
}

// -- raccourcis rapides ------------------------------------------------------------------------------

const ARMED_SECONDS = 4;
const QUICK_ICONS = {lock: 'lock', trash: 'trash', eject: 'eject'};

class QuickSection {
    constructor(core) {
        this._core = core;
        this._armedId = 0;
        this._toggles = column('');
        this._buttons = column('saturn-buttons-column');
        this.actor = column('saturn-card', this._toggles, this._buttons);
        this.update('');
    }

    update(id) {
        if (id && id !== 'quick_actions')
            return;
        const key = JSON.stringify(this._core.state('quick_actions'));
        if (key === this._key)
            return;
        this._key = key;
        this._disarm();
        this._toggles.destroy_all_children();
        this._buttons.destroy_all_children();
        const actions = this._core.state('quick_actions').actions ?? [];
        const commands = actions.filter(action => action.kind !== 'toggle');
        for (const action of actions.filter(each => each.kind === 'toggle')) {
            const control = new Toggle(() => this._core.runQuick(action.id), {small: true, accessible: action.label});
            control.state = action.active;
            this._toggles.add_child(settingRow(action.label, '', control));
        }
        let line = null;
        commands.forEach((action, index) => {
            if (index % 2 === 0)
                this._buttons.add_child(line = row('saturn-buttons'));
            line.add_child(this._command(action));
        });
        this._buttons.visible = commands.length > 0;
    }

    _command(action) {
        const count = Number(action.count ?? 0);
        const counted = action.kind === 'danger' || action.id === 'eject';
        const text = counted && count > 0 ? `${action.label}  ${count}` : action.label;
        const actor = button({text, iconName: QUICK_ICONS[action.id], size: 13, color: COLORS.muted, expand: true}, () => {
            if (action.kind === 'danger' && !this._armedId) {
                actor.caption.text = `Supprimer ${count} ?`;
                actor.add_style_class_name('saturn-btn-danger');
                this._armedId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, ARMED_SECONDS, () => {
                    this._armedId = 0;
                    actor.caption.text = text;
                    actor.remove_style_class_name('saturn-btn-danger');
                    return GLib.SOURCE_REMOVE;
                });
                return;
            }
            this._disarm();
            if (action.id === 'lock')
                this._core.emit('close-surfaces');
            this._core.runQuick(action.id, action.kind === 'danger');
        });
        actor.reactive = !counted || count > 0;
        actor.opacity = actor.reactive ? 255 : 90;
        return actor;
    }

    _disarm() {
        if (this._armedId)
            GLib.source_remove(this._armedId);
        this._armedId = 0;
    }

    destroy() {
        this._disarm();
    }
}

// -- son, écran, système -------------------------------------------------------------------------

/** Bascules de quick_actions à montrer dans une autre section. */
function quickToggles(core, ids) {
    const box = column('');
    let key = null;
    box.sync = () => {
        const actions = ids.map(id => core.quick(id)).filter(each => each);
        if (key === JSON.stringify(actions))
            return;
        key = JSON.stringify(actions);
        box.destroy_all_children();
        for (const action of actions) {
            const control = new Toggle(() => core.runQuick(action.id), {small: true, accessible: action.label});
            control.state = action.active;
            box.add_child(settingRow(action.label, '', control));
        }
    };
    box.sync();
    return box;
}

class SoundSection {
    constructor(core) {
        this._core = core;
        this._volume = new LevelSlider(core, 'volume');
        this._media = new MediaCard(core, {art: 44, styleClass: 'saturn-media saturn-media-compact'});
        this._parts = [new DeviceChips(core, 'output'), new Mixer(core), new MicLevel(core), new DeviceChips(core, 'input')];
        const [outputs, mixer, mic, inputs] = this._parts.map(part => part.actor);
        this._mixer = column('', separator(), mixer);
        this.actor = column('saturn-card', this._volume.actor, outputs, this._media.actor, this._mixer, separator(), mic, inputs);
        core.reload('audio');
        this.update('');
    }

    update() {
        const audio = this._core.state('audio');
        this._volume.update();
        this._media.update();
        this._media.actor.visible = this._core.running('media');
        this._parts.forEach(part => part.update());
        this._mixer.visible = (audio.streams ?? []).length > 0;
    }
}

class DisplaySection {
    constructor(core) {
        this._core = core;
        this._levels = [new LevelSlider(core, 'display'), new LevelSlider(core, 'keyboard')];
        this._monitors = new MonitorLevels(core);
        this._toggles = quickToggles(core, ['dark_theme', 'night_light']);
        this.actor = column('saturn-card', ...this._levels.map(level => level.actor), this._monitors.actor, this._toggles);
        core.reload('brightness');
        core.reload('displays');
    }

    update(id) {
        this._levels.forEach(level => level.update());
        if (!id || id === 'displays')
            this._monitors.update();
        if (!id || id === 'quick_actions')
            this._toggles.sync();
    }
}

/** Dans l'ordre des onglets. Une section s'ajoute ici (mélangeur, calendrier…). */
export const SECTIONS = [
    {id: 'awake', icon: 'moon', title: 'Rester éveillé', modules: ['keep_awake'], Section: AwakeSection},
    {id: 'display', icon: 'sun', title: 'Écran', modules: ['brightness', 'displays'],
        shown: core => ['display', 'keyboard'].some(kind => LevelSlider.available(core, kind)) ||
            MonitorLevels.externals(core).length > 0, Section: DisplaySection},
    {id: 'sound', icon: 'volume', title: 'Son', modules: ['audio', 'media'], Section: SoundSection},
    {id: 'system', icon: 'cpu', title: 'Système', modules: ['monitor', 'network', 'sensors'],
        Section: SystemSection},
    {id: 'timer', icon: 'timer', title: 'Minuteur', modules: ['timer'], Section: TimerSection},
    {id: 'calendar', icon: 'calendar', title: 'Calendrier', modules: ['calendar'], Section: CalendarSection},
    {id: 'agents', icon: 'agents', title: 'Agents IA', modules: ['agents'],
        shown: core => (core.state('agents').tools ?? []).length > 0, Section: AgentsSection},
    {id: 'clipboard', icon: 'clipboard', title: 'Presse-papiers',
        modules: ['clipboard', 'paste_plain', 'clipboard_clear', 'snippets'], Section: ClipboardSection},
    {id: 'windows', icon: 'app-window', title: 'Fenêtres', modules: ['windows'], Section: WindowsSection},
    {id: 'tools', icon: 'wrench', title: 'Outils', modules: ['color_picker', 'capture', 'cleaning', 'scratchpad', 'camera'],
        Section: ToolsSection},
    {id: 'quick', icon: 'toggles', title: 'Raccourcis rapides', modules: ['quick_actions'], Section: QuickSection},
];
