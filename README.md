# 岩土工程勘察数据管理系统

岩土工程师、钻探技师和试验员共同管理勘察钻孔数据，记录岩土样品试验结果，核验地层分层后按勘察规范编制报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 项目登记 | `project_register` | 勘察项目 | 项目编号、项目名称、工程地点 |
| 钻孔记录 | `borehole_record` | 钻孔档案 | 钻孔编号、所属项目、钻孔深度 |
| 地层划分 | `stratum_layer` | 地层记录 | 所属钻孔、层序编号、层底深度 |
| 土样采集 | `soil_sample` | 土样档案 | 样品编号、取样钻孔、取样深度 |
| 室内试验 | `lab_test` | 试验记录 | 试验编号、样品编号、试验项目 |
| 原位测试 | `in_situ_test` | 测试记录 | 测试编号、测试钻孔、测试类型 |
| 岩样鉴定 | `rock_sample` | 岩样档案 | 岩样编号、取样钻孔、岩石名称 |
| 水文观测 | `groundwater_obs` | 水文记录 | 钻孔编号、初见水位、稳定水位 |
| 钻探日志 | `drilling_log` | 钻探记录 | 钻孔编号、钻进回次、进尺深度 |
| 补录工作单 | `supplement_order` | 补录工作单 | 工单编号、钻孔编号、回次（run_no）、领取/接手人、完工与验收凭据 |
| 测绘布点 | `survey_point` | 测点档案 | 测点编号、所属项目、坐标X |
| 剖面图编绘 | `profile_section` | 剖面资料 | 剖面编号、所属项目、剖面起点 |
| 承载力分析 | `bearing_capacity` | 分析结果 | 分析对象、持力层深度、承载力特征值 |
| 物探测试 | `seismic_survey` | 物探数据 | 测线编号、测试方法、测线长度 |
| 参数统计 | `parameter_stat` | 统计成果 | 统计范围、参数名称、样本数量 |
| 勘察报告 | `survey_report` | 报告编制 | 报告编号、所属项目、报告章节 |
| 质量审查 | `quality_check` | 审查记录 | 审查对象、审查类型、审查标准 |
| 仪器标定 | `equipment_calib` | 标定记录 | 仪器名称、仪器编号、标定日期 |
| 数据归档 | `data_archive` | 归档档案 | 归档对象、归档类型、数据量 |

## 补录工作单与回次缺口闭环（BH64 第六回次）

钻孔资料视图按「钻孔 + 具体回次」核对缺口：被退回补充的回次派生一张绑定本孔本回次的
补录工作单，现场领取、班次交接、接班人从钻探日志详情打开原工单接手，可先验收已交班的
夜班原始日志（仪表更正待复核时给出警示），也可挂起回次、核清双方签署的仪表更正后再验收。
验收只提交一份实际所用日志，生成唯一完工记录与钻探日志验收凭据，并产生「回次放行」记录
（可延迟送达钻孔资料）。班长凭原终孔申请提交终孔，终孔接口只按**已验收**回次读取材料，
断线/重复提交按申请编号与幂等键返回同一回执；回执冻结实际采用日志与签发时更正状态，
事后更正核准不替换原回执。邻孔 BH65 的第六回次不能结掉 BH64 的工单。

内置故事数据：`BH64` 第六回次日志 `DRIL-BH64-R06`（id=106，需补充）→ 工单
`BLD-BH64-06`（id=1，小王已领取）→ 仪表更正 `YJZ-BH64-R6-01`（双方已签、待复核）→
原终孔申请 `ZHK-BH64-ORIG-01`（id=1）；`BH65` 第六回次日志 `DRIL-BH65-R06`（id=206，
已验收）为跨孔同号隔离对照。

专属接口（`app/routers/supplement.py`，OpenAPI 见 `/docs`）：

```text
GET  /api/supplement/boreholes/{bh}/materials              钻孔资料回次台账/待补缺口
GET  /api/supplement/drilling-logs/{log_id}/original-order 钻探日志详情关联的原工单
GET  /api/supplement/orders/{id}                           工单详情+时间线+关联日志/更正/放行
POST /api/supplement/orders/dispatch                       从缺口派单（同孔同回次唯一）
POST /api/supplement/orders/{id}/claim|deliver-material|handover|receive|suspend|resume|accept
POST /api/supplement/corrections                          登记仪表更正
POST /api/supplement/corrections/{id}/approve              更正核准（不回写原回执）
POST /api/supplement/releases/{id}/deliver                回次放行送达钻孔资料
POST /api/supplement/releases/deliver-all
POST /api/borehole/{bh}/final-hole                         原终孔申请提交/幂等重试，签发回执
POST /api/supplement/scenario/reset                        重置 BH64 故事到初始状态
GET  /api/supplement/scenario/state                       场景全量快照
```

上述实体同样注册为通用模块，可走统一资源接口与中文动作：
`/api/supplement_order/{id}/actions`（领取/交付材料/交班交接/接手签收/挂起回次/恢复办理/验收通过）、
`/api/drilling_log/106/actions {"action":"验收通过"}`、
`/api/instrument_correction/1/actions {"action":"核准更正"}`、
`/api/final_hole_application/1/actions {"action":"提交终孔"}`、
`/api/borehole_record/101/actions {"action":"确认终孔"}`。
模块键别名 `supplement_work_order`、`makeup_order` 指向同一工单服务。

前端入口：侧边栏「补录工作单」（`/supplement_order`，专属工作台
`src/views/SupplementView.vue`）；「钻孔记录」页内嵌 `BoreholeGapPanel` 回次缺口面板；
「钻探日志」详情弹窗内嵌 `DrillingLogOrderCard` 原工单卡片。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
