/**
 * Line drawings for screens that are empty or waiting, in one style: charcoal
 * ink at one stroke width, the cobalt pen as the only colour, manila only as
 * the fill of a folder. Never used as decoration on a busy screen.
 */
import type { ReactNode } from "react";

const ink = { stroke: "var(--color-ink)", strokeWidth: 1.5, fill: "none", strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
const pen = { ...ink, stroke: "var(--color-cobalt)" };

function Frame({ children, label }: { children: ReactNode; label: string }) {
  return (
    <svg viewBox="0 0 96 72" width="96" height="72" role="img" aria-label={label} className="shrink-0">
      {children}
    </svg>
  );
}

/** an empty in-tray: nothing waits for review */
export function EmptyTray({ label = "An empty in-tray" }: { label?: string }) {
  return (
    <Frame label={label}>
      <path {...ink} d="M14 40h20l4 8h20l4-8h20v18a3 3 0 0 1-3 3H17a3 3 0 0 1-3-3Z" />
      <path {...ink} d="M14 40l8-22h52l8 22" />
      <path {...pen} d="M40 30l5 5 11-11" strokeWidth={2} />
    </Frame>
  );
}

/** a ledger page closed with the double rule: nothing is owed */
export function SettledLedger({ label = "A settled ledger page" }: { label?: string }) {
  return (
    <Frame label={label}>
      <rect {...ink} x="26" y="8" width="44" height="56" rx="2" />
      <path {...ink} d="M33 20h22M33 27h18M33 34h22" />
      <path {...ink} d="M33 46h30M33 49.5h30" />
      <path {...pen} d="M56 23.5l3.5 3.5 7-7.5" strokeWidth={2} />
    </Frame>
  );
}

/** a lens over a blank sheet: no match */
export function NoMatch({ label = "A lens over a blank sheet" }: { label?: string }) {
  return (
    <Frame label={label}>
      <rect {...ink} x="18" y="10" width="38" height="50" rx="2" />
      <path {...ink} d="M25 22h18M25 29h12" />
      <circle {...pen} cx="58" cy="42" r="11" strokeWidth={2} />
      <path {...pen} d="M66 50l9 9" strokeWidth={2.5} />
    </Frame>
  );
}

/** a folder taking a sheet: drop files here */
export function IntoFolder({ label = "A sheet going into a folder" }: { label?: string }) {
  return (
    <Frame label={label}>
      <path d="M14 30h24l4-5h40v32a3 3 0 0 1-3 3H17a3 3 0 0 1-3-3Z" fill="var(--color-manila)" stroke="var(--color-ink)" strokeWidth={1.5} strokeLinejoin="round" />
      <rect x="34" y="6" width="28" height="34" rx="1.5" fill="var(--color-sheet)" stroke="var(--color-ink)" strokeWidth={1.5} />
      <path {...ink} d="M39 14h14M39 19h18" />
      <path {...pen} d="M48 26v12M43 33l5 5 5-5" strokeWidth={2} />
    </Frame>
  );
}

/** a sheet torn across: a file that could not be read */
export function TornSheet({ label = "A torn sheet" }: { label?: string }) {
  return (
    <Frame label={label}>
      <path {...ink} d="M26 8h44v24l-6 3-6-3-6 3-6-3-6 3-6-3-8 3Z" />
      <path {...ink} d="M26 42l8-3 6 3 6-3 6 3 6-3 6 3 6-3v25H26Z" />
      <path {...ink} d="M33 17h22M33 23h16" />
      <path {...pen} d="M44 52l8 8M52 52l-8 8" strokeWidth={2} />
    </Frame>
  );
}
