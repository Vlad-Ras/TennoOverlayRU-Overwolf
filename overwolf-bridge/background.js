/* This is the entire Overwolf component. It uses the documented GEP inventory
 * feature and writes only its inventory payload to this user's local AppData.
 * It does not access Warframe directly or transmit inventory over the network.
 */
"use strict";

const snapshotPath = overwolf.io.paths.localAppData + "/TennoOverlayRU/overwolf-snapshot.json";
let lastSnapshot = "";
let writeInProgress = false;
let pendingSnapshot = null;

function decode(value) {
  if (typeof value === "string") {
    try { return JSON.parse(value); } catch (_) { return null; }
  }
  return value;
}

function saveInventory(raw) {
  const payload = decode(raw);
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) return;
  const content = JSON.stringify(payload);
  if (!writeInProgress && pendingSnapshot === null && content === lastSnapshot) return;
  pendingSnapshot = content;
  flush();
}

function flush() {
  if (writeInProgress || pendingSnapshot === null) return;
  const data = pendingSnapshot;
  pendingSnapshot = null;
  writeInProgress = true;
  const envelope = JSON.stringify({version: 1, inventory: JSON.parse(data)});
  overwolf.io.writeFileContents(snapshotPath, envelope,
    overwolf.io.enums.eEncoding.UTF8, false, result => {
      writeInProgress = false;
      if (result.success) {
        lastSnapshot = data;
      } else {
        console.error("Tenno bridge write failed:", result.error);
        if (pendingSnapshot === null) pendingSnapshot = data;
        setTimeout(flush, 5000);
      }
      if (result.success && pendingSnapshot !== null) flush();
    });
}

function receive(info) {
  if (info && info.key === "inventory") return saveInventory(info.value);
  if (!info || !info.info) return;
  const inventory = (info.info.match_info && info.info.match_info.inventory) ||
                    (info.info.game_info && info.info.game_info.inventory);
  if (inventory !== undefined) saveInventory(inventory);
}

overwolf.games.events.onInfoUpdates2.addListener(receive);
overwolf.games.events.onError.addListener(error =>
  console.error("Tenno bridge GEP error:", error.reason));
function subscribe() {
  overwolf.games.events.setRequiredFeatures(["match_info"], result => {
  if (!result.success) {
    console.error("Tenno bridge cannot subscribe:", result.error);
    setTimeout(subscribe, 10000);
    return;
  }
  // getInfo also supports clients that do not replay the current state yet.
  overwolf.games.events.getInfo(info => {
    if (info.success && info.res) receive({info: info.res});
  });
});
}
subscribe();
