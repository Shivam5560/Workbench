import { expect, test } from "vitest"
import { ago, dayWord, fmtBytes, when } from "./when"

const at = (m: number, d: number, h = 0, min = 0) => new Date(2026, m - 1, d, h, min).getTime() / 1000
const now = at(11, 27, 10, 30) // a Friday

test("when/ago/dayWord/fmtBytes", () => {
  expect(when(at(11, 27, 10, 8), now)).toBe("Today 10:08")
  expect(when(at(11, 26, 16, 40), now)).toBe("Yesterday 16:40")
  expect(when(at(11, 23, 14, 20), now)).toBe("Mon 14:20")
  expect(when(at(11, 12, 14, 20), now)).toBe("12 Nov 14:20")
  expect(ago(now - 20, now)).toBe("just now")
  expect(ago(now - 300, now)).toBe("5 min ago")
  expect(ago(now - 7200, now)).toBe("2 h ago")
  expect(ago(at(11, 26, 9), now)).toBe("yesterday")
  expect(ago(at(11, 24, 9), now)).toBe("3 days ago")
  expect(dayWord(at(11, 27, 1), now)).toBe("today")
  expect(dayWord(at(11, 26, 1), now)).toBe("yesterday")
  expect(dayWord(at(11, 22, 1), now)).toBe("Sunday")
  expect(dayWord(at(11, 12, 1), now)).toBe("12 Nov")
  expect(fmtBytes(820 * 1024)).toBe("820 KB")
  expect(fmtBytes(3.4 * 2 ** 20)).toBe("3.4 MB")
  expect(fmtBytes(38 * 2 ** 20)).toBe("38 MB")
})
