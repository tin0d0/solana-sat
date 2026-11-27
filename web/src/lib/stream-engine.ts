import { comma, formatMs } from '@/lib/format';
import { Outcome, outcomeOf } from '@/lib/race';
import type { SlotClock } from '@/lib/slot-clock';
import type { Run, Slot } from '@/types/api';

// Fig 1, the stream. Time runs right to left at a fixed speed; the
// white line is now. Each solved slot is one column holding two thin
// bars, cold (grey) then warm (green), as tall as the time each took to
// reach its best cut on a log scale. A dot over a bar: that cut was
// proved optimal. A faint bar with no fill: no solution in budget.

const SIG = '#3ddc84';
const TX = '#ededeb';
const TX2 = '#9c9ea4';
const TX3 = '#65686f';
const BG = '#141518';
const BG_RGB = '20,21,24';
const SIG_RGB = '61,220,132';
const TX3_RGB = '154,157,164';

// Pixels per millisecond of chain time: 10 px for a 400 ms slot, 7 on
// phones. Kept in pixels per second whatever the measured slot length,
// so the motion stays the same.
const PX_PER_MS = 10 / 400;
const PHONE_PX_PER_MS = 7 / 400;
const RESCALE_DRIFT = 0.05;
const GRATICULE_S = 5;
const PHONE_GRATICULE_S = 5;
// The log axis starts here; anything faster sits on the floor.
const MIN_MS = 0.5;
const DEFAULT_BUDGET_MS = 300;
const FLASH_MS = 700;

type Column = {
    slot: Slot;
    // Local time it arrived live; history never flashes.
    born: number;
};

export class StreamEngine {
    private context: CanvasRenderingContext2D;
    private width = 0;
    private height = 0;
    private layoutSlotMs = 0;
    private phone = false;
    private top = 26;
    private bottom = 30;
    private plotHeight = 200;
    private slotWidth = 10;
    private left = 128;
    private nowX = 0;

    private columns = new Map<number, Column>();
    private synced = false;

    hoverSlot: number | null = null;
    budgetMs = DEFAULT_BUDGET_MS;
    live = true;

    constructor(
        private canvas: HTMLCanvasElement,
        private clock: SlotClock,
    ) {
        const context = canvas.getContext('2d');
        if (!context)
            throw new Error(
                'This browser cannot draw the stream (no 2D canvas).',
            );
        this.context = context;
    }

    get metrics() {
        return {
            top: this.top,
            plotHeight: this.plotHeight,
            width: this.width,
            nowX: this.nowX,
        };
    }

    layout(width: number) {
        this.phone = width < 700;
        this.plotHeight = this.phone ? 170 : 210;
        this.slotWidth =
            (this.phone ? PHONE_PX_PER_MS : PX_PER_MS) * this.clock.slotMs;
        this.left = this.phone ? 0 : 128;
        this.width = width;
        this.layoutSlotMs = this.clock.slotMs;
        this.height = this.top + this.plotHeight + this.bottom;
        this.nowX = Math.round(width - (this.phone ? 44 : 150));

        const ratio = Math.min(window.devicePixelRatio || 1, 3);
        this.canvas.width = Math.round(width * ratio);
        this.canvas.height = Math.round(this.height * ratio);
        this.canvas.style.height = `${this.height}px`;
        this.context.setTransform(ratio, 0, 0, ratio, 0, 0);
    }

    // Takes the full slot list (oldest first) whenever it changes.
    sync(slots: Slot[]) {
        const now = performance.now();
        const seen = new Set<number>();
        for (const slot of slots) {
            seen.add(slot.slot);
            const known = this.columns.get(slot.slot);
            if (known) {
                known.slot = slot;
                continue;
            }
            this.columns.set(slot.slot, {
                slot,
                born: this.synced ? now : -1e9,
            });
        }
        for (const key of this.columns.keys())
            if (!seen.has(key)) this.columns.delete(key);
        this.synced = slots.length > 0;
    }

    // The slot whose column is under x, if it has one.
    hitTest(x: number) {
        if (x < this.left || x > this.nowX) return null;
        const t = this.clock.now();
        const slot = Math.floor(t - (this.nowX - x) / this.slotWidth);
        for (const k of [slot, slot - 1, slot + 1]) {
            const column = this.columns.get(k);
            if (column) return column.slot;
        }
        return null;
    }

