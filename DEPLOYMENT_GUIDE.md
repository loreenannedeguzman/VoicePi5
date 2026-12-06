# VoicePi5 deployment and operator guide

## Verified release

VoicePi5 0.10.66 is running on the Raspberry Pi 5 from `/home/loreenanne/voicepi-me4/releases/b82566b02d4c356f`. The active pointer is `~/voicepi-me4/current`. [Active release verification](verification/voicepi5-0.10.66-deployment.json) · [Active ZIP](releases/VoicePi5-0.10.66.zip)

VoicePi5 0.10.61 is the frozen rollback release. The Pi keeps its original archive under `~/voicepi-me4/frozen/VoicePi5-0.10.61`. [Frozen release manifest](verification/voicepi5-0.10.61-release.json) · [Frozen ZIP](releases/VoicePi5-0.10.61.zip)

| Access point | Address |
| --- | --- |
| Laptop browser with the SSH tunnel active | [Open VoicePi5](http://127.0.0.1:18797/) |
| Browser directly on the Pi | [VoicePi5 on Pi loopback](http://127.0.0.1:8797/) |
| VoicePi health on the laptop | [Health endpoint](http://127.0.0.1:18797/health) |

## Start a demonstration

1. Open the laptop link. When opening a new tunnel, use the configured Pi account and hostname in place of the placeholders.

   ```sh
   ssh -N -L 18797:127.0.0.1:8797 PI_USER@PI_HOST
   ```

2. Select **Start mic** and allow browser microphone access, or type a request. For local retrieval, leave Sources empty and name the folder. To use an upload, open **Sources**, add the ZIP or document, and select it.
3. Ask VoicePi to present a finding or artifact. Expand **Evidence** for the source and location. The **Activity** panel shows turn completion, interruption and access errors.
4. To demonstrate interruption, ask for a spoken walkthrough and start the next request while it is speaking. Say **Goodbye** to stop the conversation.

The rehearsal source folder is `/home/loreenanne/me4`. Two saved demonstrations are the [inventory dashboard](http://127.0.0.1:18797/retail/pwdCq9J_T03Q6jdGtlXp9pAlkvIFZlX0) and [expansion dashboard](http://127.0.0.1:18797/retail/-6CfWkxNeB0wcHz8V1ETow940KSINPMm). The private AI 203 rehearsal PDF is pinned to its [GitHub commit](https://github.com/loreenannedeguzman/VoicePi5-AI203-Release-01061/blob/f8646743a369509c0890de822ae2226a26bb6c7b/AI%20203%20draft%20syllabus.pdf).

For a short product demo, ask VoicePi to find ME4 and read the curriculum totals aloud. Ask a follow-up about AI 306 to show that the source stays active. Open the expansion dashboard and change the scenario from two stores and six staff per store to three stores and eight staff per store. With the same pay assumptions, monthly payroll moves from ₱249,600 to ₱499,200.

## Verify the active deployment

Run these checks on the Pi. The health response should contain `"ok": true` and version `0.10.66`.

```sh
cd "$HOME/voicepi-me4"
readlink -f current
curl --fail --silent --show-error http://127.0.0.1:8797/health
cd "$HOME/voicepi-me4/frozen/VoicePi5-0.10.61"
sha256sum -c SHA256SUMS
```

To restore the frozen release, run `sh ~/voicepi-me4/runtime/switch-voicepi5-0.10.66.sh rollback`. The switch verifies the frozen archive and its installed files before restarting the service. A successful rollback reports version `0.10.61` on both VoicePi health ports.

## Provision a fresh Raspberry Pi

This is the provisioning sequence for a new host. The release verification covered the existing installation.

1. Prepare an ARM64 Pi with Python 3.13 for VoicePi, Python 3.14 and `uv` for Hermes, Git, and an authorized Gemini credential. Add Poppler, Tesseract and Bubblewrap for the document and execution features that need them.
2. Copy the ZIP and its adjacent checksum to the Pi. From the directory containing both files, verify the archive and install it in a new versioned release directory.

   ```sh
   sha256sum -c VoicePi5-0.10.61.zip.sha256
   VOICEPI_ROOT="$HOME/voicepi-me4"
   mkdir -p "$VOICEPI_ROOT/releases" "$VOICEPI_ROOT/data" "$VOICEPI_ROOT/logs"
   mkdir "$VOICEPI_ROOT/releases/235f88a1dc95bb1d"
   python3.13 -m zipfile -e VoicePi5-0.10.61.zip "$VOICEPI_ROOT/releases/235f88a1dc95bb1d"
   test ! -e "$VOICEPI_ROOT/current" && test ! -L "$VOICEPI_ROOT/current" &&
       ln -s releases/235f88a1dc95bb1d "$VOICEPI_ROOT/current"
   python3.13 -m venv "$VOICEPI_ROOT/.venv"
   "$VOICEPI_ROOT/.venv/bin/python" -m pip install -r "$VOICEPI_ROOT/current/requirements.txt"
   ```

3. Set up the separate Hermes environment at the verified upstream revision. Supply `GEMINI_API_KEY` in the provisioning process environment and run the private setup script. Keep the generated service settings on the Pi.

   ```sh
   cd "$HOME/voicepi-me4"
   git clone https://github.com/NousResearch/hermes-agent.git hermes
   git -C hermes checkout --detach 106dcc65a7eaadd2d320a62f5aa3fdf5d88bd013
   cd hermes
   uv sync --python 3.14 --locked --no-dev --extra mcp
   uv pip install --python .venv/bin/python aiohttp==3.14.5
   cd ..
   hermes/.venv/bin/python current/deploy/configure_pi.py
   ```

4. If using semantic retrieval, serve the configured Ollama embedding model `nomic-embed-text:v1.5` at `127.0.0.1:11437`. Start Hermes and VoicePi in separate Pi terminals or through the operator’s service supervisor.

   ```sh
   sh "$HOME/voicepi-me4/current/deploy/start_pi.sh" gateway
   ```

   ```sh
   sh "$HOME/voicepi-me4/current/deploy/start_pi.sh" voicepi
   ```

5. Verify the health response and open the browser. Provision Gmail and GitHub through their application setup pages only for planned demonstrations. The source ZIP excludes runtime data, provider credentials, and account tokens.

## Troubleshooting and performance follow-up

| Symptom | Check |
| --- | --- |
| Laptop browser cannot connect | Check the SSH tunnel and Pi health. Both addresses are loopback endpoints. |
| Microphone cannot start | Check browser permission and the selected input device. Try a typed turn to isolate the voice path. |
| Narration unavailable | Check the speaker output and configured Gemini synthesis. The text answer remains in Conversation. |
| No local sources found | Check the named folder on the Pi or select the source in the browser. Inspect Activity and the cited path. |
| GitHub publication blocked | Check the connected owner, repository creation permission, repository selection and contents write access. |

Keep the frozen package and its checksum as the release baseline. Record surprise end-to-end tasks separately with the exact transcript, voice or text input, source scope, elapsed time, evidence, artifacts and outcome. Mark each task complete, partial, blocked or interrupted. Separate source availability, speech transcription, routing and artifact verification when diagnosing failures. Review the collected results before changing the source bundle. Formal benchmarks are pending.
