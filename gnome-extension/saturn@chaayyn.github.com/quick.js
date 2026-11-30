// Raccourcis rapides du menu : des puces sur plusieurs lignes. Tout est exécuté par
// saturnd ; la corbeille demande un second clic.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

export const MODULE_ID = 'quick_actions';

const PER_ROW = 2;
const ARMED_SECONDS = 4;

export const QuickItem = GObject.registerClass(
class QuickItem extends PopupMenu.PopupBaseMenuItem {
    /** @param {(id: string, confirm: boolean) => void} onRun */
    _init(onRun) {
        super._init({style_class: 'saturn-quick', reactive: false, can_focus: false});
        this._onRun = onRun;
        this._armedId = 0;
        this._column = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL, x_expand: true, style_class: 'saturn-quick-rows',
        });
        this.add_child(this._column);
        this.connect('destroy', () => this._disarm());
        this.setActions([]);
    }

    setActions(actions) {
        this._disarm();
        this._column.destroy_all_children();
        this.visible = actions.length > 0;
        let row = null;
        actions.forEach((action, index) => {
            if (index % PER_ROW === 0) {
                row = new St.BoxLayout({x_expand: true, style_class: 'saturn-chips-row'});
                this._column.add_child(row);
            }
            row.add_child(this._chip(action));
        });
    }

    _chip(action) {
        const count = Number(action.count ?? 0);
        const counted = action.kind === 'danger' || action.id === 'eject';
        const name = counted && count > 0 ? `${action.label}  ${count}` : action.label;
        const label = new St.Label({text: name, style_class: 'saturn-chip-label'});
        label.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
        const chip = new St.Button({
            child: label, style_class: 'saturn-chip', x_expand: true, can_focus: true, accessible_name: name,
        });
        chip.reactive = !counted || count > 0;
        chip.opacity = chip.reactive ? 255 : 90;
        if (action.active)
            chip.add_style_pseudo_class('checked');
        chip.connect('clicked', () => {
            if (action.kind === 'danger' && !this._armedId) {
                label.text = `Supprimer ${count} ?`;
                chip.add_style_class_name('saturn-chip-armed');
                this._armedId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, ARMED_SECONDS, () => {
                    this._armedId = 0;
                    label.text = name;
                    chip.remove_style_class_name('saturn-chip-armed');
                    return GLib.SOURCE_REMOVE;
                });
                return;
            }
            const confirm = action.kind === 'danger';
            this._disarm();
            this._onRun(action.id, confirm);
        });
        return chip;
    }

    _disarm() {
        if (this._armedId) {
            GLib.source_remove(this._armedId);
            this._armedId = 0;
        }
    }
});