    xOfSlot(slot: number) {
        return this.xOf(slot, this.clock.now());
    }

    private xOf(slot: number, t: number) {
        return this.nowX - (t - slot) * this.slotWidth;
    }

    private yOf(ms: number) {
        const floor = this.top + this.plotHeight;
        const span = Math.log(this.budgetMs / MIN_MS);
        const share = Math.log(Math.max(ms, MIN_MS) / MIN_MS) / span;
        return floor - Math.min(1, Math.max(0, share)) * (this.plotHeight - 8);
    }

    draw(frameTime: number) {
        const c = this.context;
        const drift =
            Math.abs(this.clock.slotMs - this.layoutSlotMs) / this.layoutSlotMs;
        if (this.width && drift > RESCALE_DRIFT) this.layout(this.width);
        c.clearRect(0, 0, this.width, this.height);
        if (!this.width) return;
        const t = this.clock.now(frameTime);
        const floor = this.top + this.plotHeight;

        this.drawFuture(floor);
        this.drawScale(floor);

        if (!this.clock.ready) {
            this.drawQuiet('Waiting for the solver', floor);
            this.drawNow(t, floor, null);
            return;
        }

        c.save();
        c.beginPath();
        c.rect(this.left, 0, this.nowX - this.left, this.height);
        c.clip();
        this.drawGrid(t, floor);
        let shown = 0;
        for (const column of this.columns.values()) {
            if (this.drawColumn(column, t, frameTime)) shown += 1;
        }
        c.restore();

        this.drawAxis(floor);
        this.drawSecondsAgo();
        if (!shown) this.drawQuiet('No slots solved in this window', floor);
        this.drawNow(t, floor, this.latest());
    }

    private latest() {
        let best: Column | null = null;
        for (const column of this.columns.values())
            if (!best || column.slot.slot > best.slot.slot) best = column;
        return best?.slot ?? null;
    }

    private drawFuture(floor: number) {
        const c = this.context;
        const span = this.plotHeight;
        c.save();
        c.beginPath();
        c.rect(this.nowX + 1, this.top, this.width - this.nowX - 1, span);
        c.clip();
        c.strokeStyle = 'rgba(255,255,255,0.03)';
        c.lineWidth = 1;
        for (let x = this.nowX - span; x < this.width; x += 6) {
            c.beginPath();
            c.moveTo(x, floor);
            c.lineTo(x + span, this.top);
            c.stroke();
        }
        c.restore();
    }

    // Horizontal log gridlines and the budget line.
    private drawScale(floor: number) {
        const c = this.context;
        for (const ms of this.ticks()) {
            const y = Math.round(this.yOf(ms)) + 0.5;
            c.fillStyle = 'rgba(255,255,255,0.04)';
            c.fillRect(this.left, y - 0.5, this.nowX - this.left, 1);
        }
        const y = Math.round(this.yOf(this.budgetMs)) + 0.5;
        c.save();
        c.setLineDash([2, 3]);
        c.strokeStyle = 'rgba(255,255,255,0.22)';
        c.beginPath();
        c.moveTo(this.left, y);
        c.lineTo(this.nowX, y);
        c.stroke();
        c.restore();
        c.fillStyle = 'rgba(255,255,255,0.12)';
        c.fillRect(this.left, floor, this.nowX - this.left, 1);
    }

    private ticks() {
        const ticks: number[] = [];
        for (let ms = 1; ms < this.budgetMs * 0.7; ms *= 10) ticks.push(ms);
        return ticks;
    }

