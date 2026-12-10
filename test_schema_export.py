"""The checked-in SQL schema must match the versioned application migrations."""

import unittest

from export_postgres_schema import DESTINATION, render_schema


class SchemaExportTests(unittest.TestCase):
    def test_checked_in_postgres_schema_is_current(self):
        self.assertEqual(DESTINATION.read_text(encoding="utf-8"), render_schema())


if __name__ == "__main__":
    unittest.main()
