// ---------------------------------------------------------------------------
// TABLE RESERVATION SYSTEM
// Handles: date/time/guest inputs, fetching the floor plan + live
// availability, rendering the clickable layout, and submitting a booking.
// ---------------------------------------------------------------------------

document.addEventListener('DOMContentLoaded', () => {
    const dateInput = document.getElementById('resv-date');
    const timeSelect = document.getElementById('resv-time');
    const guestsValueEl = document.getElementById('resv-guests-value');
    const guestsMinusBtn = document.getElementById('resv-guests-minus');
    const guestsPlusBtn = document.getElementById('resv-guests-plus');
    const findBtn = document.getElementById('resv-find-btn');

    const floorplanSection = document.getElementById('resv-floorplan-section');
    const floorplanHeading = document.getElementById('resv-floorplan-heading');
    const canvas = document.getElementById('resv-floorplan-canvas');
    const hint = document.getElementById('resv-hint');

    const detailsCard = document.getElementById('resv-details-card');
    const detailsSummary = document.getElementById('resv-details-summary');
    const nameInput = document.getElementById('resv-name');
    const phoneInput = document.getElementById('resv-phone');
    const errorEl = document.getElementById('resv-error');
    const confirmBtn = document.getElementById('resv-confirm-btn');

    const confirmCard = document.getElementById('resv-confirm-card');
    const confirmDetails = document.getElementById('resv-confirm-details');
    const bookAnotherBtn = document.getElementById('resv-book-another-btn');

    if (!dateInput) return; // not on the reservation page

    let guests = 2;
    let selectedTableId = null;
    let selectedTableLabel = null;

    // ---- Date: default to today, no past dates ----
    const today = new Date();
    const isoToday = today.toISOString().slice(0, 10);
    dateInput.min = isoToday;
    dateInput.value = isoToday;

    // ---- Time slots: 8:00 AM to 9:30 PM, every 30 minutes ----
    function formatSlotLabel(hour, minute) {
        const suffix = hour < 12 ? 'AM' : 'PM';
        let display = hour % 12;
        if (display === 0) display = 12;
        return `${display}:${minute === 0 ? '00' : minute} ${suffix}`;
    }

    function buildTimeOptions() {
        timeSelect.innerHTML = '';
        for (let hour = 8; hour <= 21; hour++) {
            for (const minute of [0, 30]) {
                if (hour === 21 && minute === 30) continue; // last slot 9:00 PM keeps a clean close
                const value = `${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}`;
                const option = document.createElement('option');
                option.value = value;
                option.textContent = formatSlotLabel(hour, minute);
                timeSelect.appendChild(option);
            }
        }
        // Default to the next half-hour slot, or 7:00 PM if that's already past closing logic.
        const now = new Date();
        const roundedHour = now.getHours();
        const roundedMinute = now.getMinutes() < 30 ? 30 : 0;
        const defaultHour = roundedMinute === 0 ? roundedHour + 1 : roundedHour;
        const candidate = `${String(defaultHour).padStart(2, '0')}:${roundedMinute === 0 ? '00' : '30'}`;
        if ([...timeSelect.options].some(o => o.value === candidate)) {
            timeSelect.value = candidate;
        } else {
            timeSelect.value = '19:00';
        }
    }
    buildTimeOptions();

    // ---- Guests stepper ----
    function renderGuests() {
        guestsValueEl.textContent = guests;
    }
    guestsMinusBtn.addEventListener('click', () => {
        guests = Math.max(1, guests - 1);
        renderGuests();
    });
    guestsPlusBtn.addEventListener('click', () => {
        guests = Math.min(12, guests + 1);
        renderGuests();
    });
    renderGuests();

    // ---- Find a table: fetch availability and render the floor plan ----
    findBtn.addEventListener('click', () => {
        selectedTableId = null;
        selectedTableLabel = null;
        detailsCard.style.display = 'none';
        confirmCard.style.display = 'none';
        loadAvailability();
    });

    async function loadAvailability() {
        floorplanSection.style.display = 'block';
        hint.textContent = 'Loading the floor plan\u2026';
        floorplanHeading.textContent = `Choose your table \u2014 ${dateInput.value} at ${timeSelect.options[timeSelect.selectedIndex].textContent}`;
        clearTableMarkers();

        try {
            const url = `/api/reservations/availability?date=${encodeURIComponent(dateInput.value)}&time=${encodeURIComponent(timeSelect.value)}`;
            const res = await fetch(url);
            if (!res.ok) throw new Error('Could not check availability.');
            const tables = await res.json();
            renderTables(tables);
            hint.textContent = 'Tap any available table to select it.';
        } catch (err) {
            hint.textContent = 'Something went wrong loading the floor plan. Please try again.';
        }

        floorplanSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }

    function clearTableMarkers() {
        canvas.querySelectorAll('.resv-table').forEach(el => el.remove());
    }

    function sizeForCapacity(capacity) {
        if (capacity <= 2) return 58;
        if (capacity <= 4) return 72;
        return 86;
    }

    function renderTables(tables) {
        clearTableMarkers();
        tables.forEach(table => {
            const size = sizeForCapacity(table.capacity);
            const fitsParty = table.capacity >= guests;

            const el = document.createElement('button');
            el.type = 'button';
            el.className = `resv-table resv-table--${table.shape}`;
            el.style.left = `${table.posX}%`;
            el.style.top = `${table.posY}%`;
            el.style.width = `${size}px`;
            el.style.height = `${size}px`;
            el.innerHTML = `${table.label}<span class="resv-table-seats">${table.capacity} seats</span>`;
            el.title = `${table.label} \u00b7 ${table.section} \u00b7 seats ${table.capacity}`;

            if (!table.available) {
                el.classList.add('is-booked');
                el.disabled = true;
            } else if (!fitsParty) {
                el.classList.add('is-too-small');
                el.disabled = true;
            } else {
                el.addEventListener('click', () => selectTable(table, el));
            }

            canvas.appendChild(el);
        });
    }

    function selectTable(table, el) {
        canvas.querySelectorAll('.resv-table.is-selected').forEach(t => t.classList.remove('is-selected'));
        el.classList.add('is-selected');
        selectedTableId = table.id;
        selectedTableLabel = `${table.label} (${table.section}, seats ${table.capacity})`;

        detailsSummary.innerHTML = `Booking <strong>${selectedTableLabel}</strong> for <strong>${guests}</strong> guest${guests > 1 ? 's' : ''} on <strong>${dateInput.value}</strong> at <strong>${timeSelect.options[timeSelect.selectedIndex].textContent}</strong>.`;
        detailsCard.style.display = 'block';
        errorEl.style.display = 'none';
        detailsCard.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }

    // ---- Confirm reservation ----
    confirmBtn.addEventListener('click', async () => {
        errorEl.style.display = 'none';

        if (!selectedTableId) {
            showError('Please select a table on the floor plan first.');
            return;
        }
        const name = nameInput.value.trim();
        if (!name) {
            showError('Please enter your name.');
            return;
        }

        confirmBtn.disabled = true;
        confirmBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Booking\u2026';

        try {
            const res = await fetch('/api/reservations', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    tableId: selectedTableId,
                    date: dateInput.value,
                    time: timeSelect.value,
                    guests,
                    name,
                    phone: phoneInput.value.trim(),
                }),
            });
            const data = await res.json();

            if (!res.ok) {
                showError(data.error || 'That table was just taken. Please pick another.');
                // Refresh availability since the table may have just been booked by someone else.
                loadAvailability();
                return;
            }

            showConfirmation(data);
        } catch (err) {
            showError('Network error \u2014 please try again.');
        } finally {
            confirmBtn.disabled = false;
            confirmBtn.innerHTML = '<i class="fas fa-stamp"></i> Confirm Reservation';
        }
    });

    function showError(message) {
        errorEl.textContent = message;
        errorEl.style.display = 'block';
    }

    function showConfirmation(reservation) {
        detailsCard.style.display = 'none';
        floorplanSection.style.display = 'none';
        document.querySelector('.resv-search-card').style.display = 'none';

        confirmDetails.innerHTML = `
            <div><span>Reservation No.</span><span>${reservation.reservationNumber}</span></div>
            <div><span>Table</span><span>${reservation.tableLabel} (${reservation.section})</span></div>
            <div><span>Date</span><span>${reservation.date}</span></div>
            <div><span>Time</span><span>${formatSlotLabel(...reservation.time.split(':').map(Number))}</span></div>
            <div><span>Guests</span><span>${reservation.guests}</span></div>
            <div><span>Name</span><span>${reservation.guestName}</span></div>
        `;
        confirmCard.style.display = 'block';
        confirmCard.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }

    bookAnotherBtn.addEventListener('click', () => {
        confirmCard.style.display = 'none';
        document.querySelector('.resv-search-card').style.display = 'block';
        floorplanSection.style.display = 'none';
        selectedTableId = null;
        selectedTableLabel = null;
        nameInput.value = '';
        phoneInput.value = '';
        window.scrollTo({ top: 0, behavior: 'smooth' });
    });

    // =========================================================================
    // AVAILABILITY CALENDAR - month heat-map + week time-slot grid.
    // A browsing aid: pick a day (month view) drills into that week, and
    // tapping an open slot (week view) feeds straight into the date/time
    // fields above and jumps into the existing "Find a Table" flow.
    // =========================================================================
    const calMonthBtn = document.getElementById('calendar-view-month-btn');
    const calWeekBtn = document.getElementById('calendar-view-week-btn');
    const calMonthView = document.getElementById('calendar-month-view');
    const calWeekView = document.getElementById('calendar-week-view');
    const calMonthHeading = document.getElementById('calendar-month-heading');
    const calMonthGrid = document.getElementById('calendar-month-grid');
    const calMonthPrev = document.getElementById('calendar-month-prev');
    const calMonthNext = document.getElementById('calendar-month-next');
    const calWeekHeading = document.getElementById('calendar-week-heading');
    const calWeekGrid = document.getElementById('calendar-week-grid');
    const calWeekPrev = document.getElementById('calendar-week-prev');
    const calWeekNext = document.getElementById('calendar-week-next');

    const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

    let calMonthCursor = new Date(today.getFullYear(), today.getMonth(), 1);
    let calWeekCursor = new Date(today);

    function isoDate(d) {
        return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    }

    function switchCalendarView(view) {
        calMonthBtn.classList.toggle('active', view === 'month');
        calWeekBtn.classList.toggle('active', view === 'week');
        calMonthView.style.display = view === 'month' ? '' : 'none';
        calWeekView.style.display = view === 'week' ? '' : 'none';
        if (view === 'month') loadMonthCalendar(); else loadWeekCalendar();
    }

    calMonthBtn.addEventListener('click', () => switchCalendarView('month'));
    calWeekBtn.addEventListener('click', () => switchCalendarView('week'));

    calMonthPrev.addEventListener('click', () => {
        calMonthCursor = new Date(calMonthCursor.getFullYear(), calMonthCursor.getMonth() - 1, 1);
        loadMonthCalendar();
    });
    calMonthNext.addEventListener('click', () => {
        calMonthCursor = new Date(calMonthCursor.getFullYear(), calMonthCursor.getMonth() + 1, 1);
        loadMonthCalendar();
    });
    calWeekPrev.addEventListener('click', () => {
        calWeekCursor = new Date(calWeekCursor.getFullYear(), calWeekCursor.getMonth(), calWeekCursor.getDate() - 7);
        loadWeekCalendar();
    });
    calWeekNext.addEventListener('click', () => {
        calWeekCursor = new Date(calWeekCursor.getFullYear(), calWeekCursor.getMonth(), calWeekCursor.getDate() + 7);
        loadWeekCalendar();
    });

    async function loadMonthCalendar() {
        const year = calMonthCursor.getFullYear();
        const month = calMonthCursor.getMonth() + 1;
        calMonthHeading.textContent = `${MONTH_NAMES[month - 1]} ${year}`;
        calMonthPrev.disabled = (year === today.getFullYear() && month === today.getMonth() + 1);
        calMonthGrid.innerHTML = '<p class="resv-calendar-loading">Loading&hellip;</p>';
        try {
            const res = await fetch(`/api/reservations/month-summary?year=${year}&month=${month}`);
            if (!res.ok) throw new Error();
            const data = await res.json();
            renderMonthGrid(year, month, data.days);
        } catch (err) {
            calMonthGrid.innerHTML = '<p class="resv-calendar-loading">Could not load the calendar. Please try again.</p>';
        }
    }

    function renderMonthGrid(year, month, days) {
        const firstOfMonth = new Date(year, month - 1, 1);
        const leadingBlanks = (firstOfMonth.getDay() + 6) % 7; // Sun=0..Sat=6 -> Mon-first offset
        const todayIso = isoDate(today);

        let html = '';
        for (let i = 0; i < leadingBlanks; i++) {
            html += '<div class="resv-calendar-day resv-calendar-day-blank"></div>';
        }
        days.forEach((day) => {
            const dayNum = parseInt(day.date.slice(-2), 10);
            const isPast = day.date < todayIso;
            const classes = ['resv-calendar-day', `resv-day-${day.busyLevel}`];
            if (day.date === todayIso) classes.push('is-today');
            if (isPast) classes.push('is-past');
            html += `
                <button type="button" class="${classes.join(' ')}" data-date="${day.date}" ${isPast ? 'disabled' : ''}>
                    <span class="resv-calendar-day-num">${dayNum}</span>
                    ${day.reservationCount > 0 ? `<span class="resv-calendar-day-count">${day.reservationCount} booked</span>` : ''}
                </button>
            `;
        });
        calMonthGrid.innerHTML = html;

        calMonthGrid.querySelectorAll('.resv-calendar-day:not(.resv-calendar-day-blank):not(.is-past)').forEach((el) => {
            el.addEventListener('click', () => {
                calWeekCursor = new Date(`${el.dataset.date}T00:00:00`);
                switchCalendarView('week');
            });
        });
    }

    async function loadWeekCalendar() {
        const startDate = isoDate(calWeekCursor);
        calWeekHeading.textContent = 'Loading\u2026';
        calWeekGrid.innerHTML = '';
        try {
            const res = await fetch(`/api/reservations/week-grid?start_date=${startDate}`);
            if (!res.ok) throw new Error();
            renderWeekGrid(await res.json());
        } catch (err) {
            calWeekHeading.textContent = 'Could not load the week. Please try again.';
        }
    }

    function renderWeekGrid(data) {
        const days = data.days;
        const totalTables = data.totalTables;
        const first = new Date(`${days[0].date}T00:00:00`);
        const last = new Date(`${days[6].date}T00:00:00`);
        calWeekHeading.textContent = `${first.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })} \u2013 ${last.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}`;

        const todayIso = isoDate(today);
        const nowStr = `${String(today.getHours()).padStart(2, '0')}:${today.getMinutes() < 30 ? '00' : '30'}`;

        let thead = '<thead><tr><th></th>';
        days.forEach((day) => {
            const d = new Date(`${day.date}T00:00:00`);
            thead += `<th class="${day.date === todayIso ? 'is-today' : ''}">${day.weekday}<br><span class="resv-week-daynum">${d.getDate()}</span></th>`;
        });
        thead += '</tr></thead>';

        const slotCount = days[0].slots.length;
        let tbody = '<tbody>';
        for (let s = 0; s < slotCount; s++) {
            const slotTime = days[0].slots[s].time;
            tbody += `<tr><th class="resv-week-time">${formatSlotLabel(...slotTime.split(':').map(Number))}</th>`;
            days.forEach((day) => {
                const slot = day.slots[s];
                const isPastSlot = day.date < todayIso || (day.date === todayIso && slot.time < nowStr);
                const ratio = totalTables ? slot.availableTables / totalTables : 0;
                let level = 'full';
                if (ratio > 0.7) level = 'quiet';
                else if (ratio > 0.4) level = 'moderate';
                else if (ratio > 0) level = 'busy';
                const disabled = isPastSlot || slot.availableTables === 0;
                tbody += `
                    <td>
                        <button type="button" class="resv-week-cell ${disabled ? 'resv-week-cell-disabled' : `resv-week-cell-${level}`}"
                            data-date="${day.date}" data-time="${slot.time}" ${disabled ? 'disabled' : ''}
                            title="${slot.availableTables} of ${totalTables} tables free"></button>
                    </td>
                `;
            });
            tbody += '</tr>';
        }
        tbody += '</tbody>';
        calWeekGrid.innerHTML = thead + tbody;

        calWeekGrid.querySelectorAll('.resv-week-cell:not(:disabled)').forEach((btn) => {
            btn.addEventListener('click', () => {
                dateInput.value = btn.dataset.date;
                timeSelect.value = btn.dataset.time;
                document.querySelector('.resv-search-card').scrollIntoView({ behavior: 'smooth', block: 'start' });
                findBtn.click();
            });
        });
    }

    loadMonthCalendar();
});
