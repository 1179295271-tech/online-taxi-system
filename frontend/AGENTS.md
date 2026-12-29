# 前端开发约定

统一 TypeScript、Vue 3 Composition API 和 script setup，使用现有 Vue Router、Pinia、Axios 和 Element Plus。技术栈与格式见 ../docs/development/standards.md。

页面归入 src/views 对应模块，请求复用 src/api/http.ts，类型来自 src/types/api.d.ts，禁止手改生成文件。接口负责人、消费者和当前状态见 ../docs/api/catalog.md，业务步骤见 ../docs/development/roadmap.md。

B 负责乘客业务页面，C 负责司机和后台页面，A 负责账户页面及公共会话。订单状态和支付结算由 D 的后端服务执行，页面只发命令并展示可信结果。公共地图由 B 提供，订阅恢复组件由 B 与 A/D 协作。

路由守卫只控制界面，后端仍鉴权。处理加载、空数据、错误、版本冲突、未知支付与断线恢复，保留可恢复表单。禁用按钮不能代替后端幂等。

乘客与司机检查手机布局，管理员检查桌面布局。金额使用服务端结果，时刻展示业务时区，位置/路线/ETA显示来源与更新时间。模拟数据明显标注，VITE_变量视为公开信息。
