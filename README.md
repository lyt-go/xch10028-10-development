# 考古发掘资料管理系统

考古学家、发掘技师和文物修复师共同管理考古发掘探方，记录出土遗物遗存，鉴定修复后按发掘规程编制报告归档。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              20个业务模块配置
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
| 遗址登记 | `site_register` | 遗址档案 | 遗址编号、遗址名称、所属年代 |
| 探方布设 | `trench_layout` | 探方档案 | 探方编号、所属遗址、边长尺寸 |
| 地层记录 | `stratum_record` | 地层档案 | 所属探方、层位编号、土层描述 |
| 遗物登记 | `artifact_register` | 遗物档案 | 遗物编号、出土地点、出土层位 |
| 遗迹记录 | `feature_record` | 遗迹档案 | 遗迹编号、所属探方、遗迹类型 |
| 摄影记录 | `photography_log` | 照片档案 | 拍摄对象、拍摄类型、拍摄角度 |
| 绘图档案 | `drawing_archive` | 绘图记录 | 绘图编号、绘图对象、绘图类型 |
| 土样采集 | `soil_sample_tag` | 土样档案 | 样品编号、取样探方、取样层位 |
| 测年鉴定 | `dating_test` | 测年记录 | 送检样品、测年方法、测年结果 |
| 文物修复 | `restoration_record` | 修复档案 | 修复对象、病害类型、修复方法 |
| 保存环境 | `conservation_env` | 环境记录 | 保存空间、温度读数、湿度读数 |
| 陶器类型学 | `ceramic_typology` | 类型记录 | 器物编号、器型类型、纹饰描述 |
| 发掘日志 | `daily_journal` | 日志档案 | 发掘日期、所属探方、工作内容 |
| 测绘记录 | `survey_mapping` | 测绘数据 | 测绘对象、测绘方法、控制点数量 |
| 田野报告 | `field_report` | 报告档案 | 报告编号、所属遗址、报告章节 |
| 学术论文 | `academic_paper` | 论文档案 | 论文标题、研究遗址、作者团队 |
| 合作团队 | `cooperation_team` | 团队档案 | 团队名称、所属机构、参与人员 |
| 公众传播 | `public_outreach` | 传播资料 | 资料名称、传播主题、目标受众 |
| 代签委托 | `proxy_delegation` | 绘图代签委托 | 委托编号、团队编号、遗址编号、图类、被授权签署人、生效/到期日期、状态 |
| 代签受理单 | `proxy_acceptance` | 绘图代签受理单 | 受理号、团队/绘图/遗址/图类、委托编号、接收人、交件版本、原件清单、归档签名人、归档回执号 |

## 绘图代签与受理单

合作队图纸此前缺少可追溯到归档时点的委托凭据。新增「代签委托 + 绘图代签受理单」
两个模块，绘图归档请求与合作团队委托回查共用同一张受理单（旧、新班凭同一受理号
回查）。核心规则：

- 委托按「团队 + 遗址 + 图类」授权，只有范围完全匹配的委托可以领取该图签名；
  邻遗址同编号图纸（如 SITE-0421 的 DRAW-0420）必须走自己的委托。
- 新申请（从未受理）只能使用签署时点当前有效的委托；到期/撤销/未生效委托一律拒绝。
- 受理签发时快照委托编号、接收人、接收班次、图件版本与原件清单；委托到期不抹除
  这些历史记录。已受理案件的迟到签名可凭受理快照中「受理时有效」的原委托完成，
  也可由同范围当前有效委托的授权人完成。
- 一张原件对应一张受理单，最终只允许一个有效归档签名；签名后回写 `drawing_archive`
  对应图纸为「已归档」并生成归档回执号。

专用接口（请求/查询参数同时接受中英文别名）：

| 方法与路径 | 作用 |
| --- | --- |
| `GET /api/drawing-proxy/scenario` | 演练锚点数据（TEAM-420 / DRAW-0420 / 委托 / 受理单） |
| `POST /api/drawing-proxy/delegations` | 登记代签委托（按日期窗口推断状态） |
| `POST /api/drawing-proxy/delegations/{委托编号}/expire` | 委托办理到期 |
| `GET /api/drawing-proxy/delegations` | 委托台账（含 `当前有效` 计算） |
| `GET /api/drawing-proxy/permission?受理号=` 或 `团队编号/遗址编号/图类` | 权限核验，可带 `签名人` |
| `POST /api/drawing-proxy/archival-request` | 送图归档：核验委托并签发/幂等返回受理单 |
| `GET /api/drawing-proxy/acceptance/{受理号}` | 受理单卷宗 + 两层签署权限 + 交接材料 |
| `POST /api/drawing-proxy/sign` | 迟到签名/唯一归档签名（体含 `受理号`、`签名人`） |
| `POST /api/drawing-proxy/acceptance/{受理号}/handover` | 换班交接登记 |
| `GET /api/drawing-proxy/team/{团队编号}/lookup` | 合作团队委托回查 |

两个新模块同时走通用资源接口（`/api/proxy_delegation`、`/api/proxy_acceptance`
的列表/登记/动作），并注册了 `drawing_proxy_acceptance`、`signing_delegation`
等命名别名指向同一服务与数据。业务基准日可用环境变量 `ARCHIVE_TODAY` 覆盖
（默认取系统日期），便于演练换班与委托到期。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
