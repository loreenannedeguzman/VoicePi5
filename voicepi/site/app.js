"use strict";

const get = id => document.getElementById(id);
const thread = get("thread");
const question = get("question");
const conversation = crypto.randomUUID();
const session = { job: "", status: "", socket: null, stream: null, audio: null, player: null,
  playback: 0, speechRequest: null, cue: null, activity: null, quietSpeech: false,
  connecting: false, listening: false, connectTimer: null, music: null, musicVolume: 0.65,
  duckTimer: null, document: null, micWanted: false, micEpoch: 0, micWelcomed: false,
  reconnectTimer: null, reconnectAttempt: 0 };
const knownSources = new Map();
let sourceToRemove = null;
let sourceChangePending = false;

function preferences() {
  return {conversation, collection: get("collection").value, allow_web: true, allow_python: true};
}

function statusText() {
  if (session.job || (!session.quietSpeech && (session.player || session.speechRequest || session.cue))) return "Working";
  if (session.connecting) return "Connecting";
  return session.listening ? "Listening" : "Stopped";
}

function readableError(message, fallback) {
  return /\b429\b|resource_exhausted|rate limit/i.test(message || "")
    ? "The service is busy. Try again in a moment." : fallback;
}

function transcript(text) {
  const preview = get("transcript");
  preview.textContent = text;
  preview.hidden = !text;
}

function microphoneLabel(listening) {
  const label = listening ? "Stop mic" : "Start mic";
  get("mic-label").textContent = label;
  get("microphone").title = label;
  get("microphone").setAttribute("aria-pressed", String(listening));
}

async function api(url, options = {}) {
  const { headers, ...rest } = options;
  const response = await fetch(url, { ...rest, headers: {"X-Conversation": conversation, ...(headers || {})} });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.error || ("Request failed (" + response.status + ")"));
  }
  return response;
}

function post(url, value) {
  return api(url, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(value)});
}

function newNode(tag, value = "") {
  const node = document.createElement(tag);
  node.textContent = value;
  return node;
}

function appendResultsTable(parent, result, {title = "Results table", showAreas = false} = {}) {
  const panel = newNode("details");
  panel.className = "refs";
  panel.open = true;
  panel.append(newNode("summary", title + " · " + result.total + " rows"));
  const table = newNode("table");
  const heading = table.createTHead().insertRow();
  for (const column of result.columns) heading.append(newNode("th", column));
  const body = table.createTBody();
  for (const row of result.rows) {
    const displayed = body.insertRow();
    for (const cell of row) displayed.append(newNode("td", cell));
  }
  const scroll = newNode("div");
  scroll.className = showAreas ? "results-table course-areas" : "results-table";
  scroll.append(table);
  panel.append(scroll);
  if (result.rows.length < result.total) panel.append(newNode("p", "The CSV download contains all rows."));
  parent.append(panel);
}

