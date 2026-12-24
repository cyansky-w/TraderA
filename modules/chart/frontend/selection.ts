import type { Json, ModuleContext } from "@talyx/sdk";
import { post } from "./api";
import { store } from "./store";

type Choice = { panelId: string; mountId: string; chartId?: string; instrumentId?: string; symbol?: string; timeframe?: string };
export type Update = Choice & { sequence: number };
export type Snapshot = { workspaceId: string; revision: number; panelId: string | null; mountId: string | null;
  chartId?: string | null; instrumentId?: string | null; symbol?: string | null; timeframe?: string | null };

export class SelectionQueue {
  pending = true;
  snapshot: Snapshot | null = null;
  private tail = Promise.resolve();
  private counter = 0;
  constructor(private publish: (input: Update) => Promise<Snapshot>) {}
  send(choice: Choice) {
    this.pending = true;
    const sequence = this.counter = Math.max(this.counter + 1, Date.now() * 1000);
    this.tail = this.tail.then(async () => {
      const value = await this.publish({ ...choice, sequence });
      if (sequence !== this.counter || value.revision !== sequence) return;
      this.snapshot = value;
      this.pending = false;
    }).catch(() => { this.pending = true; });
    return this.tail;
  }
}

export function selectionReporter(ctx: ModuleContext) {
  const queue = new SelectionQueue(input => post(ctx, "/selection", input));
  const recent = new Map<string, () => void>();
  return (panel: ModuleContext) => {
    const { panelId, mountId } = panel.panelRef!;
    let last = "";
    const report = (force = false) => {
      const state = store.getState();
      const chartId = state.layouts[panelId]?.active;
      const doc = chartId && state.charts[chartId]?.chart?.document;
      if (!chartId || !doc) return;
      if (!force && recent.size && [...recent.keys()].at(-1) !== mountId) return;
      const choice = { panelId, mountId, chartId, instrumentId: doc.instrument.instrumentId,
        symbol: doc.instrument.symbol, timeframe: doc.series.timeframe ?? undefined };
      const key = JSON.stringify(choice);
      if (key === last && !force) return;
      last = key;
      recent.delete(mountId);
      recent.set(mountId, () => report(true));
      void queue.send(choice);
    };
    panel.actions.handle("selection_state", () => ({ pending: queue.pending, snapshot: queue.snapshot }) as Json);
    const off = store.subscribe(() => report());
    const unfocus = panel.active.watch(active => { if (active) report(true); });
    report(panel.active.get());
    return () => {
      off();
      unfocus();
      const wasCurrent = [...recent.keys()].at(-1) === mountId;
      recent.delete(mountId);
      void queue.send({ panelId, mountId });
      if (wasCurrent) [...recent.values()].at(-1)?.();
    };
  };
}
