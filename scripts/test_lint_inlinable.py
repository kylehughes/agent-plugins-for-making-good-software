"""Unit tests for plugins/swift/skills/writing-swift/scripts/lint_inlinable.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "plugins/swift/skills/writing-swift/scripts/lint_inlinable.py"


def _run_linter(
    paths: list[Path], *, resilient: bool = False, as_json: bool = True
) -> subprocess.CompletedProcess[str]:
    args = [sys.executable, str(SCRIPT)]
    if resilient:
        args.append("--resilient")
    if as_json:
        args.append("--json")
    args.extend(str(p) for p in paths)
    return subprocess.run(args, capture_output=True, text=True, check=False)


class InlinableLinterTests(unittest.TestCase):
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

    def test_clean_source_built_library_passes(self) -> None:
        path = self._write_swift(
            "CleanGeneric.swift",
            """\
public protocol Mapper {
    func transform<T>(_ value: T) -> T
}

public struct RingBuffer<Element> {
    @usableFromInline var storage: [Element?]
    public let capacity: Int

    @inlinable
    public init(capacity: Int) {
        self.capacity = capacity
        self.storage = Array(repeating: nil, count: capacity)
    }

    @inlinable
    public var isEmpty: Bool {
        storage.isEmpty
    }

    @inlinable
    public subscript(index: Int) -> Element? {
        storage[index]
    }

    @inlinable
    public mutating func append(_ element: Element) {
        storage.append(element)
    }
}

@inlinable
public func identity<T>(_ value: T) -> T {
    value
}

@inlinable
public func countAll(_ items: some Collection) -> Int {
    items.count
}

public func nonGenericOpaqueReturn() -> some Equatable {
    42
}

func internalGeneric<T>(_ value: T) -> T {
    value
}
""",
        )
        res = _run_linter([path])
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["violation_count"], 0)

    def test_flags_missing_inlinable_on_generic_apis_and_generic_type_members(self) -> None:
        path = self._write_swift(
            "MissingInlinable.swift",
            """\
public func mapOne<T, U>(_ value: T, _ transform: (T) -> U) -> U {
    transform(value)
}

public func firstElement(_ seq: some Sequence<Int>) -> Int? {
    seq.first { _ in true }
}

public struct Box<Value> {
    public let stored: Value

    public init(_ value: Value) {
        self.stored = value
    }

    public var unwrapped: Value {
        stored
    }

    public subscript(_ ignored: Int) -> Value {
        stored
    }

    public func read() -> Value {
        stored
    }
}

extension Box {
    public func duplicate() -> (Value, Value) {
        (stored, stored)
    }
}
""",
        )
        res = _run_linter([path])
        self.assertEqual(res.returncode, 1)
        data = json.loads(res.stdout)
        self.assertFalse(data["ok"])
        # Expected: mapOne, firstElement, Box.init, Box.unwrapped, Box.subscript, Box.read, Box.duplicate (7; stored skipped!)
        self.assertEqual(data["violation_count"], 7)
        self.assertTrue(all(v["rule"] == "missing-inlinable" for v in data["violations"]))

        # In --resilient mode, missing-@inlinable warnings are suppressed
        res_resilient = _run_linter([path], resilient=True)
        self.assertEqual(res_resilient.returncode, 0, res_resilient.stdout)
        self.assertTrue(json.loads(res_resilient.stdout)["ok"])

    def test_flags_redundant_and_invalid_usable_from_inline_even_in_resilient_mode(self) -> None:
        path = self._write_swift(
            "BadAttributes.swift",
            """\
public struct Container<T> {
    @inlinable
    @usableFromInline
    func redundantHelper() {}

    @usableFromInline
    private var secretCount = 0

    @usableFromInline
    fileprivate func localHelper() {}
}
""",
        )
        res_default = _run_linter([path], resilient=False)
        self.assertEqual(res_default.returncode, 1)
        data_default = json.loads(res_default.stdout)
        rules_default = [v["rule"] for v in data_default["violations"]]
        self.assertEqual(
            rules_default,
            [
                "redundant-usable-from-inline",
                "invalid-usable-from-inline-access",
                "invalid-usable-from-inline-access",
            ],
        )

        # Resilient mode STILL catches invalid/redundant attribute combinations
        res_resilient = _run_linter([path], resilient=True)
        self.assertEqual(res_resilient.returncode, 1)
        data_resilient = json.loads(res_resilient.stdout)
        self.assertEqual(data_resilient["violation_count"], 3)
        self.assertEqual(
            [v["rule"] for v in data_resilient["violations"]],
            rules_default,
        )

    def test_plain_text_output_on_directory(self) -> None:
        self._write_swift(
            "Sources/Generic.swift",
            """\
public func wrap<T>(_ x: T) -> [T] { [x] }
""",
        )
        res = _run_linter([self.root / "Sources"], as_json=False)
        self.assertEqual(res.returncode, 1)
        self.assertIn("missing-inlinable", res.stdout)

    def test_flags_public_class_func_generic_without_inlinable(self) -> None:
        path = self._write_swift(
            "ClassFactory.swift",
            """\
public class Factory {
    public class func build<U>(_ value: U) -> U { value }
}
""",
        )
        res = _run_linter([path])
        self.assertEqual(res.returncode, 1)
        data = json.loads(res.stdout)
        self.assertEqual(data["violation_count"], 1)
        self.assertEqual(data["violations"][0]["rule"], "missing-inlinable")


if __name__ == "__main__":
    unittest.main()