function addTurn(role, text, details = null, job = "") {
  get("empty")?.remove();
  const node = newNode("div");
  node.className = "turn " + role;
  node.tabIndex = -1;
  const speaker = newNode("strong", role === "user" ? "You" : "VoicePi");
  speaker.className = "speaker";
  node.append(speaker);
  const placedTable = Boolean(details?.table_after_intro && details.table && text.includes("\n\n"));
  if (placedTable) {
    const boundary = text.indexOf("\n\n");
    node.append(newNode("p", text.slice(0, boundary)));
    appendResultsTable(node, details.table, {title: "Semester-by-semester plan", showAreas: true});
    node.append(newNode("p", text.slice(boundary + 2)));
  } else {
    node.append(newNode("p", text));
  }
  if (details?.mock_exam?.length) {
    const section = newNode("section");
    section.className = "mock-exam";
    const questions = newNode("ol");
    const answers = newNode("ol");
    for (const item of details.mock_exam) {
      const entry = newNode("li");
      entry.append(newNode("p", item.question));
      questions.append(entry);
      const answer = newNode("li");
      answer.append(newNode("strong", item.title), newNode("p", item.answer),
        newNode("small", item.source + " · " + item.page));
      answers.append(answer);
    }
    const key = newNode("details");
    key.open = true;
    key.append(newNode("summary", "Answer key"), answers);
    section.append(newNode("h3", "Mock exam"), questions, key);
    node.append(section);
  }
  if (details?.inventory) {
    const listing = newNode("details");
    listing.className = "refs";
    listing.open = Boolean(details.retrieval);
    listing.append(newNode("summary", details.inventory.folder + " contents"));
    const entries = newNode("ul");
    for (const name of details.inventory.files) entries.append(newNode("li", name));
    for (const name of details.inventory.folders) entries.append(newNode("li", name + "/"));
    listing.append(entries);
    if (details.inventory.truncated) listing.append(newNode("p", "The folder listing is limited to the entries shown."));
    node.append(listing);
  }
  if (details?.coverage) {
    const coverage = details.coverage;
    const purpose = coverage.format === "outline" ? "outline" : "summary";
    const label = newNode("p", "Prepared " + coverage.pages_in_evidence + " of " + coverage.pages + " PDF pages for the " + purpose + ".");
    label.className = "muted";
    node.append(label);
    if (coverage.method === "verified_cache") node.append(newNode("p", "Reused the verified summary for this copy."));
  }
  if (details?.archive) {
    const {filename, extracted_members, issues, download_mode} = details.archive;
    const archive = newNode("details");
    archive.className = "refs";
    archive.open = Boolean(details.archive.inventory);
    const description = ["uploaded_inventory", "local_inventory"].includes(download_mode) ? " files" : " extracted files";
    archive.append(newNode("summary", filename + " · " + extracted_members.length + description));
    if (download_mode === "byte_ranges") archive.append(newNode("p", "Downloaded selected ZIP entries using byte ranges."));
    else if (details.archive.downloads?.length) archive.append(newNode("p", "The full ZIP and extracted files are saved on the Pi."));
    const files = newNode("ul");
    for (const name of extracted_members) files.append(newNode("li", name));
    archive.append(files);
    if (issues?.length) {
      const skipped = newNode("ul");
      for (const issue of issues) skipped.append(newNode("li", issue.member + " · " + issue.reason));
      archive.append(newNode("p", "Files not extracted"), skipped);
    }
    node.append(archive);
  }
  if (details?.evidence?.length) {
    const box = newNode("details");
    box.className = "refs";
    box.open = Boolean(details.retrieval);
    box.append(newNode("summary", "Evidence (" + details.evidence.length + ")"));
    const list = newNode("ol");
    const types = {document: "Document", code: "Source code", computed: "Execution receipt", external: "External source"};
    for (const item of details.evidence) {
      const line = newNode("li");
      const label = [item.source, item.locator].filter(Boolean).join(" · ");
      if (item.url?.startsWith("https://")) {
        const link = newNode("a", label);
        link.href = item.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        line.append(link);
      } else {
        line.append(newNode("strong", label));
      }
      if (types[item.kind]) line.append(newNode("span", " · " + types[item.kind]));
      for (const quote of (item.quotes || [])) line.append(newNode("p", "“" + quote + "”"));
      list.append(line);
    }
    box.append(list);
    const inferred = (details.claims || []).filter(claim => claim.role === "inference");
    if (inferred.length) {
      for (const claim of inferred) box.append(newNode("p", "Inference · " + claim.text));
    }
    node.append(box);
  }
  if (details?.retail_dashboard?.url?.startsWith("/retail/")) {
    const item = newNode("p");
    const title = {expansion: "Open retail expansion dashboard", operations: "Open replenishment dashboard"};
    const dashboard = newNode("a", title[details.retail_dashboard.kind] || "Open retail dashboard");
    dashboard.href = details.retail_dashboard.url;
    dashboard.target = "_blank";
    dashboard.rel = "noopener";
    item.append(dashboard);
    node.append(item);
  }
  for (const artifact of (details?.artifacts || [])) {
    const item = newNode("p");
    const link = newNode("a", "Download " + artifact.name);
    link.href = artifact.url;
    link.download = artifact.name;
    if (artifact.url.startsWith("/api/mail-files/")) {
      link.addEventListener("click", async event => {
        event.preventDefault();
        try {
          const response = await api(artifact.url);
          const href = URL.createObjectURL(await response.blob());
          const download = document.createElement("a");
          download.href = href;
          download.download = artifact.name;
          download.click();
          setTimeout(() => URL.revokeObjectURL(href), 1000);
        } catch (error) {
          transcript(readableError(error.message, "Could not download the file."));
        }
      });
    }
    item.append(link);
    node.append(item);
    const privatePreview = artifact.preview_url?.startsWith("/api/mail-files/");
    if (privatePreview || artifact.preview_url?.startsWith("/api/artifacts/")) {
      const preview = newNode("details");
      preview.className = "review-preview";
      preview.open = true;
      const frame = newNode("iframe");
      const title = artifact.name.replace(/\.html$/i, "");
      frame.title = title;
      frame.setAttribute("sandbox", privatePreview ? "" : "allow-popups allow-popups-to-escape-sandbox");
      frame.src = artifact.preview_url;
      preview.append(newNode("summary", title), frame);
      node.append(preview);
    }
  }
  for (const source of (details?.links || [])) {
    if (!source.url?.startsWith("https://")) continue;
    const row = newNode("p");
    const link = newNode("a", source.title);
    link.href = source.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    row.append(link);
    node.append(row);
  }
  if (details?.presentation?.slides?.length) {
    const slides = details.presentation.slides;
    const panel = newNode("section");
    panel.className = "refs";
    const label = newNode("label", "Slide text ");
    const select = newNode("select");
    for (const [index, slide] of slides.entries()) {
      const option = newNode("option", slide.label);
      option.value = String(index);
      select.append(option);
    }
    const body = newNode("p", slides[0].text);
    select.addEventListener("change", () => { body.textContent = slides[Number(select.value)].text; });
    label.append(select);
    panel.append(label, body);
    if (details.presentation.text_slides > slides.length) panel.append(newNode("p", "Download the original to see the remaining slides."));
    node.append(panel);
  }
  if (!placedTable)
    for (const resultTable of details?.tables || (details?.table ? [details.table] : []))
      appendResultsTable(node, resultTable);
  if (job && details && !details.music) {
    const button = newNode("button", details.speech_text ? "Read summary aloud" : "Read aloud");
    button.type = "button";
    button.className = "read";
    button.addEventListener("click", () => play(job, {quiet: details.status === "farewell", cue: details.speech_text || text, language: details.language, target: node}));
    node.append(button);
    if (details.speech_text) {
      const status = newNode("small");
      status.className = "speech-status";
      status.setAttribute("role", "status");
      node.append(status);
    }
  }
  thread.append(node);
  thread.scrollTop = thread.scrollHeight;
  return node;
}

