import { ref, shallowRef, onScopeDispose } from "vue";
import { isAxiosError } from "axios";
import type { Types } from "../../../api/http";
import { getRun, listRuns, startRun } from "../../../api/experiments";
import {
  describe,
  isActive,
  type Kind,
  type Status,
  type Detail,
} from "./model";

export function useRuns() {
  const history = shallowRef<Types["Page_ExperimentSummary_"]>();
  const active = ref("");
  const run = shallowRef<Detail>();
  const kind = ref<Kind | "">("");
  const status = ref<Status | "">("");
  const loading = ref(false),
    reading = ref(false);
  const listError = ref(""),
    detailError = ref("");
  let page = 1,
    listSeq = 0,
    detailSeq = 0,
    stopped = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  function schedule() {
    clearTimeout(timer);
    if (stopped || reading.value || loading.value) return;
    const updateList =
      !listError.value && history.value?.items.some((x) => isActive(x.status));
    const updateDetail =
      !detailError.value && run.value && isActive(run.value.status);
    if (!updateList && !updateDetail) return;
    timer = setTimeout(() => {
      if (updateList) void load(page, true);
      if (updateDetail) void select(active.value);
    }, 3000);
  }
  async function select(id: string) {
    const ticket = ++detailSeq;
    clearTimeout(timer);
    active.value = id;
    if (run.value?.run_id !== id) run.value = undefined;
    detailError.value = "";
    reading.value = true;
    if (!id) {
      reading.value = false;
      schedule();
      return;
    }
    try {
      const data = await getRun(id);
      if (ticket !== detailSeq) return;
      run.value = data;
      if (
        !isActive(data.status) &&
        history.value?.items.some((x) => x.run_id === id && isActive(x.status))
      )
        void load(page, true);
    } catch (e) {
      if (ticket === detailSeq) detailError.value = describe(e);
    } finally {
      if (ticket === detailSeq) {
        reading.value = false;
        schedule();
      }
    }
  }
  async function load(n = 1, keep = false) {
    const ticket = ++listSeq;
    clearTimeout(timer);
    page = n;
    if (!keep) {
      history.value = undefined;
      void select("");
    }
    loading.value = true;
    listError.value = "";
    try {
      const data = await listRuns({
        page: n,
        page_size: 8,
        type: kind.value || undefined,
        status: status.value || undefined,
      });
      if (ticket !== listSeq) return;
      if (!data.items.length && n > 1) return void load(n - 1);
      history.value = data;
      if (!keep) void select(data.items[0]?.run_id ?? "");
    } catch (e) {
      if (ticket === listSeq) listError.value = describe(e);
    } finally {
      if (ticket === listSeq) {
        loading.value = false;
        schedule();
      }
    }
  }
  function refresh() {
    void load(page, !!active.value);
    if (active.value) void select(active.value);
  }
  function created(id: string) {
    if (stopped) return;
    kind.value = "";
    status.value = "";
    void load(1, true);
    // A replay may return CREATED even if the worker has already finished.
    void select(id);
  }
  onScopeDispose(() => {
    stopped = true;
    listSeq++;
    detailSeq++;
    clearTimeout(timer);
  });
  return {
    history,
    run,
    active,
    kind,
    status,
    listError,
    detailError,
    loading,
    reading,
    select,
    load,
    refresh,
    created,
  };
}

type Pending = { body: Types["CreateExperiment"]; key: string };
export function useSubmission(
  userId: string,
  storage: Pick<Storage, "getItem" | "setItem" | "removeItem">,
) {
  const slot = "tongtu.pendingExperiment." + userId;
  const pending = shallowRef<Pending>();
  const busy = ref(false),
    error = ref("");
  try {
    const saved = JSON.parse(storage.getItem(slot) ?? "null");
    if (saved?.key && saved?.body?.config && saved.body.dataset_version)
      pending.value = saved;
  } catch {
    /* Session storage may be unavailable. Retain the request in memory. */
  }
  function save(command?: Pending) {
    pending.value = command;
    try {
      if (command) storage.setItem(slot, JSON.stringify(command));
      else storage.removeItem(slot);
    } catch {
      /* Memory still covers same-page retries. */
    }
  }
  async function submit(body: Types["CreateExperiment"]) {
    if (busy.value) return;
    busy.value = true;
    error.value = "";
    try {
      const command = pending.value ?? { body, key: crypto.randomUUID() };
      save(command);
      const receipt = await startRun(command.body, command.key);
      save();
      return receipt.run_id;
    } catch (e) {
      const response = isAxiosError(e) ? e.response : undefined;
      const code = response?.status;
      if (
        response?.data?.error?.code === "EXPERIMENT_NOT_CONFIGURED" ||
        (code && code >= 400 && code < 500 && code !== 408 && code !== 429)
      )
        save();
      error.value = describe(e);
    } finally {
      busy.value = false;
    }
  }
  return { busy, error, submit, pending };
}
