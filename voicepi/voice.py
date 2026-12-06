from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import re
import shutil
import tempfile
import wave
from pathlib import Path

from aiohttp import ClientError, ClientSession, ClientTimeout, WSMsgType, web

from .extract import InputError
from .hermes import BackendError
from .runtime import is_farewell

GREETING = "Hi, what’s on your mind today?"
FAREWELL = "Goodbye."
MAX_HOSTED_READ = 2400
SPEECH_STYLE = "Warm and clear, like speaking directly to one person. Use a relaxed conversational pace and brief pauses between ideas."

VOICE_POLICY = """You are VoicePi's microphone interpreter. The application reads the
input audio transcription, including the original language and names. After a spoken
utterance you may call handle_spoken_turn to signal that the input is complete.
Do not answer, continue the speaker's sentence, add social phrases, or emit spoken
content. After a tool response, wait for the next utterance."""


def key():
    return os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""


def speech_excerpt(transcript: str, *, full=False) -> str:
    if len(transcript) <= (MAX_HOSTED_READ if full else 1200):
        return transcript
    opening = transcript[:1120].rsplit(" ", 1)[0].rstrip(" ,.")
    return opening + ". The full answer is on screen."


async def speak(transcript: str, *, full=False) -> bytes:
    if not key():
        raise BackendError("Gemini voice key is not configured")
    model = os.getenv("VOICEPI_TTS_MODEL", "gemini-3.8-flash-lite-tts")
    voice = os.getenv("VOICEPI_VOICE", "Aoede")
    transcript = speech_excerpt(transcript, full=full)
    try:
        return await interaction_speech(transcript, model, voice)
    except (BackendError, ClientError, TimeoutError):
        alternate = os.getenv("VOICEPI_TTS_ALTERNATE", "gemini-2.5-flash-preview-tts")
        return await content_speech(transcript, alternate, voice)


async def interaction_speech(transcript, model, voice):
    payload = {
        "model": model,
        "input": [{"type": "user_input", "content": [{
            "type": "text", "text": transcript,
            "annotations": [{"type": "speech_metadata", "style": SPEECH_STYLE}],
        }]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice}]},
        "store": False,
    }
    async with ClientSession(timeout=ClientTimeout(total=27)) as http:
        async with http.post(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            json=payload, headers={"x-goog-api-key": key()},
        ) as response:
            if response.status != 200:
                raise BackendError(f"Gemini speech HTTP {response.status}")
            data = await response.json()
    for step in reversed(data.get("steps", [])):
        if step.get("type") != "model_output":
            continue
        for item in reversed(step.get("content", [])):
            if item.get("type") == "audio" and item.get("data"):
                audio = base64.b64decode(item["data"], validate=True)
                if audio[:4] == b"RIFF":
                    return audio
                raise BackendError("Gemini speech did not return WAV audio")
    raise BackendError("Gemini speech returned no audio")


async def content_speech(transcript, model, voice):
    payload = {
        "contents": [{"parts": [{"text": "Read only the text below, verbatim. " + SPEECH_STYLE + "\n\n" + transcript}]}],
        "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}},
        }},
    }
    async with ClientSession(timeout=ClientTimeout(total=25)) as http:
        async with http.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                             json=payload, headers={"x-goog-api-key": key()}) as response:
            if response.status != 200:
                raise BackendError(f"Gemini alternate speech HTTP {response.status}")
            result = await response.json()
    for candidate in result.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            blob = part.get("inlineData") or {}
            if not blob.get("data") or not blob.get("mimeType", "").casefold().startswith("audio/"):
                continue
            data = base64.b64decode(blob["data"], validate=True)
            if data.startswith(b"RIFF"):
                return data
            mime = blob["mimeType"].casefold()
            if not mime.startswith(("audio/l16", "audio/pcm")) or len(data) % 2:
                continue
            sample_rate = re.search(r"rate=(\d+)", mime)
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as output:
                output.setparams((1, 2, int(sample_rate[1]) if sample_rate else 24_000, 0, "NONE", "not compressed"))
                output.writeframes(data)
            return buffer.getvalue()
    raise BackendError("Gemini alternate speech returned no playable audio")


