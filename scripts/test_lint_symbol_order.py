"""Unit tests for plugins/swift/skills/ordering-symbols/scripts/lint_symbol_order.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "plugins/swift/skills/ordering-symbols/scripts/lint_symbol_order.py"


def _run_linter(paths: list[Path], as_json: bool = True) -> subprocess.CompletedProcess[str]:
    args = [sys.executable, str(SCRIPT), *(str(p) for p in paths)]
    if as_json:
        args.append("--json")
    return subprocess.run(args, capture_output=True, text=True, check=False)


class SymbolOrderLinterTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write_swift(self, name: str, content: str) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_script_is_executable(self) -> None:
        self.assertTrue(os.access(SCRIPT, os.X_OK))

    def test_valid_ordered_type_passes(self) -> None:
        path = self._write_swift(
            "Ordered.swift",
            """\
public class Service {
    public static let apiVersion = 2
    private static let internalTag = "svc"

    public let id: String
    private let secret: String

    public private(set) var title: String
    internal var count: Int
    private var cache: [String: Int]

    public init(id: String) {
        self.id = id
        self.secret = ""
        self.title = ""
        self.count = 0
        self.cache = [:]
    }

    open func customize() {}

    public var isReady: Bool {
        true
    }

    public static func makeDefault() -> Service {
        Service(id: "default")
    }

    public func alpha() {}
    public func beta() {}

    package func coordinate() {}

    func helperAlpha() {}
    func helperBeta() {}

    fileprivate func localStep() {}

    private var internalFlag: Bool {
        false
    }

    private func cleanUp() {}
}
""",
        )
        res = _run_linter([path])
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["violation_count"], 0)

    def test_detects_access_level_and_name_order_violations(self) -> None:
        path = self._write_swift(
            "Disordered.swift",
            """\
final class Coordinator {
    private func zPrivate() {}
    public func aPublic() {}

    public func zeta() {}
    public func alpha() {}
}
""",
        )
        res = _run_linter([path])
        self.assertEqual(res.returncode, 1)
        data = json.loads(res.stdout)
        self.assertFalse(data["ok"])
        rules = [v["rule"] for v in data["violations"]]
        self.assertIn("access-order", rules)
        self.assertIn("name-order", rules)

    def test_public_private_set_sorts_by_getter_access(self) -> None:
        valid = self._write_swift(
            "ValidSetter.swift",
            """\
final class Store {
    public var alpha: String = ""
    public private(set) var title: String = ""
    internal var count: Int = 0
    private var token: String = ""
}
""",
        )
        res_ok = _run_linter([valid])
        self.assertEqual(res_ok.returncode, 0, res_ok.stdout)

        invalid = self._write_swift(
            "InvalidSetter.swift",
            """\
final class Store {
    internal var count: Int = 0
    public private(set) var title: String = ""
}
""",
        )
        res_bad = _run_linter([invalid])
        self.assertEqual(res_bad.returncode, 1)
        data = json.loads(res_bad.stdout)
        self.assertEqual(data["violations"][0]["rule"], "access-order")
        self.assertIn("public", data["violations"][0]["message"])

        name_bad = self._write_swift(
            "InvalidSetterName.swift",
            """\
final class Store {
    public private(set) var zeta: String = ""
    public var alpha: String = ""
}
""",
        )
        res_name_bad = _run_linter([name_bad])
        self.assertEqual(res_name_bad.returncode, 1)
        self.assertEqual(json.loads(res_name_bad.stdout)["violations"][0]["rule"], "name-order")

    def test_safe_skips_enum_cases_viewbuilder_body_if_blocks_and_struct_memberwise_init(self) -> None:
        path = self._write_swift(
            "SafeSkips.swift",
            """\
enum Status {
    case zeta
    case alpha
}

struct MemberwiseRecord {
    private var zField: Int
    public var aField: String
}

struct ProfileView {
    @ViewBuilder
    var header: some View {
        EmptyView()
    }

    var body: some View {
        EmptyView()
    }

    #if os(iOS)
    private func zPlatform() {}
    public func aPlatform() {}
    #endif

    // Fake comment: public func aCommented() {}
    func alpha() {
        let _ = "public func zString() {}"
    }

    func beta() {}
}
""",
        )
        res = _run_linter([path])
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        reasons = {item["reason"] for item in data["skipped"]}
        self.assertIn("enum-case", reasons)
        self.assertIn("struct-synthesized-memberwise-init", reasons)
        self.assertIn("view-builder", reasons)
        self.assertIn("swiftui-body", reasons)
        self.assertIn("conditional-compilation", reasons)

    def test_directory_scan_finds_nested_swift_files(self) -> None:
        self._write_swift(
            "Sources/Bad.swift",
            """\
extension String {
    func zebra() {}
    func apple() {}
}
""",
        )
        res = _run_linter([self.root / "Sources"], as_json=False)
        self.assertEqual(res.returncode, 1)
        self.assertIn("name-order", res.stdout)

    def test_class_func_and_class_var_are_not_parsed_as_nested_classes(self) -> None:
        clean = self._write_swift(
            "ClassMembersClean.swift",
            """\
class Factory {
    public class func alpha() {
        let zeta = 1
        let alpha = 2
        _ = (zeta, alpha)
    }

    public class func beta() {}
}
""",
        )
        res_clean = _run_linter([clean])
        self.assertEqual(res_clean.returncode, 0, res_clean.stdout + res_clean.stderr)

        unordered = self._write_swift(
            "ClassMembersBad.swift",
            """\
class Factory {
    public class func zeta() {}
    public class func alpha() {}
}
""",
        )
        res_bad = _run_linter([unordered])
        self.assertEqual(res_bad.returncode, 1)
        data = json.loads(res_bad.stdout)
        self.assertEqual(data["violations"][0]["rule"], "name-order")


if __name__ == "__main__":
    unittest.main()
