"""Read-only checks on the connector's exported inspect response, not a DRC."""
from collections import Counter
import math


def compare(data, result, layers, point, scale):
    errors = []
    expected = {f['ref']: f for f in data['footprints']}
    actual = {c['ref']: c for c in result['components']}
    if len(actual) != len(result['components']) or set(expected) != set(actual):
        errors.append('Reference set or multiplicity mismatch')
    if result['copperLayers'] != sum(l.endswith('.Cu') for l in data['layers']):
        errors.append('Copper layer count mismatch')
    for ref in expected.keys() & actual.keys():
        f, c = expected[ref], actual[ref]
        if c['uniqueId'] != f['uuid'] or c['layer'] != layers[f['layer']]:
            errors.append(ref + ': UUID or side mismatch')
        pads = list(c['pads'])
        for p in f['pads']:
            if not any(l.endswith('.Cu') for l in p['layers']):
                continue
            # Match repeated numbers (USB shields, mechanical holes) one-to-one.
            candidates = [(math.dist(point(p['pos']), [q['x'], q['y']]), i)
                          for i, q in enumerate(pads) if str(q['num']) == p['num']]
            distance, index = min(candidates, default=(math.inf, -1))
            if distance > .005 * scale or (pads.pop(index)['net'] or '') != p['net']:
                errors.append(f"{ref}.{p['num']}: missing, moved or wrong net")
        if pads:
            errors.append(ref + ': unmatched pads')
    pours = Counter((layers[l], z['net']) for z in data['zones'] if not z['keepout'] for l in z['layers'])
    if 'pours' not in result or Counter((z['layer'], z['net']) for z in result['pours']) != pours:
        errors.append('Missing pour readback or layer/net mismatch')
    if len(result['vias']) != len(data['vias']):
        errors.append('Via count mismatch')
    return sorted(errors)
