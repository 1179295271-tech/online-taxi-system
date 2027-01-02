import axios from "axios";
import { ElMessage } from "element-plus";
import type { components } from "../types/api";
export type Types = components["schemas"];
const http = axios.create({
  baseURL: import.meta.env.VITE_API_BASE || "/api/v1",
  timeout: 10000,
});
const tokenKey = "tongtu.session";
export const credential = {
  read: () => sessionStorage.getItem(tokenKey),
  save: (token: string) => sessionStorage.setItem(tokenKey, token),
  clear: () => sessionStorage.removeItem(tokenKey),
};
http.interceptors.request.use((config) => {
  if (config.url?.startsWith("/shares/")) return config;
  const token = credential.read();
  if (token && config.url !== "/auth/login")
    config.headers.Authorization = "Bearer " + token;
  return config;
});
http.interceptors.response.use(
  (r) => r,
  (err) => {
    const detail = err.response?.data?.error;
    if (
      err.response?.status === 401 &&
      err.config.url !== "/auth/login" &&
      err.config.headers.Authorization === "Bearer " + credential.read()
    ) {
      credential.clear();
      window.dispatchEvent(new Event("session-expired"));
    }
    // 地图、报价、乘客订单与司机收入与评价有页内错误提示，避免轮询时反复弹窗。
    const url = err.config?.url ?? "";
    if (
      !url.startsWith("/map/") &&
      !url.startsWith("/city/") &&
      !url.startsWith("/admin/map/") &&
      !/^\/orders\/\d+\/(guidance|messages)$/.test(url) &&
      !url.startsWith("/me/places") &&
      !url.startsWith("/me/coupons") &&
      url !== "/me/active-order" &&
      url !== "/drivers/me/dispatch-preference" &&
      url !== "/drivers/me/locations" &&
      !url.startsWith("/admin/algorithm-runs") &&
      !url.startsWith("/quotes") &&
      url !== "/orders/export" &&
      !url.startsWith("/shares/") &&
      !/^\/orders\/\d+\/shares(?:\/\d+)?$/.test(url) &&
      !/^\/tickets(?:\/|$)/.test(url) &&
      url !== "/drivers/me/income" &&
      url !== "/drivers/me/reviews" &&
      !/^\/orders\/\d+(\/(cancel|payments|reviews|start|destination(?:\/preview)?))?$/.test(
        url,
      ) &&
      !/^\/payments\/\d+$/.test(url) &&
      !(url === "/orders" && err.config?.method === "post")
    )
      ElMessage.error(detail?.message || "无法连接服务，请检查后端是否启动");
    return Promise.reject(err);
  },
);
export async function get<T>(path: string, params?: object): Promise<T> {
  return (await http.get<{ data: T }>(path, { params })).data.data;
}
export async function post<T>(
  path: string,
  body?: object,
  key?: string,
): Promise<T> {
  return (
    await http.post<{ data: T }>(path, body, {
      headers: key ? { "Idempotency-Key": key } : {},
    })
  ).data.data;
}
export async function patch<T>(path: string, body: object): Promise<T> {
  return (await http.patch<{ data: T }>(path, body)).data.data;
}
export async function remove<T>(path: string): Promise<T> {
  return (await http.delete<{ data: T }>(path)).data.data;
}

export async function privateImage(fileId: string): Promise<Blob> {
  return (
    await http.get<Blob>("/files/" + encodeURIComponent(fileId), {
      responseType: "blob",
    })
  ).data;
}

export async function mapImage(params: object, admin = false): Promise<Blob> {
  return (
    await http.get<Blob>(admin ? "/admin/map/static-map" : "/map/static-map", {
      params,
      responseType: "blob",
    })
  ).data;
}

export async function downloadTrips(params: object): Promise<Blob> {
  try {
    const result = await http.get<Blob>("/orders/export", {
      params,
      responseType: "blob",
      timeout: 15000,
    });
    return result.data;
  } catch (error) {
    if (axios.isAxiosError(error) && error.response?.data instanceof Blob) {
      const text = await error.response.data.text();
      let failure: Types["ErrorResponse"] | undefined;
      try {
        failure = JSON.parse(text);
      } catch {
        /* Network gateway returned a non-JSON body. */
      }
      if (failure?.error?.message) throw new Error(failure.error.message);
    }
    throw new Error("导出失败，请稍后重试。");
  }
}
