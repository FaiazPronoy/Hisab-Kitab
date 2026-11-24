import { test } from "node:test";
import assert from "node:assert/strict";
import { formatMoney, moneyText } from "../lib/money";

test("taka is grouped in lakh and crore, like the printed page", () => {
  assert.equal(formatMoney("418649.25", "BDT").text, "4,18,649.25");
  assert.equal(formatMoney("108005.95", "BDT").text, "1,08,005.95");
  assert.equal(formatMoney("125500000.50", "BDT").text, "12,55,00,000.50");
  assert.equal(formatMoney("999.00", "BDT").text, "999.00");
});

test("other currencies are grouped in thousands", () => {
  assert.equal(formatMoney("418649.25", "GBP").text, "418,649.25");
  assert.equal(formatMoney("1234567.8", "USD").text, "1,234,567.80");
  assert.equal(formatMoney("12", null).text, "12.00");
});

test("a negative amount goes in brackets, the way accountants write it", () => {
  assert.deepEqual(formatMoney("-3265.75", "GBP"), { text: "3,265.75", negative: true });
  assert.equal(moneyText("-3265.75", "GBP"), "(3,265.75)");
  assert.equal(moneyText("-0.00", "GBP"), "0.00");
});

test("no float on the way: a long figure keeps every digit", () => {
  assert.equal(formatMoney("90071992547409.93", "USD").text, "90,071,992,547,409.93");
});

test("text that is not a plain number is shown as it came", () => {
  assert.equal(formatMoney("12.5 kg", "BDT").text, "12.5 kg");
  assert.equal(formatMoney("4,18,649.25", "BDT").text, "4,18,649.25");
});
