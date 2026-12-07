import unittest

from ethiroli_engine.registry import ERROR_CODES, load_contract
from ethiroli_engine.server import REGISTRY


class TestProtocolContract(unittest.TestCase):
    def test_error_codes_match_contract(self) -> None:
        contract = load_contract()
        self.assertEqual(set(contract["error_codes"]), set(ERROR_CODES))

    def test_registered_methods_exist_in_contract(self) -> None:
        contract = load_contract()
        contract_methods = {m["name"] for m in contract["methods"]}
        for name in REGISTRY.names():
            self.assertIn(name, contract_methods, f"Method {name!r} missing from contract/protocol.json")


if __name__ == "__main__":
    unittest.main()
