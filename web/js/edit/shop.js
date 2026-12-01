// A SHOP ON THE PIECE PANEL (a design decision, 2026-11-15).
// In the game a shop is its keeper, the pieces on its shelves (each linked from the keeper as `ForSale`, each with its place in the
// shop's menu, `ShopItemIndex`) and the little boards under them (oot/shops.py). So a keeper's panel, and a shelf item's, gets a
// "Shop" section: the shelves in menu order, what each sells now and for how much. Clicking a shelf selects that piece, whose own
// card has the "Sells" list (oot/options.py: one answer per kind the game sells; the build puts the right board under it).
// Prices are each item's own (the kind's file): a price of your own is not built.
//   installShop(editor, changes, {properties}) → {keeperOf(a), shelvesOf(keeper), soldBy(a), dispose}
import { h } from "./dom.js";

const FOR_SALE = "ForSale";
const isShelf = (a) => !!a && /^Shop_(?!Board)/.test(String(a.type));

export function installShop(editor, changes, { properties = changes.properties || null, api = null } = {}) {
  const offs = [];
  let table = null, asked = null;      // (GET /api/shops: everything the game sells, once)
  const get = api || ((url) => fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status))))));
  const load = () => asked || (asked = get("/api/shops").then((d) => { table = d; return d; }).catch(() => { table = { goods: [], shops: [] }; return table; }));
  const all = () => (editor.objects && editor.objects.all ? editor.objects.all() : []);
  const sells = (a) => (a.links || []).filter((l) => l && l.name === FOR_SALE).map((l) => l.to);
  const isKeeper = (a) => !!a && sells(a).length > 0;
  // the keeper a shelf item belongs to (the first one that sells it: the Kokiri shop has two versions of its keeper on the same shelves)
  const keeperOf = (a) => (isKeeper(a) ? a : isShelf(a) ? all().find((k) => sells(k).includes(a.hash)) || null : null);
  // what a shelf sells now: its Sells answer, else the kind it was placed as
  const soldBy = (a) => {
    let pick = null;
    try { pick = ((changes.tuneOf ? changes.tuneOf(a.hash) : {}) || {}).options; } catch (e) { pick = null; }
    return (pick && pick.goods) || String(a.type);
  };
  const indexOf = (a) => { const d = (a.raw && a.raw.Dynamic) || a.dynamic || {}; const n = Number(d.ShopItemIndex); return Number.isFinite(n) ? n : 0; };
  const shelvesOf = (keeper) => sells(keeper).map((x) => editor.objects.get(x)).filter(Boolean).sort((p, q) => indexOf(p) - indexOf(q));

  // a shelf's own price (the tune change's `price`, oot/enemyset.py: the build makes a copy of the item with its own price file), or null: the item's own
  const priceOf = (a) => {
    let v = null;
    try { v = ((changes.tuneOf ? changes.tuneOf(a.hash) : {}) || {}).price; } catch (e) { v = null; }
    return typeof v === "number" && Number.isFinite(v) ? v : null;
  };
  const PRICE_MAX = 9999;
  function setPrice(a, text, own) {
    const raw = String(text).trim();
    const n = raw === "" ? null : Math.round(Number(raw));
    if (n !== null && (!Number.isFinite(n) || n < 0 || n > PRICE_MAX)) return false;
    const v = n === null || n === own ? null : n;      // (the item's own price again: no copy)
    return changes.tune(a.hash, { price: v }, { label: v === null ? "Price: item's own" : `Price: ${v} rupees` }) !== false;
  }

  function render(host, a) {
    const keeper = keeperOf(a);
    if (!keeper) { host.append(h("div.oe-note", "No shopkeeper sells this shelf.")); return; }
    const list = h("div.oe-shop"), priceBox = h("div.oe-shop-set");
    host.append(priceBox, list);
    const draw = () => {
      const goods = new Map(((table && table.goods) || []).map((g) => [g.actor, g]));
      const rows = shelvesOf(keeper).map((s) => {
        const g = goods.get(soldBy(s)) || { name: s.name || s.type, price: null };
        const mine = priceOf(s);
        const was = soldBy(s) !== String(s.type) || mine !== null;
        const shown = mine !== null ? mine : g.price;
        const row = h("button.oe-shop-row" + (s.hash === a.hash ? ".on" : ""), { type: "button", dataset: { hash: s.hash },
          title: "Select this shelf" },
          h("span.oe-shop-n", String(indexOf(s) + 1)), h("span.oe-shop-name", g.name + (was ? " ·" : "")),
          h("span.oe-shop-price" + (mine !== null ? ".mine" : ""), shown || shown === 0 ? `${shown}` : "–"));
        row.onclick = () => { try { editor.select([s.hash]); } catch (e) { /* (nothing to select) */ } };
        return row;
      });
      list.replaceChildren(h("div.oe-shop-head", h("span.oe-shop-n", "#"), h("span.oe-shop-name", "Sells"), h("span.oe-shop-price", "Rupees")), ...rows,
        h("div.oe-note", rows.length ? "A dot marks a changed shelf."
          : "Nothing on the shelves."));
      // the selected shelf's own price: a number box; empty, or the item's own number, gives the item's own price back
      if (isShelf(a)) {
        const g = goods.get(soldBy(a)) || { price: null };
        const mine = priceOf(a);
        const input = h("input.oe-shop-input", { type: "number", min: "0", max: String(PRICE_MAX), step: "1", inputMode: "numeric",
          value: mine !== null ? String(mine) : g.price || g.price === 0 ? String(g.price) : "", "aria-label": "Price in rupees" });
        const say = h("span.oe-shop-own", mine !== null ? `The item's own price is ${g.price ?? "not set"}.` : "This is the item's own price.");
        const commit = () => { if (!setPrice(a, input.value, g.price)) { input.value = mine !== null ? String(mine) : String(g.price ?? ""); } };
        input.onchange = commit;
        input.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); input.blur(); } e.stopPropagation(); };
        const back = mine !== null ? h("button.oe-shop-back", { type: "button", title: "Item's own price" }, "Reset") : null;
        if (back) back.onclick = () => setPrice(a, "", g.price);
        priceBox.replaceChildren(h("label.oe-shop-label", "Price", input, h("span.oe-shop-unit", "rupees")), ...(back ? [back] : []), say);
      } else priceBox.replaceChildren();
    };
    draw();
    if (!table) load().then(() => { if (list.isConnected) draw(); });
  }
  if (properties && properties.addSection) offs.push(properties.addSection({ id: "shop", label: "Shop", order: 20, when: (a) => isKeeper(a) || (isShelf(a) && !!keeperOf(a)), render,
    untested: (a) => (!isShelf(a) ? [] : [
      ...(soldBy(a) !== String(a.type) ? [{ what: "Sells something else", why: "untested" }] : []),
      ...(priceOf(a) !== null ? [{ what: "Its own price", why: "untested" }] : [])]),
    changed: (a) => isShelf(a) && priceOf(a) !== null,
    reset: (a) => { if (isShelf(a) && priceOf(a) !== null) changes.tune(a.hash, { price: null }, { label: "Price: item's own" }); } }));
  load();
  return { keeperOf, shelvesOf, soldBy, priceOf, setPrice, isShelf, isKeeper, table: () => table, load, dispose() { for (const o of offs) { try { o(); } catch (e) { /* ignore */ } } } };
}
