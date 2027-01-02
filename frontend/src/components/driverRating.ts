const scoreFormat = new Intl.NumberFormat("zh-CN", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 2,
});

export function driverRating(score?: string | null) {
  return score == null
    ? "暂无评分"
    : scoreFormat.format(Number(score)) + " / 5.0";
}