function activityFor(prompt) {
  const list = get("activity-list");
  const entry = newNode("li");
  const label = newNode("span", "Working");
  label.className = "status";
  const request = newNode("p", prompt);
  request.className = "prompt";
  const elapsed = newNode("p");
  elapsed.className = "muted";
  entry.append(label, request, elapsed);
  list.prepend(entry);
  if (list.childElementCount > 40) list.lastElementChild.remove();
  get("activity-empty").hidden = true;
  return {
    update(message, duration, reply) {
      label.textContent = message;
      if (Number.isFinite(duration)) elapsed.textContent = (duration / 1000).toFixed(1) + " s";
      if (reply) {
        const jump = newNode("button", "Show reply");
        jump.type = "button";
        jump.className = "secondary";
        jump.addEventListener("click", () => {
          reply.focus({preventScroll: true});
          reply.scrollIntoView({block: "nearest"});
        });
        entry.append(jump);
      }
    },
  };
}

function stopSpeech() {
  session.playback++;
  if (session.speechStatus) {
    session.speechStatus.textContent = "Summary playback stopped.";
    session.speechStatus = null;
  }
  session.speechRequest?.abort();
  session.speechRequest = null;
  if (session.player) {
    session.player.pause();
    URL.revokeObjectURL(session.player.src);
    if (session.player.controls) session.player.remove();
    session.player = null;
  }
  if (session.cue) {
    session.cue = null;
    window.speechSynthesis.cancel();
  }
  updateControls();
}

function play(job, options) {
  const mode = options?.fast ? "?mode=fast" : "";
  return playAudio("/api/jobs/" + job + "/speech" + mode, options);
}

