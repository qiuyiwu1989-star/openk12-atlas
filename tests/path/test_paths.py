import sys
import unittest
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/atlas'))
from learning_paths import learning_path


def graph(ids, pairs):
    by_id = {i: {'statement': i} for i in ids}
    prior = defaultdict(list)
    for source, target in pairs:
        prior[target].append({'id': source, 'strength': 'soft', 'textbookOrder': '印证'})
    return learning_path('root', by_id, prior)


class LearningPathTest(unittest.TestCase):
    def test_nearest_first_path_without_successors(self):
        result = graph(['root', 'before', 'shared', 'later'], [
            ('before', 'root'), ('shared', 'before'), ('shared', 'root'), ('root', 'later')])
        self.assertEqual(result['total'], 3)
        self.assertEqual({n['id']: n['depth'] for n in result['nodes']}, {'root': 0, 'before': 1, 'shared': 1})
        self.assertEqual([(r['from'], r['to']) for r in result['edges']],
                         [('before', 'root'), ('shared', 'root'), ('shared', 'before')])
        self.assertEqual(result['edges'][0]['textbookOrder'], '印证')

    def test_limits_and_cycle(self):
        for size in (1, 200, 201):
            ids = ['root'] + [str(n) for n in range(1, size)]
            result = graph(ids, zip(ids[1:], ids))
            self.assertEqual(result['total'], size)
            self.assertEqual(result['truncated'], size > 200)
            self.assertEqual(len(result['nodes']), 4 if size > 200 else size)
            self.assertEqual(len(result['edges']), len(result['nodes']) - 1)
        result = graph(['root', 'a'], [('a', 'root'), ('root', 'a')])
        self.assertEqual(len(result['nodes']), 2)
        self.assertEqual(len(result['edges']), 2)


if __name__ == '__main__':
    unittest.main()
