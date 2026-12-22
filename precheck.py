"""开抢前配置一键核对 (只读, 不改任何文件).

用法:  python precheck.py
逐项比对 snap_up_server.py 的 CONFIG 与线上接口实际返回:
  1. 登录态 / 人脸核身 (cookies.json 是否还有效)
  2. 目标场次 id (BUSINESS.id) 与开抢时间 (SECKILL_TIME_STR)
  3. 活动 id / 商品 act_id / SKU / GOODS_PARAM / 地域
  4. 查库存接口连通性与当前有货地域
全部 ✅ 再启动 snap_up_server.py. 建议开抢前 5 分钟跑一次.
"""

import json
import os
import sys
from datetime import datetime

import snap_up_server as s

API_ROOT = "https://act-api.cloud.tencent.com"
# F12 抓包得到的 query-seckill-by-date 请求体 (2026-12-21 实测, days=3 返回今起三天)
QUERY_PAYLOAD = {
    "preview": 0,
    "seckill_type": "block",
    "goods_type": "goods",
    "days": 3,
    "version": "cloudproduct",
}

OK, BAD, WARN = "✅", "❌", "⚠️"
RESULTS = []  # [(level, text)]


def mark(level, text):
    RESULTS.append((level, text))
    print(f"  {level} {text}")


def check_login(session, headers):
    """查登录态 + 人脸核身, 返回是否已登录."""
    print("\n[1/4] 登录态与人脸核身")
    try:
        resp = session.post(
            f"{API_ROOT}/user/get-facecheck-info", json={}, headers=headers, timeout=10
        )
        result = resp.json()
    except Exception as e:  # noqa: BLE001 - 核对脚本只报告不抛异常
        mark(WARN, f"人脸核身接口请求失败: {e}")
        return False
    if result.get("code") != 0:
        mark(
            BAD,
            f"登录态无效: {result.get('code')} {result.get('msg')}"
            " → 先跑 get_cookies.py 重新扫码",
        )
        return False
    mark(OK, "登录态有效 (cookies.json 可用)")
    if bool((result.get("data") or {}).get("ever_pass")):
        mark(OK, "人脸核身已通过 (ever_pass=true)")
    else:
        mark(
            BAD,
            "人脸核身未通过 → 开抢必报 1100202, 先完成验证: "
            "https://cloud.tencent.com/act/pro/face_authentication",
        )
    return True


def fetch_sessions(session, headers):
    """拉取今起三天的场次列表 flashResult[日期] -> [场次...]."""
    payload = dict(QUERY_PAYLOAD, activity_id=s.CONFIG["ACTIVITY_ID"])
    resp = session.post(
        f"{API_ROOT}/dianshi/query-seckill-by-date",
        json=payload,
        headers=headers,
        timeout=10,
    )
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(f"{data.get('code')} {data.get('msg')}")
    return (data.get("data") or {}).get("flashResult") or {}


def check_session(session, headers):
    """核对 SECKILL_TIME_STR / BUSINESS.id, 返回命中的场次 dict (失败返回 None)."""
    print("\n[2/4] 场次与开抢时间 (query-seckill-by-date)")
    cfg = s.CONFIG
    target = datetime.strptime(cfg["SECKILL_TIME_STR"], "%Y-%m-%d %H:%M:%S")
    date_str, time_str = target.strftime("%Y-%m-%d"), target.strftime("%H:%M:%S")
    try:
        flash = fetch_sessions(session, headers)
    except Exception as e:  # noqa: BLE001
        mark(BAD, f"场次接口调用失败: {e}")
        return None
    sessions = flash.get(date_str) or []
    if not sessions:
        mark(
            BAD,
            f"接口未返回 {date_str} 的场次 → 活动可能换期, "
            "用 F12 核对 ACTIVITY_ID / query-seckill-by-date",
        )
        return None
    print(f"  📅 {date_str} 场次列表:")
    for x in sessions:
        print(
            f"     id={x.get('id')}  {x.get('start_time')}-{x.get('end_time')}"
            f"  {x.get('dynamic_status_cn')}"
        )
    hit = next((x for x in sessions if x.get("start_time") == time_str), None)
    if not hit:
        mark(BAD, f"没有 {time_str} 开抢的场次, 请核对 SECKILL_TIME_STR")
        return None
    mark(OK, f"SECKILL_TIME_STR={cfg['SECKILL_TIME_STR']} 命中场次 id={hit.get('id')}")
    status = hit.get("dynamic_status_cn")
    if status == "已结束":
        mark(WARN, f"该场次状态: {status}")
    else:
        mark(OK, f"场次状态: {status}")
    if cfg["BUSINESS"]["id"] == hit.get("id"):
        mark(OK, f"BUSINESS.id={cfg['BUSINESS']['id']} 与接口一致")
    else:
        mark(
            BAD,
            f"BUSINESS.id 当前 {cfg['BUSINESS']['id']} ≠ 接口 {hit.get('id')}"
            f" → 应改为 {hit.get('id')}",
        )
    return hit


