"""Construct the nearest-first prerequisite subgraph for each public capability."""
from collections import deque


def learning_path(target, by_id, prerequisites):
    depths = {target: 0}
    queue = deque([target])
    while queue:
        current = queue.popleft()
        for prior in prerequisites.get(current, []):
            pid = prior['id']
            if pid not in depths:
                depths[pid] = depths[current] + 1
                queue.append(pid)

    truncated = len(depths) > 200
    visible = {cid: depth for cid, depth in depths.items() if not truncated or depth <= 3}
    nodes = [{'id': cid, 'statement': by_id[cid]['statement'], 'depth': depth}
             for cid, depth in visible.items()]
    edges = []
    for cid in visible:
        for prior in prerequisites.get(cid, []):
            if prior['id'] in visible:
                edges.append({'from': prior['id'], 'to': cid, 'strength': prior['strength'],
                              'textbookOrder': prior.get('textbookOrder')})
    return {'target': target, 'total': len(depths), 'truncated': truncated, 'nodes': nodes, 'edges': edges}
