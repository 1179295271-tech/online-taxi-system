"""Check driver home across fleet membership states on a running local dev server."""

from playwright.sync_api import expect, sync_playwright


def check_home(browser, paired):
    with browser.new_context(viewport={"width": 1440, "height": 960}) as context:
        page = context.new_page()
        workspace = {
            "scenario_id": "paired" if paired else None,
            "experience_scene_id": "paired",
            "active_order": None,
            "radius_m": 5000,
            "position": None,
        }
        # Keep this layout check independent of real pending offers and live orders.
        page.route(
            "**/drivers/me",
            lambda route: route.fulfill(
                json={
                    "data": {
                        "qualification_status": "APPROVED",
                        "vehicles": [],
                        "online": paired,
                        "active_vehicle_id": None,
                        "pending_offer": None,
                    }
                }
            ),
        )
        page.route(
            "**/drivers/me/workspace",
            lambda route: route.fulfill(json={"data": workspace}),
        )
        page.goto("http://127.0.0.1:5173/login?localDemo=driver")
        page.wait_for_url("**/driver")
        for width in (1440, 390):
            page.set_viewport_size({"width": width, "height": 960})
            for name in (
                "听单大厅",
                "附近订单地图",
                "体验出车状态" if paired else "常规出车状态",
                "接单方式",
                "常用功能",
            ):
                expect(
                    page.get_by_role("heading", name=name, exact=True)
                ).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        tracking = page.get_by_role("button", name="开启真实定位")
        if paired:
            expect(tracking).to_have_count(0)
            expect(page.get_by_role("button", name="自主抢单")).to_have_attribute(
                "aria-pressed", "true"
            )
            expect(page.get_by_role("button", name="平台派单")).to_be_disabled()
        else:
            expect(tracking).to_be_visible()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        for paired in (False, True):
            check_home(browser, paired)
        browser.close()
