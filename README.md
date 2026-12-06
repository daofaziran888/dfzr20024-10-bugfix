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

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 同号馆藏编号与实物身份核对

同一个馆藏编号可能对应多册不同实物（如两笔 `BK-0001` 分别为甲本、乙本）。
系统以**古籍记录 id（book.id）**作为实物身份锚点，编号只是著录文本，修复工序一律绑定
`实际古籍id`，因此编号更正不会让历史工序串册。

- **冲突提示**：古籍登记遇到同号编号时返回结构化 `conflict`（候选记录），列表对重号记录
  显示「同号冲突×N」徽标；未完成核对/更正前，`提交古籍`（成为已确认有效馆藏）会被拦截。
- **馆藏核对回执**：在古籍行内「馆藏核对」或修复登记窗的引用核对步骤中选定实际册后，
  `POST /api/book/verify`（或 `POST /api/book/{book_id}/verify`）出具
  `HDHZ-日期-序号` 回执，回执标明 `古籍记录id`、书名、版本等实物信息；
  回执存于 SQLite `docs` 表 `verify_receipts` 文档。
- **凭回执登记修复**：`POST /api/restore` 在编号对应多条记录时必须带 `核对回执编号`，
  且回执与候选一致；编号唯一时兼容无回执的既有调用。携带回执但编号当前唯一
  （例如已先更正乙本）同样按回执绑定并标记 `实物核对状态=已核对`。
- **编号更正幂等**：`POST /api/book/{book_id}/correct-number` 改号并出具
  `GZHZ-...` 更正回执；相同 `申请编号`（或同册同目标编号的重复提交）回放原回执，
  不再改号；新编号被其他记录占用时拒绝写入。更正记录存于 `number_corrections`。
- **历史工序核对与生命周期**：修复单支持 `领取`、`核对实物`（`POST /api/restore/{id}/verify-object`，
  候选含“当前同号”与“曾用该号后已更正”的册）、`结案`、`合并重复工序` 动作
  （也可走通用动作接口，参数放 `values`）。历史工单保留原 `古籍编号` 与领取等处理事实，
  身份未明时为 `实物核对状态=待核对`。
- **同页段重复认定**：核对后若两笔工序绑定同册、同页（`第N页`/`页号` 解析）、同类损坏
  （虫蛀/开裂/水渍…归一化），标记 `页段重复` 并要求合并；同一页段的第二笔结案会被拦截，
  不能认定损坏完成两次；若核对为不同册，则两册各自领取、处理、结案，成果按 book_id 归属。

场景测试见 `backend/tests/test_identity_workflow.py`（6+1 个用例，使用临时数据库，
覆盖题目叙述的甲/乙本、第8页虫蛀、幂等更正、同册合并与异册并行两条分支）。
浏览器端到端核验脚本与本地 Playwright 环境放在仓库外的 `.verify/`（不参与应用构建）。

