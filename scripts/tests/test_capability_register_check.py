import unittest

from scripts.verify_capability_register import check


class RegisterCheckTests(unittest.TestCase):
    def test_detects_missing_versions_duplicates_and_claims(self):
        catalogue = [{'id': 'engine.a', 'version': '1.0', 'source': 'a.py', 'assumptions': [], 'limitations': []}]
        register = [dict(catalogue[0], status='UNKNOWN', field_vendor_customer_validation='NOT_MEASURED')]
        self.assertEqual(check(register, catalogue), [])
        self.assertTrue(check([], catalogue))
        self.assertTrue(check([register[0], register[0]], catalogue))
        self.assertTrue(check([dict(register[0], version='2.0')], catalogue))
        self.assertTrue(check([dict(register[0], assumptions=['unreviewed'])], catalogue))
        self.assertTrue(check([dict(register[0], field_vendor_customer_validation='PASS')], catalogue))


if __name__ == '__main__':
    unittest.main()
