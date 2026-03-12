import unittest

from src.integration.smart_send import MentionEvent, SmartSendEngine
from src.integration.telegram_commands import is_whoami_command, parse_delay_command


def _event(*, event_id: str, created_ts: float, text: str = "hello") -> MentionEvent:
    return MentionEvent(
        event_id=event_id,
        dedupe_key="crm.lead:12:7",
        receiver_id="123456",
        text=text,
        source_url="https://odoo.test/web#id=12&model=crm.lead&view_type=form",
        created_ts=created_ts,
    )


class SmartSendTests(unittest.TestCase):
    def test_first_event_sends_immediately(self) -> None:
        engine = SmartSendEngine(
            default_delay_minutes=5,
            min_delay_minutes=1,
            max_delay_minutes=30,
        )
        action = engine.on_event(_event(event_id="1", created_ts=1000))
        self.assertIsNotNone(action)
        self.assertEqual(action.reason, "immediate")
        self.assertEqual(action.event_ids, ["1"])

    def test_repeated_events_are_debounced_then_flushed(self) -> None:
        engine = SmartSendEngine(
            default_delay_minutes=5,
            min_delay_minutes=1,
            max_delay_minutes=30,
        )
        first = engine.on_event(_event(event_id="1", created_ts=1000, text="a"))
        self.assertIsNotNone(first)

        second = engine.on_event(_event(event_id="2", created_ts=1010, text="b"))
        self.assertIsNone(second)
        self.assertEqual(engine.flush_due(1200), [])

        due = engine.flush_due(1301)
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0].reason, "debounced_digest")
        self.assertEqual(due[0].event_ids, ["2"])

    def test_duplicate_event_ignored_within_window(self) -> None:
        engine = SmartSendEngine(
            default_delay_minutes=1,
            min_delay_minutes=1,
            max_delay_minutes=30,
            duplicate_window_seconds=60,
        )
        first = engine.on_event(_event(event_id="1", created_ts=1000, text="same"))
        self.assertIsNotNone(first)
        duplicate = engine.on_event(_event(event_id="2", created_ts=1030, text="same"))
        self.assertIsNone(duplicate)

    def test_delay_command_parsing(self) -> None:
        parsed = parse_delay_command("/delay 8")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.minutes, 8)

    def test_delay_command_bad_syntax_raises(self) -> None:
        with self.assertRaisesRegex(ValueError, "Usage: /delay <minutes>"):
            parse_delay_command("/delay soon")

    def test_whoami_command_recognition(self) -> None:
        self.assertTrue(is_whoami_command("/whoami"))
        self.assertTrue(is_whoami_command("/whoami@cheap_messaging_service_bot"))
        self.assertFalse(is_whoami_command("/delay 5"))


if __name__ == "__main__":
    unittest.main()
