import { expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { passengerRoutes } from "../../router/passenger";
import { redirect } from "../../router/access";
import { contactError, normalizeContact, useContactWrite } from "./contactForm";
import { useQuery } from "./useQuery";
import {
  contacts,
  createContact,
  editContact,
  deleteContact,
} from "../../api/passenger";
import { get, post, patch, remove } from "../../api/http";

vi.mock("../../api/http", () => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  remove: vi.fn(),
}));
vi.mock("../../api/order", () => ({ orders: vi.fn() }));

it("B02 联系人页面仅供乘客访问，资料复用公共入口", () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: passengerRoutes,
  });
  const target = router.resolve("/passenger/contacts");
  expect(target.matched).toHaveLength(1);
  const restricted = target.meta.passengerOnly === true;
  expect(redirect("PASSENGER", target.path, restricted)).toBe(true);
  expect(redirect("DRIVER", target.path, restricted)).toBe("/driver");
  expect(redirect("ADMIN", target.path, restricted)).toBe("/admin");
  expect(redirect(undefined, target.path, restricted)).toBe("/login");
  expect(redirect("PASSENGER", "/profile")).toBe(true);
});

it("B02 校验与规范化保持后端一致", () => {
  expect(normalizeContact({ name: " 张三 ", phone: " 13800000001 " })).toEqual({
    name: "张三",
    phone: "13800000001",
  });
  expect(contactError({ name: "张三", phone: "13800000001" })).toBe("");
  for (const name of ["", " ", "人".repeat(65)])
    expect(contactError({ name, phone: "13800000001" })).not.toBe("");
  for (const phone of ["", "23800000001", "1380000000", "1380000000x"])
    expect(contactError({ name: "张三", phone })).not.toBe("");
});

it("B02 同一时间仅允许一次写入，失败后可重试", async () => {
  const { busy, run } = useContactWrite();
  let finish!: () => void;
  const task = vi.fn(
    () =>
      new Promise<void>((resolve) => {
        finish = resolve;
      }),
  );
  const first = run(task);
  expect(busy.value).toBe(true);
  await run(task);
  expect(task).toHaveBeenCalledTimes(1);
  finish();
  await first;
  expect(busy.value).toBe(false);
  await expect(
    run(async () => {
      throw new Error("failed");
    }),
  ).rejects.toThrow("failed");
  expect(busy.value).toBe(false);
});

it("B02 列表错误后重试，并区分空列表", async () => {
  const request = vi
    .fn()
    .mockRejectedValueOnce(new Error())
    .mockResolvedValueOnce([]);
  const state = useQuery(request);
  await state.load();
  expect(state.failed.value).toBe(true);
  expect(state.data.value).toBeUndefined();
  await state.load();
  expect(state.failed.value).toBe(false);
  expect(state.data.value).toEqual([]);
});

it("B02 请求复用 HTTP，ID 不转换为 JS number", async () => {
  const body = { name: "张三", phone: "13800000001" };
  const id = "9007199254740993";
  await contacts();
  await createContact(body);
  await editContact(id, body);
  await deleteContact(id);
  expect(get).toHaveBeenCalledWith("/me/contacts");
  expect(post).toHaveBeenCalledWith("/me/contacts", body);
  expect(patch).toHaveBeenCalledWith(`/me/contacts/${id}`, body);
  expect(remove).toHaveBeenCalledWith(`/me/contacts/${id}`);
});
