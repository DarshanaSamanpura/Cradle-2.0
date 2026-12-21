# xAI Voice Features (Grok) — a developer's guide

> It doesn't replace xAI's own API docs — it tells you **which
> capability to reach for** and **what actually matters once you build
> against them for real**, so you can go read the right doc with the
> right questions in mind instead of starting cold. Written from
> hands-on experience building a phone agent, a browser-based voice
> assistant, and a one-way spoken-alert feature on top of this stack.

## Where this fits in a Hipo Agent

Voice is an **Interface**-layer concern (see `CLAUDE.md` → "The mental
model" — Role / Brain / Tools / Interface). A voice front-end sits
alongside (or replaces) the SSE chat interface in
`backend/agent/server.py`; it doesn't change the Role or the Brain.

If the agent needs to look things up or take actions mid-call, the
Voice Agent API's function/tool calling (§2.4 below) reaches into the
same **Tools** surface as everything else — `backend/agent/tools.py`.
The tool schemas are the same JSON-Schema-shaped function defs the SDK
already uses; you're not building a second tool system.

If you adopt any of this for a specific agent: record it as an
integration in `AGENT.md §11`, and if there's a hard limit on what the
agent may say or do over a live call (e.g. "never give financial advice
mid-call," "always disclose it's an AI"), that belongs in `AGENT.md
§10` — voice features raise the stakes on compliance limits because
there's no UI affordance to soften a bad answer.

---

## 1. The four APIs, in one paragraph each

xAI ships voice as four separate capabilities. They share infrastructure
(same voice roster, same account/billing) but are genuinely different
tools — picking the wrong one is the most common way to over-build a
feature.

### Voice Agent API (a.k.a. "realtime", speech-to-speech)

A persistent WebSocket (`wss://api.x.ai/v1/realtime`) that takes raw audio
in and gives raw audio back, from a single model — no separate
speech-to-text → LLM → text-to-speech pipeline for you to glue together.
It also does turn-detection (knowing when the caller stopped talking),
barge-in detection (knowing when the caller interrupted the agent), and
function/tool calling, all as first-class primitives of the same
protocol. **This is what you want for anything that's a two-way spoken
conversation** — a phone agent, a voice assistant, a customer-support bot.
Full reference: xAI's Voice Agent API docs.

### Text to Speech (TTS)

A plain unary `POST /v1/tts`: text in, audio bytes out. No conversation,
no state, no WebSocket. **This is what you want for one-way
announcements** — a spoken alert, a scripted greeting rendered outside a
realtime session, an audiobook-style narration. Full reference: xAI's
Text to Speech API docs.

### Speech to Text (STT)

A plain unary `POST /v1/stt` (or a streaming variant): audio in, text
out. **This is what you want when you only need a transcript** and have
no reason to also generate spoken output — e.g. transcribing a voicemail,
indexing a recorded meeting. Full reference: xAI's Speech to Text API
docs. **A common trap:** if you're building a two-way spoken
conversation, you don't need this at all, even though it feels like the
obvious "step one" of a voice pipeline — the Voice Agent API already
does speech-in/speech-out in a single hop, with no separate transcription
stage for you to wire up. Reach for standalone STT only when there's no
spoken reply involved.

### Ephemeral Tokens

A short-lived, scoped token your server mints so a **browser** can open
a realtime WebSocket directly to xAI without the browser ever holding
your real API key. Full reference: xAI's Ephemeral Tokens docs. There
are two legitimate architectures for a browser-based voice feature, and
this is what decides between them:

- **Relay through your server** — the browser talks to your own
  already-authenticated WebSocket endpoint, and your server opens a
  second WebSocket to xAI holding the real API key, pumping events
  through in both directions. One extra network hop, but reuses
  whatever auth your app already has, and no token-minting endpoint to
  build.
- **Direct browser connection** — your server mints an ephemeral token
  and hands it to the browser, which opens the realtime WebSocket to
  xAI itself. Lower latency (no relay hop), but you now need an
  endpoint whose whole job is minting short-lived tokens safely.

Default to relaying unless the extra hop is a measured problem.

---

## 2. How the Voice Agent API actually works

This is the one you'll reach for most often, and the one with the most
non-obvious behavior. The mental model: you open one WebSocket per
conversation, configure it once, then stream audio in both directions
until the conversation ends.

### 2.1 Connect and configure

```
wss://api.x.ai/v1/realtime?model=<model-name>
Authorization: Bearer <XAI_API_KEY>
```

Right after connecting, send exactly one `session.update` (you can send
more later to change config mid-call, but one up front is the normal
case):

```json
{
  "type": "session.update",
  "session": {
    "instructions": "You are a helpful customer support agent.",
    "voice": "eve",
    "audio": {
      "input":  {"format": {"type": "audio/pcmu", "rate": 8000}},
      "output": {"format": {"type": "audio/pcmu", "rate": 8000}}
    },
    "turn_detection": {
      "type": "server_vad",
      "threshold": 0.85,
      "silence_duration_ms": 500,
      "prefix_padding_ms": 333
    },
    "tools": [ /* function-tool schemas, see 2.4 */ ],
    "resumption": {"enabled": true}
  }
}
```

**Pin a specific model version** (e.g. `grok-voice-think-fast-1.0`), not
`grok-voice-latest` — `latest` moves under you with no warning, which is
fine for a demo and a real hazard in production. Bump the pin
deliberately when you want the new behavior, never silently.

**Match your audio transport's native format** in `audio.input`/
`audio.output` if you can. Twilio's Media Streams sends/expects
`audio/pcmu` (mulaw) at 8kHz — configuring the session for exactly that
means caller audio and the model's replies cross the bridge with **zero
resampling in either direction**: an inbound Twilio frame's base64 string
forwards straight into `input_audio_buffer.append`, and an outbound
`response.output_audio.delta`'s base64 string forwards straight into a
Twilio `media` message. A browser mic, by contrast, usually gives you
PCM16 — resample once at the edge (see the Voice Agent API's
"Configuring Audio Format" docs for the conversion snippets) rather
than fighting the format at every frame.

### 2.2 Stream audio

Two directions, both continuous, both fire-and-forget from your side:

- **You → xAI**: `{"type": "input_audio_buffer.append", "audio": "<base64>"}`
  for every inbound audio chunk, as fast as it arrives. Don't batch, don't
  wait for a "turn boundary" — the server's own VAD figures out where
  turns start and end from the continuous stream.
- **xAI → you**: `{"type": "response.output_audio.delta", "delta": "<base64>"}`
  for every chunk of the model's spoken reply. Forward each one to your
  playback destination (a speaker, a Twilio `media` message) as it
  arrives — don't wait for the whole response.

### 2.3 Turn-taking and barge-in — one mechanism, two jobs

`server_vad` does **both** end-of-turn detection (the caller stopped
talking, generate a reply) and barge-in *detection* (the caller started
talking again while the agent's reply was still playing). When it
detects barge-in, the server cancels its own in-progress response on its
own — you don't have to ask.

**What it does *not* do: make the interruption audible.** The server
cancelling generation doesn't un-send audio you've already forwarded to
your playback destination — if you already pushed three seconds of reply
audio to Twilio, Twilio plays all three seconds regardless of what the
server just cancelled. You have to explicitly flush your own playback
buffer the moment you see `input_audio_buffer.speech_started` (the event
that means "the caller just started talking"):

```python
if event_type == "input_audio_buffer.speech_started":
    flush_playback_buffer()  # your transport's "stop whatever's queued right now" call
```

This is an easy gap to leave in by accident: barge-in can work correctly
(heard, understood, answered) while remaining completely inaudible,
because the agent's own voice keeps playing over the caller until
something explicitly flushes it. Find your transport's equivalent of
"stop whatever's queued for playback right now" — Twilio's Media Streams
has a dedicated `clear` message for exactly this; every playback
destination needs some version of it, since none of them get it for
free from `server_vad`.

### 2.4 Function/tool calling

Tools are declared once in `session.update`'s `tools` array, each as a
plain JSON Schema-shaped function definition — a `name`, a
`description`, and `parameters`, the same shape most function-calling
LLM APIs use. The model decides on its own when to call one; you don't
drive that.

The sequencing matters more than it looks like it would, because getting
it wrong causes overlapping audio:

1. `response.function_call_arguments.done` arrives — a tool call the
   model wants to make, with `call_id`, `name`, and JSON `arguments`.
2. If more than one call was requested in the same turn, run them
   **concurrently** (`asyncio.gather`), never sequentially — nothing
   about the protocol requires waiting for one before starting the next.
3. If a call's expected latency is non-trivial (a network fetch, a slow
   query), consider sending a `force_message` filler line first (2.5) so
   the caller hears something rather than silence.
4. Send `conversation.item.create` with a `function_call_output` for
   **every** call the model requested, before sending `response.create`.
   A `response.create` sent before all outputs are in will generate a
   reply that doesn't know about every call's result.
5. Send `response.create` to actually generate the model's next reply.

```json
{
  "type": "conversation.item.create",
  "item": {
    "type": "function_call_output",
    "call_id": "call_abc123",
    "output": "{\"result\": \"...\"}"
  }
}
```

Multi-round tool use (the model calls another tool after seeing the
first result) isn't a special protocol feature — it's just another
ordinary turn. There's no bounded "tool loop" primitive the way some
non-realtime tool-use APIs have one; if you need a safety bound against a
pathological chain of calls, build it into the tools themselves (a query
row limit, a statement timeout), not into the calling protocol.

### 2.5 `force_message` — scripted lines without involving the model

For a greeting, a scripted disclaimer, or a filler line while a slow tool
call runs, `force_message` speaks exact text via TTS **without asking the
model to generate anything**:

```json
{
  "type": "conversation.item.create",
  "item": {
    "type": "force_message",
    "role": "assistant",
    "interruptible": true,
    "content": [{"type": "output_text", "text": "One moment while I check that."}]
  }
}
```

**Never follow it with `response.create`** — the `force_message` *is*
the turn; the server drives its own
`response.created` → `response.output_audio.delta` → `response.done`
lifecycle for it automatically. Sending `response.create` afterward just
generates an unwanted second reply.

### 2.6 Session resumption

`"resumption": {"enabled": true}` in `session.update` opts in on your
side; the server then caches the conversation (transcripts, tool calls,
outputs) keyed by a `conversation_id` you get from the
`conversation.created` event. If your connection drops, reconnect with
`&conversation_id=<id>` appended to the connect URL and the server
replays the cached context — the caller doesn't have to repeat
themselves after a network blip. The cache expires after 30 minutes
idle. Pair this with your own reconnect/backoff logic (e.g. exponential
backoff, capped at a handful of attempts) — resumption alone doesn't
reconnect you, it just makes a reconnect-you-already-did not lose
context.

### 2.7 Transcripts — getting text out of a speech-to-speech session

Because the whole point of this API is that you *don't* need a separate
STT stage, it's easy to assume you have no text visibility into the
call at all. Not true — both directions have a transcript event, they
just aren't symmetric:

| Who | Event | Opt-in required? |
|---|---|---|
| The assistant | `response.output_audio_transcript.done` | No — arrives free alongside `response.output_audio.delta` |
| The caller | `conversation.item.input_audio_transcription.completed` | Yes — set `audio.input.transcription.model = "grok-transcribe"` in `session.update` |

Both carry the text in a `transcript` field. Both also have a streaming
counterpart (`.delta` for the assistant; xAI renames OpenAI's `.delta` to
`.updated` for the caller side, and it carries the *cumulative* text, not
an increment) — for logging purposes you almost always want only the
`.done`/`.completed` variant, one clean line per turn, not a stream of
partial fragments.

If you wire caller/assistant transcripts into a Hipo Agent's memory
fabric, log and remember them the same way any other conversation turn
is handled — see `docs/reference/HIPPODB.md` and the `hippodb.*` logging
convention in `docs/protocols/LOGGING.md`. A voice turn is still a turn.

### 2.8 What you will *not* find: usage or cost data

There is no event, field, or endpoint anywhere in the Voice Agent
API that reports token usage, minutes billed, or cost for a session.
OpenAI's realtime API has a `rate_limits.updated` event for exactly this;
xAI's own compatibility notes explicitly say that event is **"Not
emitted."** If a feature needs to show "this call cost $X" or "you have
N minutes left," that data has to come from somewhere else (your own
duration tracking, or your xAI account dashboard/billing API if one
exists outside the realtime protocol) — don't build a feature that
assumes the realtime session will hand you a number.

---

## 3. Decision guide — which one do I actually need?

| What you're building | Use | Why |
|---|---|---|
| A phone/voice agent that talks back and forth | Voice Agent API | Only this one does turn-taking + barge-in + tool calling as protocol primitives |
| The agent needs to look things up / take actions mid-conversation | Voice Agent API + function tools (2.4) | Tool calling is built into the same session, no separate orchestration layer needed |
| A spoken alert, confirmation, or announcement with no reply expected | Text to Speech | No conversation state to manage; one HTTP call, done |
| Transcribing a pre-recorded file or voicemail | Speech to Text | You only need text out; don't stand up a WebSocket for this |
| A browser client that should talk to xAI directly (not through your server) | Ephemeral Tokens + Voice Agent API | Keeps your real API key server-side while still letting the browser hold the realtime connection |
| You need to know what a call cost | Nothing in this API — see 2.8 | Track duration/usage yourself; there is no billing event to read |

---

## 4. Gotchas checklist (things that bit us)

- **Model pinning.** `grok-voice-latest` is fine for exploration, a real
  hazard in production — pin a version.
- **Barge-in is silent unless you flush playback yourself** (2.3) — this
  is the single easiest thing to miss, because the *detection* half works
  perfectly on its own and looks done.
- **Caller-side transcription needs an explicit opt-in** (2.7) — the
  assistant side looks symmetric but isn't; if you only wire the
  assistant's `.done` event you'll get half a transcript and not notice
  until someone asks where the caller's words went.
- **Don't send `response.create` after a `force_message`** (2.5) — it's
  a full turn on its own.
- **There's no usage/cost event** (2.8) — don't design a feature around
  one existing.
- **Match your audio transport's native format** (2.1) — resampling at
  every frame is wasted CPU and a source of subtle quality loss; almost
  every telephony transport already speaks mulaw/8kHz, which the Voice
  Agent API accepts natively.
- **Multi-round tool use has no built-in bound** — put your safety net
  (row limits, timeouts) in the tool implementation, not in the calling
  protocol.
