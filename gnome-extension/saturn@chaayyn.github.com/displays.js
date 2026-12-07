// Écrans : voile logiciel par écran, et un curseur de luminosité par écran externe dans le menu.

import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {throttle} from './cards.js';
import {COLORS, column, icon, label, row, slider} from './ui.js';

const MODULE = 'displays';

/** Un voile noir, sans clic ni survol, au-dessus de tout sur chaque écran atténué. */
export class DimOverlays {
    constructor(core) {
        this._core = core;
        this._veils = new Map();
        core.connectObject('changed', (_core, id) => id === MODULE && this._sync(), this);
        Main.layoutManager.connectObject('monitors-changed', () => this._sync(true), this);
        this._sync();
    }

    _index(connector) {
        try {
            return global.backend.get_monitor_manager().get_monitor_for_connector(connector);
        } catch {
            return -1;
        }
    }

    _sync(rebuild = false) {
        if (rebuild)
            this._clear();
        const monitors = this._core.running(MODULE) ? this._core.state(MODULE).monitors ?? [] : [];
        const wanted = new Map();
        for (const monitor of monitors) {
            if (monitor.method !== 'software' || !(Number(monitor.level) < 1))
                continue;
            const index = this._index(monitor.connector);
            const geometry = Main.layoutManager.monitors[index];
            if (geometry)
                wanted.set(monitor.connector, {geometry, opacity: Math.round((1 - Number(monitor.level)) * 255)});
        }
        for (const [connector, veil] of this._veils) {
            if (!wanted.has(connector)) {
                veil.destroy();
                this._veils.delete(connector);
            }
        }
        for (const [connector, {geometry, opacity}] of wanted) {
            let veil = this._veils.get(connector);
            if (!veil) {
                veil = new St.Widget({style: 'background-color: black;', reactive: false, can_focus: false});
                global.stage.add_child(veil);  // au-dessus de l'interface du Shell, menus et notifications compris
                this._veils.set(connector, veil);
            }
            veil.set_position(geometry.x, geometry.y);
            veil.set_size(geometry.width, geometry.height);
            veil.opacity = opacity;
        }
    }

    _clear() {
        this._veils.forEach(veil => veil.destroy());
        this._veils.clear();
    }

    destroy() {
        this._core.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        this._clear();
    }
}

/** Un curseur par écran externe ; reconstruits seulement quand la liste des écrans change. */
export class MonitorLevels {
    constructor(core) {
        this._core = core;
        this._key = '';
        this._rows = new Map();
        this.actor = column('saturn-monitors');
        this.update();
    }

    static externals(core) {
        return (core.state(MODULE).monitors ?? []).filter(m => !m.builtin && m.method !== 'none');
    }

    update() {
        const monitors = MonitorLevels.externals(this._core);
        const key = monitors.map(m => `${m.id}\u0000${m.name}\u0000${m.method}`).join('\u0001');
        if (key !== this._key) {
            this._key = key;
            this.actor.destroy_all_children();
            this._rows.clear();
            for (const monitor of monitors) {
                const send = throttle(value => this._core.update(MODULE, 'set', {id: monitor.id, value}));
                const level = slider(send, `Luminosité de ${monitor.name}`);
                const image = new St.Bin({style_class: 'saturn-slider-icon'});
                image.set_child(icon('display', 16, COLORS.text));
                const name = label(monitor.name, 'saturn-monitor-name', {x_expand: true});
                this.actor.add_child(column('saturn-monitor', name, row('saturn-slider-row', image, level)));
                this._rows.set(monitor.id, level);
            }
        }
        for (const monitor of monitors)
            this._rows.get(monitor.id)?.setValue(Math.max(0, Number(monitor.level)));
        this.actor.visible = monitors.length > 0;
    }
}
