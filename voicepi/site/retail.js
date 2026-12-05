"use strict";

const $ = id => document.getElementById(id);
const PAGE_SIZE = 50;
const pesos = new Intl.NumberFormat("en-PH", {style: "currency", currency: "PHP"});
const dateTime = new Intl.DateTimeFormat("en-PH", {dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Manila"});
let report;
let page = 0;

function node(tag, value, className) {
  const item = document.createElement(tag);
  if (value !== undefined) item.textContent = value;
  if (className) item.className = className;
  return item;
}

const money = amount => amount == null ? "—" : pesos.format(amount / 100);
const difference = amount => amount == null ? "—" : (amount > 0 ? "+" : "") + money(amount);
const timestamp = value => value ? dateTime.format(new Date(value)) + " PHT" : "—";

function marketStatus(offer) {
  return offer && !offer.stale ? offer.status : "Missing";
}

function filtered(report, {view, retailer, category, search, sort}) {
  const fields = product => [product.name, product.sku, product.barcode, product.brand, product.description].filter(Boolean);
  const accepts = products => (!category || products.some(p => p.category === category)) &&
    (!search || products.flatMap(fields).join(" ").toLocaleLowerCase().includes(search.toLocaleLowerCase().trim()));
  const rows = view === "unmatched" ? report.unmatched.filter(row =>
    (retailer === "" || row.side === Number(retailer)) && accepts([row.product])) : report.pairs.filter(row => {
    const status = marketStatus(report.market.offers?.[row.id]);
    return accepts(retailer === "" ? [row.a, row.b] : [retailer === "0" ? row.a : row.b]) &&
      (view === "matched" || (view === "exact" && status === "Exact specification") ||
       (view === "approximate" && status === "Approximate") || (view === "missing" && status !== "Exact specification"));
  });
  const name = row => (row.a || row.product).name;
  return rows.sort((a, b) => sort === "gap" && a.a && b.a
    ? (b.delta == null ? -1 : Math.abs(b.delta)) - (a.delta == null ? -1 : Math.abs(a.delta)) || name(a).localeCompare(name(b))
    : name(a).localeCompare(name(b)));
}

function categoryGaps(rows) {
  const groups = new Map();
  for (const row of rows) {
    if (row.delta == null) continue;
    const name = row.a.category || "Uncategorized";
    const group = groups.get(name) || {name, total: 0, count: 0};
    group.total += Math.abs(row.delta);
    group.count++;
    groups.set(name, group);
  }
  return [...groups.values()].map(row => ({...row, mean: row.total / row.count})).sort((a, b) => b.mean - a.mean);
}

function marketDifference(product, offer) {
  if (marketStatus(offer) !== "Exact specification" || product.price == null) return null;
  const delta = product.price - offer.price;
  return {delta, percent: delta / offer.price * 100};
}

function priceCell(product, book) {
  const cell = node("td");
  cell.append(node("strong", money(product.price)), node("span", "Cost " + money(product.cost), "detail"));
  const count = product.stock == null ? "Stock quantity unavailable" : `${product.stock.toLocaleString("en-PH")} on hand`;
  cell.append(node("span", count, "detail"), node("span", product.sku, "detail"));
  const refs = [product.price_cell, ...product.stock_cells].filter(Boolean);
  if (refs.length) cell.append(node("span", `${book.sheet}!${refs.join(", ")}`, "detail"));
  return cell;
}

function quoteCell(row, sides) {
  const offer = report.market.offers?.[row.id];
  const cell = node("td");
  if (!offer) {
    const label = report.market.unavailable?.includes(String(row.id)) ? "Source unavailable" :
      report.market.attempted?.includes(String(row.id)) ? "No reliable listing" : "Outside lookup sample";
    cell.textContent = label;
    return cell;
  }
  cell.append(node("strong", money(offer.price)), node("span", `${offer.stale ? "Stale · " : ""}${offer.status}`, "detail"));
  const validLink = /^https:\/\/shopmetro\.ph\/product\/[a-z0-9-]+\/$/.test(offer.url);
  const source = node(validLink ? "a" : "span", `${offer.source} · ${offer.name}`, "detail");
  if (validLink) {
    source.href = offer.url;
    source.target = "_blank";
    source.rel = "noopener noreferrer";
  }
  cell.append(source, node("span", timestamp(offer.checked_at), "detail"));
  for (const side of sides) {
    const measure = marketDifference(side ? row.b : row.a, offer);
    if (measure) cell.append(node("span", `${report.workbooks[side].retailer}: ${difference(measure.delta)} ` +
      `(${measure.percent.toFixed(1)}%)`, "detail"));
  }
  return cell;
}

function render() {
  const filter = Object.fromEntries(["search", "retailer", "category", "view", "sort"].map(id => [id, $(id).value]));
  const rows = filtered(report, filter);
  const unmatched = filter.view === "unmatched";
  const sides = filter.retailer === "" ? [0, 1] : [Number(filter.retailer)];
  const headings = unmatched ? ["Product", "Retailer and record", "Status"] : ["Product", ...sides.map(side => report.workbooks[side].retailer), "Price difference", "Public market listing"];
  const head = node("tr");
  head.append(...headings.map(label => node("th", label)));
  $("columns").replaceChildren(head);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  page = Math.min(page, pages - 1);
  const fragment = document.createDocumentFragment();
  for (const row of rows.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE)) {
    const product = row.a || row.product;
    const tr = node("tr");
    const item = node("td");
    item.append(node("strong", product.name), node("span", [product.category, product.subcategory, product.pack].filter(Boolean).join(" · "), "detail"));
    if (product.barcode) item.append(node("span", "Barcode " + product.barcode, "detail"));
    tr.append(item);
    if (unmatched) {
      const book = report.workbooks[row.side];
      const record = priceCell(product, book);
      record.prepend(node("span", book.retailer, "detail"));
      tr.append(record, node("td", row.status));
    } else {
      if (row.b.barcode && row.b.barcode !== product.barcode) item.append(node("span", "Second barcode " + row.b.barcode, "detail"));
      sides.forEach(side => tr.append(priceCell(side ? row.b : row.a, report.workbooks[side])));
      const delta = node("td", difference(row.delta));
      delta.append(node("span", row.percent == null ? "Percent unavailable" : `${row.percent.toFixed(2)}% of first retailer`, "detail"));
      tr.append(delta, quoteCell(row, sides));
    }
    fragment.append(tr);
  }
  if (!rows.length) {
    const message = node("td", "No records match these filters.");
    message.colSpan = headings.length;
    const row = node("tr");
    row.append(message);
    fragment.append(row);
  }
  $("rows").replaceChildren(fragment);
  $("page").textContent = rows.length ? `${page * PAGE_SIZE + 1}–${Math.min(rows.length, (page + 1) * PAGE_SIZE)} of ${rows.length.toLocaleString("en-PH")}` : "0 records";
  $("previous").disabled = page === 0;
  $("next").disabled = page + 1 === pages;

  const variation = unmatched ? [] : categoryGaps(rows);
  $("variation").replaceChildren(...variation.map(group => {
    const line = node("div", undefined, "category-line");
    const meter = node("meter");
    meter.min = 0;
    meter.max = Math.max(1, variation[0].mean);
    meter.value = group.mean;
    meter.setAttribute("aria-label", group.name + " mean absolute gap");
    line.append(node("span", group.name), meter, node("span", `${money(group.mean)} · ${group.count} pairs`, "detail"));
    return line;
  }));
  if (!variation.length) $("variation").append(node("p", "No priced workbook pairs in this view.", "secondary"));
}

function summary() {
  const market = report.market || {};
  const findings = report.findings;
  const counts = findings.market_counts;
  const labels = [
    [report.pairs.length, "Matched workbook products", `${report.unmatched.length} unmatched or uncertain rows`],
    [findings.exact, "Exact public references", `${findings.approximate} approximate · ${report.pairs.length - findings.exact} lack an exact price`],
    [findings.largest ? money(Math.abs(findings.largest.delta)) : "—", "Largest workbook gap", findings.largest?.a.name || ""],
    [`${counts.above || 0} / ${counts.below || 0}`, "Above / below market", "Workbook prices with exact references"]
  ];
  $("metrics").replaceChildren(...labels.map(([value, label, detail]) => {
    const card = node("div", undefined, "metric");
    card.append(node("strong", typeof value === "number" ? value.toLocaleString("en-PH") : value), node("span", label), node("span", detail, "secondary"));
    return card;
  }));
  $("market-time").textContent = market.checked_at ? `Last market check ${timestamp(market.checked_at)}` : "Market prices have not been checked";
  $("market-note").textContent = `Workbook difference is second retailer minus first. Market differences compare each workbook price with the exact ShopMetro listing. ${market.attempted?.length || 0} matched rows were included in the bounded lookup; market prices are from one retailer.`;
}

function setup(data) {
  report = data;
  $("sources").textContent = data.workbooks.map(book => `${book.retailer}${book.date ? ` · ${book.date}` : ""}`).join(" and ") +
    (data.workbooks.some(book => book.simulated) ? " · Simulated workbook inventories" : "");
  data.workbooks.forEach((book, index) => $("retailer").append(new Option(book.retailer, index)));
  const categories = new Set([...data.pairs.map(row => row.a.category), ...data.unmatched.map(row => row.product.category)].filter(Boolean));
  [...categories].sort().forEach(category => $("category").append(new Option(category)));
  for (const book of data.workbooks) {
    const fields = node("ul");
    fields.append(...book.schema.map(field => node("li", `${field.column} · ${field.header}${field.field ? " · " + field.field : ""}`)));
    $("schemas").append(node("h3", book.retailer), node("p", `${book.source} · ${book.sheet} · ${book.count} rows`), fields);
  }
  $("schemas").append(node("p", "A workbook pair requires a unique normalized description, brand, category and pack. Shared barcode identity is not assumed. Stock comes from the recorded total, or the sum of shelf and stockroom when the total is unavailable."));
  $("refresh").disabled = !data.allow_web;
  if (data.expansion) {
    $("refresh").textContent = "Refresh public prices and costs";
    window.retailExpansion.setup(data);
  } else if (data.checks?.length) {
    $("evidence-panel").hidden = false;
    const list = node("ul");
    for (const check of data.checks) {
      const cells = check.sources.map(item => `${item.workbook}, ${item.sheet}!${[item.price_cell, ...item.stock_cells].join(", ")}`);
      list.append(node("li", `${check.product} · ${cells.join(" | ")}`));
    }
    $("expansion-evidence").replaceChildren(list);
  }
  summary();
  render();
  $("status").textContent = "";
}

if (typeof module !== "undefined") module.exports = {filtered, categoryGaps, marketDifference};

if (typeof document !== "undefined") {
  const identity = window.location.pathname.split("/").pop();
  const endpoint = `/api/retail/${identity}`;
  for (const id of ["search", "retailer", "category", "view", "sort"]) {
    $(id).addEventListener(id === "search" ? "input" : "change", () => { if (report) { page = 0; render(); } });
  }
  $("previous").addEventListener("click", () => { if (report && page > 0) { page--; render(); } });
  $("next").addEventListener("click", () => { if (report) { page++; render(); } });
  $("refresh").addEventListener("click", async () => {
    $("refresh").disabled = true;
    $("status").textContent = report.expansion ? "Checking public product prices and operating-cost sources…" : "Checking current ShopMetro listings…";
    try {
      const response = await fetch(endpoint + "/refresh", {method: "POST"});
      const updated = await response.json();
      if (!response.ok) throw new Error(updated.error || "Market refresh failed.");
      Object.assign(report, updated);
      summary();
      render();
      if (report.expansion) window.retailExpansion.update(report);
      const staleCosts = Object.values(updated.operating_costs?.offers || {}).some(offer => offer.status !== "Verified");
      $("status").textContent = updated.market.unavailable.length
        ? "Refresh completed. Some product lookups were unavailable. Previous references from those lookups are marked stale."
        : report.expansion ? (staleCosts ? "Refresh completed. Some operating-cost references could not be verified." : "Public price and cost refresh complete.")
          : "Market price check complete.";
    } catch (error) {
      $("status").textContent = error.message || "Could not refresh market prices.";
    } finally {
      $("refresh").disabled = !report.allow_web;
    }
  });
  fetch(endpoint).then(response => {
    if (!response.ok) throw new Error("Could not open the saved comparison.");
    return response.json();
  }).then(setup).catch(error => { $("status").textContent = error.message; });
}
