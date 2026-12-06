# 古籍数字化修复管理平台

图书馆登记古籍、管理修复工序与扫描批次，追踪每册从入库到数字化的全流程。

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
| 古籍登记 | `book` | 古籍 | 书名、著者、版本年代 |
| 修复工序 | `restore` | 修复单 | 古籍编号、损坏描述、修复方案 |
| 纸页检测 | `paper_test` | 检测记录 | 古籍编号、页号、纤维成分 |
| 扫描批次 | `scan_batch` | 扫描批 | 古籍编号、扫描页数、分辨率 |
| 版本比对 | `version_diff` | 比对记录 | 古籍编号、对照版本、异文条数 |
| 库房管理 | `storage` | 库房位置 | 库房编号、架号、层号 |
| 调阅记录 | `lend` | 调阅单 | 古籍编号、调阅人、调阅目的 |
| 专家鉴定 | `expert` | 鉴定单 | 古籍编号、鉴定领域、指派专家 |
| 损坏报告 | `damage` | 损坏记录 | 古籍编号、损坏类型、发现日期 |
| 数字发布 | `publish` | 数字版本 | 古籍编号、文件大小、开放范围 |
| 编目扩展 | `catalog` | 编目条目 | 古籍编号、分类号、主题词 |
| 读者反馈 | `feedback` | 反馈记录 | 古籍编号、反馈内容、反馈人 |
| 经费项目 | `grant` | 项目档案 | 项目名称、经费来源、金额 |
| 展览策划 | `exhibit` | 展览活动 | 展览主题、展品数量、开展日期 |
| 保险登记 | `insurance` | 保险单 | 古籍编号、保险公司、保额 |
| 释读记录 | `transcript` | 释读稿 | 古籍编号、原文段落、释读结果 |
| 温湿度监控 | `temp_monitor` | 环境数据 | 库房编号、记录时间、温度 |
| 缩微拍摄 | `microfilm` | 缩微胶卷 | 古籍编号、胶卷编号、拍摄帧数 |
| 装帧修复 | `bind_repair` | 装帧记录 | 古籍编号、装帧类型、修复材料 |
| 应急方案 | `emergency` | 应急记录 | 方案名称、适用场景、演练日期 |

## 损坏报告接单流程（修复接收工作台）

损坏报告只记录“发现了什么损坏”，接单流程在此基础上按**古籍 + 损坏种类 + 页段**受理：

- 前端新增两个页面（左侧导航可见）：
  - `/intake` 修复接收工作台：选择一笔**已确认**损坏报告发起修复接收，取得带受理范围的修复接收单；视图按古籍、损坏种类聚合页段与报告来源，展开已派工项可查看报告编号/页段、关联工单、重叠占用与剩余页，一键跳到接单页。
  - `/repair-tasks` 修复接单工序：按修复接收单的页段工单领取、录入实际开工、登记实际修复结果、提交实物复核，查看只增不改的开工与流转记录。
  - 工作台右上角「载入 BK-0001 示例场景」可一键演示题目中的 10-13/12-16 虫蛀与封面脱落场景。
- 后端新增：
  - `app/services/page_segment.py`：页段解析（`10-13`、`10至13页`、`10,11,12`、`封面` 等）与损坏种类归一化。
  - `app/services/damage.py`：损坏报告持久化 `报告编号`、`页段`、`起始页/结束页`、`页段明细`；撤回只改状态，依据字段永久保留。
  - `app/services/intake_flow.py` + `app/routers/intake_flow.py`：接收单、页段工单、审计事件与全部规则；流程数据存独立的 `collections` 表，不改变 20 个标准模块口径。
- 关键接口（业务失败仍返回 HTTP 200 + `{ok:false,message}`）：
  - `POST /api/intake/orders`：发起接收；请求带 `damage_id`（或 `报告编号`）与 `idempotency_key`/`申请编号`，网络中断按原报告+原申请重试只找回同一张接收单（响应 `idempotent_replay:true`）。
  - `GET /api/intake/workbench?古籍编号=&损坏类型=`：按损坏种类返回页段、来源报告、接收单项、剩余页与接单列表。
  - `POST /api/intake/orders/{id}/dispatch`：派工；按 `(古籍, 损坏种类, 页键)` 去重，已被待领取/已领取/已开工同类工单占用的页段不再生成第二张可开工工单，只建立关联；不同损坏种类（如封面脱落）互不影响。
  - `GET /api/repair-tasks/claim-list`、`POST /api/repair-tasks/{id}/claim|start|results|reinspect|actions`：领取、实际开工、结果登记、实物复核。
  - 撤回损坏报告走既有 `POST /api/damage/{id}/actions {"action":"撤回记录"}`（另有 `/api/damage/{id}/withdraw` 别名）。
- 依据规则：页段是否可登记修复结果，按**当前仍为已确认且未撤回**的报告实时计算。报告撤回后，仍被其他有效报告覆盖的页段（如 12-13 页）可继续登记；失去全部依据的页段（如 10-11 页）返回 `blocked_pages` 与「须先实物复核」判定，复核通过后恢复；原开工记录与事件流始终可查。
- 回归测试：`backend/tests/test_intake_workflow.py` 覆盖幂等重试、重叠去重、种类隔离、撤回依据独立性、结果门禁、实物复核与审计留痕。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
