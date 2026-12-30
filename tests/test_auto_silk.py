import unittest
from scripts.auto_silk import align, candidates, match


class SilkTests(unittest.TestCase):
    def setUp(self):
        self.pads = [dict(num=str(i), pos=[0, y], layers=['F.Cu'])
                     for i, y in enumerate((2.54, -2.54), 1)]
        self.source = [dict(num=str(i), centerX=x, centerY=50)
                       for i, x in enumerate((-100, 100), 1)]

    def test_rotation_and_translation(self):
        r, delta, err = align(self.pads, self.source[::-1])
        self.assertEqual(r, 1)
        self.assertAlmostEqual(delta, 1.27)
        self.assertAlmostEqual(err, 0)

    def test_reject_bad_pads(self):
        for change in [dict(num='1'), dict(num='3'), dict(centerX=150)]:
            with self.assertRaises(ValueError):
                align(self.pads, [self.source[0], dict(self.source[1], **change)])

    def test_reject_partial_graphics(self):
        with self.assertRaisesRegex(ValueError, 'unsupported'):
            match(dict(localPads=self.pads), [('PAD', p) for p in self.source] +
                  [('FILL', dict(layerId=3))])

    def test_ambiguous_catalogue(self):
        props = {'Supplier Part': 'C12'}
        devices = [dict(otherProperty=props, footprintUuid=u) for u in ['x','y']]
        plan = candidates(dict(sha256='abc', footprints=[dict(ref='R1', properties=props)]), devices, {})
        self.assertEqual(plan['components']['R1']['action'], 'keep')