function speakCue(text, language) {
  if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) return false;
  const spanish = language === "es" || /[¿¡]/.test(text);
  const voice = window.speechSynthesis.getVoices().find(voice => voice.localService && (spanish
    ? /^es\b/i.test(voice.lang)
    : /^en\b/i.test(voice.lang) && /\b(zira|aria|jenny|samantha|karen|victoria|ava|serena|moira|joanna|susan)\b/i.test(voice.name)));
  if (!voice) return false;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = voice.lang;
  utterance.voice = voice;
  session.cue = utterance;
  utterance.onend = utterance.onerror = () => {
    if (session.cue === utterance) session.cue = null;
    updateControls();
  };
  window.speechSynthesis.speak(utterance);
  return true;
}

async function playAudio(path, {quiet = false, cue = "", language = "", target = null} = {}) {
  stopSpeech();
  const status = target?.querySelector(".speech-status");
  if (status) {
    session.speechStatus = status;
    status.textContent = "Preparing summary audio…";
  }
  const generation = session.playback;
  const request = new AbortController();
  session.speechRequest = request;
  session.quietSpeech = quiet;
  updateControls();
  try {
    const response = await api(path, {signal: request.signal});
    const audio = await response.blob();
    if (session.playback !== generation) return;
    const player = new Audio(URL.createObjectURL(audio));
    session.player = player;
    updateControls();
    player.onplaying = () => { if (status) status.textContent = "Playing summary…"; };
    player.onended = () => {
      if (session.player === player) {
        if (status) status.textContent = "Summary playback finished.";
        session.speechStatus = null;
        stopSpeech();
      }
    };
    await player.play();
  } catch (error) {
    if (session.playback === generation) {
      if (error.name === "NotAllowedError" && session.player && target) {
        session.player.controls = true;
        session.player.setAttribute("aria-label", "Play VoicePi reply");
        target.append(session.player);
        if (status) status.textContent = "Select Play to hear the summary.";
        return;
      }
      if (session.player) stopSpeech();
      const fallback = cue && speakCue(cue, language);
      if (status) {
        session.speechStatus = null;
        status.textContent = fallback ? "Reading with the browser voice." : "Summary audio unavailable.";
      }
      if (!quiet && !fallback) addTurn("agent error", readableError(error.message, "Could not play the reply. Try Read aloud again."));
    }
  } finally {
    if (session.speechRequest === request) session.speechRequest = null;
    updateControls();
  }
}

function updateControls() {
  get("stop").disabled = !session.job && !session.player && !session.speechRequest && !session.cue &&
    (!session.music || session.music.paused);
  const indicator = get("state");
  const status = statusText();
  if (indicator.textContent !== status) indicator.textContent = status;
  if (session.music) {
    const ducking = session.duckTimer || session.player || session.speechRequest || session.cue;
    session.music.volume = ducking ? Math.min(session.musicVolume, 0.16) : session.musicVolume;
  }
}

function stopMusic() {
  if (session.music) {
    session.music.pause();
    session.music.currentTime = 0;
  }
  updateControls();
}

async function applyMusic(details, reply) {
  const line = reply.querySelector("p");
  if (details.action === "play") {
    stopMusic();
    const player = new Audio(details.url);
    player.volume = session.musicVolume;
    player.controls = true;
    player.setAttribute("aria-label", details.title);
    session.music = player;
    reply.append(player);
    player.onplaying = () => {
      if (session.music === player) line.textContent = "Playing " + details.title + ".";
      updateControls();
    };
    player.onpause = player.onended = updateControls;
    player.onerror = () => {
      if (session.music === player) line.textContent = "Could not play " + details.title + ".";
      updateControls();
    };
    try {
      await player.play();
    } catch (error) {
      if (session.music === player) {
        line.textContent = error.name === "NotAllowedError" ? details.title + " is ready. Press Play to start it."
          : "Could not play " + details.title + ".";
      }
    }
  } else if (!session.music) {
    line.textContent = "There is no music playback in this conversation.";
  } else if (details.action.startsWith("volume")) {
    const previous = session.musicVolume;
    const target = details.action === "volume" ? details.percent / 100 :
      previous + (details.action === "volume_down" ? -0.2 : 0.2);
    session.musicVolume = Math.max(0, Math.min(1, target));
    line.textContent = "Music volume is " + Math.round(session.musicVolume * 100) + "%.";
  } else if (details.action === "resume") {
    try {
      await session.music.play();
      line.textContent = "Music resumed.";
    } catch {
      line.textContent = "Use the track’s Play button to resume.";
    }
  } else {
    if (details.action === "stop") stopMusic();
    else session.music.pause();
    line.textContent = details.action === "pause" ? "Music paused." : "Music stopped.";
  }
  updateControls();
}