    private drawGrid(t: number, floor: number) {
        const c = this.context;
        const first =
            Math.floor(t - (this.nowX - this.left) / this.slotWidth) - 1;
        const current = Math.floor(t);
        c.font = '10px "Geist Mono"';
        c.textAlign = 'center';
        const every = this.phone ? 50 : 25;
        for (let slot = first; slot <= current + 1; slot++) {
            const x = Math.round(this.xOf(slot, t)) + 0.5;
            if (x > this.nowX) continue;
            const major = slot % every === 0;
            const mid = slot % 5 === 0;
            if (major) {
                c.fillStyle = 'rgba(255,255,255,0.06)';
                c.fillRect(x - 0.5, this.top, 1, this.plotHeight);
            }
            c.fillStyle = major
                ? 'rgba(255,255,255,0.45)'
                : mid
                  ? 'rgba(255,255,255,0.2)'
                  : 'rgba(255,255,255,0.08)';
            c.fillRect(x - 0.5, floor, 1, major ? 8 : mid ? 4 : 2);
            if (!major || x >= this.nowX - 60) continue;
            const label = comma(slot);
            if (x - c.measureText(label).width / 2 < this.left) continue;
            c.fillStyle = TX3;
            c.fillText(label, x, floor + 21);
        }
    }

    // One slot's two bars; false once it has scrolled off the left.
    private drawColumn(column: Column, t: number, frameTime: number) {
        const c = this.context;
        const { slot } = column;
        const x = this.xOf(slot.slot, t);
        if (x + this.slotWidth < this.left || x > this.nowX) return false;
        const floor = this.top + this.plotHeight;
        const hovered = this.hoverSlot === slot.slot;

        if (hovered) {
            c.fillStyle = 'rgba(237,237,235,0.07)';
            c.fillRect(x, this.top, this.slotWidth, this.plotHeight);
        }

        const age = frameTime - column.born;
        if (age < FLASH_MS) {
            c.fillStyle = `rgba(237,237,235,${0.12 * (1 - age / FLASH_MS)})`;
            c.fillRect(x, this.top, this.slotWidth, this.plotHeight);
        }

        const bar = Math.max(2, Math.floor((this.slotWidth - 2) / 2));
        const gap = Math.max(1, Math.round(this.slotWidth - 2 * bar) / 2);
        const outcome = outcomeOf(slot);
        this.drawBar(
            slot.cold,
            Math.round(x + gap / 2),
            bar,
            TX3_RGB,
            hovered || outcome === Outcome.COLD ? 0.95 : 0.6,
            floor,
        );
        this.drawBar(
            slot.warm,
            Math.round(x + gap / 2) + bar + 1,
            bar,
            SIG_RGB,
            hovered || outcome === Outcome.WARM ? 1 : 0.55,
            floor,
        );
        return true;
    }

    private drawBar(
        run: Run,
        x: number,
        w: number,
        rgb: string,
        alpha: number,
        floor: number,
    ) {
        const c = this.context;
        if (run.best == null || run.best_ms == null) {
            // Searched the whole budget, found nothing balanced.
            const y = Math.round(this.yOf(run.total_ms));
            c.fillStyle = `rgba(${rgb},${0.14 * alpha})`;
            c.fillRect(x, y, w, floor - y);
            return;
        }
        const y = Math.min(floor - 2, Math.round(this.yOf(run.best_ms)));
        c.fillStyle = `rgba(${rgb},${alpha})`;
        c.fillRect(x, y, w, floor - y);
        if (run.proved) {
            c.beginPath();
            c.arc(x + w / 2, y - 4, Math.max(1.5, w / 2 + 0.5), 0, Math.PI * 2);
            c.fill();
        }
    }