async def local_speak(transcript: str, *, language="") -> bytes:
    home = Path(os.getenv("VOICEPI_ROOT", str(Path.home() / "voicepi-me4"))) / "runtime"
    program = Path(os.getenv("VOICEPI_PIPER", str(home / "tts-venv/bin/piper")))
    setting, name = (("VOICEPI_PIPER_MODEL_ES", "es_ES-sharvard-medium") if language == "es"
                     else ("VOICEPI_PIPER_MODEL", "en_US-ljspeech-medium"))
    model = Path(os.getenv(setting, str(home / "speech-model" / (name + ".onnx"))))
    neural = program.is_file() and model.is_file() and model.with_suffix(".onnx.json").is_file()
    local_espeak = Path(os.getenv("VOICEPI_ESPEAK", str(home / "espeak/speak")))
    if language == "es":
        fallback = str(local_espeak) if local_espeak.is_file() else shutil.which("espeak-ng")
    else:
        fallback = shutil.which("ffmpeg")
    if not neural and not fallback:
        raise BackendError("The local speech voice is unavailable")
    with tempfile.TemporaryDirectory(prefix="voicepi-speech-") as directory:
        folder = Path(directory)
        wav_path = folder / "reply.wav"
        text = " ".join(transcript[:12_120].split()) + "\n"
        if neural:
            command = (str(program), "--model", str(model), "--output-file", str(wav_path))
            data = text.encode("utf-8")
        elif language == "es":
            command = (fallback, "--stdin", "-v", "es+f3", "-w", "reply.wav")
            data = text.encode("utf-8")
        else:
            (folder / "input.txt").write_text(text, encoding="utf-8")
            command = (fallback, "-nostdin", "-f", "lavfi", "-i", "flite=textfile=input.txt:voice=slt",
                       "-ar", "24000", "reply.wav")
            data = b""
        process = await asyncio.create_subprocess_exec(*command, cwd=folder, stdin=asyncio.subprocess.PIPE,
                                                       stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        try:
            await asyncio.wait_for(process.communicate(data), timeout=55 if len(text) > 1200 else 18)
            if process.returncode:
                raise BackendError("Local speech could not read the reply")
        except (TimeoutError, asyncio.CancelledError):
            process.kill()
            await process.wait()
            raise
        raw = wav_path.read_bytes() if wav_path.is_file() else b""
        if not raw.startswith(b"RIFF"):
            raise BackendError("Local speech did not return WAV audio")
        return raw


async def live(request, runtime):
    ws = web.WebSocketResponse(heartbeat=25, max_msg_size=180_000)
    await ws.prepare(request)
    if not key():
        await ws.send_json({"type": "error", "message": "Gemini voice key is not configured", "retryable": False})
        await ws.close()
        return ws
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=key(), http_options={"api_version": "v1beta"})
    async with client.aio as google:
        try:
            start = await ws.receive_json(timeout=8)
            if start.get("type") != "start":
                raise InputError("Voice client did not initialize")
            await bridge(ws, runtime, start, google, types)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if not ws.closed:
                code = getattr(exc, "code", None)
                code = f" {code}" if isinstance(code, int) else ""
                await ws.send_json({"type": "error", "message": f"Gemini Live connection ended ({type(exc).__name__}{code})",
                                    "retryable": not isinstance(exc, InputError) and getattr(exc, "code", None) not in {401, 403}})
    await ws.close()
    return ws


async def bridge(ws, runtime, start, google, types):
    rate = start.get("sample_rate", 16000)
    if type(rate) is not int or not 8000 <= rate <= 96000:
        raise InputError("Invalid microphone sample rate")
    live_model = os.getenv("VOICEPI_LIVE_MODEL", "gemini-3.8-live")
    definition = types.FunctionDeclaration(
        name="handle_spoken_turn",
        description="Signal that microphone input ended. The application reads the separate audio transcription.",
        parameters_json_schema={"type": "object", "properties": {}},
    )
    config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=VOICE_POLICY,
        input_audio_transcription=types.AudioTranscriptionConfig(),
        tools=[types.Tool(function_declarations=[definition])],
    )
    prefs = {key_: start.get(key_) for key_ in
             ("conversation", "collection", "allow_web", "allow_python", "allow_mail")}
    lock = asyncio.Lock()
    async with google.live.connect(model=live_model, config=config) as session:
        await ws.send_json({"type": "ready", "greeting": GREETING})

        async def acknowledge(call):
            async with lock:
                await session.send_tool_response(function_responses=[types.FunctionResponse(
                    id=call.id, name=call.name, response={"input_transcription_handled_by_client": True},
                )])

        async def send_audio():
            async for message in ws:
                if message.type == WSMsgType.BINARY and 0 < len(message.data) < 100_000:
                    async with lock:
                        await session.send_realtime_input(audio=types.Blob(
                            data=message.data, mime_type=f"audio/pcm;rate={rate}",
                        ))
                elif message.type == WSMsgType.TEXT:
                    update = json.loads(message.data)
                    if update.get("type") == "options":
                        for field in ("collection", "allow_web", "allow_python", "allow_mail"):
                            prefs[field] = update.get(field)
                    elif update.get("type") == "audio_end":
                        async with lock:
                            await session.send_realtime_input(audio_stream_end=True)

        async def submit_turn(question):
            farewell = is_farewell(question)
            job = runtime.start({**prefs, "question": question}, origin="microphone_transcript")
            if job is None:
                await ws.send_json({"type": "transcript", "text": ""})
                return False
            await ws.send_json({"type": "turn", "id": job, "text": question, "farewell": farewell,
                                "origin": "microphone_transcript"})
            return farewell

        async def receive_events():
            transcript = ""
            dispatched = False
            while not ws.closed:
                received = False
                async for message in session.receive():
                    received = True
                    content = message.server_content
                    if content and content.input_transcription:
                        transcription = content.input_transcription
                        if transcription.text:
                            transcript = (transcript + transcription.text)[-3800:]
                            await ws.send_json({"type": "transcript", "text": transcript.strip()})
                        question = transcript.strip()
                        if transcription.finished is True and not dispatched and question:
                            if await submit_turn(question):
                                return
                            dispatched = True
                    cancellation = message.tool_call_cancellation
                    if cancellation and not dispatched:
                        await ws.send_json({"type": "interrupted"})
                    if message.tool_call:
                        for call in message.tool_call.function_calls or ():
                            if call.name == "handle_spoken_turn":
                                await acknowledge(call)
                    if content and content.interrupted and not dispatched:
                        await ws.send_json({"type": "interrupted"})
                    if content and content.turn_complete:
                        if not dispatched and transcript.strip() and await submit_turn(transcript.strip()):
                            return
                        transcript = ""
                        dispatched = False
                if not received:
                    return

        tasks = {asyncio.create_task(send_audio()), asyncio.create_task(receive_events())}
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
