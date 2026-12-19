# Debugging Ottobot on the mesh

When the bot "didn't answer", there are three possibilities. It never heard
the message. It answered, but the reply never reached the mesh. Or it
answered and the reply reached the mesh, but the person asking didn't receive
it. Two tools tell these apart:

- **Honeycomb** shows what the bot itself saw and did: every packet it heard,
  every dispatch and command, and every send.
- **Beacon** (https://analyzer.meshmapper.net/) shows what the rest of the
  mesh heard. It collects packets from observers (MQTT-connected nodes)
  around Ottawa (IATA `YOW`) and beyond.

Checking a message in both and lining them up usually answers the question.

## The packet hash ties the two together

Beacon identifies every packet by a hash of its payload:
`SHA-256(payload_type byte + payload)[:8]`, as hex (see
`src/ottobot/beacon.py`). The path isn't hashed, so every relayed copy of a
message has the same hash, whichever repeaters it came through. The firmware
uses the same hash to drop duplicate floods.

On the Honeycomb side:

- The `rx packet` and `dispatch` spans record it as `ottobot.packet_hash`.
- `!ping` replies include it as a short link: `https://m.tahnok.ca/<hash>`
  redirects to `https://analyzer.meshmapper.net/?hash=<hash>&analyze=1`
  (`deploy/short-links/Caddyfile`).
- The bot's **own** sends don't carry a hash (the `send` span only has the
  text). To find a reply on Beacon, browse the channel's messages around
  that time.

A resend from the retry in `runner._send_chan_msg` reuses the same timestamp
and text. That makes it the same packet with the same hash, so Beacon shows a
retried send as one packet, not two.

## Reading a packet on Beacon

Open `https://m.tahnok.ca/<hash>` in a browser. It goes to the analyzer's
page for that packet, which shows:

- **How many observers heard it.** For the bot's pongs that's typically
  about 18–20. **If Beacon has no record of a packet the bot sent, nobody
  heard it.** It was lost on the air, almost always by colliding at the
  bot's repeater.
- **How long the flood ran**, from first to last hearing (often 4–6 s). This
  is why `SEND_SPACING_SECONDS` and `REPLY_DELAY_SECONDS` in `runner.py` are
  as long as they are.
- **Each hearing**, with the observer, time, hop count, RSSI/SNR and the
  route, with path hashes resolved to named repeaters.
- **The decrypted sender and text**, for channels Beacon has the key for
  (`#bots` and `#testing`, not `#ottobot-testing` or `#ott-alerts`).

Every ottobot packet enters the mesh through one repeater, `309947…`
(`MrAlders0n_R4`). It's the first hop in every observation of the bot's
packets and the last hop in the bot's own `ottobot.path`. If something the
bot sends collides there, nothing gets out.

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
  rebroadcast can still collide further out, so check Beacon. On 2026-10-14
  at 06:06 ET a `!roll` reply had `repeat_heard=true` but no observer heard
  it, because it went out at the same moment as an unrelated mesh-wide flood.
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
   - No `dispatch`: the bot never heard it. Look the message up on Beacon
     and check the observations' paths to see whether it reached a repeater
     near the bot.
   - `outcome` isn't `replied`: it's a dispatch problem (wrong channel, not
     addressed, unknown command).
3. Look at the trace's `send` span: `attempts`, `repeat_heard`, and the
   delay before sending.
4. On Beacon, browse the channel's messages around that time and look for an
   `ottobot` message. If there isn't one, the reply never reached the mesh. If
   there is one, compare how many observers heard it with the ping. When the reply
   reached the mesh but not the user, the problem is the route back to them,
   not the bot.

For `#bots` and `#testing`, Honeycomb alone often answers step 4: the bot
hears its own channels, so raw `dispatch` spans for the window (sender, text,
packet hash) show what else was said there, including another bot's replies.
