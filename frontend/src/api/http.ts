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
    // 地图与报价在对应区域提示失败和重试，底图失败返回的也是 Blob。
    if (!err.config?.url?.startsWith("/map/") && err.config?.url !== "/quotes")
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

export async function mapImage(params: object): Promise<Blob> {
  return (
    await http.get<Blob>("/map/static-map", { params, responseType: "blob" })
  ).data;
}
