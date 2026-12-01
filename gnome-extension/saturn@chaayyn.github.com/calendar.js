// Prochains évènements, regroupés par jour, dans le menu et dans l'îlot.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';

import {clockTime, column, label, row} from './ui.js';

const MAX_SHOWN = 8;

/** « Aujourd'hui », « Demain » ou « Mercredi 2 décembre ». */
function dayName(unix) {
    const day = GLib.DateTime.new_from_unix_local(Math.round(unix));
    const now = GLib.DateTime.new_now_local();
    const midnight = date => GLib.DateTime.new_local(date.get_year(), date.get_month(), date.get_day_of_month(), 0, 0, 0);
    const days = Math.round(midnight(day).difference(midnight(now)) / GLib.TIME_SPAN_DAY);
    if (days <= 0)
        return 'Aujourd\'hui';
    if (days === 1)
        return 'Demain';
    const text = day.format('%A %-d %B');
    return text.charAt(0).toUpperCase() + text.slice(1);
}

function when(event) {
    if (event.all_day)
        return 'Journée';
    const now = Date.now() / 1000;
    return event.start <= now ? `→ ${clockTime(event.end)}` : clockTime(event.start);
}

export class CalendarCard {
    constructor(core, {onBuilt = null} = {}) {
        this._core = core;
        this._onBuilt = onBuilt;
        this.actor = column('saturn-calendar');
        core.reload('calendar');
        this.update('calendar');
    }

    update(id) {
        if (id && id !== 'calendar')
            return;
        const {events = [], calendars = 0, days = 7} = this._core.state('calendar');
        const key = JSON.stringify([events, calendars, Math.floor(Date.now() / 60000)]);
        if (key === this._key)
            return;
        this._key = key;
        this.actor.destroy_all_children();
        if (events.length === 0) {
            this.actor.add_child(label(calendars ? `Rien de prévu dans les ${days} jours` : 'Aucun agenda trouvé',
                'saturn-hint'));
        }
        let day = '';
        for (const event of events.slice(0, MAX_SHOWN)) {
            const name = dayName(event.start);
            if (name !== day) {
                day = name;
                this.actor.add_child(label(name, 'saturn-calendar-day'));
            }
            this.actor.add_child(this._event(event));
        }
        if (events.length > MAX_SHOWN) {
            const more = events.length - MAX_SHOWN;
            this.actor.add_child(label(more > 1 ? `et ${more} autres` : 'et 1 autre', 'saturn-hint'));
        }
        this._onBuilt?.();
    }

    _event(event) {
        const bar = new St.Widget({style_class: 'saturn-calendar-bar', y_expand: true,
            style: event.color ? `background-color: ${event.color};` : ''});
        const texts = column('', label(event.title, 'saturn-row-title', {x_expand: true}));
        texts.y_align = Clutter.ActorAlign.CENTER;
        if (event.location) {
            texts.add_child(label(event.location.split('\n')[0], 'saturn-row-subtitle', {x_expand: true}));
        }
        return row('saturn-calendar-event', bar, texts, label(when(event), 'saturn-mono'));
    }

    refresh() {
        this.update('calendar');
    }
}

export class CalendarSection {
    constructor(core) {
        this._card = new CalendarCard(core);
        this.actor = column('saturn-card', this._card.actor);
    }

    update(id) {
        this._card.update(id);
    }
}
