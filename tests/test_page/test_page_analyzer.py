"""PageAnalyzer 纯逻辑测试（不启动浏览器）。

覆盖：smart_fill 规则表匹配语义、_public_request 内部字段清洗。
浏览器交互方法（open_page/fill_form/click 等）需要真实 Playwright 实例，
不在单元测试范围内，由手动链路验证覆盖。
"""

from app.services.page_analyzer import PageAnalyzer


def _elem(**kw):
    """构造元素 dict 的快捷方式。"""
    kw.setdefault("selector", "#x")
    kw.setdefault("label", "")
    kw.setdefault("name", "")
    kw.setdefault("placeholder", "")
    return kw


class TestSmartFill:
    """smart_fill 规则表匹配（与原 if/elif 链语义一致：命中即停，类型不匹配不填）。"""

    def setup_method(self):
        self.analyzer = PageAnalyzer()

    def test_input_product_label_not_filled(self):
        """input 的"商品"字段不填（商品规则只限 select）。"""
        r = self.analyzer.smart_fill("需求", [_elem(type="input", label="商品")])
        assert r == {}

    def test_select_product_takes_first_option(self):
        """select 的"商品"字段填第一个选项。"""
        r = self.analyzer.smart_fill(
            "需求", [_elem(type="select", label="商品", options=["苹果", "梨"])]
        )
        assert r == {"#x": "苹果"}

    def test_quantity_filled_with_1(self):
        r = self.analyzer.smart_fill("需求", [_elem(type="input", name="quantity")])
        assert r == {"#x": "1"}

    def test_address_filled(self):
        r = self.analyzer.smart_fill("需求", [_elem(type="input", label="收货地址")])
        assert r == {"#x": "北京市朝阳区测试地址1号"}

    def test_phone_filled(self):
        r = self.analyzer.smart_fill("需求", [_elem(type="input", name="phone")])
        assert r == {"#x": "13800138000"}

    def test_name_filled(self):
        r = self.analyzer.smart_fill("需求", [_elem(type="input", label="姓名")])
        assert r == {"#x": "测试用户"}

    def test_product_name_input_not_filled(self):
        """product_name 命中"商品"关键词但类型是 input：不填，且不继续匹配 name 规则。"""
        r = self.analyzer.smart_fill("需求", [_elem(type="input", name="product_name")])
        assert r == {}

    def test_remark_filled(self):
        r = self.analyzer.smart_fill("需求", [_elem(type="textarea", label="备注")])
        assert r == {"#x": "测试备注"}

    def test_email_filled(self):
        r = self.analyzer.smart_fill("需求", [_elem(type="input", name="email")])
        assert r == {"#x": "test@example.com"}

    def test_date_filled(self):
        r = self.analyzer.smart_fill("需求", [_elem(type="input", label="下单日期")])
        assert r == {"#x": "2024-01-01"}

    def test_unrecognized_field_not_filled(self):
        r = self.analyzer.smart_fill("需求", [_elem(type="input", label="优惠码", name="coupon")])
        assert r == {}

    def test_element_without_selector_skipped(self):
        r = self.analyzer.smart_fill("需求", [_elem(type="input", label="姓名", selector="")])
        assert r == {}


class TestPublicRequest:
    """_public_request 清洗：剔除内部字段（下划线前缀）。"""

    def test_strips_internal_fields(self):
        raw = {"url": "http://a", "method": "GET", "_request_ref": object()}
        public = PageAnalyzer._public_request(raw)
        assert public == {"url": "http://a", "method": "GET"}

    def test_keeps_all_normal_fields(self):
        raw = {"url": "http://a", "status": 200, "post_data": "x=1"}
        assert PageAnalyzer._public_request(raw) == raw

    def test_empty_dict(self):
        assert PageAnalyzer._public_request({}) == {}
