import { expect, it } from "vitest";
import { matchCities } from "./citySearch";

const cities = [
  { name: "天津市", province: "天津市", longitude: 117.2, latitude: 39.1 },
  { name: "石家庄市", province: "河北省", longitude: 114.5, latitude: 38.0 },
  { name: "唐山市", province: "河北省", longitude: 118.2, latitude: 39.6 },
];

it("按省名列出所有下属城市，支持简称和省市组合", () => {
  for (const query of ["河北", "河北省"]) {
    expect(matchCities(cities, query)).toEqual([cities[1], cities[2]]);
  }
  for (const query of ["石家庄", "河北省 石家庄", "河北石家庄市"]) {
    expect(matchCities(cities, query)).toEqual([cities[1]]);
  }
  expect(matchCities(cities, "天津")).toEqual([cities[0]]);
  expect(matchCities(cities, "不存在的城市")).toEqual([]);
});
