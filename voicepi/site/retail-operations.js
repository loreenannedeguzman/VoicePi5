"use strict";

const element = id => document.getElementById(id);
const numeric = new Intl.NumberFormat("en-PH", {maximumFractionDigits: 2});
const percent = new Intl.NumberFormat("en-PH", {style: "percent", maximumFractionDigits: 1});
const number = value => value == null ? "—" : numeric.format(value);
const rate = (count, eligible) => eligible ? percent.format(count / eligible) : "—";
const textQuery = value => value.toLocaleLowerCase().trim();
const includes = (fields, query) => fields.some(value => value && textQuery(value).includes(query));
let report, branches = [], products = [], page = 0;
const pageSize = 40;

function node(tag, value, className) {
  const item = document.createElement(tag);
  if (value != null) item.textContent = value;
  if (className) item.className = className;
  return item;
}

function detail(main, reference) {
  const value = document.createDocumentFragment();
  value.append(node("span", main));
  if (reference) value.append(node("small", reference, "detail"));
  return value;
}

function row(values) {
  const result = document.createElement("tr");
  for (const value of values) {
    const cell = result.insertCell();
    if (typeof value === "string") cell.textContent = value;
    else cell.append(value);
  }
  return result;
}

function showRows(id, rows, columns) {
  const body = element(id);
  if (rows.length) body.replaceChildren(...rows);
  else {
    const empty = row(["No records match this selection."]);
    empty.firstChild.colSpan = columns;
    body.replaceChildren(empty);
  }
}

function metric(label, value) {
  const card = node("div", null, "metric");
  card.append(node("strong", value), node("span", label));
  return card;
}

function options(id, values) {
  const select = element(id);
  for (const name of [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b))) {
    const option = node("option", name);
    option.value = name;
    select.append(option);
  }
}

function groupedBranches(items, key) {
  const groups = new Map();
  for (const branch of items) {
    const label = branch[key] || "Unknown";
    if (!groups.has(label)) groups.set(label, {label, count: 0, twentyFour: 0, staff: 0, lanes: 0, missingLanes: 0});
    const group = groups.get(label);
    group.count += 1;
    group.twentyFour += Number(branch.hours === 24);
    group.staff += branch.staff;
    if (branch.pos_lanes == null) group.missingLanes += 1;
    else group.lanes += branch.pos_lanes;
  }
  return [...groups.values()].sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
}

function renderBranches() {
  const search = textQuery(element("branch-search").value);
  const region = element("branch-region").value;
  const island = element("branch-island").value;
  const format = element("branch-format").value;
  const hours = element("branch-hours").value;
  const filtered = branches.filter(branch => (!region || branch.region === region) && (!island || branch.island === island)
    && (!format || branch.format === format) && (!hours || (hours === "24" ? branch.hours === 24 : branch.hours !== 24 && branch.schedule))
    && (!search || includes([branch.name, branch.code, branch.city, branch.distribution_center], search)));
  element("branch-count").textContent = `${number(filtered.length)} of ${number(branches.length)} directory entries`;
  showRows("branch-rows", filtered.map(branch => row([
    detail(branch.name, branch.code), branch.city || "—", detail(branch.region, branch.island), branch.format, branch.schedule || "—",
    number(branch.staff), number(branch.pos_lanes), branch.distribution_center || "—",
  ])), 8);
  for (const name of ["island", "region"]) {
    const summaries = groupedBranches(filtered, name).map(group => row([
      group.label, number(group.count), number(group.twentyFour), number(group.staff),
      detail(number(group.lanes), group.missingLanes ? `${group.missingLanes} missing` : ""),
    ]));
    showRows(`${name}-rows`, summaries, 5);
  }
}

function shortfall(product) {
  return product.stock == null || product.reorder_point == null ? null : Math.max(0, product.reorder_point - product.stock);
}

function scenarioStats(rows, override, delta) {
  const stats = {recordedEligible: 0, recordedBelow: 0, scenarioEligible: 0, scenarioBelow: 0, newlyBelow: 0, noLongerBelow: 0};
  for (const item of rows) {
    if (item.stock == null) continue;
    const current = shortfall(item);
    const threshold = override ?? item.reorder_point;
    if (current != null) {
      stats.recordedEligible += 1;
      stats.recordedBelow += Number(current > 0);
    }
    if (threshold != null) {
      stats.scenarioEligible += 1;
      const simulated = Math.max(0, item.stock + delta) < threshold;
      stats.scenarioBelow += Number(simulated);
      if (current != null) {
        stats.newlyBelow += Number(simulated && !current);
        stats.noLongerBelow += Number(!simulated && current > 0);
      }
    }
  }
  return stats;
}

