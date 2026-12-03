from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone, tzinfo

from app_support.local_time import when_words

PACIFIC = timezone(timedelta(hours=-8))
NOW = datetime(2026, 11, 14, 19, 30, tzinfo=PACIFIC)


class _ClocksGoForwardInSummer(tzinfo):
    def utcoffset(self, moment):
        return timedelta(hours=-7 if 4 <= moment.month <= 10 else -8)

    def dst(self, moment):
        return self.utcoffset(moment) + timedelta(hours=8)


def test_a_moment_today_reads_today_in_local_time():
    made = datetime(2026, 11, 15, 2, 5, 9, tzinfo=UTC)
    assert when_words(made, NOW, PACIFIC) == "Today 2026/11/14 18:05"


def test_a_moment_yesterday_reads_yesterday():
    assert when_words(datetime(2026, 11, 13, 23, 59, 59, tzinfo=PACIFIC), NOW, PACIFIC) == (
        "Yesterday 2026/11/13 23:59")


def test_an_older_moment_reads_its_day_of_the_week():
    assert when_words(datetime(2026, 11, 12, 8, 0, tzinfo=PACIFIC), NOW, PACIFIC) == "Thu 2026/11/12 08:00"


def test_a_stored_stamp_without_a_zone_is_utc():
    assert when_words("2026-11-15 02:05:09", NOW, PACIFIC) == "Today 2026/11/14 18:05"


def test_a_stored_stamp_with_a_zone_keeps_it():
    assert when_words("2026-11-12T16:00:00+00:00", NOW, PACIFIC) == "Thu 2026/11/12 08:00"


def test_a_date_alone_reads_without_a_clock():
    assert when_words("2026-11-13", NOW, PACIFIC) == "Yesterday 2026/11/13"
    assert when_words(date(2026, 11, 10), NOW, PACIFIC) == "Tue 2026/11/10"


def test_month_and_day_keep_their_leading_zero():
    assert when_words("2026-01-03", NOW, PACIFIC) == "Sat 2026/01/03"


def test_a_stamp_that_is_no_time_reads_as_it_was_stored():
    assert when_words("last spring", NOW, PACIFIC) == "last spring"
    assert when_words("", NOW, PACIFIC) == ""


def test_each_moment_takes_its_own_seasons_offset_in_a_zone_that_changes_its_clocks():
    summer_noon = datetime(2026, 7, 1, 19, 0, tzinfo=UTC)
    assert when_words(summer_noon, NOW, _ClocksGoForwardInSummer()) == "Wed 2026/07/01 12:00"


def test_without_a_zone_the_computers_own_is_used():
    made = datetime(2026, 7, 1, 19, 0, tzinfo=UTC)
    assert when_words(made, NOW).endswith(f"{made.astimezone():%Y/%m/%d %H:%M}")


def test_now_defaults_to_the_computers_clock():
    assert when_words(datetime.now().astimezone()).startswith("Today ")
