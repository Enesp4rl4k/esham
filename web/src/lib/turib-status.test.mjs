import test from "node:test";
import assert from "node:assert/strict";
import { withDataStatus } from "./turib-status.ts";

const meta = { label: "TÜRİB endeksleri", asOf: "2026-01-02", status: "fresh", undatedCount: 1 };

test("bölüm durumu data-status satırından gelir", () => {
  const out = withDataStatus({ indices: meta, straits: meta }, [{ id: "turib:indices", status: "stale", as_of: "2026-01-02" }]);
  assert.deepEqual(out.indices, { ...meta, status: "stale" });
  assert.deepEqual(out.straits, meta); // satırı olmayan bölüm olduğu gibi kalır
});

test("data-status yoksa yayındaki damga kalır", () => {
  assert.deepEqual(withDataStatus({ indices: meta }, undefined), { indices: meta });
  assert.equal(withDataStatus(undefined, []), undefined);
});
