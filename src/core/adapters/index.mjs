import { dshAdapter } from "./dsh.mjs";
import { mimoAdapter } from "./mimo.mjs";
import { opencodeAdapter } from "./opencode.mjs";
import { piAdapter } from "./pi.mjs";
import { zcodeAdapter } from "./zcode.mjs";

export const adapters = [opencodeAdapter, mimoAdapter, piAdapter, zcodeAdapter, dshAdapter];

export function getAdapter(id) {
  return adapters.find((a) => a.id === id) || null;
}
