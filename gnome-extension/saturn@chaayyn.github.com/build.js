// Empreinte du code chargé, calculée une fois : GNOME garde ce code jusqu'à la déconnexion,
// même si les fichiers changent. Même calcul dans saturn/shell_extension.py.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

const encoder = new TextEncoder();
const FOLDER = Gio.File.new_for_uri(import.meta.url).get_parent();

function names(folder, prefix, suffixes) {
    const found = [];
    const list = folder.enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
    for (let info = list.next_file(null); info; info = list.next_file(null)) {
        if (suffixes.some(suffix => info.get_name().endsWith(suffix)))
            found.push(prefix + info.get_name());
    }
    return found;
}

export function currentBuild() {
    try {
        const files = [...names(FOLDER, '', ['.js', '.css']), 'metadata.json',
            ...names(FOLDER.get_child('schemas'), 'schemas/', ['.xml'])].sort();
        const checksum = new GLib.Checksum(GLib.ChecksumType.SHA256);
        for (const name of files) {
            checksum.update(encoder.encode(`${name}\0`));
            checksum.update(FOLDER.get_child(name).load_contents(null)[1]);
            checksum.update(new Uint8Array(1));
        }
        return checksum.get_string();
    } catch (error) {
        logError(error, 'Saturn : empreinte');
        return '';
    }
}

export const LOADED_BUILD = currentBuild();
export const EXTENSION_FOLDER = FOLDER.get_path();

export function outdated() {
    const now = currentBuild();
    return now !== '' && now !== LOADED_BUILD;
}
