// Menu radial : une roue d'éléments autour du pointeur.
//
// Ouverture par raccourci (Super+Maj+A par défaut). On vise un élément en déplaçant le pointeur
// dans sa direction puis on clique ; en gardant Super enfoncé, le relâcher lance l'élément visé.
// Chiffres 1 à 8, flèches et Entrée au clavier ; Tab passe au profil suivant ; Échap ferme.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {COLORS, EASE, defaultSeat, icon} from './ui.js';

const MODULE = 'radial';
const RADIUS = 104;        // centre des éléments
const DISC = 138;          // rayon du fond
const ITEM = 56;           // diamètre d'un élément
const CENTER = 96;         // diamètre du disque central
const DEAD_ZONE = 28;      // en deçà, rien n'est visé
const KEY_GAP_MS = 12;

const MODIFIERS = {Control: Clutter.KEY_Control_L, Primary: Clutter.KEY_Control_L, Shift: Clutter.KEY_Shift_L,
    Alt: Clutter.KEY_Alt_L, Super: Clutter.KEY_Super_L};

const wait = ms => new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
    resolve();
    return GLib.SOURCE_REMOVE;
}));

/** « <Control><Shift>t » → touches à presser, dans l'ordre ; null si une touche est inconnue. */
export function parseKeys(accel) {
    const keys = [];
    const rest = accel.replace(/<(\w+)>/g, (_m, name) => {
        keys.push(MODIFIERS[name] ?? null);
        return '';
    });
    keys.push(Clutter[`KEY_${rest}`] ?? null);
    return keys.includes(null) || !rest ? null : keys;
}

function short(text) {
    return text.length > 26 ? `${text.slice(0, 25).trimEnd()}…` : text;
}

function focusedAppId() {
    const window = global.display.focus_window;
    const app = window ? Shell.WindowTracker.get_default().get_window_app(window) : null;
    return app?.get_id() ?? '';
}

export class RadialMenu {
    /** @param {(item: object) => void} runTool exécute un élément du catalogue de l'îlot */
    constructor(core, runTool) {
        this._core = core;
        this._runTool = runTool;
        this._root = null;
        this._grab = null;
        this._keyboard = null;
        core.connectObject(
            'close-surfaces', () => this.close(),
            'changed', (_core, id) => id === MODULE && !core.running(MODULE) && this.close(), this);
    }

    get isOpen() {
        return this._root !== null;
    }

    toggle() {
        if (this.isOpen)
            this.close();
        else
            this.open().catch(error => logError(error, 'Saturn : menu radial'));
    }

    async open(profile = '') {
        if (!this._core.running(MODULE) || Main.sessionMode.isLocked)
            return;
        const [x, y] = global.get_pointer();
        const wheel = await this._core.call(MODULE, 'wheel', profile ? {profile} : {app: focusedAppId()});
        if (!wheel || this.isOpen)
            return;
        this._core.emit('close-surfaces');
        Main.overview.hide();
        this._wheel = wheel;
        this._build(x, y);
    }

