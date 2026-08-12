"""Word 测试用例报告生成器：基于 python-docx 生成带截图的测试用例文档。"""

import os
from datetime import datetime
from typing import Dict

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor


class WordTestCaseGenerator:
    """生成 Word 格式的测试用例报告。"""

    def __init__(self):
        self.doc = Document()
        self._setup_styles()

    def _setup_styles(self):
        """设置文档样式"""
        # 标题样式
        title = self.doc.add_heading('', level=0)
        title_run = title.add_run('测试用例报告')
        title_run.font.size = Pt(24)
        title_run.font.bold = True
        title_run.font.color.rgb = RGBColor(0x8B, 0x6F, 0x47)  # 陶土色
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER

        # 添加信息表格
        self._add_info_table()

    def _add_info_table(self):
        """添加基本信息表格"""
        table = self.doc.add_table(rows=4, cols=2)
        table.style = 'Table Grid'
        table.alignment = WD_TABLE_ALIGNMENT.CENTER

        info = [
            ('项目名称', 'AI 测试效能平台'),
            ('生成时间', datetime.now().strftime('%Y-%m-%d %H:%M:%S')),
            ('测试类型', '页面功能测试'),
            ('执行人', 'AI 辅助测试')
        ]

        for i, (key, value) in enumerate(info):
            row = table.rows[i]
            row.cells[0].text = key
            row.cells[1].text = value
            # 设置第一列加粗
            row.cells[0].paragraphs[0].runs[0].font.bold = True

    def add_test_case(self, case_data: Dict):
        """
        添加测试用例

        case_data 结构：
        {
            "case_id": "TC001",
            "title": "正常下单流程",
            "precondition": "用户已登录，商品库存充足",
            "steps": [
                {"action": "打开下单页面", "expected": "页面正常显示"},
                {"action": "选择商品", "expected": "商品被选中"},
                {"action": "填写数量", "expected": "数量输入成功"},
                {"action": "点击提交", "expected": "订单创建成功"}
            ],
            "actual_result": "订单创建成功，返回订单号 123456",
            "status": "passed",  # passed / failed
            "screenshots": ["step1.png", "step2.png"]  # 截图路径
        }
        """
        # 用例标题
        heading = self.doc.add_heading(f"{case_data['case_id']}：{case_data['title']}", level=1)
        # 只改当前标题颜色：必须改 run，不能改 style
        # （style 是文档级样式对象，改它会影响所有同级标题）
        for run in heading.runs:
            run.font.color.rgb = RGBColor(0xB8, 0x5A, 0x3A)  # 朱红

        # 基本信息表格
        table = self.doc.add_table(rows=3, cols=2)
        table.style = 'Table Grid'

        info = [
            ('用例编号', case_data['case_id']),
            ('前置条件', case_data['precondition']),
            ('执行结果', '✓ 通过' if case_data['status'] == 'passed' else '✗ 失败')
        ]

        for i, (key, value) in enumerate(info):
            row = table.rows[i]
            row.cells[0].text = key
            row.cells[1].text = value

        # 测试步骤
        self.doc.add_paragraph('测试步骤：', style='Heading 2')
        steps_table = self.doc.add_table(rows=len(case_data['steps'])+1, cols=3)
        steps_table.style = 'Table Grid'

        # 表头
        header = steps_table.rows[0]
        header.cells[0].text = '步骤'
        header.cells[1].text = '操作'
        header.cells[2].text = '预期结果'

        # 步骤内容
        for i, step in enumerate(case_data['steps'], 1):
            row = steps_table.rows[i]
            row.cells[0].text = str(i)
            row.cells[1].text = step['action']
            row.cells[2].text = step['expected']

        # 实际结果
        self.doc.add_paragraph('实际结果：', style='Heading 2')
        result_para = self.doc.add_paragraph(case_data['actual_result'])
        if case_data['status'] == 'failed':
            result_para.runs[0].font.color.rgb = RGBColor(0xFF, 0x00, 0x00)

        # 截图
        if case_data.get('screenshots'):
            self.doc.add_paragraph('操作截图：', style='Heading 2')
            for screenshot in case_data['screenshots']:
                if os.path.exists(screenshot):
                    self.doc.add_picture(screenshot, width=Inches(6))
                    # 添加截图说明
                    caption = self.doc.add_paragraph(f"图：{os.path.basename(screenshot)}")
                    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER

        # 分页
        self.doc.add_page_break()

    def add_summary(self, total: int, passed: int, failed: int):
        """添加汇总信息"""
        self.doc.add_heading('测试汇总', level=1)

        table = self.doc.add_table(rows=4, cols=2)
        table.style = 'Table Grid'

        info = [
            ('总用例数', str(total)),
            ('通过', str(passed)),
            ('失败', str(failed)),
            ('通过率', f"{(passed/total*100):.1f}%" if total > 0 else "0%")
        ]

        for i, (key, value) in enumerate(info):
            row = table.rows[i]
            row.cells[0].text = key
            row.cells[1].text = value

    def save(self, filepath: str):
        """保存文档"""
        # 确保目录存在
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        self.doc.save(filepath)
        return filepath
