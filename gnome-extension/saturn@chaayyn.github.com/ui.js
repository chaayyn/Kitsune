// Briques visuelles communes au menu et à l'îlot.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Slider from 'resource:///org/gnome/shell/ui/slider.js';

export const COLORS = {
    text: '#ededef', muted: '#9c9da3', faint: '#6b6c72', accent: '#3478f6', white: '#ffffff', danger: '#ff5f52',
};
export const EASE = Clutter.AnimationMode.EASE_OUT_EXPO;

/** Le siège d'entrée (clavier, souris) : GNOME 51 n'a plus `Clutter.get_default_backend()`. */
export function defaultSeat() {
    const backend = global.stage?.context?.get_backend?.() ?? Clutter.get_default_backend?.();
    return backend.get_default_seat();
}
export const VERTICAL = Clutter.Orientation.VERTICAL;

const decoder = new TextDecoder();
const encoder = new TextEncoder();
const iconCache = new Map();
let iconRoot = '';

export function setIconRoot(path) {
    iconRoot = path;
    iconCache.clear();
}

/** Icône de assets/icons/ui dans la couleur voulue (St ne recolore pas les traits). */
export function gicon(name, color = COLORS.text) {
    const key = `${name} ${color}`;
    if (!iconCache.has(key)) {
        try {
            const [, bytes] = GLib.file_get_contents(`${iconRoot}/${name}.svg`);
            const svg = decoder.decode(bytes).replaceAll('currentColor', color)
                .replace('width="24" height="24"', 'width="96" height="96"');
            iconCache.set(key, new Gio.BytesIcon({bytes: new GLib.Bytes(encoder.encode(svg))}));
        } catch (error) {
            logError(error, `Saturn : icône ${name}`);
            iconCache.set(key, null);
        }
    }
    return iconCache.get(key);
}

export function icon(name, size = 16, color = COLORS.text) {
    const actor = new St.Icon({gicon: gicon(name, color), icon_size: size, y_align: Clutter.ActorAlign.CENTER});
    actor.setIcon = (next, tint = COLORS.text) => {
        actor.gicon = gicon(next, tint);
    };
    return actor;
}

export function label(text, styleClass = '', params = {}) {
    const actor = new St.Label({text, style_class: styleClass, y_align: Clutter.ActorAlign.CENTER, ...params});
    actor.clutter_text.ellipsize = params.x_expand ? Pango.EllipsizeMode.END : Pango.EllipsizeMode.NONE;
    return actor;
}

export function wrapped(text, styleClass) {
    const actor = new St.Label({text, style_class: styleClass, x_expand: true});
    actor.clutter_text.line_wrap = true;
    actor.clutter_text.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
    actor.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
    return actor;
}

export function row(styleClass = '', ...children) {
    const box = new St.BoxLayout({style_class: styleClass, x_expand: true});
    children.forEach(child => box.add_child(child));
    return box;
}

export function column(styleClass = '', ...children) {
    const box = new St.BoxLayout({style_class: styleClass, x_expand: true, orientation: VERTICAL});
    children.forEach(child => box.add_child(child));
    return box;
}

/** Bouton : icône et/ou texte. */
export function button({text = '', iconName = '', styleClass = 'saturn-btn', size = 16, color = COLORS.text,
    accessible = '', expand = false}, onClicked) {
    const box = new St.BoxLayout({style_class: 'saturn-btn-box', x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER});
    const image = iconName ? icon(iconName, size, color) : null;
    const caption = text ? label(text, 'saturn-btn-label') : null;
    // Trop étroit (grand texte, longue traduction), le libellé se termine par « … » au lieu
    // d'élargir ce qui le contient.
    if (caption)
        caption.clutter_text.ellipsize = Pango.EllipsizeMode.END;
    if (image)
        box.add_child(image);
    if (caption)
        box.add_child(caption);
    const actor = new St.Button({child: box, style_class: styleClass, can_focus: true, track_hover: true,
        x_expand: expand, accessible_name: accessible || text});
    actor.connect('clicked', () => onClicked?.());
    actor.image = image;
    actor.caption = caption;
    return actor;
}

