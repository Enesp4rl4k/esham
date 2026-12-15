import test from "node:test";
import assert from "node:assert/strict";
import { extraPages, pageCount, pagePath, parsePage, slicePage } from "./paginate.ts";

test("sayfa sayısı ve dilim", () => {
  assert.equal(pageCount(0, 24), 1);
  assert.equal(pageCount(24, 24), 1);
  assert.equal(pageCount(25, 24), 2);
  assert.deepEqual(slicePage([1, 2, 3, 4, 5], 2, 2), [3, 4]);
  assert.deepEqual(slicePage([1, 2, 3], 9, 2), []);
});

test("1. sayfa kök adrestir (mevcut URL değişmez); 2+ /sayfa/<n>", () => {
  assert.equal(pagePath("/arsiv", 1), "/arsiv");
  assert.equal(pagePath("/arsiv", 3), "/arsiv/sayfa/3");
  assert.equal(pagePath("/kategori/bist", 2), "/kategori/bist/sayfa/2");
});

test("statik parametreler 2..N; geçersiz sayfa null", () => {
  assert.deepEqual(extraPages(50, 24), [2, 3]);
  assert.deepEqual(extraPages(10, 24), []);
  assert.equal(parsePage("2", 50, 24), 2);
  assert.equal(parsePage("1", 50, 24), null); // 1. sayfa kök adreste
  assert.equal(parsePage("4", 50, 24), null);
  assert.equal(parsePage("02", 50, 24), null);
  assert.equal(parsePage("x", 50, 24), null);
});
