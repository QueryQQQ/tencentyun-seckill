# 腾讯云服务器秒杀脚本

腾讯云轻量应用服务器秒杀脚本：扫码登录 → 开抢前核对 → 对时等待 → 并发抢购 → 抢到后提取订单/付款页。

目标商品：`featured-202607` 会场轻量 4 核 4G（SKU `bundle_budget_mc_lg4_01`）。

> 本项目基于 [Allenalonel/tencentyun-seckill](https://github.com/Allenalonel/tencentyun-seckill) 二次开发，
> 上游负责「扫码登录 + 对时 + 并发抢购」主体，本仓库新增了开抢前自动核对、系统 Edge 登录与完整文档。

## 二次开发改动（相对上游）

| 文件 | 类型 | 改了什么 |
|---|---|---|
| `precheck.py` | **新增** | 开抢前一键只读核对：① 登录态 / 人脸核身 ② 场次与开抢时间（校验 `SECKILL_TIME_STR` 命中场次、`BUSINESS.id` 与线上一致）③ `ACTIVITY_ID` / `CHECK_ACT_ID` / `BUY_ACT_ID` / `SKU` / `GOODS_PARAM` / `REGION_PRIORITY` 与线上 `query-seckill-by-date` 逐项比对 ④ `check-available` 接口连通性与当前有货地域。有不一致时直接给出应改的值和退出码 1 |
| `get_cookies.py` | 修改 | 启动浏览器改为 `channel="msedge"`，直接复用系统已装 Edge，无需 `playwright install chromium`；补充 ruff `noqa` 注释 |
| `snap_up_server.py` | 修改 | 仅适配当期活动参数：`SECKILL_TIME_STR`、`ACTIVITY_ID=166111704417621`、`CHECK/BUY_ACT_ID=1996855673581677`、`BUSINESS.id`、`ACT_URL_FALLBACK` 改为 `double11-202611?page=featured-202607`；修正 `REGION_NAMES` 地域名（1=华南、8=华北） |
| `README.md` | 修改 | 重写为三脚本工作流文档，补充 `precheck.py` 四段核对说明、返回码处理表、使用步骤与注意事项 |
| `.gitignore` | **新增** | 忽略 `cookies.json`、`config.json`、`logs/`、缓存、本地 zip 与工作区数据，避免登录态泄露 |

抢购主流程（`snap_up_server.py` 的对时、并发、重试、错误码分类、日志）沿用上游实现，未改动逻辑。

```text
1. python get_cookies.py     # 扫码登录 + 人脸核身预检，自动同步活动 URL 到 config.json
2. python precheck.py        # 开抢前配置一键核对（只读；建议提前 5 分钟跑）
3. python snap_up_server.py  # 提前 3 分钟启动，等到点开打
```

## 文件说明

| 文件 | 作用 |
|---|---|
| `get_cookies.py` | Playwright 驱动系统 Edge 扫码登录，保存 `cookies.json`，检测人脸核身状态，同步活动 URL 和状态到 `config.json` |
| `precheck.py` | 开抢前只读自检：登录态/人脸核身、场次与开抢时间、活动/商品/参数、查库存接口 |
| `snap_up_server.py` | 抢购主程序：会话自检 → 人脸预检 → 对时等待 → 提前开打 → 并发重试 → 成功提取订单并弹付款页 |
| `腾讯云活动接口错误码全景速查手册.md` | `do-goods` 等接口错误码、触发原因与应对策略汇总 |
| `probe.txt` | 历史遗留文件，无实际作用 |

运行产生的文件（**不要上传到公开库**）：`cookies.json`（登录态）、`config.json`（扫码时自动同步的活动 URL 与人脸状态）、`logs/`（运行日志 `snap_YYYYmmdd_HHMMSS.log`）、`__pycache__/`。

## 三个脚本各自做什么

### get_cookies.py

- 用 Playwright 以 `channel="msedge"` 启动**系统已装的 Edge**（不用 `playwright install chromium`）。
- 打开 `https://cloud.tencent.com/login`，等页面跳到任意 `**/act/pro/**` 活动页即视为登录成功，保存 `cookies.json`。
- 登录后查 `user/get-facecheck-info` 的 `ever_pass`：
  - `true`：直接通过；
  - `false`：在同一浏览器打开 `https://cloud.tencent.com/act/pro/face_authentication`，每 15 秒轮询一次，最多等 10 分钟，等你完成微信扫一扫 + 人脸；
  - 查不到：只提示，不中断。
- 把最终活动页 URL、`updated`、`facecheck{ever_pass, checked}` 写入 `config.json`。

### precheck.py

只读，不改任何文件。自己 import `snap_up_server.CONFIG`，逐项比对线上接口，四段检查：

| 段 | 检查内容 |
|---|---|
| `[1/4]` 登录态与人脸核身 | `user/get-facecheck-info` 是否返回 `code=0`、`ever_pass=true`；查询失败会提示但继续后面的核对 |
| `[2/4]` 场次与开抢时间 | 用 `dianshi/query-seckill-by-date`（`days=3`）查今起三天场次，校验 `SECKILL_TIME_STR` 命中的场次、`BUSINESS.id` 是否与接口一致 |
| `[3/4]` 活动 / 商品 / 参数 | 校验 `ACTIVITY_ID`、`CHECK_ACT_ID` 是否在本场 `sales` 中、`BUY_ACT_ID`、`SKU` 是否在 `typeMap` 可选值内、`GOODS_PARAM` 与 `defaultGoodsParam`（去掉 `regionId`）是否一致、`REGION_PRIORITY` 是否都在 `regionMap` 地域表内 |
| `[4/4]` 查库存接口自检 | 调用 `check_available()` 确认 `check-available` 接口正常，并打印当前有货地域 |

全部通过退出码 0；有 ❌ 项退出码 1，并汇总要改哪里。

### snap_up_server.py

顶部 `CONFIG` 集中全部参数，启动后流程：

1. `setup_logging()`：控制台输出同时写入 `logs/snap_*.log`。
2. `build_session()`：加载 `cookies.json` 建会话；`x-csrf-token` 由 `skey` 按 `g_tk` 算法自动算（`X_CSRF_TOKEN_MANUAL` 仅在无 `skey` 时兜底）；活动 URL 优先读 `config.json["act_url"]`，否则用 `ACT_URL_FALLBACK`。
3. `check_face()`：实时查 `ever_pass`，查询失败时回退读 `config.json` 里 24 小时内的记录；未通过会在开抢前预警（仍按时开打）。
4. `check_available()`：从活动页 `regionMap` 解析本商品全量地域，调用 `check-available` 做连通性自检，并打印提前查到的有货地域。
5. 对时：距开抢超过 `SYNC_AHEAD_S`（60 秒）先休眠；进入校准点后 `HEAD` `SERVER_TIME_URL` 采样 `SYNC_SAMPLES`（5）次取中位数校准钟差，之后纯本地钟等待，不再发网络请求。
6. 提前 `LEAD_MS`（1500ms）开打，在 `RETRY_WINDOW_S`（30 秒）窗口内循环：
   - 每轮对 `REGION_PRIORITY` 各地域并发发 `do-goods`，每请求超时 `BUY_TIMEOUT_S`（3 秒）；
   - 轮间基础间隔 `ROUND_GAP_S`（0.35 秒）+ 0~`ROUND_JITTER_S`（0.25 秒）随机抖动；
   - 命中 `408` 退避 `BACKOFF_408_S`（1.5 秒）后继续；
   - 成功立即停；终场打印各返回码计数汇总。
7. 成功后 `handle_success()` 打印完整返回体，提取订单号/付款链接（递归匹配 `order_id`、`orderId`、`deal_id`、`pay_url`、`payUrl`、`cashier_url`、`redirect_url` 等常见 key），有付款链接就自动用浏览器打开；没有则提示去控制台订单中心。
8. 遇到 `1101411`（有未支付订单）停手，从返回 `msg` 中提取 `bigDealId` 生成订单页链接并自动打开。

### do-goods 返回码处理

| 码 | 含义 | 脚本动作 |
|---|---|---|
| `0` | 下单成功 | 停，打印完整返回、提取订单并弹付款页 |
| `1100202` | 需要人脸核身 | 停（开抢前已预警） |
| `1101411` | 有未支付订单占坑 | 停，提取订单链接弹订单页 |
| `CSRF-ERROR` / `NOT-LOGINED` | 会话失效 | 停，重新扫码 |
| `408` | 请求频率过快 | 退避 1.5 秒后继续 |
| `1100205` | 系统繁忙 | 继续重试 |
| `1100136` | 未到抢购时间 / 已抢完（接口兜底文案） | 继续重试 |
| 其他 / 请求超时（`None`） | 未知或网络异常 | 继续重试，统计里记为「异常」 |

## 使用说明

### 环境

```bash
pip install requests playwright
```

登录脚本走 `channel="msedge"`，直接用系统已装的 Edge 即可，不需要再执行 `playwright install chromium`。

### 步骤

1. **扫码登录**：`python get_cookies.py`，自动弹出 Edge，扫码并完成登录；若提示需人脸核身，按页面完成验证（最多等 10 分钟），看到“浏览器已关闭”即可。
2. **核对当期参数**：打开 `snap_up_server.py` 顶部 `CONFIG`，确认 `SECKILL_TIME_STR`、`ACTIVITY_ID`、`CHECK_ACT_ID`、`BUY_ACT_ID`、`BUSINESS.id`、`SKU`、`GOODS_PARAM`、`REGION_PRIORITY` 当期有效（活动页每期可能变，以活动页 `__NEXT_DATA__` 或 F12 抓包为准）。
3. **跑一次预检**：`python precheck.py`，确认没有 ❌（会逐项列出不一致字段和应改的值）。建议开抢前 5 分钟跑。
4. **提前 3 分钟启动抢购**：`python snap_up_server.py`，看到 `✅ 人脸核身已通过`、`🕒 钟差已校准` 后保持窗口运行即可；日志同步写在 `logs/`。
5. **抢到后付款**：脚本自动打开付款页（或打印订单号/付款链接）；若提示有未支付订单，先到订单中心支付或取消。

## 注意事项

1. **每次开抢前重新扫码**：cookie 有有效期；`get_cookies.py` 还会顺带同步新的活动 URL 和人脸状态。
2. **人脸提前做**：开打后才报 `1100202` 已经来不及，登录流程里会提前检查并让你当场完成验证。
3. **`408` 连片是 IP 级限流**：脚本退避只能缓解，持续触发需要换出口 IP 或冷却；当天高频刷过的号/IP 第二天可能仍在限制期。
4. **`1101411` 是占坑不是没抢到**：说明账号已有同商品未支付订单（也可能是超时但服务端已建单），先支付或取消，否则后续下单都会被挡。
5. **超时 ≠ 失败**：网络超时时服务端可能已建单，先去订单中心看一眼，不要长时间无脑重发。
6. **敏感文件不要提交**：`cookies.json`、`config.json`、`logs/`、`__pycache__/` 含登录态、订单号等，仅保留在本地。
7. **每期必核对**：`ACTIVITY_ID`、`CHECK_ACT_ID`、`BUY_ACT_ID`、`BUSINESS.id`、`SECKILL_TIME_STR`、`GOODS_PARAM`、`REGION_PRIORITY` 在换期后可能全变，以 `precheck.py` 输出为准。
8. 仅供个人学习研究，抢到与否取决于库存和网络，脚本只负责“快”和“出错时按码分类处理”。
