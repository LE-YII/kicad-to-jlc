import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import importlib.util

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from readback import compare


class MigrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cfg = root / 'migration.json'
        cfg.write_text(json.dumps(dict(output='out', baseline='base.json')))
        (root / 'base.json').write_text('{}')
        spec = importlib.util.spec_from_file_location('driver', SCRIPTS / 'native_driver.py')
        self.d = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, KICAD_JLC_CONFIG=str(cfg)):
            spec.loader.exec_module(self.d)
        self.d.DATA.update(schema=2, layers=['F.Cu','B.Cu','In1.Cu','In2.Cu'], footprints=[], vias=[],
            zones=[dict(id='z', net='VIN', layers=['In2.Cu'], polygons=[[[0,0],[1,0],[1,1]]],
                        holes=[[]], keepout=False, priority=0, fillMode='0')],
            tracks=[dict(type='PCB_TRACK', id='t', net='VIN', layer='F.Cu', start=[0,0],end=[1,0],width=.2)],
            drawings=[dict(shape='0', layer='Edge.Cuts', start=[x,y], end=[u,v], width=.1)
                      for x,y,u,v in [(0,0,1,0),(1,0,1,1),(1,1,0,0)]])

    def test_pour_and_track(self):
        self.assertEqual(self.d.preflight(),4)
        outline,line,pour = self.d.board_objects()
        self.assertEqual((outline['layer'],line['kind'],pour['layer'],pour['net']),(11,'line',16,'VIN'))
        self.assertLess(pour['paths'][0][-3],0)
        self.assertEqual(self.d.graphics(dict(self.d.DATA['drawings'][0],layer='F.Silkscreen'))[0]['kind'],'polyline')

    def test_legacy_or_complex_zones_stop(self):
        self.d.DATA['schema']=1
        with self.assertRaises(RuntimeError):self.d.preflight()
        self.d.DATA['schema']=2
        self.d.DATA['zones'][0]['holes']=[[[[1,2]]]]
        with self.assertRaises(RuntimeError):self.d.preflight()

    def test_conflicting_nets_stop(self):
        self.d.DATA['footprints']=[dict(ref='J1',pads=[dict(num='1',net=n) for n in ('VIN','GND')])]
        with self.assertRaises(RuntimeError):self.d.preflight()

    def test_no_blind_retry(self):
        state=dict(projectUuid='a',documentUuid='b',placedBatches=[0])
        with patch.object(self.d,'redraw',return_value={'created':[]}) as action:
            for _ in range(2):
                with self.assertRaises(RuntimeError):self.d.batch('draw',state,[{}],4,0)
            self.assertEqual(action.call_count,1)

    def test_missing_or_wrong_pour(self):
        r=dict(components=[],copperLayers=4,vias=[],pours=[dict(layer=16,net='VIN')])
        check=lambda:compare(self.d.DATA,r,self.d.L,self.d.point,self.d.MM)
        self.assertEqual(check(),[])
        r['pours'][0]['net']='GND'
        self.assertTrue(check())
        del r['pours']
        self.assertTrue(check())