function showDocument(details, reply) {
  session.document?.remove();
  session.document = null;
  if (details.action !== "view") return;
  const panel = newNode("section");
  panel.className = "pdf-preview";
  panel.setAttribute("aria-label", details.title);
  const tools = newNode("div");
  if (details.file_url) {
    const link = newNode("a", "Open PDF in browser");
    link.href = details.file_url;
    link.target = "_blank";
    link.rel = "noopener";
    tools.append(link);
  }
  for (const [label, command, disabled] of [
    ["Previous page", "Previous page", details.page <= 1],
    ["Next page", "Next page", details.page >= details.pages],
    ["Read page", "Read this page", false],
  ]) {
    const control = newNode("button", label);
    control.type = "button";
    control.className = "secondary";
    control.disabled = disabled;
    control.addEventListener("click", () => {
      question.value = command;
      get("ask").requestSubmit();
    });
    tools.append(control);
  }
  const image = new Image();
  image.alt = details.title + " · page " + details.page;
  image.src = details.image_url;
  image.onerror = () => image.replaceWith(newNode("p", "Could not load the page preview."));
  panel.append(tools, image);
  reply.append(panel);
  session.document = panel;
}

async function monitor(job, spoken, prompt) {
  if (session.job) session.activity?.update("Superseded");
  const activity = activityFor(prompt);
  session.activity = activity;
  session.job = job;
  session.status = "accepted";
  updateControls();
  while (session.job === job) {
    try {
      const progress = await (await api("/api/jobs/" + job)).json();
      if (session.job !== job) return;
      session.status = progress.stage;
      if (progress.stage === "completed") {
        session.job = "";
        const farewell = progress.result.status === "farewell";
        if (farewell) {
          releaseMic();
          stopMusic();
        }
        updateControls();
        const reply = progress.result.answer ? addTurn("agent", progress.result.answer, progress.result, job) : null;
        if (progress.result.selected_source) {
          remember(progress.result.selected_source);
          get("collection").value = progress.result.selected_source.id;
          updateSources();
          sharePreferences();
        }
        const label = progress.result.status === "unknown" ? "No verified answer"
          : progress.result.status === "blocked" ? "Needs setup or access"
          : progress.result.status === "clarification" ? "Needs input"
          : farewell ? "Stopped" : "Replied";
        activity.update(label, progress.elapsed_ms, reply);
        if (progress.result.document) showDocument(progress.result.document, reply);
        if (progress.result.music) applyMusic(progress.result.music, reply);
        else if (reply && (spoken || progress.result.document?.read || progress.result.read_full || progress.result.speech_text)) {
          play(job, {fast: true, quiet: farewell, cue: progress.result.speech_text || progress.result.answer,
            language: progress.result.language, target: reply});
        }
        return;
      }
      if (progress.stage === "failed" || progress.stage === "cancelled") {
        session.job = "";
        updateControls();
        const reply = progress.stage === "failed" ? addTurn("agent error", readableError(progress.error, progress.error || "The request could not finish.")) : null;
        activity.update(progress.stage === "failed" ? "Could not finish" : "Stopped", progress.elapsed_ms, reply);
        return;
      }
      const stages = {verifying: "Checking evidence", finding_local_source: "Finding local files", retrieving_bm25: "Searching files with BM25", locating_archive: "Finding ZIP", reading_archive: "Reading ZIP",
        reading_saved_archive: "Reading saved files", reading_document: "Reading document", reading_web: "Opening web sources",
        searching_web: "Checking the book catalog", drafting: "Preparing the teaching plan",
        searching_documents: "Checking more document passages",
        finding_review_sources: "Finding course materials", acquiring_review_sources: "Downloading course files",
        building_reviewer: "Building the study material", preparing_experiment: "Checking notebook and data",
        running_experiment: "Running the autoencoder", searching_arxiv: "Checking arXiv",
        reading_inventory: "Reading inventory workbooks", matching_inventory: "Matching product specifications",
        reading_branch_directory: "Reading branch profiles", checking_operating_costs: "Checking operating-cost references",
        checking_market_prices: "Checking current public prices", building_dashboard: "Building the retail dashboard",
        finding_mail_attachments: "Searching Gmail", saving_mail_attachments: "Saving attachments",
        calculating_workbook_totals: "Checking workbook totals", reading_saved_workbooks: "Reading saved workbooks",
        building_mock_exam: "Preparing the mock exam",
        exporting_mock_exam: "Exporting the exam PDFs",
        building_menu_site: "Building the menu website",
        publishing_website: "Committing the website",
        publishing_github_file: "Committing the generated file",
        creating_github_repository: "Creating the GitHub repository",
        waiting_provider: "Working"};
      let stage = stages[progress.stage] || "Working";
      if (progress.stage === "downloading_archive") {
        const {downloaded, total} = progress.progress;
        stage = "Downloading ZIP · " + Math.round(downloaded / 1e6) + " MB" + (total ? " of " + Math.round(total / 1e6) + " MB" : "");
      } else if (progress.stage === "extracting_archive") {
        stage = "Extracting ZIP · " + progress.progress.extracted + " of " + progress.progress.members + " files";
      }
      activity.update(stage, progress.elapsed_ms);
    } catch (error) {
      if (session.job === job) {
        session.job = "";
        updateControls();
        activity.update("Connection issue", null, addTurn("agent error", readableError(error.message, "The request connection was lost.")));
      }
      return;
    }
    await new Promise(resolve => setTimeout(resolve, 350));
  }
}

