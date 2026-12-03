import { dshAdapter } from "./dsh.mjs";
import { opencodeAdapter } from "./opencode.mjs";
import { piAdapter } from "./pi.mjs";

export const adapters = [opencodeAdapter, piAdapter, dshAdapter];

export function getAdapter(id) {
  return adapters.find((a) => a.id === id) || null;
}
