import { get, post, type Types } from "./http";

const base = "/admin/algorithm-runs";
export type Filters = {
  type?: Types["ExperimentType"];
  status?: Types["ExperimentStatus"];
  page: number;
  page_size: number;
};
export function listRuns(filters: Filters) {
  return get<Types["Page_ExperimentSummary_"]>(base, filters);
}
export function startRun(body: Types["CreateExperiment"], key: string) {
  return post<Types["ExperimentReceipt"]>(base, body, key);
}
export function getRun(
  id: string,
  page?: { artifact: string; offset: number; limit: number },
) {
  return get<Types["ExperimentDetail"]>(
    base + "/" + encodeURIComponent(id),
    page,
  );
}