async function stopWork() {
  stopSpeech();
  stopMusic();
  const job = session.job;
  session.job = "";
  updateControls();
  if (job) {
    const activity = session.activity;
    activity.update("Stopping");
    try {
      const progress = await (await post("/api/jobs/" + job + "/stop", {})).json();
      activity.update(progress.stage === "completed" ? "Completed before stop" : "Stop requested", progress.elapsed_ms);
    } catch (error) {
      activity.update("Stop could not be confirmed");
      return;
    }
  }
}

function sharePreferences() {
  const summary = get("source-summary");
  const selection = knownSources.get(get("collection").value);
  summary.textContent = selection ? "Using " + selection.name : "";
  summary.hidden = !selection;
  if (session.socket?.readyState === WebSocket.OPEN) {
    session.socket.send(JSON.stringify({type: "options", ...preferences()}));
  }
}

function updateSources() {
  const list = get("source-list");
  list.replaceChildren();
  for (const source of knownSources.values()) {
    const item = newNode("li");
    item.className = "source-item";
    const row = newNode("div");
    row.className = "source-row";
    row.append(newNode("span", source.name));
    if (source.id.startsWith("upload-")) {
      const remove = newNode("button", "Remove");
      remove.type = "button";
      remove.className = "secondary remove-source";
      remove.setAttribute("aria-label", "Remove " + source.name);
      remove.disabled = sourceChangePending;
      remove.addEventListener("click", () => {
        sourceToRemove = source;
        const dialog = get("remove-source");
        dialog.returnValue = "";
        get("remove-source-description").textContent = source.name +
          "\nVoicePi will delete its uploaded copy and search index. You can add the original file again.";
        dialog.showModal();
      });
      row.append(remove);
    }
    item.append(row);
    if (source.issues?.length) {
      const details = newNode("details");
      details.append(newNode("summary", source.issues.length + " intake issue(s)"));
      for (const issue of source.issues) details.append(newNode("p", issue.source + " · " + issue.issue));
      item.append(details);
    }
    list.append(item);
  }
}

function remember(source) {
  if (!knownSources.has(source.id)) get("collection").append(new Option(source.name, source.id));
  knownSources.set(source.id, source);
}