/**
 * Enfants tenus à jour sans être refaits : un bouton reconstruit sous la souris perd son
 * survol et le clic en cours. `key` identifie un élément, `create` fait l'acteur, `sync`
 * (facultatif) l'actualise.
 */
export class KeyedChildren {
    constructor(box, {key, create, sync = null}) {
        Object.assign(this, {_box: box, _key: key, _create: create, _sync: sync, _actors: new Map()});
        box.connect('destroy', () => this._actors.clear());
    }

    get actors() {
        return [...this._actors.values()];
    }

    update(items) {
        const keys = items.map(item => this._key(item));
        for (const [key, actor] of [...this._actors]) {
            if (!keys.includes(key)) {
                this._actors.delete(key);
                actor.destroy();
            }
        }
        items.forEach((item, index) => {
            let actor = this._actors.get(keys[index]);
            if (!actor) {
                actor = this._create(item);
                this._actors.set(keys[index], actor);
                this._box.add_child(actor);
            }
            this._sync?.(actor, item);
            if (this._box.get_child_at_index(index) !== actor)
                this._box.set_child_at_index(actor, index);
        });
    }
}

/** Interrupteur bleu. */
export const Toggle = GObject.registerClass(
class SaturnToggle extends St.Button {
    _init(onToggled, {small = false, accessible = ''} = {}) {
        super._init({
            style_class: small ? 'saturn-toggle saturn-toggle-small' : 'saturn-toggle',
            can_focus: true, track_hover: true, y_align: Clutter.ActorAlign.CENTER, accessible_name: accessible,
        });
        this._knob = new St.Widget({style_class: 'saturn-toggle-knob', x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER, x_expand: true, y_expand: true});
        const holder = new St.Widget({layout_manager: new Clutter.BinLayout(), x_expand: true, y_expand: true});
        holder.add_child(this._knob);
        this.set_child(holder);
        this._travel = small ? 14 : 24;
        this._on = false;
        this.connect('clicked', () => onToggled?.(!this._on));
    }

    get state() {
        return this._on;
    }

    set state(on) {
        if (this._on === Boolean(on))
            return;
        this._on = Boolean(on);
        if (this._on)
            this.add_style_class_name('saturn-toggle-on');
        else
            this.remove_style_class_name('saturn-toggle-on');
        this._knob.ease({translation_x: this._on ? this._travel : 0, duration: 320, mode: EASE});
    }
});

/** Curseur 0–1 ; `onMoved` n'est pas appelé par `setValue`. */
export function slider(onMoved, accessible = '', maximum = 1) {
    const actor = new Slider.Slider(0);
    if (maximum > 1) {
        actor.maximum_value = maximum;
        actor.overdrive_start = 1;  // au-delà de 100 % : autre couleur
    }
    actor.add_style_class_name('saturn-slider');
    actor.x_expand = true;
    actor.y_align = Clutter.ActorAlign.CENTER;
    actor.accessible_name = accessible;
    let silent = false;
    actor.connect('notify::value', () => {
        if (!silent)
            onMoved(actor.value);
    });
    actor.setValue = value => {
        if (actor._dragging)
            return;
        silent = true;
        actor.value = Math.max(0, Math.min(maximum, value));
        silent = false;
    };
    return actor;
}

export function swatchIcon(hex) {
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 96 96">
        <circle cx="48" cy="48" r="40" fill="${hex}" stroke="rgba(255,255,255,0.35)" stroke-width="2"/></svg>`;
    return new Gio.BytesIcon({bytes: new GLib.Bytes(encoder.encode(svg))});
}

const pad = value => value < 10 ? `0${value}` : `${value}`;

/** « 1:05:09 » ou « 05:09 ». */
export function duration(seconds) {
    const total = Math.max(0, Math.round(seconds));
    const hours = Math.floor(total / 3600);
    return `${hours > 0 ? `${hours}:` : ''}${pad(Math.floor(total % 3600 / 60))}:${pad(total % 60)}`;
}

export function clockTime(unix) {
    return GLib.DateTime.new_from_unix_local(Math.round(unix)).format('%H:%M');
}
