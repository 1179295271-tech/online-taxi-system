import { onScopeDispose, ref } from "vue";
import { deviceLocation } from "../components/location";
import { convertPosition, uploadPosition } from "../api/experience";

export function useDriverTracking() {
  const enabled = ref(false),
    busy = ref(false),
    status = ref("尚未开启设备定位"),
    updated = ref("");
  let generation = 0;
  let queued = false;
  let timer: ReturnType<typeof setTimeout>;
  async function capture() {
    if (!enabled.value) return;
    if (busy.value) {
      queued = true;
      return;
    }
    const current = generation;
    busy.value = true;
    clearTimeout(timer);
    try {
      const gps = await deviceLocation();
      if (current !== generation || !enabled.value) return;
      if (!Number.isFinite(gps.accuracy_m) || gps.accuracy_m > 150)
        throw new Error("定位精度超过150米，暂不上传，请移动到开阔位置");
      if (Date.now() - Date.parse(gps.collected_at) > 12000)
        throw new Error("设备返回旧位置，等待重新采集");
      const converted = await convertPosition(gps);
      if (current !== generation || !enabled.value) return;
      if (Date.now() - Date.parse(gps.collected_at) > 12000)
        throw new Error("坐标转换耗时过长，重新采集后再上传");
      const receipt = await uploadPosition({
        ...converted,
        collected_at: gps.collected_at,
        source: "REAL",
      });
      if (current !== generation || !enabled.value) return;
      updated.value = receipt.received_at;
      status.value =
        receipt.status === "SUSPECT"
          ? "定位已上传，但轨迹异常待核查"
          : `定位已上传 · 精度约${Math.round(gps.accuracy_m)}米`;
    } catch (error) {
      if (current !== generation) return;
      const e = error as {
        code?: number;
        response?: { data?: { error?: { message?: string } } };
        message?: string;
      };
      status.value =
        e.code === 1
          ? "定位权限被拒绝，请在站点设置中允许后重试"
          : e.response?.data?.error?.message ||
            e.message ||
            "定位上传失败，稍后重试";
      if (e.code === 1) {
        enabled.value = false;
        generation++;
      }
    } finally {
      busy.value = false;
      if (enabled.value)
        timer = setTimeout(() => void capture(), queued ? 0 : 5000);
      queued = false;
    }
  }
  function start() {
    if (enabled.value) return;
    enabled.value = true;
    generation++;
    queued = false;
    status.value = "正在获取设备定位…";
    void capture();
  }
  function stop() {
    enabled.value = false;
    generation++;
    clearTimeout(timer);
    status.value = "定位上传已停止";
  }
  onScopeDispose(stop);
  return { enabled, busy, status, updated, start, stop, capture };
}