get("remove-source").addEventListener("close", async event => {
  const source = sourceToRemove;
  sourceToRemove = null;
  if (!source || event.currentTarget.returnValue !== "remove") return;
  const state = get("upload-state");
  sourceChangePending = true;
  get("uploads").disabled = true;
  updateSources();
  try {
    await api("/api/sources/" + encodeURIComponent(source.id), {method: "DELETE"});
    knownSources.delete(source.id);
    const select = get("collection");
    if (select.value === source.id) select.value = "";
    [...select.options].find(option => option.value === source.id)?.remove();
    sharePreferences();
    state.textContent = "Removed " + source.name;
  } catch (error) {
    state.textContent = error.message;
  } finally {
    sourceChangePending = false;
    get("uploads").disabled = false;
    updateSources();
    if (get("sources").open) get("collection").focus();
  }
});

async function loadStatus() {
  try {
    const result = await (await api("/api/status")).json();
    const connection = get("connection");
    connection.hidden = result.hermes && result.gemini_configured;
    connection.textContent = !result.hermes ? "Service unavailable" : "Voice connection needs setup";
    result.sources.forEach(remember);
    updateSources();
  } catch (error) {
    get("connection").hidden = false;
    get("connection").textContent = error.message;
  }
}

async function uploadFiles(input) {
  const files = Array.from(input.files);
  if (!files.length) return;
  const controls = [get("uploads"), get("send")];
  sourceChangePending = true;
  updateSources();
  controls.forEach(control => { control.disabled = true; });
  try {
    for (const file of files) {
      const reading = "Reading " + file.name;
      get("upload-state").textContent = reading;
      get("source-summary").textContent = reading;
      get("source-summary").hidden = false;
      try {
        const response = await api("/api/upload", {method: "POST", body: file,
          headers: {"X-Filename": encodeURIComponent(file.name)}});
        const source = await response.json();
        remember(source);
        if (files.length === 1) get("collection").value = source.id;
        else get("collection").value = "";
        get("upload-state").textContent = source.sources + " readable file(s) in " + file.name;
      } catch (error) {
        addTurn("agent error", file.name + " · " + (error instanceof TypeError
          ? "The transfer was interrupted. Try again or give VoicePi the ZIP link." : error.message));
        get("upload-state").textContent = "Some files could not be opened";
      }
    }
    sharePreferences();
  } finally {
    sourceChangePending = false;
    input.value = "";
    controls.forEach(control => { control.disabled = false; });
    updateSources();
  }
}

get("uploads").addEventListener("change", event => uploadFiles(event.target));

get("ask").addEventListener("submit", async event => {
  event.preventDefault();
  if (get("send").disabled) return;
  const text = question.value.trim();
  if (!text) return;
  stopSpeech();
  question.value = "";
  addTurn("user", text);
  try {
    const data = await (await post("/api/turn", {question: text, ...preferences()})).json();
    monitor(data.id, false, text);
  } catch (error) {
    addTurn("agent error", readableError(error.message, "Could not submit the request."));
    question.value = text;
  }
});

question.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    get("ask").requestSubmit();
  }
});

get("collection").addEventListener("change", sharePreferences);
get("stop").addEventListener("click", stopWork);
get("open-sources").addEventListener("click", () => get("sources").showModal());

function releaseMic() {
  session.micWanted = false;
  session.micEpoch++;
  clearTimeout(session.connectTimer);
  clearTimeout(session.reconnectTimer);
  clearTimeout(session.duckTimer);
  session.duckTimer = null;
  session.connectTimer = session.reconnectTimer = null;
  session.reconnectAttempt = 0;
  session.micWelcomed = false;
  session.connecting = session.listening = false;
  const socket = session.socket;
  session.socket = null;
  socket?.close();
  session.stream?.getTracks().forEach(track => track.stop());
  session.audio?.close().catch(() => {});
  session.stream = session.audio = null;
  microphoneLabel(false);
  transcript("");
  updateControls();
}

