import type { Event } from "@contracts/types";
import { env } from "../config/env";
import { getStoredToken } from "./client";
import { apiUrl, routes } from "./url";

export type ConnectionState = "connecting" | "open" | "closed";

export interface RunEventStream {
  close: () => void;
}

export interface StreamHandlers {
  onEvent: (event: Event) => void;
  onState?: (state: ConnectionState) => void;
}

/** Same signature for the real stream and the mock stream. */
export type OpenStream = (runId: string, handlers: StreamHandlers, after?: number) => RunEventStream;

const RETRY_MS = 2000;
const QUIET_MS = 45_000; // the server sends something every 15 seconds

/** Cuts a stream of text into its `data:` frames; an unfinished frame waits for the next piece. */
export function frameReader(onData: (data: string) => void): (piece: string) => void {
  let held = "";
  return (piece) => {
    held += piece;
    const frames = held.split(/\r?\n\r?\n/);
    held = frames.pop() ?? "";
    for (const frame of frames) {
      const data = frame
        .split(/\r?\n/)
        .filter((l) => l.startsWith("data:"))
        .map((l) => l.slice(5).replace(/^ /, ""));
      if (data.length > 0) onData(data.join("\n"));
    }
  };
}

/**
 * Subscribe to a run's event stream. It is read with fetch, because a run belongs to its owner and
 * EventSource cannot send the sign-in header (a token in the address would end up in logs). A lost
 * connection is opened again after the last event received; an answer in the 400s is final.
 */
export const openRealStream: OpenStream = (runId, handlers, after = 0) => {
  let closed = false;
  let last = after;
  let abort = new AbortController();

  const listen = async (): Promise<void> => {
    while (!closed) {
      abort = new AbortController();
      handlers.onState?.("connecting");
      let quiet = setTimeout(() => abort.abort(), QUIET_MS);
      try {
        const token = getStoredToken();
        const res = await fetch(`${apiUrl(env.apiBaseUrl, routes.events(runId))}?after=${last}`, {
          signal: abort.signal,
          headers: { Accept: "text/event-stream", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        });
        if (res.status >= 400 && res.status < 500) break;
        if (res.ok && res.body) {
          handlers.onState?.("open");
          const read = frameReader((data) => {
            try {
              const event = JSON.parse(data) as Event;
              last = Math.max(last, event.id);
              if (!closed) handlers.onEvent(event);
            } catch (err) {
              console.error("Sarvam: unparseable event frame", err);
            }
          });
          const text = new TextDecoder();
          const reader = res.body.getReader();
          for (;;) {
            const { done, value } = await reader.read();
            if (done || closed) break;
            clearTimeout(quiet);
            quiet = setTimeout(() => abort.abort(), QUIET_MS);
            read(text.decode(value, { stream: true }));
          }
        }
      } catch {
        // The connection was lost; it is opened again below, and the state says so meanwhile.
      } finally {
        clearTimeout(quiet);
      }
      if (!closed) {
        handlers.onState?.("connecting");
        await new Promise((r) => setTimeout(r, RETRY_MS));
      }
    }
    if (!closed) {
      closed = true;
      handlers.onState?.("closed");
    }
  };
  void listen();
  return {
    close: () => {
      if (closed) return;
      closed = true;
      abort.abort();
      handlers.onState?.("closed");
    },
  };
};
