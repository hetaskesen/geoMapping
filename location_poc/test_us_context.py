import unittest
from .us_context import qualified_lookup


class USContextTests(unittest.TestCase):
    def test_only_explicit_unambiguous_state_context_is_used(self):
        for evidence, expected in [
            ('EIS No. 20260140, Draft, NOAA, WI,\nProposed Green Bay reserve', 'Green Bay, Wisconsin'),
            ('Proposed reserve in Green Bay, Wisconsin.', 'Green Bay, Wisconsin'),
            ('Proposed reserve in Green Bay.', 'Green Bay'),
            ('Project in Wisconsin and Michigan.', 'Green Bay'),
        ]:
            self.assertEqual(qualified_lookup({'mention': 'Green Bay', 'evidence': evidence}), expected)

    def test_explicit_place_qualifiers_are_not_replaced(self):
        self.assertEqual(qualified_lookup({'mention': 'Monona County, Iowa',
            'evidence': 'Burt County, Nebraska and Monona County, Iowa.'}), 'Monona County, Iowa')
        self.assertEqual(qualified_lookup({'mention': 'Green Bay',
            'evidence': 'An agency in Washington discussed the Green Bay project.'}), 'Green Bay')

    def test_named_river_is_not_its_namesake_state(self):
        self.assertEqual(qualified_lookup({'mention': 'Missouri River',
            'evidence': 'Crossing the Missouri River near Decatur, Nebraska.'}), 'Missouri River')

    def test_west_virginia_does_not_also_match_virginia(self):
        self.assertEqual(qualified_lookup({'mention': 'Charleston', 'evidence': 'Charleston in West Virginia.'}), 'Charleston, West Virginia')
