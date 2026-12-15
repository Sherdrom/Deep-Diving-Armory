"""Strict per-line decoding, including repeated keys and non-standard byte encodings."""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent))
from replay_bench import decode_rows


def strict(items):
    obj=dict(items)
    if len(obj)!=len(items):
        raise ValueError("duplicate key")
    return obj


class Input:
    def __init__(self, data):
        self.data=data

    def read_bytes(self):
        return self.data


class Decode(unittest.TestCase):
    def same(self, raw):
        baseline=[json.loads(line,object_pairs_hook=strict) for line in raw.splitlines()]
        known=json.dumps(baseline,sort_keys=True,allow_nan=True)
        self.assertEqual(known,json.dumps(decode_rows(Input(raw),strict),sort_keys=True,allow_nan=True))

    def test_utf8_and_precision(self):
        self.same('{"a":"舱","b":[{}]}\r\n[]\n{"x":1.2345678901234567,"n":-0.0}\n'.encode())

    def test_fresh_mutable_values_and_file_changes(self):
        doc=Input(b'{"a":{"b":[5]}}\n')
        decode_rows(doc,strict)[0]["a"]["b"][0]=6
        self.assertEqual(decode_rows(doc,strict),[{"a":{"b":[5]}}])
        doc.data=b'{"a":{"b":1,"b":2}}\n'
        with self.assertRaisesRegex(ValueError,"duplicate key"):
            decode_rows(doc,strict)

    def test_hash_and_newline_do_not_separate_keys(self):
        for line in [b'{"a":1,"a":1}', b'{"q":[{"a":2,"\\u0061":3}]}',
                     b'{"a":2,"a":3}\n{"b":1}', b'{"header":"#"}\n{"a":2,"a":2}']:
            with self.subTest(line=line), self.assertRaisesRegex(ValueError,"duplicate key"):
                decode_rows(Input(line+b'\n'),strict)

    def test_bom_and_alternate_encoding(self):
        for codec in ["utf-8-sig","utf-16","utf-32","utf-16-be","utf-32-le"]:
            self.same('{"z":"大"}'.encode(codec)+b'\n')
        self.same(b'{"x":"\xed\xa0\x80"}\n')

    def test_invalid_json_and_truncated_stream(self):
        for raw in (b'',b'{}',b'{}\n{}\n\n',b'{"a":0}\n{}{} \n',b'{"x":"\xff"}\n',b'{\n}\n'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode_rows(Input(raw),strict)

    def test_hook_rechecks_every_object(self):
        seen=[]
        def count(pairs):
            seen.append(tuple(pairs))
            return strict(pairs)
        doc=Input(b'{"a":[{},{}]}\n{"b":0}\n')
        decode_rows(doc,count)
        decode_rows(doc,count)
        self.assertEqual(len(seen),8)


if __name__=="__main__":
    unittest.main()
