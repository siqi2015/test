"""Synthetic fixtures only. No page scripts, network, or private samples required."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from page_text import Gap, check_parser, extract, preview
from prepare import digest, index_assets, prepare, read_rows


EX = Path(__file__).resolve().parent / "examples"
FLOW = ('<div><div>换乘</div><div><div><div>①</div><div>出站</div>'
        '<div>走东门</div></div><div>→</div><div><div>②</div>'
        '<div>上车</div><div>带票</div></div></div></div>')
BARS = ('<div><div>示意</div><div><div>甲</div><div style="width:20%"></div>'
        '<div style="width:80%"></div><div>仅作参考</div></div></div>')


def page(fragment, tail=";"):
    return ('<main><p>开始</p><figure><script>r.attachShadow();r.innerHTML=' +
            json.dumps(fragment) + tail + '</script></figure><p>结束</p></main>')


class PageTests(unittest.TestCase):
    def test_flow_groups_and_verification(self):
        self.assertIn("libxml2", check_parser())
        value, notes = preview(page(FLOW))
        self.assertEqual(value, "开始\n【配图文字】\n换乘\n- ①\n  出站\n  走东门\n→\n- ②\n  上车\n  带票\n结束")
        self.assertEqual(notes, [{"kind": "widget", "figure": 0}])
        with self.assertRaisesRegex(Gap, "visual_unverified"):
            extract(page(FLOW))
        self.assertEqual(extract(page(FLOW), "verified_widget"), value)

    def test_style_only_marks_are_not_data(self):
        value, notes = preview(page(BARS))
        self.assertIn("仅作参考", value)
        self.assertNotIn("%", value)
        self.assertEqual(notes[-1], {"kind": "visual_relation_unverified", "marks": 2})
        with self.assertRaisesRegex(Gap, "visual_relation_unverified"):
            extract(page(BARS), "verified_widget")

    def test_table_in_widget(self):
        table = '<table><tr><th>站点</th><th>票价(元)</th></tr><tr><td>乙</td><td>6</td></tr></table>'
        self.assertIn("站点：乙 | 票价(元)：6", extract(page('<div>'+table+'</div>'), "verified_widget"))
        with self.assertRaisesRegex(Gap, "missing_headers"):
            preview(page(table.replace('th>', 'td>')))

    def test_reject_unsupported_markup_or_script(self):
        for sample in [page(FLOW, ";change();"), page(FLOW, '+ "other";'),
                       page(FLOW.replace("div", "svg")), page(FLOW + FLOW),
                       page('<div hidden>hidden</div>'), page('<div onload="x">skip</div>'),
                       page(FLOW).replace("<script>", '<script src="other">'),
                       page(FLOW).replace('r.attachShadow()', 'other()')]:
            with self.subTest(sample=sample[:40]), self.assertRaises(Gap):
                preview(sample)

    def test_real_mount_contract_without_private_code(self):
        suffix = ';/* fixture */'
        markup = ('<figure><div class="widget-mount" id="mount"></div><p>尾注</p>'
                  '<script>(function(){var h=document.getElementById("mount");'
                  'if(h){var r=h.attachShadow({mode:"open"});r.innerHTML='
                  + json.dumps(FLOW) + suffix + '</script></figure>')
        with patch('page_text._FIT', digest(suffix)):
            value = extract(markup, "verified_widget")
            self.assertLess(value.index('带票'), value.index('尾注'))
            for sample in (markup.replace('id="mount"', 'id="other"'),
                           markup.replace('尾注', '<b id="mount">x</b>'),
                           markup.replace(suffix, suffix+'unexpected()')):
                with self.assertRaises(Gap):
                    preview(sample)

    def test_image_is_a_separate_asset(self):
        viewer = '/* fixture */'
        markup = ('<figure><img onclick="__openViewer(this.src)" src="data:image/jpeg;base64,YQ==">'
                  '<script>' + viewer + '</script></figure><p>请带伞。</p>')
        with self.assertRaisesRegex(Gap, "unverified_script"):
            preview(markup)
        with patch('page_text._VIEWER', digest(viewer)):
            value, notes = preview(markup)
            self.assertEqual(value, "请带伞。")
            self.assertEqual(notes[0]['kind'], 'visual_unverified')
            self.assertNotIn('data:image', str(notes))
            with self.assertRaisesRegex(Gap, 'visual_unverified'):
                extract(markup)
            self.assertEqual(extract(markup, "redundant"), value)

    def test_same_task_only_target_detail_changes(self):
        row = next(read_rows(EX/'tasks.jsonl'))[1]
        assets = index_assets(EX/'assets.jsonl')
        record = next(iter(assets.values()))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/'page.html'
            a, _ = prepare(row, {}, root)
            for fragment, status, expected in [(FLOW, "partial", "unverified_completeness"),
                                                 (BARS, "complete", "visual_relation_unverified"),
                                                 (FLOW, "complete", "verified")]:
                path.write_text(page(fragment), encoding='utf-8')
                record.update(file=path.name, sha256=digest(path.read_bytes()),
                              visual="verified_widget", text_status=status)
                b, log = prepare(row, assets, root)
                self.assertEqual(log['feeds'][0]['reason'], expected)
                if expected == "verified":
                    body = b['output']['cards'][1]['feedInfo'].pop('detailContent')
                    self.assertIn('带票', body)
                self.assertEqual(a, b)
