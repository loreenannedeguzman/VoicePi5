// Exercise the deployed browser client with recorded speech on a virtual microphone.
const {readFileSync, writeFileSync} = require("node:fs");
const path = require("node:path");
const {chromium} = require(process.argv[2]);
const [chrome, audioDirectory, expectedVersion, output] = process.argv.slice(3);
const base = "http://127.0.0.1:18797";
const spec = JSON.parse(readFileSync(path.join(__dirname, "../0.10.66-evaluation/cases.json"), "utf8"));
const voiceCases = spec.cases.filter(item => item.group === "Voice");
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function until(test, label, timeout) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    const value = await test();
    if (value) return value;
    await sleep(120);
  }
  throw new Error("Timed out waiting for " + label);
}

async function main() {
  const browser = await chromium.launch({executablePath: chrome, headless: true,
    args: ["--autoplay-policy=no-user-gesture-required"]});
  const observations = [];
  try {
    const context = await browser.newContext();
    await context.addInitScript(() => {
      let inputContext, destination;
      const clips = {};
      navigator.mediaDevices.getUserMedia = async () => {
        inputContext = new AudioContext();
        await inputContext.resume();
        destination = inputContext.createMediaStreamDestination();
        return destination.stream;
      };
      window.prepareEvaluationClip = async (id, wav) => {
        const pcm = Uint8Array.from(atob(wav), byte => byte.charCodeAt(0));
        clips[id] = await inputContext.decodeAudioData(pcm.buffer);
        return clips[id].duration;
      };
      window.playEvaluationClip = id => {
        const utterance = inputContext.createBufferSource();
        utterance.buffer = clips[id];
        utterance.connect(destination);
        utterance.start();
      };
    });
    const page = await context.newPage();
    const turns = [];
    const partials = [];
    const responses = new Map();
    const stages = new Map();
    const speechErrors = [];
    const speechRequests = new Map();
    page.on("request", request => {
      const match = new URL(request.url()).pathname.match(/^\/api\/jobs\/([^/]+)\/speech$/);
      if (match) speechRequests.set(match[1], {started_at: Date.now()});
    });
    page.on("websocket", ws => {
      if (!ws.url().endsWith("/voice")) return;
      ws.on("framereceived", ({payload}) => {
        if (typeof payload !== "string") return;
        const value = JSON.parse(payload);
        if (value.type === "turn") turns.push({...value, received_at: Date.now()});
        if (value.type === "transcript") partials.push({text: value.text, received_at: Date.now()});
        if (value.type === "error") speechErrors.push(value.message);
      });
    });
    page.on("response", async response => {
      const url = new URL(response.url());
      const audio = url.pathname.match(/^\/api\/jobs\/([^/]+)\/speech$/);
      if (audio && speechRequests.has(audio[1])) {
        const measurement = speechRequests.get(audio[1]);
        measurement.headers_at = Date.now();
        measurement.engine = response.headers()["x-voicepi-speech-engine"] || null;
        measurement.mode = url.searchParams.get("mode") || "default";
      }
      const match = url.pathname.match(/^\/api\/jobs\/([^/]+)$/);
      if (match && response.ok()) {
        try {
          const value = await response.json();
          const stageSet = stages.get(match[1]) || new Set();
          stageSet.add(value.stage);
          stages.set(match[1], stageSet);
          if (["completed", "failed", "cancelled"].includes(value.stage)) {
            responses.set(match[1], {...value, received_at: Date.now()});
          }
        } catch (_) { /* The browser may cancel polling when a new utterance arrives. */ }
      }
    });
    const health = await context.request.get(base + "/health");
    if ((await health.json()).version !== expectedVersion) throw new Error("Unexpected deployed version");
    const response = await context.request.get(base + "/api/status");
    const matches = (await response.json()).sources.filter(source => source.name === "Voice latency Alder Basin.zip");
    if (matches.length !== 1) throw new Error("Expected one indexed latency fixture");
    const [alder] = matches;
    await page.goto(base);
    await page.locator("#open-sources").click();
    await page.locator("#collection").selectOption(alder.id);
    await page.getByRole("button", {name: "Close", exact: true}).click();
    await page.locator("#microphone").click();
    await until(() => page.evaluate(() => session.listening), "the live microphone", 25000);
    await until(() => page.evaluate(() => !session.speechRequest && !session.player && !session.cue),
                "the greeting to finish", 30000);
    const durations = new Map();
    for (const item of voiceCases) {
      const wav = readFileSync(path.join(audioDirectory, item.id + ".wav")).toString("base64");
      durations.set(item.id, await page.evaluate(([id, bytes]) => window.prepareEvaluationClip(id, bytes), [item.id, wav]));
    }
    async function playback(timeout = 28000) {
      return until(() => page.evaluate(() => {
        const audio = session.player;
        if (!audio || audio.paused || audio.currentTime < 0.05) return null;
        window.evaluationPlayback = audio;
        return {duration: audio.duration, current_time: audio.currentTime};
      }), "spoken reply playback", timeout);
    }
    async function utterance(item, interrupting) {
      const previousAudio = interrupting ? await playback() : null;
      const from = turns.length;
      const start = Date.now();
      await page.evaluate(id => window.playEvaluationClip(id), item.id);
      let interruption = null;
      if (previousAudio) {
        try {
          const player = await until(() => page.evaluate(() => {
            const audio = window.evaluationPlayback;
            return audio?.paused ? {ended: audio.ended, paused_at: audio.currentTime} : null;
          }), "interruption during playback", 12000);
          interruption = {...player, latency_ms: Date.now() - start, before: previousAudio};
        } catch (error) {
          interruption = {error: error.message, before: previousAudio};
        }
      }
      if (item.id === "V04") {
        await sleep(2200);
        return {case: item.id, answer: null, interruption,
          transcript: turns.slice(from).map(turn => turn.text).join(" ") ||
                     partials.filter(part => part.received_at >= start).slice(-1)[0]?.text,
          microphone_active: await page.evaluate(() => session.listening)};
      }
      const turn = await until(() => turns[from], "a committed voice transcript", 28000);
      const result = await until(() => responses.get(turn.id), "the answer", 115000);
      const row = {case: item.id, transcript: turn.text, origin: turn.origin,
        input_audio_seconds: durations.get(item.id), stages: [...(stages.get(turn.id) || [])],
        dispatch_ms: turn.received_at - start, elapsed_ms: result.elapsed_ms,
        response_ms: result.received_at - start, interruption, stage: result.stage,
        answer: result.result?.answer, evidence: result.result?.evidence || [], error: result.error};
      if (result.stage === "completed") {
        try {
          row.playback = await playback();
          row.playback_started_ms = Date.now() - start;
          const speech = speechRequests.get(turn.id);
          if (speech?.headers_at) {
            row.speech_requested_ms = speech.started_at - start;
            row.speech_http_ms = speech.headers_at - speech.started_at;
            row.speech_engine = speech.engine;
            row.speech_mode = speech.mode;
          }
        } catch (error) {
          row.playback_error = error.message;
        }
      }
      return row;
    }
    for (const item of voiceCases) {
      try {
        const row = await utterance(item, ["V03", "V04"].includes(item.id));
        observations.push(row);
        console.log(item.id, row.stage || "observed", row.transcript || "");
        if (item.id === "V01" && row.playback) {
          await until(() => page.evaluate(() => window.evaluationPlayback?.ended), "the first reply to finish", 45000);
        }
      } catch (error) {
        const prior = observations.find(row => row.case === item.id);
        if (prior) prior.harness_error = error.message;
        else observations.push({case: item.id, error: error.message, stage: "error"});
        console.log(item.id, error.message);
      }
    }
    writeFileSync(output, JSON.stringify({version: expectedVersion, input: "Windows speech clips into a synthetic microphone",
      observations, speechErrors}, null, 2) + "\n");
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error.stack); process.exitCode = 1; });