    // Left axis: ms labels on the log scale.
    private drawAxis(floor: number) {
        const c = this.context;
        const budgetY = this.yOf(this.budgetMs);
        if (this.phone) {
            const fade = c.createLinearGradient(0, 0, 30, 0);
            fade.addColorStop(0, `rgba(${BG_RGB},0.9)`);
            fade.addColorStop(1, `rgba(${BG_RGB},0)`);
            c.fillStyle = fade;
            c.fillRect(0, this.top, 30, this.plotHeight);
            c.font = '10px "Geist Mono"';
            c.textAlign = 'left';
            const label = (text: string, y: number, color: string) => {
                c.fillStyle = BG;
                c.fillRect(0, y - 10, c.measureText(text).width + 6, 13);
                c.fillStyle = color;
                c.fillText(text, 0, y);
            };
            label(`${Math.round(this.budgetMs)} MS BUDGET`, budgetY + 13, TX2);
            for (const ms of this.ticks())
                if (this.yOf(ms) - 4 > budgetY + 26)
                    label(`${ms} MS`, this.yOf(ms) - 4, TX3);
            return;
        }

        c.fillStyle = BG;
        c.fillRect(0, 0, this.left, this.height);
        const fade = c.createLinearGradient(this.left, 0, this.left + 30, 0);
        fade.addColorStop(0, `rgba(${BG_RGB},1)`);
        fade.addColorStop(1, `rgba(${BG_RGB},0)`);
        c.fillStyle = fade;
        c.fillRect(this.left, this.top, 30, this.plotHeight);
        c.fillStyle = 'rgba(255,255,255,0.1)';
        c.fillRect(this.left, this.top, 1, this.plotHeight);

        c.textAlign = 'left';
        c.font = '10px "Geist Mono"';
        c.fillStyle = TX3;
        c.fillText('TIME TO BEST CUT', 0, 14);
        c.font = '12px "Geist"';
        c.fillStyle = TX;
        c.fillText(`${Math.round(this.budgetMs)} ms budget`, 0, budgetY + 4);
        c.fillStyle = TX2;
        for (const ms of this.ticks())
            c.fillText(`${ms} ms`, 0, this.yOf(ms) + 4);
        c.font = '10px "Geist Mono"';
        c.fillStyle = TX3;
        c.fillText('SLOT', 0, floor + 21);
    }

    private drawSecondsAgo() {
        const c = this.context;
        c.font = '10px "Geist Mono"';
        c.textAlign = 'center';
        const seconds = this.phone ? PHONE_GRATICULE_S : GRATICULE_S;
        const step = ((seconds * 1000) / this.clock.slotMs) * this.slotWidth;
        for (let k = 1; this.nowX - k * step > this.left + 30; k++) {
            const x = Math.round(this.nowX - k * step) + 0.5;
            c.fillStyle = 'rgba(255,255,255,0.18)';
            c.fillRect(x - 0.5, this.top - 5, 1, 5);
            c.fillStyle = TX3;
            c.fillText(`${k * seconds} s ago`, x, 14);
        }
    }

    private drawNow(t: number, floor: number, latest: Slot | null) {
        const c = this.context;
        c.fillStyle = this.live ? TX : TX3;
        c.fillRect(this.nowX, this.top - 6, 1, this.plotHeight + 14);
        c.font = '500 10px "Geist Mono"';
        const label = this.live ? 'NOW' : 'NOT LIVE';
        const hang = this.phone && !this.live;
        c.textAlign = hang ? 'right' : 'left';
        c.fillText(label, hang ? this.width : this.nowX + 7, 14);
        c.textAlign = 'left';
        if (this.phone || !latest) return;

        c.fillStyle = this.live ? TX : TX3;
        c.font = '500 10px "Geist Mono"';
        c.fillText(comma(Math.floor(t)), this.nowX + 7, floor + 21);
        this.drawReadout('COLD, LAST SLOT', latest.cold, TX, this.top + 22);
        this.drawReadout('WARM, LAST SLOT', latest.warm, SIG, this.top + 92);
        c.fillStyle = TX3;
        c.font = '10px "Geist Mono"';
        c.fillText(
            `1 SLOT = ${Math.round(this.clock.slotMs)} MS`,
            this.nowX + 18,
            floor - 8,
        );
    }

    private drawReadout(label: string, run: Run, color: string, y: number) {
        const c = this.context;
        c.fillStyle = TX3;
        c.font = '10px "Geist Mono"';
        c.fillText(label, this.nowX + 18, y);
        c.fillStyle = color;
        c.font = '500 20px "Geist Mono"';
        c.fillText(formatMs(run.best_ms), this.nowX + 18, y + 26);
        c.fillStyle = TX2;
        c.font = '10px "Geist Mono"';
        const cut =
            run.best == null
                ? 'NO SOLUTION'
                : `CUT ${comma(run.best)}${run.proved ? ', OPTIMAL' : ''}`;
        c.fillText(cut, this.nowX + 18, y + 42);
    }

    private drawQuiet(text: string, floor: number) {
        const c = this.context;
        const x = this.left + (this.nowX - this.left) / 2;
        const y = (this.top + floor) / 2;
        c.textAlign = 'center';
        c.fillStyle = TX2;
        c.font = '12px "Geist"';
        c.fillText(text, x, y);
        c.textAlign = 'left';
    }
}
