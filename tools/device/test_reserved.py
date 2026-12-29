"""Synthetic cross-checks for reserved.sh. Addresses are test vectors only."""

import subprocess
import unittest
from tempfile import NamedTemporaryFile

import libfdt

from reserved import inspect


def fixture(nodes="", table="", memory="<1 0 2 0>", width=2):
    source = f"""/dts-v1/;
    {table}
    / {{
        #address-cells = <2>; #size-cells = <{width}>;
        memory@100000000 {{ device_type = "memory"; reg = {memory}; }};
        reserved-memory {{
            #address-cells = <2>; #size-cells = <{width}>; ranges;
            {nodes}
        }};
    }};
    """
    return subprocess.run(["/tools/bin/dtc", "-I", "dts", "-O", "dtb", "-"],
                          input=source.encode(), capture_output=True, check=True, timeout=5).stdout


def mu_end(blob):
    with NamedTemporaryFile(suffix=".dtb") as dtb:
        dtb.write(blob)
        dtb.flush()
        result = subprocess.run(["./adapter", dtb.name], check=True, capture_output=True, timeout=5)
    return int(result.stdout.split()[2])


class Reserved(unittest.TestCase):
    def test_control_and_reg(self):
        for node, end in [("", 0x2ffffe000),
                          ("cut@1e8000000 {reg=<1 0xe8000000 0 0x200000>;};", 0x1e8000000)]:
            blob = fixture(node)
            self.assertEqual(inspect(blob).main_end(), end)
            self.assertEqual(mu_end(blob), end)

    def test_table_missed_by_mu(self):
        blob = fixture(table="/memreserve/ 0x1e8000000 0x200000;")
        self.assertEqual(inspect(blob).main_end(), 0x1e8000000)
        self.assertEqual(mu_end(blob), 0x2ffffe000)

    def test_spanning_start_missed_by_mu(self):
        blob = fixture("cut@10bf00000 {reg=<1 0xbf00000 0 0x200000>;};")
        with self.assertRaisesRegex(ValueError, "covers main"):
            inspect(blob).main_end()
        self.assertEqual(mu_end(blob), 0x2ffffe000)

    def test_half_open_start_and_table(self):
        safe = fixture(table="/memreserve/ 0x10bf00000 0x100000;")
        self.assertEqual(inspect(safe).main_end(), 0x2ffffe000)
        for start in (0x10bffffff, 0x10c000000):
            with self.assertRaisesRegex(ValueError, "covers main"):
                inspect(fixture(table=f"/memreserve/ {start} 2;")).main_end()

    def test_disabled_and_multiple_ranges(self):
        blob = fixture('''off@10c000000 { status="disabled"; reg=<1 0xc000000 0 1>; };
            pool@200000000 { no-map; reg=<2 0 0 1>, <1 0x80000abc 0 1>; };''',
                       table="/memreserve/ 0x1a0000000 0x2000;")
        self.assertEqual(inspect(blob).main_end(), 0x180000000)

    def test_more_than_eight_ranges(self):
        regs = [f"<2 {i * 4096} 0 4096>" for i in range(8)] + ["<1 0x90000000 0 1>"]
        blob = fixture("pool@200000000 {reg=" + ",".join(regs) + ";};")
        self.assertEqual(inspect(blob).main_end(), 0x190000000)
        self.assertEqual(mu_end(blob), 0x200000000)

    def test_more_than_32_nodes(self):
        later = "".join(f"r@2{i:08x} {{reg=<2 {i} 0 1>;}};" for i in range(32))
        blob = fixture(later + "early@190000000 {reg=<1 0x90000000 0 1>;};")
        self.assertEqual(inspect(blob).main_end(), 0x190000000)
        self.assertEqual(mu_end(blob), 0x200000000)

    def test_dynamic_blocks_verdict(self):
        with self.assertRaisesRegex(ValueError, "dynamic"):
            inspect(fixture("dma {size=<0 0x100000>;};")).main_end()

    def test_size_cells(self):
        blob = fixture("cut@180000000 {reg=<1 0x80000000 4096>;};",
                       memory="<1 0 0xc0000000>", width=1)
        self.assertEqual(inspect(blob).main_end(), 0x180000000)

    def test_invalid_entries(self):
        for node in ["bad { reg=<0 1>; };", "bad { reg=<1 0 0 0>; };",
                     "bad { reg=<0xffffffff 0xfffffff0 0 32>; };",
                     "bad { no-map; reusable; reg=<1 0 0 1>; };", 'bad {status="fail";};']:
            with self.subTest(node=node), self.assertRaises(ValueError):
                inspect(fixture(node))

    def test_bad_table_or_truncated(self):
        valid = fixture()
        bad = bytearray(valid)
        bad[int.from_bytes(valid[16:20], "big")] = 1
        for blob in (bad, valid[:-1], valid + bytes(1), b""):
            with self.assertRaises((ValueError, libfdt.FdtException)):
                inspect(blob)

    def test_reject_inadequate_window(self):
        for mem in ("<1 0 17 0>", "<1 0 2 0>, <1 0 1 0>"):
            with self.assertRaises(ValueError):
                inspect(fixture(memory=mem)).main_end()
        with self.assertRaisesRegex(ValueError, "insufficient"):
            inspect(fixture(table="/memreserve/ 0x11c000000 1;")).main_end()


if __name__ == "__main__":
    unittest.main()
