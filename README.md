# 社区居家养老管理平台

社区管家、护理员和健康管理师共同管理老人档案、照护计划与上门服务，确保每一位老人在家就能获得定制化的日常照料。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/ReliefWorkbench.vue    助餐接替工作台（筛选/领取/释放/回执/核实）
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装（relief-service.ts 为接替工作台接口）
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/business.py  跨模块业务接口（含助餐接替工作台）
│   ├── app/services/meal_relief.py  接替领域规则（领取/释放/回执/改派/核实）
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
| 老人档案 | `elder` | 服务对象 | 姓名、身份证号、居住地址 |
| 健康档案 | `health_file` | 健康记录 | 基础疾病、过敏史、用药情况 |
| 照护计划 | `care_plan` | 照护方案 | 照护等级、服务项目、执行周期 |
| 上门探访 | `home_visit` | 探访记录 | 探访日期、精神状态、生活自理 |
| 助餐配送 | `meal_deliver` | 配送单 | 餐食类型、禁忌备注、配送地址、片区、原配送时段、接替状态 |
| 接替配送员 | `delivery_rider` | 接替配送员 | 配送员姓名、承接片区、在岗状态 |
| 助餐接替清单 | `delivery_relief` | 接替清单 | 片区、交付期限、原配送员、接替配送员、有效送达结果 |
| 居家清洁 | `house_clean` | 清洁任务 | 清洁项目、服务时长、清洁用品 |
| 用药提醒 | `medicine_rem` | 提醒记录 | 药品名称、服用时间、用量 |
| 康复训练 | `rehab_train` | 训练计划 | 训练项目、训练频次、指导人员 |
| 定期体检 | `health_check` | 体检记录 | 体检日期、体检机构、主要发现 |
| 紧急救助 | `emer_rescue` | 救助记录 | 求助时间、求助方式、响应时长 |
| 志愿者调配 | `volunteer` | 志愿者 | 志愿者姓名、特长方向、可服务时段 |
| 文娱活动 | `activity_org` | 活动安排 | 活动主题、活动日期、参与人数 |
| 辅具管理 | `device_mgr` | 辅具设备 | 设备名称、设备型号、使用对象 |
| 心理关怀 | `mental_care` | 关怀记录 | 对象、评估工具、主要情绪 |
| 家属通知 | `family_notify` | 通知记录 | 通知事项、家属联系、通知方式 |
| 服务评价 | `service_eval` | 评价记录 | 评价对象、服务项、评分 |
| 机构对接 | `agency_link` | 对接记录 | 对接机构、对接事项、经办人员 |
| 经费使用 | `fund_use` | 支出记录 | 支出项目、金额、支出日期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载各模块的业务规则。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 助餐配送接替工作台

针对原司机回执迟到、无人领取等场景，新增按片区和交付期限筛选可接替配送单的入口
（前端导航「助餐接替工作台」，路由 `/meal-relief`）。规则与接口：

**业务规则（`app/services/meal_relief.py`）**

- 只有愿意承接该片区的在岗配送员（`delivery_rider`）能领取，其他片区不出现在可接替结果。
- 同一配送员同一时间只能领用一份「已领取待出发」的接替餐；第二次领取会被拦截并返回释放入口。
- 一户只保留一份有效送达结果：原司机回执或接替送达回执先到为准，后到的回执被拒绝。
- 各户清单相互独立：甲户接替失败/取消不会让乙户从清单消失；取消的清单作为旧归档保留。
- 旧清单可凭「原配送时段」查到原配送员与实际送达回执（含已取消、已送达）。
- 照护计划依据关联清单上的实际送达结果决定是否上门确认；仍有未送达户时可申请上门核实。

**接口（前缀 `/api/business`）**

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/meal-relief/candidates` | 按片区 `area`、交付期限 `deadline`、配送员 `rider_id` 查可接替单 |
| POST | `/meal-relief/{meal_id}/claim` | 配送员领取某户接替清单 |
| POST | `/meal-relief/{meal_id}/cancel` | 管家取消接替，释放原占用（入口一） |
| POST | `/meal-relief/relief/{relief_id}/release-occupancy` | 值班人解除原占用（入口二） |
| POST | `/meal-deliver/{meal_id}/original-receipt` | 补录原司机回执，自动释放已领用未出发的占用 |
| POST | `/meal-relief/{meal_id}/relief-delivery` | 接替配送员登记实际送达回执 |
| POST | `/meal-relief/reassign` / `reassign-open` | 把同一配送员从甲户改排给乙户 |
| GET | `/meal-relief/archive` | 凭原配送时段查旧清单 |
| GET | `/care-plan/{id}/meal-verification` | 照护计划是否需要上门核实 |
| POST | `/care-plan/{id}/home-verification` | 发起上门核实申请 |

**甲/乙场景结论**：甲已领未出发时若原司机送达回执补到，`original-receipt` 会自动释放该
配送员的占用；也可由管家 `cancel` 或值班人 `release-occupancy` 主动解除。占用释放后，
配送员即可在工作台把同一人改排给乙户（乙的后续申请此时才能继续），照护计划则按各户清单
上的实际送达结果分别判断是否还要上门确认。

