export interface RideCity {
  name: string;
  province?: string;
  longitude: number;
  latitude: number;
}

export function matchCities(cities: RideCity[], input: string) {
  const query = input.replace(/\s+/g, "");
  return cities
    .filter(({ name, province = "" }) => {
      const shortProvince = province.replace(
        /(?:壮族自治区|回族自治区|维吾尔自治区|自治区|特别行政区|省|市)$/,
        "",
      );
      return [name, province, province + name, shortProvince + name].some(
        (label) => label.includes(query),
      );
    })
    .sort((a, b) => a.name.localeCompare(b.name, "zh-CN"));
}