function scopedProducts() {
  const search = textQuery(element("product-search").value);
  const retailer = element("product-retailer").value;
  const category = element("product-category").value;
  const geography = element("product-geography").value;
  return products.filter(product => (!retailer || product.book.retailer === retailer) && (!category || product.category === category)
    && (!geography || Boolean(product.geography[geography === "location" ? "reported_location" : geography]))
    && (!search || includes([product.name, product.sku], search)));
}

function productRows(selected) {
  const flag = element("product-status").value;
  const sort = element("product-sort").value;
  const rows = selected.filter(item => {
    if (flag === "below") return shortfall(item) > 0;
    if (flag === "zero") return item.stock === 0;
    if (flag === "unknown") return shortfall(item) == null;
    return !flag || item.outlier === flag;
  });
  return rows.sort((a, b) => {
    const byName = () => a.name.localeCompare(b.name) || a.sku.localeCompare(b.sku);
    if (sort === "lowest") return (a.stock ?? Infinity) - (b.stock ?? Infinity) || byName();
    if (sort === "highest") return (b.stock ?? -Infinity) - (a.stock ?? -Infinity) || byName();
    if (sort === "name") return byName();
    return (shortfall(b) ?? -1) - (shortfall(a) ?? -1) || byName();
  });
}

function renderProducts() {
  const selected = scopedProducts();
  const rows = productRows(selected);
  page = Math.min(page, Math.max(0, Math.ceil(rows.length / pageSize) - 1));
  const start = page * pageSize;
  const visible = rows.slice(start, start + pageSize);
  showRows("product-rows", visible.map(product => {
    const {book, cells, geography} = product;
    const refs = keys => keys.filter(Boolean).map(ref => `${book.sheet}!${ref}`).join(" + ");
    const gap = shortfall(product);
    const flags = [gap > 0 ? `${number(gap)} below point` : gap == null ? "Stock or point missing" : "At or above point", product.outlier ? `${product.outlier} stock` : ""];
    const place = [geography.branch || geography.store, geography.region || geography.reported_location, geography.centre].filter(Boolean).join(" · ");
    return row([
      detail(product.name, `${product.sku} · ${book.sheet} row ${product.row}`), detail(book.retailer, product.category),
      detail(number(product.stock), refs(product.stock_cells)), detail(number(product.reorder_point), refs([cells.reorder_point])),
      detail(number(product.reorder_qty), refs([cells.reorder_qty])), detail(number(product.sold_30d), refs([cells.sold_30d])),
      detail(product.lead_time == null ? "—" : `${number(product.lead_time)} days`, product.lead_cell),
      detail(place || "No location recorded", geography.source), detail(flags[0], flags[1]),
    ]);
  }), 9);
  element("product-count").textContent = `${number(rows.length)} records in the current table view`;
  element("product-page").textContent = visible.length ? `${number(start + 1)}–${number(start + visible.length)} of ${number(rows.length)}` : "0 records";
  element("previous").disabled = page === 0;
  element("next").disabled = start + visible.length >= rows.length;
  renderScenario(selected);
}

function renderScenario(selected = scopedProducts()) {
  const point = element("scenario-point");
  const adjust = element("scenario-adjust");
  const display = element("scenario-results");
  if (!point.validity.valid || !adjust.validity.valid) {
    display.replaceChildren(node("p", "Enter whole-unit assumptions within the displayed limits."));
    return;
  }
  const outcome = scenarioStats(selected, point.value === "" ? null : point.valueAsNumber, adjust.value === "" ? 0 : adjust.valueAsNumber);
  display.replaceChildren(
    metric("Below recorded point", `${number(outcome.recordedBelow)} / ${number(outcome.recordedEligible)}`),
    metric("Below hypothetical point", `${number(outcome.scenarioBelow)} / ${number(outcome.scenarioEligible)}`),
    metric("Newly flagged among comparable rows", number(outcome.newlyBelow)),
    metric("No longer flagged among comparable rows", number(outcome.noLongerBelow)),
  );
}

