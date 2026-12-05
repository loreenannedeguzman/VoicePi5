"use strict";

(() => {
  const $ = id => document.getElementById(id);
  const formatNumber = new Intl.NumberFormat("en-PH", {maximumFractionDigits: 2});
  const pesos = new Intl.NumberFormat("en-PH", {style: "currency", currency: "PHP"});
  const checkedTime = new Intl.DateTimeFormat("en-PH", {dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Manila"});

  function tag(name, text) {
    const element = document.createElement(name);
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function counts(rows, field) {
    const groups = new Map();
    for (const row of rows) {
      const name = row[field] || "Unspecified";
      groups.set(name, (groups.get(name) || 0) + 1);
    }
    return [...groups].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  }

  function scenario({stores, area, staff, hours, days, paidDays, wage, intensity, tariff}) {
    if (![stores, area, staff, hours, days, paidDays, wage, intensity, tariff].every(value => Number.isFinite(value) && value >= 0)) return null;
    const headcount = stores * staff;
    const openHours = stores * hours * days;
    const energy = openHours * area * intensity;
    const payroll = headcount * paidDays * wage;
    const electricity = energy * tariff;
    return {headcount, area: stores * area, openHours, energy, payroll, electricity, total: payroll + electricity};
  }

  function metrics(values) {
    return values.map(([label, value]) => {
      const item = tag("div");
      item.className = "metric";
      item.append(tag("strong", value), tag("span", label));
      return item;
    });
  }

  function branchView(profiles) {
    const region = $("branch-region").value;
    const selected = profiles.filter(profile => !region || profile.region === region);
    const open = selected.filter(row => row.hours === 24).length;
    const staff = selected.reduce((sum, row) => sum + row.staff, 0);
    $("branch-count").textContent = `${selected.length} directory profiles · ${open} open 24 hours · ` +
      `${formatNumber.format(staff / Math.max(1, selected.length))} staff per store on average`;
    const geography = counts(selected, "island").map(([island, count]) => {
      const panel = tag("section");
      panel.append(tag("h3", `${island} · ${count} branches`));
      for (const [name, total] of counts(selected.filter(row => row.island === island), "region")) {
        const line = tag("div");
        line.className = "category-line";
        const bar = tag("meter");
        bar.max = profiles.length;
        bar.value = total;
        bar.setAttribute("aria-label", `${name}, ${total} of ${profiles.length} directory profiles`);
        line.append(tag("span", name), bar, tag("span", total));
        panel.append(line);
      }
      return panel;
    });
    $("branch-geography").replaceChildren(...geography);
    const characteristics = [["Store formats", "format"], ["Operating schedules", "schedule"], ["Assigned centres", "distribution_center"]];
    $("branch-characteristics").replaceChildren(...characteristics.map(([label, field]) => {
      const item = tag("section");
      const list = tag("ul");
      for (const [name, total] of counts(selected, field)) list.append(tag("li", `${name} · ${total}`));
      item.append(tag("h3", label), list);
      return item;
    }));
    $("branch-rows").replaceChildren(...selected.map(row => {
      const tr = tag("tr");
      [row.locator, `${row.island} · ${row.region}`, `${row.format} · ${row.area} m²`, row.schedule, row.staff, row.distribution_center || "—"]
        .forEach(value => tr.append(tag("td", value)));
      return tr;
    }));
  }

  function model(formats, reset = false) {
    const format = formats[$("scenario-format").value];
    if (reset) {
      $("scenario-staff").value = Math.round(format.staff);
      $("scenario-hours").value = format.hours ?? "";
    }
    $("scenario-format-area").textContent = `${formatNumber.format(format.area)} m² per store from the selected format’s directory median (${format.count} profiles).`;
    const fields = document.querySelectorAll("#scenario-controls input");
    const valid = [...fields].every(field => field.validity.valid && Number.isFinite(field.valueAsNumber));
    const value = id => $("scenario-" + id).valueAsNumber;
    const plan = valid && scenario({stores: value("stores"), area: format.area, staff: value("staff"), hours: value("hours"), days: value("days"),
      paidDays: value("payd"), wage: value("wage"), intensity: value("intensity"), tariff: value("tariff")});
    $("scenario-results").replaceChildren(...(plan ? metrics([
      ["Total headcount", formatNumber.format(plan.headcount)], ["Total floor area", `${formatNumber.format(plan.area)} m²`],
      ["Monthly open hours", formatNumber.format(plan.openHours)], ["Estimated monthly energy", `${formatNumber.format(plan.energy)} kWh`],
      ["Monthly payroll", pesos.format(plan.payroll)], ["Monthly electricity", pesos.format(plan.electricity)],
      ["Monthly payroll and electricity subtotal", pesos.format(plan.total)]
    ]) : [tag("p", "Enter values within the ranges shown for all scenario assumptions.")]));
  }

  function verifiedLink(url, title, allowed) {
    let link;
    try { link = new URL(url); } catch { return tag("span", title); }
    if (link.protocol !== "https:" || !allowed.includes(link.hostname)) return tag("span", title);
    const anchor = tag("a", title);
    anchor.href = link.href;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    return anchor;
  }

  function costs(report) {
    const offers = report.operating_costs?.offers || {};
    $("operating-costs").replaceChildren(...[["electricity", "Electricity reference"], ["labor", "Labor reference"]].map(([key, label]) => {
      const item = tag("article");
      const offer = offers[key];
      item.append(tag("strong", offer?.label || label));
      if (offer?.url) {
        const amount = key === "electricity" ? offer.value.toFixed(4) : offer.value.toFixed(2);
        item.append(tag("p", `${amount} ${offer.unit} · ${offer.period} · ${offer.status}`), tag("p", offer.scope));
        const citation = tag("p");
        citation.append(verifiedLink(offer.url, offer.source, ["www.meralco.com.ph", "nwpc.dole.gov.ph"]),
                        ` · Observed ${checkedTime.format(new Date(offer.checked_at))} PHT`);
        item.append(citation);
      } else {
        item.append(tag("p", report.allow_web ? "No verifiable public value was returned." : "Public lookup is disabled for this dashboard."));
      }
      return item;
    }));
  }

  function assortment(report) {
    const category = $("category").value;
    const unmatched = report.unmatched.filter(row => row.status === "Unmatched" && (!category || row.product.category === category));
    const byRetailer = report.workbooks.map((book, side) => `${book.retailer}: ${unmatched.filter(row => row.side === side).length}`);
    $("assortment-note").textContent = `${category || "All product categories"} · Unmatched workbook records by retailer. ${byRetailer.join(" · ")}. Check apparent exclusivity against product codes and sales data before changing assortment.`;
  }

  function decisions(report) {
    const profiles = report.expansion.profiles;
    const [[top, total]] = counts(profiles, "region");
    const gap = report.findings.category;
    const byCategory = counts(report.unmatched.filter(row => row.status === "Unmatched").map(row => row.product), "category");
    const markets = report.findings.exact;
    $("expansion-decisions").replaceChildren(
      tag("p", `Geographic investigation. Use ${top} (${total} directory profiles) as a footprint comparison point. Investigate other supplied regions only after obtaining population, foot traffic, sales, rent, competitors and transport costs for candidate sites.`),
      tag("p", `Assortment investigation. ${byCategory.length ? `${byCategory[0][0]} has the most unmatched records (${byCategory[0][1]}). ` : ""}${gap ? `The largest mean absolute workbook price gap is in ${gap[0]}. ` : ""}The public-price check has ${markets} exact references. Validate real SKU availability and demand before changing the assortment.`),
      tag("p", "Operations investigation. Use format and hours to size floor space, staffing and energy scenarios. Review recorded centre assignments with real routes, delivery windows, capacity and freight costs before committing to service levels.")
    );
    assortment(report);
  }

  function evidence(report) {
    const expand = report.expansion;
    const pool = $("expansion-evidence");
    const items = tag("ul");
    const addSource = (key, source, detail) => {
      const item = tag("li");
      const link = tag("a", source);
      link.href = "/api" + window.location.pathname + "/sources/" + key;
      item.append(link, ` · ${detail}`);
      items.append(item);
    };
    addSource("directory", expand.source, "Detailed Branch Profiles. Source for regional labels, formats, hours, staffing and assigned centres.");
    report.workbooks.forEach((book, index) => addSource(`workbook-${index + 1}`, book.source,
      `${book.sheet} · ${book.count} rows. Source for SKU, price and stock comparisons.`));
    for (const check of report.checks || []) {
      const locations = check.sources.map(item => `${item.workbook}, ${item.sheet}!${[item.price_cell, ...item.stock_cells].join(", ")}`);
      items.append(tag("li", `${check.product} · Checked price and stock cells: ${locations.join(" | ")}`));
    }
    if (expand.reused_comparison) items.append(tag("li", "The previous comparison was reused after both workbook fingerprints matched."));
    items.append(tag("li", "Public prices link to product listings in the comparison table. Utility and wage benchmarks link to their publisher above. Scenario inputs record the assumptions used in the calculations."));
    pool.replaceChildren(items);
    $("evidence-panel").hidden = false;
  }

  function setup(report) {
    const data = report.expansion;
    $("expansion").hidden = false;
    $("dashboard-title").textContent = "Retail expansion dashboard";
    document.title = "Retail expansion dashboard · VoicePi";
    $("branch-source").textContent = `${data.title} · Region labels from the directory · Geographic distribution by count`;
    counts(data.profiles, "region").map(([name]) => name).sort().forEach(name => $("branch-region").append(new Option(name)));
    $("branch-region").addEventListener("change", () => branchView(data.profiles));
    $("category").addEventListener("change", () => assortment(report));
    const formats = Object.keys(data.formats).sort((a, b) => data.formats[b].count - data.formats[a].count);
    formats.forEach(name => $("scenario-format").append(new Option(name)));
    $("scenario-format").addEventListener("change", () => model(data.formats, true));
    $("scenario-controls").addEventListener("input", () => model(data.formats));
    branchView(data.profiles);
    model(data.formats, true);
    for (const key of ["stores", "staff", "wage", "payd"]) {
      if (Number.isFinite(data.initial_scenario?.[key])) {
        $("scenario-" + key).value = data.initial_scenario[key];
      }
    }
    model(data.formats);
    update(report);
    evidence(report);
  }

  function update(report) {
    costs(report);
    decisions(report);
  }

  if (typeof module !== "undefined") module.exports = {scenario, counts};
  if (typeof window !== "undefined") window.retailExpansion = {setup, update};
})();
