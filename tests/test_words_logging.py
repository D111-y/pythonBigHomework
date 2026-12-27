"""分词器终端输出过滤回归：只保留词典构建完成行，不影响其他警告与错误日志。"""
from io import StringIO
import logging
import unittest
import warnings

from dashboard.services.words import _JiebaInitLogFilter, get_jieba


class JiebaLogFilterTests(unittest.TestCase):
    def test_only_noisy_init_lines_are_filtered(self):
        stream = StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("jieba.filter-test")
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
        logger.addFilter(_JiebaInitLogFilter())
        self.addCleanup(logger.removeHandler, handler)
        self.addCleanup(logger.removeFilter, logger.filters[-1])

        logger.debug("Building prefix dict from the default dictionary ...")
        logger.debug("Loading model from cache C:/Temp/jieba.cache")
        logger.debug("Loading model cost 0.491 seconds.")
        logger.debug("Prefix dict has been built successfully.")
        logger.error("Dump cache file failed.")

        output = stream.getvalue()
        self.assertNotIn("Building prefix dict", output)
        self.assertNotIn("Loading model from cache", output)
        self.assertNotIn("Loading model cost", output)
        self.assertIn("Prefix dict has been built successfully.", output)
        self.assertIn("Dump cache file failed.", output)

    def test_import_scoped_warning_filter_does_not_leak(self):
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            get_jieba()
            warnings.warn("unrelated test warning", UserWarning)
        messages = [str(item.message) for item in captured]
        self.assertIn("unrelated test warning", messages)


if __name__ == "__main__":
    unittest.main()