function renderEvidence() {
  const contents = report.workbooks.map(book => {
    const block = node("section");
    block.append(node("h3", book.retailer), node("p", `${book.source} · ${book.sheet} · ${book.count} rows${book.date ? ` · ${book.date}` : ""}`, "secondary"));
    if (book.store.code) block.append(node("p", `${book.store.code} · ${book.store.location} · ${book.store.locator}`));
    const schema = node("details");
    const fields = node("ul");
    for (const entry of book.schema) fields.append(node("li", `${entry.column}: ${entry.header}`));
    schema.append(node("summary", "Inventory columns"), fields);
    const checks = node("ul");
    for (const check of book.checks) checks.append(node("li", `${check.sku}: ${number(check.stock)} on hand from ${book.sheet}!${check.stock_cells.join(" + ")}. Reorder point ${number(check.reorder_point)} in ${book.sheet}!${check.reorder_cell}.`));
    block.append(schema, checks);
    return block;
  });
  element("operations-sources").replaceChildren(node("p", report.directory.source), ...contents);
  const linked = report.workbooks.reduce((count, book) => count + book.stats.branch_linked, 0);
  const centres = report.workbooks.reduce((count, book) => count + book.stats.centre_linked, 0);
  element("operations-exceptions").replaceChildren(...[
    `The records support ${number(linked)} directory-branch assignments and ${number(centres)} distribution-centre associations for stock rows. A reported store location identifies the workbook snapshot's geographic scope.`,
    "Use recorded reorder points and tested cell values to flag products for review. Use reported sales totals and supplier lead times as inputs to a replenishment analysis. Unusual stock counts call for checking sell-through, package sizes and stock accuracy.",
    "Daily POS transactions, complete inventory movements and verified branch stock positions are needed to estimate demand variability, safety stock and branch-level transfers.",
    "Branch schedules, staffing and assigned distribution centres describe the operating network. Delivery routes, capacity and actual receiving records are needed to plan shipment volumes or resupply frequency.",
  ].map(message => node("li", message)));
}

function setup(data) {
  report = data;
  branches = data.directory.profiles;
  products = data.workbooks.flatMap(book => book.records.map(product => ({...product, book})));
  const totals = scenarioStats(products, null, 0);
  const linked = data.workbooks.reduce((n, book) => n + book.stats.branch_linked, 0);
  element("scope").textContent = data.directory.fictional || data.workbooks.some(book => book.simulated) ? "Simulated branch and inventory records" : "Branch directory and workbook snapshots";
  element("metrics").replaceChildren(metric("Directory branches", number(branches.length)), metric("Inventory records", number(products.length)),
    metric("Below recorded reorder point", number(totals.recordedBelow)), metric("Verified branch assignments for stock rows", number(linked)));
  options("branch-region", branches.map(branch => branch.region));
  options("branch-island", branches.map(branch => branch.island));
  options("branch-format", branches.map(branch => branch.format));
  options("product-retailer", data.workbooks.map(book => book.retailer));
  options("product-category", products.map(item => item.category));
  showRows("retailer-rows", data.workbooks.map(book => {
    const stats = book.stats;
    return row([book.retailer, detail(book.store.location || "—", book.store.code), number(stats.covered), number(stats.below),
      number(stats.equal), rate(stats.below, stats.covered), number(stats.stockout), number(stats.lead_known)]);
  }), 8);
  showRows("category-rows", data.workbooks.flatMap(book => book.categories.map(group => ({...group, nameOfRetailer: book.retailer})))
    .sort((a, b) => b.below - a.below).map(group => row([group.nameOfRetailer, group.name, number(group.below), number(group.covered), rate(group.below, group.covered)])), 5);
  renderBranches();
  renderProducts();
  renderEvidence();
  element("status").textContent = "";
}

for (const id of ["branch-search", "branch-island", "branch-region", "branch-format", "branch-hours"]) {
  element(id).addEventListener(id.endsWith("search") ? "input" : "change", renderBranches);
}
for (const id of ["product-search", "product-retailer", "product-category", "product-status", "product-geography", "product-sort"]) {
  element(id).addEventListener(id.endsWith("search") ? "input" : "change", () => { page = 0; renderProducts(); });
}
for (const id of ["scenario-point", "scenario-adjust"]) element(id).addEventListener("input", () => renderScenario());
element("previous").addEventListener("click", () => { page -= 1; renderProducts(); });
element("next").addEventListener("click", () => { page += 1; renderProducts(); });

fetch("/api" + location.pathname).then(response => {
  if (!response.ok) throw new Error("The replenishment report could not be loaded.");
  return response.json();
}).then(setup).catch(error => { element("status").textContent = error.message; });