def check_goods(hit):
    """核对活动 id / 商品 act_id / SKU / GOODS_PARAM / 地域."""
    print("\n[3/4] 活动 / 商品 / 参数")
    cfg = s.CONFIG
    if hit.get("activity_id") == cfg["ACTIVITY_ID"]:
        mark(OK, f"ACTIVITY_ID={cfg['ACTIVITY_ID']} 与场次一致")
    else:
        mark(
            BAD,
            f"ACTIVITY_ID 当前 {cfg['ACTIVITY_ID']} ≠ 场次 {hit.get('activity_id')}",
        )
    sales = hit.get("sales") or []
    print("  🛒 本场商品:")
    for g in sales:
        print(f"     act_id={g.get('act_id')}  {g.get('goods_name')}")
    act_ids = [g.get("act_id") for g in sales]
    goods = next((g for g in sales if g.get("act_id") == cfg["CHECK_ACT_ID"]), None)
    if goods:
        mark(OK, f"CHECK_ACT_ID={cfg['CHECK_ACT_ID']} 在本场商品中")
    else:
        mark(
            BAD,
            f"CHECK_ACT_ID={cfg['CHECK_ACT_ID']} 不在本场商品里 → 从上面 act_id 选目标商品",
        )
    if cfg["BUY_ACT_ID"] == cfg["CHECK_ACT_ID"]:
        mark(OK, f"BUY_ACT_ID={cfg['BUY_ACT_ID']} (与 CHECK_ACT_ID 一致)")
    elif cfg["BUY_ACT_ID"] in act_ids:
        mark(OK, f"BUY_ACT_ID={cfg['BUY_ACT_ID']} 在本场商品中")
    else:
        mark(BAD, f"BUY_ACT_ID={cfg['BUY_ACT_ID']} 不在本场商品里")
    if not goods:
        return
    type_data = (goods.get("typeMap") or {}).get("data") or {}
    types = [t.get("value") for arr in type_data.values() for t in arr]
    if cfg["SKU"] in types:
        mark(OK, f"SKU={cfg['SKU']} 在商品可选 type 中")
    else:
        mark(BAD, f"SKU 当前 {cfg['SKU']} 不在可选 type {types} 中")
    default = dict(goods.get("defaultGoodsParam") or {})
    default.pop("regionId", None)  # regionId 下单时按地域填入, 模板里没有
    if default == cfg["GOODS_PARAM"]:
        mark(OK, "GOODS_PARAM 与接口 defaultGoodsParam 一致")
    else:
        mark(BAD, "GOODS_PARAM 与接口 defaultGoodsParam 不一致:")
        print(f"     接口: {json.dumps(default, ensure_ascii=False)}")
        print(f"     脚本: {json.dumps(cfg['GOODS_PARAM'], ensure_ascii=False)}")
    region_data = (goods.get("regionMap") or {}).get("data") or {}
    regions = [r.get("value") for arr in region_data.values() for r in arr]
    extra = [r for r in cfg["REGION_PRIORITY"] if r not in regions]
    if extra:
        mark(BAD, f"REGION_PRIORITY 含接口没有的地域 {extra} (接口地域: {regions})")
    else:
        mark(OK, f"REGION_PRIORITY={cfg['REGION_PRIORITY']} 均在接口地域表 {regions} 中")


def check_stock(session, headers):
    """查库存接口自检 (连通性 + 当前有货地域)."""
    print("\n[4/4] 查库存接口自检 (check-available)")
    ok, stock = s.check_available(session, headers)
    if not ok:
        mark(BAD, "check-available 异常 (多半是登录态或 ACTIVITY_ID / CHECK_ACT_ID 问题)")
        return
    mark(OK, "check-available 接口正常")
    if stock:
        mark(OK, f"当前有货地域: {[s.region_label(r) for r in stock]}")
    else:
        mark(WARN, "当前查到无货 (开抢瞬间才放库存, 属正常现象)")


def summary():
    bad = [t for lv, t in RESULTS if lv == BAD]
    warn = [t for lv, t in RESULTS if lv == WARN]
    print("\n" + "=" * 48)
    if bad:
        print(f"🛑 核对未通过: {len(bad)} 项不一致, {len(warn)} 项提醒")
        for t in bad:
            print(f"   ❌ {t}")
        print("   按提示改好 CONFIG / 重新扫码后, 再跑一次 precheck.py")
    else:
        print(f"🎉 全部一致, 可以开抢 (提醒 {len(warn)} 项)")
        for t in warn:
            print(f"   ⚠️ {t}")
        print("   启动: python snap_up_server.py (提前 3 分钟)")
    print("   ⏰ 每次开抢前记得先跑 get_cookies.py 重新扫码, 再跑本脚本!")
    return 1 if bad else 0


def main():
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8")
    cfg = s.CONFIG
    print("🔍 开抢前配置核对 (只读, 不改文件)")
    print(f"📄 脚本: {os.path.abspath(s.__file__)}")
    now = datetime.now()
    print(f"⏰ 当前: {now:%Y-%m-%d %H:%M:%S}")
    try:
        target = datetime.strptime(cfg["SECKILL_TIME_STR"], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        print(f"❌ SECKILL_TIME_STR 格式错误: {cfg['SECKILL_TIME_STR']!r}")
        return 1
    delta = (target - now).total_seconds()
    if delta > 0:
        print(
            f"🎯 目标: {cfg['SECKILL_TIME_STR']} (还有 {int(delta)} 秒, 约 {delta / 60:.1f} 分钟)"
        )
    else:
        print(f"🎯 目标: {cfg['SECKILL_TIME_STR']} (已过 {int(-delta)} 秒)")
    try:
        session, csrf_token, token_source = s.build_session()
    except Exception as e:  # noqa: BLE001
        print(f"❌ {e}")
        return 1
    print(f"🔑 x-csrf-token 来源: {token_source}")
    headers = s.make_headers(csrf_token)
    logged = check_login(session, headers)
    # 场次/商品接口不依赖登录态, 登录失效时也照常核对, 一次看全所有问题
    hit = check_session(session, headers)
    if hit:
        check_goods(hit)
    if logged:
        check_stock(session, headers)
    else:
        print("\n[4/4] 查库存接口自检 (check-available)")
        mark(BAD, "登录态无效, 无法自检库存接口 → 先跑 get_cookies.py 重新扫码")
    return summary()


if __name__ == "__main__":
    main()  # 不用 sys.exit, 避免 VS Code 调试器把"核对未通过"当成 SystemExit 异常弹窗
