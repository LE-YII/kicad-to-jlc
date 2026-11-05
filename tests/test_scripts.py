import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import bind_metadata as binding
import catalog_serial as catalog


def source(rows):
    return '\n'.join(json.dumps({'type': t, 'id': i})+'||'+json.dumps(b)+'|'
                     for (t, i), b in rows.items())


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.rows = {
            ('COMPONENT', 'c'): {'x': 1, 'y': 2, 'layerId': 2, 'angle': 90,
                'attrs': {'Reference': 'R1', 'Name': '10k', 'Value': '10k', 'Unique ID': 'id', 'Footprint': 'original'}},
            ('PAD_NET', 'p'): {'netName': 'GND'},
            ('POUR', 'z'): {'path': [0, 0, 'L', 10, 10], 'netName': 'GND'},
        }
        self.matches = [{'ref': 'R1', 'verified': True,
                         'metadata': {'Supplier': 'LCSC', 'Supplier Part': 'C0000'}}]

    def test_metadata_can_change_without_altering_footprint_or_pour(self):
        before = source(self.rows)
        plan = binding.plan_bindings(before, self.matches)
        self.assertEqual(plan[0]['patch']['otherProperty']['Footprint'], 'original')
        after = copy.deepcopy(self.rows)
        after['COMPONENT', 'c']['attrs'].update(self.matches[0]['metadata'])
        binding.audit(before, source(after), plan)

    def test_audit_rejects_pour_network_or_component_motion(self):
        before = source(self.rows)
        plan = binding.plan_bindings(before, self.matches)
        for key, field, value in [(('POUR', 'z'), 'path', [1, 2]),
                                  (('PAD_NET', 'p'), 'netName', 'VIN'),
                                  (('COMPONENT', 'c'), 'x', 5)]:
            with self.subTest(key=key):
                after = copy.deepcopy(self.rows)
                after['COMPONENT', 'c']['attrs'].update(self.matches[0]['metadata'])
                after[key][field] = value
                with self.assertRaises(RuntimeError):
                    binding.audit(before, source(after), plan)

    def test_unverified_matches_and_footprint_replacement_are_rejected(self):
        for match in [{'ref': 'R1', 'verified': False, 'metadata': {'Supplier': 'LCSC'}},
                      {'ref': 'R1', 'verified': True, 'metadata': {'Footprint': 'replacement'}}]:
            with self.assertRaises(ValueError):
                binding.plan_bindings(source(self.rows), [match])


class CatalogTests(unittest.TestCase):
    def test_wait_is_measured_from_completion_and_success_is_cached(self):
        now, calls = [100.0], []

        def run(args, **kwargs):
            calls.append(now[0])
            now[0] += 2  # Request runtime must not count toward the idle interval.
            return type('Process', (), {'returncode': 0, 'stdout': '{"ok":true,"result":{}}'})()

        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            with patch.object(catalog.time, 'time', side_effect=lambda: now[0]), \
                 patch.object(catalog.time, 'sleep', side_effect=lambda delay: now.__setitem__(0, now[0]+delay)), \
                 patch.object(catalog.subprocess, 'run', side_effect=run):
                catalog.query('easyeda', ['lib', 'search', 'A'], cache, ['--window', 'test'])
                catalog.query('easyeda', ['lib', 'search', 'B'], cache, ['--window', 'test'])
                catalog.query('easyeda', ['lib', 'search', 'A'], cache, ['--window', 'test'])
            self.assertEqual(calls, [100.0, 108.0])
            self.assertFalse((cache/'query.lock').exists())

    def test_second_process_cannot_query_or_remove_existing_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            (cache/'query.lock').write_text('another process')
            with patch.object(catalog.subprocess, 'run') as run:
                with self.assertRaises(FileExistsError):
                    catalog.query('easyeda', ['lib', 'search', 'A'], cache, ['--window', 'test'])
                run.assert_not_called()
            self.assertTrue((cache/'query.lock').exists())


if __name__ == '__main__':
    unittest.main()
