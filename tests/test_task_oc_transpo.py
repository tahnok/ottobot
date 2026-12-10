"""Tests for the oc_transpo_alerts scheduled task."""

import httpx
import pytest
import respx

from helpers import ReplyRecorder
from ottobot.channels import TRANSPO_ALERTS
from ottobot.config import BotConfig
from ottobot.context import TaskContext
from ottobot.registry import module_tasks
from ottobot.tasks import oc_transpo as transpo_mod


@pytest.fixture(autouse=True)
def reset_state(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transpo_mod, "_primed", False)
    monkeypatch.setattr(transpo_mod, "_seen", set())


def link(number: int) -> str:
    return f"https://www.octranspo.com/e/{number}"


def feed(*numbers: int, title: str = "Detour") -> httpx.Response:
    items = "".join(
        f"<item><title><![CDATA[{title} {number}]]></title>"
        "<pubDate>Fri, 04 Dec 2026 16:36:00 EST</pubDate>"
        f"<link>{link(number)}</link><guid>{link(number)}</guid></item>"
        for number in numbers
    )
    return httpx.Response(
        200,
        text='<?xml version="1.0" encoding="UTF-8"?>'
        f'<rss version="2.0"><channel><title>t</title>{items}</channel></rss>',
    )


async def poll(
    api: respx.MockRouter, response: httpx.Response | Exception
) -> list[str]:
    """Run the task once against *response* and return what it sent."""
    route = api.get(transpo_mod.RSS_URL)
    if isinstance(response, Exception):
        route.mock(side_effect=response)
    else:
        route.mock(return_value=response)
    reply = ReplyRecorder()
    await transpo_mod.oc_transpo_alerts(TaskContext(_reply=reply, config=BotConfig()))
    return reply.replies


def test_registered_on_the_transpo_channel() -> None:
    (scheduled,) = module_tasks(transpo_mod)
    assert scheduled.channel is TRANSPO_ALERTS


async def test_first_poll_is_silent(api: respx.MockRouter) -> None:
    assert await poll(api, feed(1, 2)) == []


async def test_unchanged_feed_stays_silent(api: respx.MockRouter) -> None:
    # Regression: the backlog used to be rebroadcast on every poll.
    for _ in range(4):
        assert await poll(api, feed(1, 2)) == []


async def test_new_alert_is_announced_exactly_once(api: respx.MockRouter) -> None:
    await poll(api, feed(1, 2))
    sent = await poll(api, feed(3, 1, 2))
    assert sent == [f"Detour 3\n2026-12-04 21:36\n{link(3)}"]
    for _ in range(3):
        assert await poll(api, feed(3, 1, 2)) == []


async def test_alert_that_drops_out_and_returns_is_not_repeated(
    api: respx.MockRouter,
) -> None:
    await poll(api, feed(1, 2))
    assert await poll(api, feed(1)) == []
    assert await poll(api, feed(1, 2)) == []


async def test_alert_after_an_empty_feed_is_announced(api: respx.MockRouter) -> None:
    assert await poll(api, feed()) == []
    assert len(await poll(api, feed(1))) == 1


async def test_long_title_is_clipped(api: respx.MockRouter) -> None:
    await poll(api, feed())
    sent = await poll(api, feed(1, title="x" * 200))
    assert sent[0] == "x" * 137 + "..."
    assert sent[1].endswith(link(1))


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(503),
        httpx.ReadTimeout("timed out"),
        httpx.Response(200, text="<html><body>down for maintenance</body></html>"),
        httpx.Response(200, text=""),
        httpx.Response(200, text='<rss version="2.0"><channel><title>t</ti'),
    ],
    ids=["http-error", "timeout", "html", "empty", "truncated"],
)
async def test_failed_poll_raises_and_leaves_state_alone(
    api: respx.MockRouter, failure: httpx.Response | Exception
) -> None:
    # Failing on startup must not prime as empty and flood the next poll.
    with pytest.raises((httpx.HTTPError, ValueError)):
        await poll(api, failure)
    assert await poll(api, feed(1, 2)) == []

    with pytest.raises((httpx.HTTPError, ValueError)):
        await poll(api, failure)
    assert len(await poll(api, feed(3, 1, 2))) == 1


def trips(*ids: str, title: str = "85 Lees : Cancelled trip") -> httpx.Response:
    """A feed of cancelled trips, numbered by position as the real one is."""
    items = "".join(
        f"<item><title>{title}</title>"
        "<pubDate>Thu, 10 Dec 2026 07:51:00 -0500</pubDate>"
        f"<link>{url}</link><guid>{url}</guid></item>"
        for url in (
            f"https://www.octranspo.com/en/alerts#{trip}-{position}"
            for position, trip in enumerate(ids)
        )
    )
    return httpx.Response(
        200, text=f'<rss version="2.0"><channel>{items}</channel></rss>'
    )


async def test_cancelled_trip_is_not_repeated_when_its_position_shifts(
    api: respx.MockRouter,
) -> None:
    # Regression: ids seen live on 2026-12-10, renumbered as trips came and went.
    first, second, third = "57-0-1796903760", "85-0-1796907060", "98-0-1796908020"
    await poll(api, feed())
    assert len(await poll(api, trips(first, second))) == 2
    assert await poll(api, trips(second)) == []
    assert len(await poll(api, trips(third, second))) == 1


async def test_cancelled_trips_on_one_route_are_each_announced(
    api: respx.MockRouter,
) -> None:
    await poll(api, trips("85-0-1796907060"))
    assert len(await poll(api, trips("85-0-1796907060", "85-0-1796909999"))) == 1


async def test_cancelled_trips_differing_only_by_title_are_both_announced(
    api: respx.MockRouter,
) -> None:
    await poll(api, trips("85-0-1796907060"))
    sent = await poll(api, trips("85-0-1796907060", title="85 Bayshore"))
    assert len(sent) == 1
