import unittest
from logging import LoggerAdapter
from unittest.mock import patch

from logzero.jsonlogger import JsonFormatter

from nskit.common.logging import LibraryLoggerFactory, get_library_logger, get_logger


class LoggerTestCase(unittest.TestCase):
    def test_get_logger(self):
        self.assertIsInstance(get_logger("nskit.test"), LoggerAdapter)

    def test_logger_process(self):
        logger = get_logger("nskit.test")
        msg, extra = logger.process("abc", kwargs={"d": 1, "e": 2})
        self.assertEqual(msg, "abc")
        self.assertEqual(set(extra.keys()), {"exc_info", "extra"})
        self.assertEqual(extra["extra"]["extra"], {"d": 1, "e": 2})

    def test_logger_json(self):
        logger = get_logger("nskit.test", config={"json_format": True})
        self.assertIsInstance(logger.logger.handlers[0].formatter, JsonFormatter)

    def test_logger_not_json(self):
        logger = get_logger("nskit.test", config={"json_format": False})
        self.assertNotIsInstance(logger.logger.handlers[0].formatter, JsonFormatter)

    def test_get_library_logger(self):
        logger = get_library_logger("nskit", "0.0.0", "nskit.test")
        self.assertIsInstance(logger, LoggerAdapter)
        self.assertEqual(logger.extra, {"library": {"name": "nskit", "version": "0.0.0"}})


class LoggerDecoratorTestCase(unittest.TestCase):
    def setUp(self):
        self.logger = get_logger("nskit.test.decorators")

    def test_log_return_logs_and_returns_the_result(self):
        @self.logger.log_return(level="INFO", step="add")
        def add(a, b):
            return a + b

        with patch.object(self.logger, "info") as info:
            self.assertEqual(add(1, 2), 3)
        info.assert_called_once_with(add.__qualname__, result=3, step="add")

    def test_log_inputs_logs_before_calling(self):
        """Inputs are logged before the call, so they are recorded even if the call raises."""
        events = []

        @self.logger.log_inputs("adding", level="WARNING")
        def add(a, b=0):
            events.append("called")
            return a + b

        with patch.object(self.logger, "warning", side_effect=lambda *a, **k: events.append("logged")) as warning:
            self.assertEqual(add(1, b=2), 3)
        warning.assert_called_once_with("adding", inputs=((1,), {"b": 2}))
        self.assertEqual(events, ["logged", "called"])
