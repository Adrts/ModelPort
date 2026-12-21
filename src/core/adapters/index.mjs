import { dshAdapter } from "./dsh.mjs";
import { mimoAdapter } from "./mimo.mjs";
import { ompAdapter } from "./omp.mjs";
import { opencodeAdapter } from "./opencode.mjs";
import { piAdapter } from "./pi.mjs";
import { vscodeAdapter } from "./vscode.mjs";
import { zcodeAdapter } from "./zcode.mjs";

export const adapters = [opencodeAdapter, mimoAdapter, piAdapter, ompAdapter, zcodeAdapter, dshAdapter, vscodeAdapter];

export function getAdapter(id) {
  return adapters.find((a) => a.id === id) || null;
}
