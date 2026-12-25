import { failure, type ModuleContext } from "@talyx/sdk";
import { seriesId, type SeriesId } from "@talyx/vocab";
import { createClient } from "../../../market/public/ts/types";
import { t } from "../i18n";

export async function watchInstrument(ctx: ModuleContext, defaultSymbol: string, picked?: string) {
  const market = createClient(ctx);
  // An explicit perpetual preset may start with a cold cache. Chart loads its live series.
  if (!picked && /^binance:(BTC|ETH)\/USDT:USDT$/.test(defaultSymbol)) {
    const {items} = await market["instruments.get"]({symbols:[defaultSymbol]});
    const instrumentId = items[0]?.instrument?.instrumentId;
    if (!instrumentId) throw failure("unavailable", t("Choose a symbol with minute bars."));
    return {instrumentId, focus:undefined};
  }
  let sample = false;
  if (!picked) {
    let cursor: string | null = null;
    do {
      const page = await market.read_source({ view: "list", ...(cursor ? { cursor } : {}) });
      sample = page.sources.some(x => x.enabled && x.source.sourceId === "futures_fixture");
      cursor = page.nextCursor;
    } while (!sample && cursor);
  }
  const symbols = new Set([picked ?? (sample ? "xcme:MNQ" : defaultSymbol)]);
  if (!picked && !sample) {
    const local = await market.read_coverage({ data: "bars", timeframe: "1m", group: "instrument", limit: 50 });
    const pos = local.columns.findIndex(c => c.name === "instrumentId");
    for (const row of local.rows) if (typeof row[pos] === "string") symbols.add(row[pos] as string);
  }
  for (const symbol of symbols) {
    try {
      const match = (await market["instruments.get"]({ symbols: [symbol] })).items[0];
      const inst = match?.instrument;
      if (!inst) continue;
      const instrumentId = inst.instrumentId;
      const coverage = await market.read_coverage({ symbols: [instrumentId], data: "bars", timeframe: "1m" });
      if (!coverage.rows.length) continue;
      const series: SeriesId = {
        seriesId: "", identityVersion: 1, instrumentId, capability: "ohlcv", timeframe: "1m", priceBasis: "last",
        sessionScope: ["24_7", "FX_24_5"].includes(inst.calendarId) ? "continuous" : "regular",
        adjustment: inst.adjustmentEligible ? (inst.venueId === "CN" ? "split_dividend" : "split") : "not_applicable",
        referenceKind: null, valueUnit: null,
      };
      series.seriesId = await seriesId(series);
      const request = { instrumentId, series, limit: 60 };
      const hasAggregates = async (focus?: number) => {
        for (const timeframe of ["5m", "30m"]) {
          const aggregate = { ...series, timeframe };
          aggregate.seriesId = await seriesId(aggregate);
          const query = { instrumentId, series: aggregate, limit: 2 };
          if (focus !== undefined) {
            const page = await market.read_series({ ...query, start: String(BigInt(focus) * 1000000n),
              before: String(BigInt(focus + 1800000) * 1000000n), fill: "await" });
            if (!page.columns.time.length) return false;
          } else if (!(await market.read_series({ ...query, fill: "none" })).columns.time.length
              && !(await market.read_series({ ...query, fill: "await" })).columns.time.length) return false;
        }
        return true;
      };
      if (inst.calendarId === "CME") {
        const { futures } = (await market["instruments.terms"]({ symbols: [instrumentId] })).items[0];
        if (futures?.sourceId === "futures_fixture") {
          const focus = Date.parse("2025-12-22T14:30:00Z");
          const page = await market.read_series({ ...request, start: String(BigInt(focus) * 1000000n),
            before: String(BigInt(focus + 300000) * 1000000n), fill: "await" });
          if (page.columns.time.length && await hasAggregates(focus)) return { instrumentId, focus };
          continue;
        }
      }
      if (sample) continue;
      const cached = await market.read_series({ ...request, fill: "none" });
      if ((cached.columns.time.length || (await market.read_series({ ...request, fill: "await" })).columns.time.length)
          && await hasAggregates()) return { instrumentId };
    } catch (error) {
      if (picked || sample || symbols.size === 1) throw error;
    }
  }
  throw failure("unavailable", sample ? t("Sample MNQ data unavailable") : t("Choose a symbol with minute bars."));
}
