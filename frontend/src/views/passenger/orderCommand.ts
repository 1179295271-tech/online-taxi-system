import { isAxiosError } from "axios";
import type { Types } from "../../api/http";

export function requestKey() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) =>
    n.toString(16).padStart(2, "0"),
  ).join("");
}

export function orderFailure(error: unknown) {
  const response = isAxiosError<Types["ErrorResponse"]>(error)
    ? error.response
    : undefined;
  const detail = response?.data?.error;
  const status = response?.status;
  return {
    detail,
    unavailable: status === 401 || status === 403 || status === 404,
    uncertain:
      !status ||
      status === 408 ||
      status >= 500 ||
      detail?.code === "REQUEST_IN_PROGRESS",
  };
}

export function isOrderId(id: unknown): id is string {
  return typeof id === "string" && /^[1-9]\d{0,19}$/.test(id);
}
