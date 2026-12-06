import { describe, expect, it } from "vitest";
import { rankEquipment } from "./equipmentMatch";

const registry = [
  { tag: "11A-MOV-601", name: "Tank 601 inlet valve", aliases: "t601 inlet mov motorised valve actuator" },
  { tag: "11A-MOV-602", name: "Tank 601 outlet valve", aliases: "t601 outlet mov motorised valve actuator" },
  { tag: "11-MOV-501", name: "Tank 501 inlet valve", aliases: "t501 inlet mov motorised valve actuator" },
  { tag: "11A-LT-601", name: "Tank 601 level transmitter", aliases: "t601 level gauge lt" },
  { tag: "1-P-101B", name: "Booster pump B", aliases: "booster pump b p102" },
  { tag: "21B-P-401A", name: "Line 4 main pump A (pump 401A)", aliases: "line 4 pump a line4 pump a pump 401 main pump line 4 p401" },
  { tag: "21B-P-401B", name: "Line 4 main pump B (pump 402)", aliases: "line 4 pump b line4 pump b pump 402 main pump line 4 p402" },
  { tag: "21B-LOP-401A", name: "Line 4 pump A lube oil pumps panel", aliases: "lop panel line 4 lube oil pumps lop pump 401 panel 4" },
  { tag: "21B-VFD-401A", name: "Line 4 pump A variable speed drive", aliases: "line 4 pump a vfd drive panel 4 p401 vfd" },
];

const first = (query: string) => rankEquipment(registry, query)[0]?.tag;

describe("equipment matching", () => {
  it("matches plain descriptions, short forms and tags the way the server does", () => {
    expect(first("tank 601 inlet valve")).toBe("11A-MOV-601");
    expect(first("T601 inlet")).toBe("11A-MOV-601");
    expect(first("tank 601 outlet")).toBe("11A-MOV-602");
    expect(first("mov 501")).toBe("11-MOV-501");
    expect(first("11-mov-501")).toBe("11-MOV-501");
    expect(first("tank 601 level")).toBe("11A-LT-601");
    expect(first("booster pump b")).toBe("1-P-101B");
  });

  it("finds the pump itself, not its panel or drive, and tells pump A from pump B", () => {
    expect(first("line 4 pump a")).toBe("21B-P-401A");
    expect(first("line 4 pump b")).toBe("21B-P-401B");
    expect(first("pump 401")).toBe("21B-P-401A");
    expect(first("line 4 pump a lop panel")).toBe("21B-LOP-401A");
    expect(first("pump a vfd")).toBe("21B-VFD-401A");
  });

  it("does not offer a match on one shared word", () => {
    expect(rankEquipment(registry, "offline drain line near the jetty")).toEqual([]);
    expect(first("line 4")).toBe("21B-P-401A"); // a matching number is enough
  });

  it("returns nothing for unrelated or empty text", () => {
    expect(rankEquipment(registry, "the")).toEqual([]);
    expect(rankEquipment(registry, "compressor 9")).toEqual([]);
  });
});
