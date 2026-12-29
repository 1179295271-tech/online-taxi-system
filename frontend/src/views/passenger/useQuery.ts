import { ref, shallowRef } from "vue";

// 新查询或输入变化后，旧请求即使更晚返回也不能覆盖页面。
export function useQuery<T>(request: () => Promise<T>) {
  const data = shallowRef<T>();
  const loading = ref(false);
  const failed = ref(false);
  let version = 0;
  function reset() {
    version++;
    data.value = undefined;
    failed.value = false;
    loading.value = false;
  }
  async function load() {
    reset();
    const current = version;
    loading.value = true;
    try {
      const result = await request();
      if (current === version) data.value = result;
    } catch {
      if (current === version) failed.value = true;
    } finally {
      if (current === version) loading.value = false;
    }
  }
  return { data, loading, failed, load, reset };
}
