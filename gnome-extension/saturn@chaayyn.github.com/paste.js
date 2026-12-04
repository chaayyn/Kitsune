// Coller en texte brut sous GNOME : seul le Shell peut lire et écrire le
// presse-papiers d'une autre appli, et y envoyer Ctrl+V.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';

import {getContent} from './clipboard.js';
import {defaultSeat} from './ui.js';

export const MODULE_ID = 'paste_plain';

const TYPE = St.ClipboardType.CLIPBOARD;
const PROTOCOL = new Set(['TARGETS', 'TIMESTAMP', 'MULTIPLE', 'SAVE_TARGETS', 'DELETE']);
const PLAIN = new Set(['text/plain;charset=utf-8', 'text/plain', 'UTF8_STRING', 'STRING', 'TEXT', 'COMPOUND_TEXT']);
const MAX_BYTES = 25 * 1024 * 1024;
const READ_TIMEOUT_MS = 2000;
const RELEASE_TIMEOUT_MS = 2000;
// Envoyées d'un coup, les touches laissent l'appli visée bloquée sur la lecture du
// presse-papiers : on les espace comme une vraie frappe.
const KEY_GAP_MS = 25;
const HELD = Clutter.ModifierType.SHIFT_MASK | Clutter.ModifierType.CONTROL_MASK |
    Clutter.ModifierType.MOD1_MASK | Clutter.ModifierType.MOD4_MASK | Clutter.ModifierType.SUPER_MASK;

const wait = ms => new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
    resolve();
    return GLib.SOURCE_REMOVE;
}));

// Une appli qui ne répond pas ne doit pas bloquer le collage.
const orTimeout = promise => Promise.race([promise, wait(READ_TIMEOUT_MS).then(() => null)]);

function readText(clipboard) {
    return orTimeout(new Promise(resolve => clipboard.get_text(TYPE, (_c, text) => resolve(text))));
}

function readBytes(clipboard, mime) {
    return orTimeout(getContent(clipboard, mime));
}

/** Les touches du raccourci doivent être relâchées, sinon l'appli verrait Super+Ctrl+V. */
async function modifiersReleased() {
    const end = GLib.get_monotonic_time() + RELEASE_TIMEOUT_MS * 1000;
    while (global.get_pointer()[2] & HELD) {
        if (GLib.get_monotonic_time() > end)
            return false;
        await wait(20);
    }
    return true;
}

function focusedApp() {
    const window = global.display.focus_window;
    return window ? `${window.get_wm_class() ?? ''} ${window.get_gtk_application_id() ?? ''}`.toLowerCase() : '';
}

export class PlainPaster {
    /** @param {() => object} getClient renvoie le DaemonClient */
    constructor(getClient) {
        this._getClient = getClient;
        this._busy = false;
        this._keyboard = null;
    }

    async run({delay, terminals, text = null}) {
        if (this._busy)
            return;
        this._busy = true;
        let result = {status: 'error', restored: false, message: ''};
        try {
            result = await this._paste(Number(delay ?? 500), terminals ?? [], text);
        } catch (error) {
            logError(error, 'Saturn : collage en texte brut');
            result.message = error.message;
        } finally {
            this._busy = false;
        }
        await this._getClient()?.callAction(MODULE_ID, 'finished', {
            status: new GLib.Variant('s', result.status),
            restored: new GLib.Variant('b', result.restored),
            message: new GLib.Variant('s', result.message ?? ''),
        });
    }

    /** `given` : texte à coller à la place du presse-papiers, qui est remis ensuite. */
    async _paste(delay, terminals, given) {
        const clipboard = St.Clipboard.get_default();
        const mimes = clipboard.get_mimetypes(TYPE).filter(mime => !PROTOCOL.has(mime));
        const text = given ?? await readText(clipboard);
        if (!text)
            return {status: 'empty', restored: false, message: 'Aucun texte à coller'};

        // Déjà du texte brut : rien à échanger, rien à remettre.
        const rich = given !== null || mimes.some(mime => !PLAIN.has(mime));
        const original = {};
        let complete = true;
        if (rich) {
            for (const mime of mimes) {
                const bytes = await readBytes(clipboard, mime);
                if (bytes && bytes.length <= MAX_BYTES)
                    original[mime] = GLib.Variant.new_from_bytes(new GLib.VariantType('ay'), new GLib.Bytes(bytes), true);
                else
                    complete = false;
            }
        }
        if (!await modifiersReleased())
            return {status: 'error', restored: rich === false, message: 'Relâchez le raccourci pour coller'};

        let changed = false;
        if (rich) {
            clipboard.set_text(TYPE, text);
            const selection = global.display.get_selection();
            // Une autre copie pendant l'attente : on ne l'écrasera pas.
            const id = selection.connect('owner-changed', (_s, type) => {
                if (type === Meta.SelectionType.SELECTION_CLIPBOARD)
                    changed = true;
            });
            try {
                await this._sendPaste(terminals);
                await wait(delay);
            } finally {
                selection.disconnect(id);
            }
            // Presse-papiers vide au départ : rien à remettre, l'extrait y reste.
            if (changed || mimes.length === 0)
                return {status: 'ok', restored: false, message: ''};
            return {status: 'ok', ...await this._restore(original, complete)};
        }
        await this._sendPaste(terminals);
        return {status: 'ok', restored: true, message: ''};
    }

    async _restore(original, complete) {
        try {
            await this._getClient().callAction(MODULE_ID, 'restore',
                {formats: new GLib.Variant('a{sv}', original)});
            return {restored: complete, message: complete ? '' : 'Certains formats n\'ont pas pu être remis'};
        } catch (error) {
            // Sans XWayland, on ne sait remettre qu'un format : le texte brut reste en place.
            return {restored: false, message: `Mise en forme d'origine non remise : ${error.message}`};
        }
    }

    async _sendPaste(terminals) {
        this._keyboard ??= defaultSeat()
            .create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        const app = focusedApp();
        const terminal = terminals.some(name => name && app.includes(name.toLowerCase()));
        const keys = [Clutter.KEY_Control_L, ...terminal ? [Clutter.KEY_Shift_L] : [], Clutter.KEY_v];
        for (const key of keys) {
            this._keyboard?.notify_keyval(GLib.get_monotonic_time(), key, Clutter.KeyState.PRESSED);
            await wait(KEY_GAP_MS);
        }
        for (const key of keys.reverse()) {
            this._keyboard?.notify_keyval(GLib.get_monotonic_time(), key, Clutter.KeyState.RELEASED);
            await wait(KEY_GAP_MS);
        }
    }

    destroy() {
        this._keyboard = null;
        this._getClient = () => null;
    }
}
