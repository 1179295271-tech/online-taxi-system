import { createSSRApp, h } from "vue";
import { renderToString } from "vue/server-renderer";
import { expect, it } from "vitest";
import CouponList from "./CouponList.vue";

it("renders independent rules and a single selected coupon for the same fare", async () => {
  const base = {
    valid_from: "2026-12-01T00:00:00Z",
    valid_until: "2027-01-01T00:00:00Z",
    min_fare: "8.00",
    per_user_limit: 1,
    remaining_uses: 1,
  };
  const items = [
    {
      ...base,
      name: "通用券",
      code: "ALL",
      promotion_version_id: "6",
      discount_amount: "6.00",
      vehicle_type_id: null,
    },
    {
      ...base,
      name: "快车券",
      code: "CAR",
      promotion_version_id: "4",
      discount_amount: "4.00",
      vehicle_type_id: "1",
      min_fare: "0.00",
    },
  ];
  const markup = await renderToString(
    createSSRApp({
      render: () =>
        h(CouponList, {
          items,
          vehicles: [{ id: "1", name: "模拟快车" }],
          selected: "6",
          disabled: false,
        }),
    }),
  );
  expect(markup.match(/使用说明<\/summary>/g)).toHaveLength(2);
  expect(markup.match(/type="radio"/g)).toHaveLength(2);
  expect(markup.match(/ checked/g)).toHaveLength(1);
  for (const text of [
    "通用券使用说明",
    "快车券使用说明",
    "模拟快车",
    "全部可用车型",
    "无最低车费要求",
    "2026/12/01 08:00:00",
    "每单限用一张",
  ])
    expect(markup).toContain(text);
});