function connectMic(audio) {
  if (!session.micWanted || session.audio !== audio) return;
  const socket = new WebSocket(new URL("/voice", window.location.href).href.replace(/^http/, "ws"));
  session.socket = socket;
  let readySince = null;
  function disconnected() {
    if (session.socket !== socket || !session.micWanted) return;
    clearTimeout(session.connectTimer);
    session.connectTimer = null;
    session.socket = null;
    socket.close();
    session.listening = false;
    session.connecting = true;
    if (readySince !== null && performance.now() - readySince >= 10000) session.reconnectAttempt = 0;
    const delay = Math.min(15000, 500 * 2 ** session.reconnectAttempt++);
    transcript("Reconnecting microphone…");
    updateControls();
    session.reconnectTimer = setTimeout(() => {
      session.reconnectTimer = null;
      connectMic(audio);
    }, delay);
  }
  session.connectTimer = setTimeout(disconnected, 20000);
  socket.onopen = () => socket.send(JSON.stringify({
    type: "start", sample_rate: audio.sampleRate, ...preferences()
  }));
  socket.onmessage = event => {
    if (session.socket !== socket) return;
    const data = JSON.parse(event.data);
    if (data.type === "ready") {
      if (session.listening) return;
      clearTimeout(session.connectTimer);
      session.connectTimer = null;
      session.connecting = false;
      session.listening = true;
      readySince = performance.now();
      transcript("");
      updateControls();
      if (!session.micWelcomed) {
        session.micWelcomed = true;
        if (data.greeting) {
          addTurn("agent", data.greeting);
          playAudio("/api/voice/welcome", {quiet: true, cue: data.greeting});
        }
      }
    } else if (data.type === "transcript") {
      if ((session.player || session.speechRequest || session.cue) &&
          /^(?:please\s+)?(?:stop|pause)\s+(?:reading|speaking|playback)\b/i.test(data.text.trim())) {
        stopSpeech();
      }
      transcript(data.text);
    } else if (data.type === "turn") {
      if (data.origin !== "microphone_transcript") return;
      stopSpeech();
      transcript("");
      addTurn("user", data.text);
      if (data.farewell) releaseMic();
      monitor(data.id, true, data.text);
    } else if (data.type === "interrupted") {
      stopSpeech();
      transcript("");
    } else if (data.type === "error") {
      if (data.retryable === false) {
        releaseMic();
        addTurn("agent error", readableError(data.message, "The voice service needs setup before it can connect."));
      } else {
        disconnected();
      }
    }
  };
  socket.onclose = disconnected;
  socket.onerror = disconnected;
}

async function openMic() {
  if (session.micWanted) {
    releaseMic();
    await stopWork();
    return;
  }
  const epoch = ++session.micEpoch;
  session.micWanted = true;
  microphoneLabel(true);
  session.connecting = true;
  updateControls();
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true}
    });
    if (epoch !== session.micEpoch) {
      stream.getTracks().forEach(track => track.stop());
      return;
    }
    session.stream = stream;
    const audio = new AudioContext();
    session.audio = audio;
    await audio.resume();
    await audio.audioWorklet.addModule("/assets/mic.js");
    if (epoch !== session.micEpoch) return;
    const track = audio.createMediaStreamSource(stream);
    const mic = new AudioWorkletNode(audio, "voicepi-microphone");
    const silent = audio.createGain();
    silent.gain.value = 0;
    track.connect(mic).connect(silent).connect(audio.destination);
    for (const device of stream.getAudioTracks()) {
      device.addEventListener("ended", () => {
        if (epoch !== session.micEpoch) return;
        releaseMic();
        addTurn("agent error", "The microphone is no longer available.");
      });
    }
    mic.port.onmessage = event => {
      const socket = session.socket;
      if (epoch !== session.micEpoch || !session.listening ||
          socket?.readyState !== WebSocket.OPEN || socket.bufferedAmount > 240000) return;
      if (event.data.speech && session.music && !session.music.paused) {
        clearTimeout(session.duckTimer);
        session.duckTimer = setTimeout(() => {
          session.duckTimer = null;
          updateControls();
        }, 1500);
        updateControls();
      }
      if (event.data.speech && ((session.player && !session.player.paused) || session.cue)) {
        stopSpeech();
        updateControls();
      }
      socket.send(event.data.audio);
    };
    connectMic(audio);
  } catch (error) {
    if (epoch !== session.micEpoch) return;
    releaseMic();
    addTurn("agent error", error.name === "NotAllowedError" ? "Microphone permission was denied." : "Could not open the microphone.");
  }
}

get("microphone").addEventListener("click", openMic);
window.addEventListener("pagehide", releaseMic);
loadStatus();
