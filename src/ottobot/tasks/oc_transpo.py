from datetime import timedelta

import feedparser
import httpx

from ottobot import TaskContext, task
from ottobot.channels import TRANSPO_ALERTS
from ottobot.messages import MAX_MESSAGE_LEN, pack_messages

RSS_URL = "https://www.octranspo.com/en/feeds/updates-en/"

_primed: bool = False
# Every alert id announced, or in the feed on the priming run. Never pruned:
# ids are small and few, and an alert that drops out of the feed and comes
# back shouldn't be announced twice.
_seen: set[str] = set()


def generate_alert_messages(entry: dict):
    published = entry["published_parsed"]
    date = f"{published[0]:04}-{published[1]:02}-{published[2]:02} {published[3]:02}:{published[4]:02}"
    link = entry["link"]
    title = entry["title"]

    if len(title) > MAX_MESSAGE_LEN:
        title = title[: MAX_MESSAGE_LEN - 3].strip() + "..."

    return pack_messages([title, date, link], sep="\n")


async def fetch_entries() -> list[dict]:
    """Fetch the feed's entries, raising if it can't be fetched or isn't a feed.

    feedparser is only handed the body: given a URL it makes a blocking
    request, and returns an HTTP error or timeout as an empty feed.
    """
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        response = await client.get(RSS_URL)
        response.raise_for_status()
    feed = feedparser.parse(response.content)
    # An unrecognized document (e.g. an HTML error page) has no version; a
    # parse error with no entries is a truncated feed. Neither means there
    # are no alerts.
    if not feed.get("version") or (feed.bozo and not feed.entries):
        raise ValueError("OC Transpo response is not a readable RSS feed")
    return feed.entries


@task(
    "oc_transpo_alerts",
    interval=timedelta(minutes=10),
    channel=TRANSPO_ALERTS,
    help="Announce new OC Transpo service alerts",
)
async def oc_transpo_alerts(ctx: TaskContext) -> None:
    global _primed

    # A failed fetch just raises: the runner logs a raising task and keeps
    # the schedule going, and the state below is untouched for the next poll.
    entries = await fetch_entries()

    new = [entry for entry in entries if entry["id"] not in _seen]
    _seen.update(entry["id"] for entry in new)

    if not _primed:
        _primed = True
        return

    for entry in new:
        await ctx.reply_many(generate_alert_messages(entry))
