"""修复接收工作台（按古籍+损坏页段受理）关键业务回归测试。

每个用例使用独立的古籍编号/报告编号，完整覆盖题目场景：
某册 10-13 页虫蛀被甲师傅领取开工后，同册 12-16 页第二份虫蛀报告确认；
第一份报告撤回后，12-13 仍有第二份依据、14-16 仍可受理，
10-11 失据页必须等实物复核，原开工记录始终可查；重试幂等、同类工单不重复、
封面脱落不受虫蛀占用影响。
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def post(path, payload):
    resp = client.post(path, json=payload)
    return resp.status_code, resp.json()


def get(path):
    resp = client.get(path)
    return resp.status_code, resp.json()


class Scenario:
    """单个用例的独立场景标识与常用动作。"""

    def __init__(self):
        self.token = uuid.uuid4().hex[:10]
        self.book = f"BK-IT-{self.token}"
        self.r1_no = f"DM-R1-{self.token}"
        self.r2_no = f"DM-R2-{self.token}"
        self.c1_no = f"DM-C1-{self.token}"
        self.key_o1 = f"apply-o1-{self.token}"
        self.key_o2 = f"apply-o2-{self.token}"
        self.key_oc = f"apply-oc-{self.token}"

    def make_book(self):
        _, data = post("/api/book", {"values": {
            "书名": f"接单测试古籍{self.token}", "著者": "测试", "版本年代": "清刻本",
            "馆藏编号": self.book, "册数": "1", "保存状态": "虫蛀", "登记员": "测试员",
        }})
        assert data["ok"] is True, data
        return data["entry"]["id"]

    def make_damage(self, report_no, damage_type, page_text, start, end, date="2026-12-01"):
        _, data = post("/api/damage", {"values": {
            "古籍编号": self.book, "损坏类型": damage_type, "发现日期": date,
            "发现人": "李芳", "紧急程度": "高", "页段": page_text, "报告编号": report_no,
        }})
        assert data["ok"] is True, data
        entry = data["entry"]
        if start is not None:
            assert entry["起始页"] == start and entry["结束页"] == end, entry
        did = entry["id"]
        assert post(f"/api/damage/{did}/actions", {"action": "提交确认"})[1]["ok"]
        confirmed = post(f"/api/damage/{did}/actions", {"action": "提交损坏记录"})[1]
        assert confirmed["entry"]["status"] == "已确认", confirmed
        return did

    def create_order(self, damage_id, key, apply_no=None):
        payload = {"damage_id": damage_id, "idempotency_key": key, "报告人": "王明"}
        if apply_no:
            payload["申请编号"] = apply_no
        return post("/api/intake/orders", payload)[1]

    def dispatch(self, order_id):
        return post(f"/api/intake/orders/{order_id}/dispatch", {})[1]

    def workbench_worm(self):
        _, wb = get(f"/api/intake/workbench?古籍编号={self.book}")
        return next(g for g in wb["groups"] if g["损坏种类"] == "虫蛀")


def test_intake_order_returns_scope_and_is_idempotent():
    """选中已确认报告开具带受理范围的接收单；原申请重试找回同一张单。"""
    s = Scenario()
    s.make_book()
    r1 = s.make_damage(s.r1_no, "虫蛀", "10-13页", 10, 13)
    first = s.create_order(r1, s.key_o1, f"SQ-{s.token}-1")
    assert first["ok"] is True, first
    order = first["order"]
    assert order["古籍编号"] == s.book
    assert order["损坏种类"] == "虫蛀"
    assert order["受理范围"] == "10-13页"
    assert order["scope_keys"] == [10, 11, 12, 13]
    assert order["报告编号"] == s.r1_no
    oid = order["id"]

    retry = s.create_order(r1, s.key_o1, f"SQ-{s.token}-1")
    assert retry["ok"] is True
    assert retry["order"]["id"] == oid
    assert retry["idempotent_replay"] is True

    _, by_apply = post("/api/intake/orders", {"报告编号": s.r1_no, "申请编号": f"SQ-{s.token}-1"})
    assert by_apply["order"]["id"] == oid


def test_dispatch_dedup_same_kind_and_cover_independent():
    """已领走页段不再产生第二份同类可开工工单；封面脱落互不影响。"""
    s = Scenario()
    s.make_book()
    r1 = s.make_damage(s.r1_no, "虫蛀", "10-13页", 10, 13)
    o1 = s.create_order(r1, s.key_o1, f"SQ-{s.token}-1")["order"]
    d1 = s.dispatch(o1["id"])
    assert d1["ok"] and len(d1["tasks"]) == 1, d1
    t1 = d1["tasks"][0]
    assert t1["page_keys"] == [10, 11, 12, 13]
    t1_id = t1["id"]

    claim = post(f"/api/repair-tasks/{t1_id}/claim", {"修复师": "甲师傅"})[1]
    assert claim["ok"] and claim["task"]["status"] == "已领取", claim
    start = post(f"/api/repair-tasks/{t1_id}/start",
                 {"修复师": "甲师傅", "开工时间": "2026-11-22 09:30:00"})[1]
    assert start["ok"] and start["task"]["status"] == "已开工", start

    r2 = s.make_damage(s.r2_no, "虫蛀", "12至16页", 12, 16, date="2026-12-03")
    o2 = s.create_order(r2, s.key_o2, f"SQ-{s.token}-2")["order"]
    assert o2["scope_keys"] == [12, 13, 14, 15, 16]

    worm = s.workbench_worm()
    assert worm["pending_pages"] == [14, 15, 16]
    assert worm["occupied_pages"] == [10, 11, 12, 13]
    item2 = next(it for it in worm["items"] if it["order_id"] == o2["id"])
    assert item2["remaining_pages"] == [14, 15, 16]

    d2 = s.dispatch(o2["id"])
    assert d2["ok"], d2
    assert len(d2["tasks"]) == 1, d2
    t2 = d2["tasks"][0]
    assert t2["page_keys"] == [14, 15, 16]
    overlap = {(l["page"], l["task_id"]) for l in d2["order"]["overlap_links"]}
    assert overlap == {(12, t1_id), (13, t1_id)}

    _, cl = get(f"/api/repair-tasks/claim-list?古籍编号={s.book}")
    worm_pages = sorted(tok for t in cl["claim_list"] if t["损坏种类"] == "虫蛀" for tok in t["page_keys"])
    assert worm_pages == [14, 15, 16]

    rc = s.make_damage(s.c1_no, "封面脱落", "封面", None, None, date="2026-12-04")
    oc = s.create_order(rc, s.key_oc, f"SQ-{s.token}-C")["order"]
    dc = s.dispatch(oc["id"])
    assert dc["ok"] and len(dc["tasks"]) == 1, dc
    tc = dc["tasks"][0]
    assert tc["损坏种类"] == "封面脱落" and tc["page_keys"] == ["封面"]
    cc = post(f"/api/repair-tasks/{tc['id']}/claim", {"修复师": "陈师傅"})[1]
    assert cc["ok"], cc

    again = s.dispatch(o1["id"])
    assert len(again["tasks"]) == 1


def test_withdraw_report_basis_and_result_gate():
    """撤回 R1 后：12-13 靠 R2、14-16 可接单；10-11 须实物复核；开工记录永存。"""
    s = Scenario()
    s.make_book()
    r1 = s.make_damage(s.r1_no, "虫蛀", "10-13页", 10, 13)
    o1 = s.create_order(r1, s.key_o1, f"SQ-{s.token}-1")["order"]
    t1 = s.dispatch(o1["id"])["tasks"][0]
    t1_id = t1["id"]
    post(f"/api/repair-tasks/{t1_id}/claim", {"修复师": "甲师傅"})
    post(f"/api/repair-tasks/{t1_id}/start",
         {"修复师": "甲师傅", "开工时间": "2026-11-22 09:30:00", "备注": "原始开工备注"})

    r2 = s.make_damage(s.r2_no, "虫蛀", "12-16页", 12, 16)
    o2 = s.create_order(r2, s.key_o2, f"SQ-{s.token}-2")["order"]
    t2 = s.dispatch(o2["id"])["tasks"][0]
    t2_id = t2["id"]

    wd = post(f"/api/damage/{r1}/actions", {"action": "撤回记录"})[1]
    assert wd["ok"] and wd["entry"]["status"] == "已撤回"

    _, listed = get("/api/damage?size=200")
    r1_rows = [r for r in listed["items"] if r.get("报告编号") == s.r1_no]
    assert len(r1_rows) == 1
    assert r1_rows[0]["status"] == "已撤回" and r1_rows[0]["页段"] == "10-13页"

    worm = s.workbench_worm()
    pages = {p["page"]: p for p in worm["pages"]}
    assert pages[12]["active_basis"] and pages[13]["active_basis"]
    assert not pages[10]["active_basis"] and not pages[11]["active_basis"]
    assert any(src["报告编号"] == s.r1_no and src["status"] == "已撤回" for src in worm["reports"])

    _, detail = get(f"/api/repair-tasks/{t1_id}")
    readiness = detail["task"]["readiness"]
    assert sorted(readiness["blocked_pages"]) == [10, 11]
    assert sorted(readiness["allowed_pages"]) == [12, 13]
    assert "实物复核" in readiness["message"]
    assert detail["task"]["start_record"]["operator"] == "甲师傅"
    assert detail["task"]["start_record"]["note"] == "原始开工备注"
    _, events = get(f"/api/repair-tasks/{t1_id}/events")
    assert any(e["type"] == "task_started" and e["actor"] == "甲师傅" for e in events["events"])

    blocked = post(f"/api/repair-tasks/{t1_id}/results",
                   {"修复师": "甲师傅", "修复结果": "整段修复", "pages": [10, 11, 12, 13]})[1]
    assert blocked["ok"] is False
    assert "实物复核" in blocked["message"]
    assert sorted(blocked["blocked_pages"]) == [10, 11]

    ok1213 = post(f"/api/repair-tasks/{t1_id}/results",
                  {"修复师": "甲师傅", "修复结果": "12-13页补洞完成", "pages": [12, 13]})[1]
    assert ok1213["ok"] is True, ok1213

    still_blocked = post(f"/api/repair-tasks/{t1_id}/results",
                         {"修复师": "甲师傅", "修复结果": "10-11补洞", "pages": [10, 11]})[1]
    assert still_blocked["ok"] is False

    review = post(f"/api/repair-tasks/{t1_id}/reinspect",
                  {"复核人": "赵研究员", "复核结论": "实物复核确认10、11页虫蛀仍存在", "pages": [10, 11]})[1]
    assert review["ok"] and review["task"]["reinspection_status"] == "复核通过"
    done = post(f"/api/repair-tasks/{t1_id}/results",
                {"修复师": "甲师傅", "修复结果": "10-11复核后补洞完成", "pages": [10, 11], "complete": True})[1]
    assert done["ok"] and done["task"]["status"] == "已完成", done

    claim2 = post(f"/api/repair-tasks/{t2_id}/claim", {"修复师": "乙师傅"})[1]
    assert claim2["ok"], claim2
    start2 = post(f"/api/repair-tasks/{t2_id}/start", {"修复师": "乙师傅"})[1]
    assert start2["ok"] and start2["task"]["status"] == "已开工"

    dup = post(f"/api/repair-tasks/{t1_id}/start", {"修复师": "甲师傅"})[1]
    assert dup["ok"] is False and "开工记录" in dup["message"]
    _, detail2 = get(f"/api/repair-tasks/{t1_id}")
    assert detail2["task"]["start_record"]["at"] == "2026-11-22 09:30:00"


def test_only_confirmed_report_can_open_intake():
    """草稿/不存在的损坏报告不能发起接收。"""
    s = Scenario()
    s.make_book()
    _, created = post("/api/damage", {"values": {
        "古籍编号": s.book, "损坏类型": "水渍", "发现日期": "2026-12-01", "页段": "1-3页",
    }})
    draft_id = created["entry"]["id"]
    denied = post("/api/intake/orders", {"damage_id": draft_id})[1]
    assert denied["ok"] is False and "已确认" in denied["message"]
    missing = post("/api/intake/orders", {"damage_id": 9_999_999})[1]
    assert missing["ok"] is False
