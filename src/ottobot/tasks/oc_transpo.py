import logging
import traceback
from datetime import timedelta

import feedparser

from ottobot import TaskContext, task
from ottobot.channels import TRANSPO_ALERTS
from ottobot.messages import MAX_MESSAGE_LEN, pack_messages

logger = logging.getLogger(__name__)

RSS_URL = "https://www.octranspo.com/en/feeds/updates-en/"

_primed: bool = False
_seen: set[str] = set()


def generate_alert_messages(entry: dict):
    published = entry["published_parsed"]
    date = f"{published[0]:04}-{published[1]:02}-{published[2]:02} {published[3]:02}:{published[4]:02}"
    link = entry["link"]
    title = entry["title"]

    if len(title) > MAX_MESSAGE_LEN:
        title = title[: MAX_MESSAGE_LEN - 3].strip() + "..."

    return pack_messages([title, date, link], sep="\n")


@task(
    "oc_transpo_alerts",
    interval=timedelta(minutes=10),
    channel=TRANSPO_ALERTS,
    help="Announce new OC Transpo service alerts",
)
async def oc_transpo_alerts(ctx: TaskContext) -> None:
    global _primed
    global _seen

    try:
        feed = feedparser.parse(RSS_URL)
    except Exception as e:
        logger.error(f"Error while fetching OC Transpo feed: {e}")
        traceback.print_exception(e)
        return

    alerts = [entry for entry in feed["entries"] if entry["id"] not in _seen]

    if not _primed:
        _seen.update(alert["id"] for alert in alerts)
        _primed = True
        return

    messages = []

    for alert in alerts:
        messages += generate_alert_messages(alert)

    await ctx.reply_many(messages)

    _seen.clear()
    _seen.update(alert["id"] for alert in alerts)