    _build(px, py) {
        const monitor = Main.layoutManager.monitors.find(m =>
            px >= m.x && px < m.x + m.width && py >= m.y && py < m.y + m.height) ?? Main.layoutManager.primaryMonitor;
        const margin = DISC + 12;
        const cx = Math.round(Math.max(monitor.x + margin, Math.min(monitor.x + monitor.width - margin, px)));
        const cy = Math.round(Math.max(monitor.y + margin, Math.min(monitor.y + monitor.height - margin, py)));
        this._center = [cx, cy];

        // Toute la surface prend les clics : un clic hors de la roue la ferme.
        const root = new St.Widget({reactive: true, can_focus: true, layout_manager: new Clutter.FixedLayout(),
            x: 0, y: 0, width: global.stage.width, height: global.stage.height});
        const disc = new St.Widget({style_class: 'saturn-radial', layout_manager: new Clutter.FixedLayout(),
            x: cx - DISC, y: cy - DISC, width: DISC * 2, height: DISC * 2});
        disc.set_pivot_point(0.5, 0.5);
        root.add_child(disc);

        const items = this._wheel.items;
        this._buttons = items.map((item, index) => {
            const angle = -Math.PI / 2 + index * 2 * Math.PI / items.length;
            const button = new St.Button({style_class: 'saturn-radial-item', can_focus: false,
                x: Math.round(DISC + Math.cos(angle) * RADIUS - ITEM / 2),
                y: Math.round(DISC + Math.sin(angle) * RADIUS - ITEM / 2), width: ITEM, height: ITEM});
            button.accessible_name = item.label;
            const image = item.gicon
                ? new St.Icon({gicon: Gio.icon_new_for_string(item.gicon), icon_size: 28})
                : icon(item.icon, 22, COLORS.text);
            button.set_child(image);
            button.connect('clicked', () => this._activate(index));
            button.connect('notify::hover', () => button.hover && this._highlight(index));
            disc.add_child(button);
            return button;
        });

        // Texte centré sur deux lignes au plus (un libellé fait 40 caractères au maximum).
        const centered = (text, styleClass) => {
            const actor = new St.Label({text, style_class: styleClass, x_align: Clutter.ActorAlign.CENTER});
            actor.clutter_text.set({line_wrap: true, line_wrap_mode: Pango.WrapMode.WORD_CHAR,
                line_alignment: Pango.Alignment.CENTER, ellipsize: Pango.EllipsizeMode.NONE});
            return actor;
        };
        this._title = centered('', 'saturn-radial-title');
        this._profile = centered(this._wheel.profile.name, 'saturn-radial-profile');
        const labels = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER, x_expand: true, y_expand: true});
        labels.add_child(this._title);
        labels.add_child(this._profile);
        const middle = new St.Bin({style_class: 'saturn-radial-center', child: labels,
            x: DISC - CENTER / 2, y: DISC - CENTER / 2, width: CENTER, height: CENTER});
        disc.add_child(middle);
        if (items.length === 0)
            this._title.text = 'Roue vide';

        root.connect('motion-event', (_actor, event) => {
            const [ex, ey] = event.get_coords();
            const index = this._aimed(ex, ey);
            if (index >= 0)
                this._highlight(index);
            return Clutter.EVENT_PROPAGATE;
        });
        root.connect('button-press-event', (_actor, event) => {
            if (global.stage.get_event_actor(event) !== root)
                return Clutter.EVENT_PROPAGATE;
            const [ex, ey] = event.get_coords();
            const index = this._aimed(ex, ey);
            if (index >= 0 && Math.hypot(ex - cx, ey - cy) <= DISC + 60)
                this._activate(index);
            else
                this.close();
            return Clutter.EVENT_STOP;
        });
        root.connect('key-press-event', (_actor, event) => this._onKey(event));
        root.connect('key-release-event', (_actor, event) => {
            // Raccourci gardé enfoncé : le relâcher lance ce qui est visé.
            const key = event.get_key_symbol();
            if ((key === Clutter.KEY_Super_L || key === Clutter.KEY_Super_R) && this._moved && this._index >= 0)
                this._activate(this._index);
            return Clutter.EVENT_PROPAGATE;
        });

        Main.layoutManager.addTopChrome(root);
        const grab = Main.pushModal(root, {actionMode: Shell.ActionMode.POPUP});
        if (grab.is_revoked?.()) {
            Main.popModal(grab);
            root.destroy();
            return;
        }
        this._root = root;
        this._grab = grab;
        this._disc = disc;
        this._index = -1;
        this._moved = false;
        root.grab_key_focus();
        disc.set({opacity: 0, scale_x: 0.86, scale_y: 0.86});
        disc.ease({opacity: 255, scale_x: 1, scale_y: 1, duration: 220, mode: EASE});
    }

    /** L'élément dans la direction du pointeur, -1 près du centre. */
    _aimed(x, y) {
        const n = this._wheel.items.length;
        const [cx, cy] = this._center;
        if (n === 0 || Math.hypot(x - cx, y - cy) < DEAD_ZONE)
            return -1;
        this._moved = true;
        const angle = Math.atan2(y - cy, x - cx) + Math.PI / 2;
        const step = 2 * Math.PI / n;
        return ((Math.round(angle / step) % n) + n) % n;
    }

    _highlight(index) {
        if (index === this._index || !this._buttons[index])
            return;
        this._buttons[this._index]?.remove_style_pseudo_class('selected');
        this._index = index;
        this._buttons[index].add_style_pseudo_class('selected');
        this._title.text = short(this._wheel.items[index].label);
    }

    _onKey(event) {
        const key = event.get_key_symbol();
        const n = this._wheel.items.length;
        if (key === Clutter.KEY_Escape) {
            this.close();
        } else if (key === Clutter.KEY_Return || key === Clutter.KEY_KP_Enter || key === Clutter.KEY_space) {
            if (this._index >= 0)
                this._activate(this._index);
        } else if (key === Clutter.KEY_Tab || key === Clutter.KEY_ISO_Left_Tab) {
            this._nextProfile(key === Clutter.KEY_ISO_Left_Tab ? -1 : 1);
        } else if (n && [Clutter.KEY_Right, Clutter.KEY_Down, Clutter.KEY_Left, Clutter.KEY_Up].includes(key)) {
            const step = key === Clutter.KEY_Right || key === Clutter.KEY_Down ? 1 : -1;
            this._highlight(((this._index < 0 ? (step > 0 ? -1 : 0) : this._index) + step + n) % n);
        } else {
            const digit = event.get_key_unicode();
            if (/^[1-8]$/.test(digit) && Number(digit) <= n)
                this._activate(Number(digit) - 1);
            else
                return Clutter.EVENT_PROPAGATE;
        }
        return Clutter.EVENT_STOP;
    }

    _nextProfile(step) {
        const profiles = this._wheel.profiles;
        if (profiles.length < 2)
            return;
        const at = profiles.findIndex(p => p.id === this._wheel.profile.id);
        const next = profiles[(at + step + profiles.length) % profiles.length];
        this.close(false);
        this.open(next.id).catch(error => logError(error, 'Saturn : menu radial'));
    }

    _activate(index) {
        const item = this._wheel.items[index];
        if (!item)
            return;
        this.close();
        // La fenêtre d'avant reprend le clavier avant qu'on lui envoie quoi que ce soit.
        GLib.timeout_add(GLib.PRIORITY_DEFAULT, 120, () => {
            this._run(item).catch(error => Main.notifyError('Saturn', `${item.label} : ${error.message}`));
            return GLib.SOURCE_REMOVE;
        });
    }

    async _run(item) {
        const context = global.create_app_launch_context(0, -1);
        switch (item.kind) {
        case 'app': {
            const app = Shell.AppSystem.get_default().lookup_app(item.target);
            if (!app)
                throw new Error('appli introuvable');
            app.activate();
            break;
        }
        case 'file':
        case 'url':
            Gio.AppInfo.launch_default_for_uri(item.uri, context);
            break;
        case 'keys':
            await this._type(item.target);
            break;
        case 'tool':
            this._runTool(item.run);
            break;
        }
    }

    async _type(accel) {
        const keys = parseKeys(accel);
        if (!keys)
            throw new Error('raccourci inconnu');
        this._keyboard ??= defaultSeat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        for (const key of keys) {
            this._keyboard.notify_keyval(GLib.get_monotonic_time(), key, Clutter.KeyState.PRESSED);
            await wait(KEY_GAP_MS);
        }
        for (const key of [...keys].reverse()) {
            this._keyboard.notify_keyval(GLib.get_monotonic_time(), key, Clutter.KeyState.RELEASED);
            await wait(KEY_GAP_MS);
        }
    }

    close(animate = true) {
        if (!this._root)
            return;
        if (this._grab)
            Main.popModal(this._grab);
        this._grab = null;
        const root = this._root;
        const disc = this._disc;
        this._root = null;
        root.reactive = false;
        if (!animate) {
            root.destroy();
            return;
        }
        disc.ease({opacity: 0, scale_x: 0.92, scale_y: 0.92, duration: 140, mode: EASE, onStopped: () => root.destroy()});
    }

    destroy() {
        this._core.disconnectObject(this);
        this.close(false);
        this._keyboard = null;
    }
}
