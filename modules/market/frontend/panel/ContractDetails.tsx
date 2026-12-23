import { useContext, useEffect, useState } from "react";
import { ModuleContextProvider, TxButton, TxInput } from "@talyx/sdk";
import type { Instrument } from "@talyx/vocab";
import { createClient, type ContractTypes } from "../../public/ts/types";
import { t } from "../i18n";
import { errorText } from "./data";

type Item = ContractTypes["instruments.terms"]["output"]["items"][number];
type Calendar = ContractTypes["calendar.sessions"]["output"];
const chicago = new Intl.DateTimeFormat("en-GB", { timeZone: "America/Chicago", hour: "2-digit", minute: "2-digit" });

export function ContractDetails({ futures: f, calendar }: { futures: Item["futures"]; calendar?: Calendar }) {
  if (!f) return <p>{t("Terms unavailable")}</p>;
  const session = calendar?.sessions[0];
  const hours = !calendar || calendar.evidence !== "verified" ? t("Not verified")
    : !session ? t("Closed") : chicago.format(new Date(session.open)) + " – " + chicago.format(new Date(session.close));
  const rows = [
    [t("Contract multiplier"), f.multiplier + " " + f.currency],
    [t("Minimum tick"), f.tickSize],
    [t("Tick value"), f.tickValue + " " + f.currency],
    [t("Fee per side per contract"), f.feePerSide + " " + f.currency],
    [t("Contract expiry"), f.expiry.replace("T", " ")],
    [t("Roll window (UTC)"), f.validFrom.slice(0, 16).replace("T", " ") + " → " + f.validUntil.slice(0, 16).replace("T", " ")],
    [t("Trading calendar"), f.calendarId + " · " + (calendar?.timezone ?? "America/Chicago")],
    [t("Regular hours (CT)"), "17:00 – 16:00 (+1)"],
    [t("Maintenance (CT)"), "16:00 – 17:00"],
    [t("Session hours (CT)"), hours + (session?.short ? " · " + t("Early close") : "")],
  ];
  return <section data-source={f.sourceId}>
    <h2>{f.continuousSymbol} · {f.contractId}</h2>
    <p>{f.sourceId === "futures_fixture" && <strong>{t("Sample data")} · </strong>}{f.sourceId}</p>
    <dl>{rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd className="mkb-num">{value}</dd></div>)}</dl>
  </section>;
}

export function ContractPane({ initial, close }: { initial: Instrument; close: () => void }) {
  const ctx = useContext(ModuleContextProvider)!;
  const [inst, select] = useState(initial);
  const [directory, setDirectory] = useState<Instrument[]>([]);
  const [day, setDay] = useState("");
  const [retry, refresh] = useState(0);
  const [detail, setDetail] = useState<{ item: Item; calendar?: Calendar; date: string }>();
  const [problem, setProblem] = useState("");
  useEffect(() => {
    let current = true;
    const client = createClient(ctx);
    setProblem("");
    setDetail(undefined);
    void (async () => {
      const result = await client["instruments.terms"]({ symbols: [inst.instrumentId],
        ...(day ? { futuresAt: day + "T12:00:00Z" } : {}) });
      const item = result.items[0];
      if (!current || item?.instrumentId !== inst.instrumentId) return;
      const date = day || (item.futures?.sourceId === "futures_fixture" ? "2025-12-22" : new Date().toISOString().slice(0, 10));
      const calendar = item.futures ? await client["calendar.sessions"]({
        calendarId: item.futures.calendarId, startDate: date, endDate: date,
      }) : undefined;
      if (current) setDetail({ item, calendar, date });
    })().catch(error => { if (current) setProblem(errorText(error)); });
    return () => { current = false; };
  }, [ctx, inst, day, retry]);
  useEffect(() => {
    let current = true;
    const client = createClient(ctx);
    void (async () => {
      const items: Instrument[] = [];
      let cursor: string | null = null;
      do {
        const page: ContractTypes["instruments.search"]["output"] = await client["instruments.search"]({
          venue: initial.venueId, marketType: "future", limit: 50, ...(cursor ? { cursor } : {}),
        });
        if (!current) return;
        for (const { instrument } of page.results) if (!instrument.expiry) items.push(instrument as Instrument);
        cursor = page.nextCursor;
      } while (cursor);
      setDirectory(items);
    })().catch(error => { if (current) setProblem(errorText(error)); });
    return () => { current = false; };
  }, [ctx, initial.venueId, retry]);

  return <div className="mkb-contract" onKeyDown={e => { if (e.key === "Escape") close(); }}>
    <header><strong>{inst.venueId.toUpperCase()} · {t("Contract details")}</strong>
      <TxButton size="sm" variant="quiet" onClick={close}>{t.c("action", "Close")}</TxButton></header>
    <nav>{directory.map(x => <TxButton key={x.instrumentId} size="sm"
      variant={x.instrumentId === inst.instrumentId ? "primary" : "quiet"}
      onClick={() => select(x)}>{x.symbol}</TxButton>)}</nav>
    <label>{t("Trading date")} <TxInput type="date" value={day || detail?.date || ""}
      onChange={event => setDay(event.target.value)} /></label>
    {problem ? <p role="alert">{problem} <TxButton size="sm" onClick={() => refresh(n => n + 1)}>{t("Retry")}</TxButton></p>
      : !detail ? <p>{t("Loading…")}</p>
      : detail.item.futures ? <ContractDetails futures={detail.item.futures} calendar={detail.calendar} />
      : <p>{t("Terms unavailable")} · {detail.item.unavailable.futures ?? detail.item.unavailable.contractMultiplier}</p>}
  </div>;
}
