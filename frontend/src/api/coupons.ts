import { get, post, type Types } from "./http";

export const couponCenter = () => get<Types["CouponCenter"]>("/me/coupons");
export const dailyCoupon = () =>
  post<Types["WalletCoupon"]>("/me/coupons/daily");
export const issueCoupon = (body: Types["AdminCouponRequest"], key: string) =>
  post<Types["WalletCoupon"]>("/admin/coupons", body, key);
