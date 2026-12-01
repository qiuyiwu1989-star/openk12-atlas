"""Exercise migration cases that raw count comparisons cannot distinguish."""
import unittest

from release_candidate import comparable_edge, migration, v2_cap


def capability(statement, deprecated=False, replacement=None):
    return {
        'subject': '数学', 'statement': statement, 'grades': {'from': 3, 'to': 4},
        'standard': {'doc': '义务教育数学课程标准（2022年版）', 'page': 12},
        'status': {'deprecated': deprecated, 'replacedBy': replacement},
    }


class MigrationTest(unittest.TestCase):
    def test_capability_changes_are_independent(self):
        old = {key: v2_cap(record) for key, record in {
            'a': capability('读数'), 'b': capability('口算', True),
            'c': capability('画图', True), 'removed': capability('旧条目'),
        }.items()}
        current = {'a': capability('读出四位数', True, 'b'), 'b': capability('口算'),
                   'c': capability('画图', True), 'new': capability('新条目')}
        changes, _ = migration(old, current, {}, {})
        self.assertEqual(changes['added'], [{'id': 'new'}])
        self.assertEqual(changes['removed'], [{'id': 'removed'}])
        self.assertEqual(changes['revised'], [{'id': 'a', 'fields': ['statement']}])
        self.assertEqual(changes['newlyDeprecated'], ['a'])
        self.assertEqual(changes['reactivated'], ['b'])
        self.assertEqual(changes['deprecatedInventory'], [
            {'id': 'a', 'replacementStatus': '有替代', 'replacedBy': 'b'},
            {'id': 'c', 'replacementStatus': '无替代', 'replacedBy': None},
        ])

    def test_equal_edge_counts_still_report_swapped_endpoints_and_edits(self):
        old_fields = comparable_edge({'strength': 'soft', 'type': 'concept', 'reason': '先理解'}, True)
        same = comparable_edge({'strength': 'soft', 'kind': 'concept', 'reason': '先理解'}, False)
        old = {('a', 'b'): old_fields, ('a', 'c'): old_fields}
        new = {('b', 'a'): same, ('a', 'c'): {**same, 'strength': 'hard'}}
        _, changed = migration({}, {}, old, new)
        self.assertEqual(changed, {
            'added': [{'from': 'b', 'to': 'a'}], 'removed': [{'from': 'a', 'to': 'b'}],
            'revised': [{'from': 'a', 'to': 'c', 'fields': ['strength']}],
        })

    def test_replacement_must_point_to_a_live_record(self):
        for other in ({}, {'b': capability('归档', True)}):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError, '无效替代'):
                migration({}, {'a': capability('旧说法', True, 'b'), **other}, {}, {})


if __name__ == '__main__':
    unittest.main()
