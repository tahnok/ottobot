# Debugging Ottobot on the mesh

When the bot "didn't answer", there are three possibilities. It never heard
the message. It answered, but the reply never reached the mesh. Or it
answered and the reply reached the mesh, but the person asking didn't receive
it.

**Honeycomb** shows what the bot itself saw and did: every packet it heard,
every dispatch and command, and every send. It settles the first possibility.
For the other two it only shows whether a repeater near the bot picked the
reply up, not how far the reply got after that.

## How packets travel

Every packet is identified by a hash of its payload:
`SHA-256(payload_type byte + payload)[:8]`, as hex (see
`src/ottobot/packet_hash.py`). The path isn't hashed, so every relayed copy
of a message has the same hash, whichever repeaters it came through. The
firmware uses the same hash to drop duplicate floods.

- The `rx packet` and `dispatch` spans record it as `ottobot.packet_hash`, so
  you can find every copy of a message the bot heard.
- The bot's **own** sends don't carry a hash (the `send` span only has the
  text).
- A resend from the retry in `runner._send_chan_msg` reuses the same timestamp
  and text, so it's the same packet with the same hash.

A flood often runs for 4–6 s. This is why `SEND_SPACING_SECONDS` and
`REPLY_DELAY_SECONDS` in `runner.py` are as long as they are.

Every ottobot packet enters the mesh through one repeater, `309947…`
(`MrAlders0n_R4`). It's usually the last hop in the bot's own `ottobot.path`.
If something the bot sends collides there, nothing gets out.

## Honeycomb

The dataset is `ottobot`, in environment `test`. These spans are the useful
ones:

| Span | Key attributes |
|---|---|
| `rx packet` | `ottobot.packet_hash`, `ottobot.payload_type`, `ottobot.route_type`, `ottobot.path`, `ottobot.hops`, `ottobot.last_hop`, `ottobot.snr`, `ottobot.rssi`, `ottobot.raw` |
| `dispatch` (root) | `ottobot.packet_hash`, `ottobot.channel`, `ottobot.sender_name`, `ottobot.text`, `ottobot.outcome` (`replied`, `not_a_command`, …) |
| `command <name>` | `ottobot.command`, `ottobot.args` |
| `send` | `ottobot.channel_idx`, `ottobot.text`, `ottobot.send_wait_seconds`, `ottobot.attempts`, `ottobot.repeat_heard`, `ottobot.repeat_wait_seconds` |
| `task <name>` (root) | `ottobot.task` |

What the send attributes mean:

- `repeat_heard=true` means the bot's radio heard a repeater re-flood its own
  packet. That only proves the first hop: the bot to `309947`. The repeater's
  rebroadcast can still collide further out, where the bot can't see it. On
  2026-10-14 at 06:06 ET a `!roll` reply had `repeat_heard=true` but was lost,
  because it went out at the same moment as an unrelated mesh-wide flood.
- `attempts=2` means the first copy went unheard and the bot sent it again.

**Check `service.instance.id` before blaming new code.** It changes on every
restart. If a `send` span lacks attributes that a recent change added, the old
build was still running. This happened with the fix in #122: it merged about
25 minutes before it was deployed.

## Worked example: "ottobot didn't answer my !ping"

1. Convert the reported time to UTC. Ottawa is UTC−4 during EDT and UTC−5
   during EST.
2. In Honeycomb, list raw `dispatch` and `send` spans for that window. Find
   the `dispatch` with the user's text and note its `ottobot.packet_hash`,
   `ottobot.outcome` and trace ID.
   - No `dispatch`: the bot never heard it.
   - `outcome` isn't `replied`: it's a dispatch problem (wrong channel, not
     addressed, unknown command).
3. Look at the trace's `send` span: `attempts`, `repeat_heard`, and the
   delay before sending.
   - `repeat_heard=false`: the reply probably never reached the mesh.
   - `repeat_heard=true`: it got at least as far as the first repeater, and
     was lost somewhere between there and the user.

Raw `dispatch` spans for the window also show what else was said on the bot's
channels (sender, text, packet hash), including another bot's replies.
